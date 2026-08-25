"""How long does the CP-SAT approach need to reach the legacy result?

The legacy MILP's headline tile is 198 solar panels, 168 accumulators, 5
substations and 10 medium poles: an exact cover of a 50x50 tile producing
8316 kW at normal quality. Finding it from scratch is the Stage A+B problem,
which the original could not solve directly -- `legacy/solve_system_highs.py`
is documented as "days to weeks on one core", and the tile that actually
shipped came out of a population search over pre-chosen networks.

This measures the other side of that: wall clock for the CP-SAT model to
produce a tile that matches the legacy result -- same panel count, same
accumulator count, same sustained power -- with the electric network searched
rather than supplied. Three timings per run:

    build     seconds spent constructing the model
    target    seconds until the first incumbent that matches the legacy tile
    proof     seconds until the search closes the bound

`--stage b` is the easier question for contrast: hand the solver a network and
let it pack only. `--stage joint` is the honest one, where the substations and
poles are variables like everything else.

    uv run python tools/legacy_target_bench.py --stage joint --workers 16
    uv run python tools/legacy_target_bench.py --sweep-workers 1,2,4,8,16,32
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass, asdict
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from ortools.sat.python import cp_model  # noqa: E402

from factorio_solar import config as cfgmod  # noqa: E402
from factorio_solar import network as netmod  # noqa: E402
from factorio_solar.backends import cpsat  # noqa: E402

# legacy/README.md: "198 solar panels, 168 accumulators, 5 substations, 10
# medium poles and 1 roboport, an exact cover of all 2500 tiles" -> 8316 kW.
TARGET = dict(panels=198, accumulators=168, substations=5, medium_poles=10,
              power_kw=8316.0, tiles=2500)


SEEDS = ROOT / "legacy" / "staged_seeds"
_PAIR = re.compile(r"\((\d+),\s*(\d+)\)")


def seed_network(path: Path) -> tuple[list, list]:
    """Read a Stage-A seed from the population run that produced 8316 kW.

    The seeds are comment lines, not solution vectors: the network is written
    out as `# Substations = ((4, 20), ...)` and `# Medium poles = (...)`.
    """
    substations, poles = [], []
    for line in path.read_text().splitlines():
        pairs = [(int(r), int(c)) for r, c in _PAIR.findall(line)]
        if "Substations" in line:
            substations = pairs
        elif "Medium poles" in line:
            poles = pairs
    if not substations and not poles:
        raise ValueError(f"{path} carries no network")
    return substations, poles


@dataclass
class Timing:
    stage: str
    label: str
    workers: int
    build_s: float
    target_s: float | None
    proof_s: float | None
    total_s: float
    power_kw: float
    panels: int
    accumulators: int
    substations: int
    medium_poles: int
    tiles_used: int
    status: str
    incumbents: int
    hit_target: bool
    trajectory: list

    def line(self) -> str:
        target = f"{self.target_s:8.2f}s" if self.target_s is not None else "    ---- "
        proof = f"{self.proof_s:8.2f}s" if self.proof_s is not None else "    ---- "
        return (f"{self.label:>16} {self.workers:>4}  {self.build_s:7.2f}s "
                f"{target} {proof}  {self.power_kw:9.1f} kW  "
                f"{self.panels:>3}p {self.accumulators:>3}a "
                f"{self.substations:>2}s {self.medium_poles:>2}m  "
                f"{self.tiles_used}/{TARGET['tiles']}  {self.status}")


class _Watch(cp_model.CpSolverSolutionCallback):
    """Timestamp every improving incumbent; optionally stop on the target."""

    def __init__(self, handles, scale, target_scaled, stop_on_target):
        super().__init__()
        self._handles = handles
        self._scale = scale
        self._target = target_scaled
        self._stop = stop_on_target
        self.trajectory: list[tuple[float, float]] = []
        self.target_s: float | None = None
        self.count = 0

    def on_solution_callback(self):
        self.count += 1
        scaled = self.value(self._handles["scaled_power"])
        self.trajectory.append((round(self.wall_time, 3),
                                round(scaled / self._scale, 3)))
        if self.target_s is None and scaled >= self._target:
            self.target_s = self.wall_time
            if self._stop:
                self.stop_search()


def _count(solver, bag) -> int:
    return sum(1 for var in bag.values() if solver.value(var))


def run(stage: str, workers: int, seconds: float, *, exact_cover: bool,
        stop_on_target: bool, config_path: Path, fix_target: bool = False,
        seed: Path | None = None, label: str | None = None) -> Timing:
    config = cfgmod.load(config_path)
    fix_panels = TARGET["panels"] if fix_target else None
    fix_accumulators = TARGET["accumulators"] if fix_target else None

    build_start = time.perf_counter()
    if stage == "joint":
        model, handles = cpsat.build_joint(
            config,
            substations=TARGET["substations"],
            medium_poles=TARGET["medium_poles"],
            exact_cover=exact_cover,
            fix_panels=fix_panels,
            fix_accumulators=fix_accumulators,
            # The legacy model is toroidal throughout: footprints and supply
            # windows both wrap. Matching it here keeps the comparison honest.
            self_contained=False,
        )
    else:
        if seed is not None:
            sub_pairs, pole_pairs = seed_network(seed)
            substations = tuple(config.index(r, c) for r, c in sub_pairs)
            medium_poles = tuple(config.index(r, c) for r, c in pole_pairs)
        else:
            substations, medium_poles = netmod.build(config)
        model, handles = cpsat.build_stage_b(
            config, substations=substations, medium_poles=medium_poles,
            exact_cover=exact_cover, standalone=False,
            fix_panels=fix_panels, fix_accumulators=fix_accumulators,
        )
    build_s = time.perf_counter() - build_start

    panel_coeff, accumulator_coeff, scale = config.power.integer_objective
    target_scaled = int(Fraction(TARGET["power_kw"]) * scale)

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = workers
    solver.parameters.max_time_in_seconds = seconds
    watch = _Watch(handles, scale, target_scaled, stop_on_target)
    status = solver.solve(model, watch)

    names = {cp_model.OPTIMAL: "OPTIMAL", cp_model.FEASIBLE: "FEASIBLE",
             cp_model.INFEASIBLE: "INFEASIBLE", cp_model.UNKNOWN: "UNKNOWN"}
    feasible = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)

    panels = _count(solver, handles["panels"]) if feasible else 0
    accumulators = _count(solver, handles["accumulators"]) if feasible else 0
    if handles.get("joint"):
        # Only meaningful once a solution exists: reading variable values off a
        # solver that returned UNKNOWN yields garbage, not zeros.
        substation_count = _count(solver, handles["substation_vars"]) if feasible else 0
        pole_count = _count(solver, handles["pole_vars"]) if feasible else 0
    else:
        substation_count = len(handles["substations"])
        pole_count = len(handles["medium_poles"])
    power = (solver.value(handles["scaled_power"]) / scale) if feasible else 0.0
    tiles = (panels * config.solar.size**2
             + accumulators * config.accumulator.size**2
             + substation_count * config.substation.size**2
             + pole_count * config.medium_pole.size**2
             + len(handles["roboports"]) * config.roboport.size**2)

    return Timing(
        stage=stage,
        label=label or stage,
        workers=workers,
        build_s=build_s,
        target_s=watch.target_s,
        # A proved INFEASIBLE is a closed search too, not a timeout.
        proof_s=(solver.wall_time
                 if status in (cp_model.OPTIMAL, cp_model.INFEASIBLE) else None),
        total_s=build_s + solver.wall_time,
        power_kw=power,
        panels=panels,
        accumulators=accumulators,
        substations=substation_count,
        medium_poles=pole_count,
        tiles_used=tiles,
        status=names.get(status, str(status)),
        incumbents=watch.count,
        hit_target=watch.target_s is not None,
        trajectory=watch.trajectory,
    )


HEADER = (f"{'arm':>16} {'wrk':>4}  {'build':>8} {'target':>9} {'proof':>9}  "
          f"{'power':>12}  counts            tiles      status")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path,
                        default=ROOT / "config" / "runs" / "nauvis_normal_permanent_8316kw.toml")
    parser.add_argument("--stage", default="joint", choices=("joint", "b"))
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--sweep-workers", type=str, default=None,
                        metavar="1,2,4,...")
    parser.add_argument("--seconds", type=float, default=600.0)
    parser.add_argument("--exact-cover", action="store_true")
    parser.add_argument("--keep-going", action="store_true",
                        help="do not stop at the target; run on to the proof")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--fix-target", action="store_true",
                        help="fix the counts to the legacy tile: a decision "
                             "problem, the way the legacy population search "
                             "was hardcoded to its target")
    parser.add_argument("--seed", type=Path, default=None, metavar="SEED.sol",
                        help="stage b on one legacy Stage-A seed network")
    parser.add_argument("--seed-all", action="store_true",
                        help="stage b on every legacy seed network in turn")
    parser.add_argument("--label", default=None)
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args(argv)

    worker_counts = ([int(w) for w in args.sweep_workers.split(",")]
                     if args.sweep_workers else [args.workers])

    print(f"target: {TARGET['panels']} panels, {TARGET['accumulators']} "
          f"accumulators, {TARGET['power_kw']:.0f} kW  "
          f"(legacy 50x50 normal-quality tile)")
    print(f"config: {args.config.name}   limit {args.seconds:g}s   "
          f"stage {args.stage}"
          f"{'   exact cover' if args.exact_cover else ''}")
    print()
    print(HEADER)
    print("-" * len(HEADER))

    seeds = (sorted(SEEDS.glob("seed_*.sol")) if args.seed_all
             else [args.seed])

    results = []
    for workers in worker_counts:
        for seed in seeds:
            for _ in range(args.repeat):
                label = args.label or (seed.stem if seed else args.stage)
                timing = run(args.stage, workers, args.seconds,
                             exact_cover=args.exact_cover,
                             stop_on_target=not args.keep_going,
                             config_path=args.config, fix_target=args.fix_target,
                             seed=seed, label=label)
                results.append(timing)
                print(timing.line(), flush=True)

    if args.json:
        args.json.write_text(json.dumps([asdict(r) for r in results], indent=2))
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
