"""The full cycle: chart cell -> many Stage A networks -> Stage B oracle.

One Stage A network is not enough, and that is not a bug in Stage A. The
placement-reach rule it enforces is **necessary but not sufficient**: a network
can satisfy reach, roboport power, non-overlap and connectivity and still admit
no exact cover at all. We measured exactly that - the first network Stage A
produced for cell (198 panels, 5 substations) passed all four rules, and Stage B
proved an upper bound of 8255.9 kW on it, below the 8316 the cell is worth.

So Stage A streams candidates and Stage B judges them. That is the author's own
two-stage loop:

    "first finding as many good electric networks with valid connectivity and
     tileability as possible, and then going through them one by one to see if
     they allow good packing of the remaining buildings around them"

The difference is the cost of the inner test. The author scanned "around 200
networks" by hand for the 8358 tile and needed weeks of scripted iteration for
the permanent-roboport one. Asked as a decision problem - fix the panel and
accumulator counts, demand an exact cover - CP-SAT settles a network in about
0.03 s, so a scan of hundreds is minutes.

    uv run python tools/stage_loop.py config/runs/nauvis_normal_permanent_target8316kw_stage-a.toml \
        --scan 200 --out results/loop --blueprint

The oracle is exact: INFEASIBLE is a proof that this network cannot host the
cell, not a timeout. Networks that time out instead are counted separately and
reported, never silently treated as failures.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from ortools.sat.python import cp_model                    # noqa: E402

from factorio_solar import blueprint as blueprint_module    # noqa: E402
from factorio_solar import chart as chartmod                # noqa: E402
from factorio_solar import config as cfgmod                 # noqa: E402
from factorio_solar import network as netmod                # noqa: E402
from factorio_solar.backends import cpsat                   # noqa: E402
from factorio_solar.runlog import configure                 # noqa: E402


@dataclass
class Scan:
    """Tally over the candidate networks tested."""

    tested: int = 0
    infeasible: int = 0
    unknown: int = 0
    packed: int = 0
    seconds: float = 0.0

    def line(self) -> str:
        return (f"scanned {self.tested} network(s) in {self.seconds:.1f}s: "
                f"{self.infeasible} proved unpackable, {self.unknown} "
                f"undecided, {self.packed} packed")


def oracle(config, substations, poles, cell, *, seconds: float, workers: int):
    """Can this network host the chart cell exactly? Proof either way.

    Fixing both counts and demanding an exact cover turns the packing into a
    decision problem, which is what makes it cheap. ``None`` means the solver
    ran out of time - undecided, not refuted.
    """
    # Cover propagation first (docs/19): a ~30 ms proof that refuses almost
    # every network the full solve refuses, and has never refused one that
    # packs. It makes the scan an order of magnitude cheaper per candidate.
    if cpsat.presolve_refutes(config, substations=substations,
                              medium_poles=poles, panels=cell.panels,
                              accumulators=cell.accumulators):
        return False, None
    try:
        model, handles = cpsat.build_stage_b(
            config, substations=substations, medium_poles=poles,
            exact_cover=True, standalone=False,
            fix_panels=cell.panels, fix_accumulators=cell.accumulators,
        )
    except ValueError:
        # A tile no building can cover: an exact cover is impossible outright.
        return False, None
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = workers
    solver.parameters.max_time_in_seconds = seconds
    status = solver.solve(model)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return True, (solver, handles)
    if status == cp_model.INFEASIBLE:
        return False, None
    return None, None


def harvest(config, solver, handles, cell):
    """Turn a satisfied oracle model into the CLI's solution shape."""
    chosen = lambda bag: tuple(sorted(r for r, v in bag.items()
                                      if solver.value(v)))
    panels = chosen(handles["panels"])
    accumulators = chosen(handles["accumulators"])
    used = (len(panels) * config.solar.size ** 2
            + len(accumulators) * config.accumulator.size ** 2
            + len(handles["substations"]) * config.substation.size ** 2
            + len(handles["medium_poles"]) * config.medium_pole.size ** 2
            + len(handles["roboports"]) * config.roboport.size ** 2)
    return cpsat.Solution(
        status="OPTIMAL",
        power_kw=cell.power_kw,
        panels=panels,
        accumulators=accumulators,
        substations=handles["substations"],
        medium_poles=handles["medium_poles"],
        roboports=handles["roboports"],
        wall_time_s=solver.wall_time,
        proven_optimal=False,
        covered_tiles=used,
        total_tiles=handles["torus"].area,
    )


def write_solution(path: Path, config, solution) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "run": config.name,
        "blueprint": blueprint_module.from_solution(solution, config,
                                                    label=config.name),
        "rows": config.rows, "cols": config.cols,
        "qualities": config.qualities,
        "power_kw": float(solution.power_kw),
        "kw_per_tile": float(solution.power_kw) / solution.total_tiles,
        "proven_optimal": solution.proven_optimal,
        "exact_cover": solution.is_exact_cover,
        "solar_panels": [config.coordinate(i) for i in solution.panels],
        "accumulators": [config.coordinate(i) for i in solution.accumulators],
        "substations": [config.coordinate(i) for i in solution.substations],
        "medium_poles": [config.coordinate(i) for i in solution.medium_poles],
        "roboports": [config.coordinate(i) for i in solution.roboports],
    }, indent=2) + "\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path)
    parser.add_argument("--scan", type=int, default=200,
                        help="how many candidate networks to test at most")
    parser.add_argument("--oracle-seconds", type=float, default=10.0,
                        help="per-network decision budget")
    parser.add_argument("--stage-a-seconds", type=float, default=600.0)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--max-rounds", type=int, default=4000,
                        help="Stage A solve rounds across the whole scan")
    parser.add_argument("--out", type=Path, default=Path("results/loop"))
    parser.add_argument("--blueprint", action="store_true",
                        help="write the blueprint string beside the solution")
    parser.add_argument("-v", "--verbose", action="count", default=1)
    args = parser.parse_args(argv)

    configure(args.verbose)
    config = cfgmod.load(args.config)
    settings = config.network
    cell = chartmod.cell(config, int(settings["panels"]),
                         int(settings["substations"]))

    print(f"run          {config.name}")
    print(f"target cell  {cell.describe()}")
    print(f"network      {cell.substations} substations + up to "
          f"{cell.spare_tiles} medium poles = {cell.network_tiles} tiles")
    print(f"oracle       exact cover, {cell.panels} panels, "
          f"{cell.accumulators} accumulators, {args.oracle_seconds:g}s each")
    print(f"scan         up to {args.scan} network(s)\n")

    if cell.verdict is chartmod.Verdict.IMPOSSIBLE:
        print("cell is impossible by the four-colour parity theorem; nothing "
              "to scan")
        return 1

    scan = Scan()
    started = time.perf_counter()
    networks = netmod.iter_placement_covers(
        config,
        seconds=args.stage_a_seconds,
        workers=args.workers,
        max_rounds=args.max_rounds,
        composition=(cell.substations, cell.spare_tiles),
        corners=bool(settings.get("corners", True)),
        max_depth=int(settings.get("max_depth", 0)),
        # The colour cut (docs/02-model.md 2.7) belongs in the generator, not
        # in this loop: every network the stream yields then already satisfies
        # a condition the oracle would otherwise have to spend a solve
        # refuting. It is sound here because the cell fixes an exact cover.
        colour_cuts=bool(settings.get("colour_cuts", True)),
    )

    for substations, poles in networks:
        if scan.tested >= args.scan:
            print(f"\nreached the {args.scan}-network scan limit")
            break
        scan.tested += 1
        verdict, payload = oracle(config, substations, poles, cell,
                                  seconds=args.oracle_seconds,
                                  workers=args.workers)
        elapsed = time.perf_counter() - started
        mark = {True: "PACKS", False: "unpackable", None: "undecided"}[verdict]
        print(f"  [{scan.tested:>4}] {len(substations)}s {len(poles):>2}m  "
              f"{mark:<11} {elapsed:>7.1f}s", flush=True)
        if verdict is False:
            scan.infeasible += 1
            continue
        if verdict is None:
            scan.unknown += 1
            continue

        scan.packed += 1
        scan.seconds = elapsed
        solver, handles = payload
        solution = harvest(config, solver, handles, cell)
        print(f"\n{solution.describe(config)}")
        print(f"\n{scan.line()}")

        args.out.mkdir(parents=True, exist_ok=True)
        solution_path = args.out / f"{config.name}_packed.json"
        write_solution(solution_path, config, solution)
        print(f"solution  {solution_path}")
        if args.blueprint:
            string = blueprint_module.from_solution(solution, config,
                                                    label=config.name)
            bp_path = args.out / f"{config.name}_packed.txt"
            bp_path.write_text(string + "\n")
            print(f"blueprint {bp_path}")
        return 0

    scan.seconds = time.perf_counter() - started
    print(f"\n{scan.line()}")
    print("no network in this scan can host the cell")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
