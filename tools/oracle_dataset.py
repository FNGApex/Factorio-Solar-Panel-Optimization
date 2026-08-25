"""Label networks with the exact Stage B oracle, in parallel, to a JSONL file.

Every line is a network and a proof: `packs` is true when CP-SAT found an exact
cover of the chart cell around that network, false when it proved none exists.
Nothing here is a heuristic verdict - an undecided solve is recorded as such and
never as a failure.

Two reasons this file exists.

**It is the CNN's training set.** The packability filter the project wants is a
learned surrogate for this oracle, and every call made here is a labelled
example that costs nothing extra.

**It measures how brittle packability is.** The `--seed` mode perturbs a network
that is KNOWN to pack - move one distributor, keep every exact condition - and
asks how far you can walk before the packing dies. That number is the honest
difficulty of Stage A: if a single tile of movement kills it, no generator will
stumble on an answer, and the search has to be led there.

    uv run python tools/oracle_dataset.py CONFIG --seed legacy \
        --samples 2000 --moves 1 --workers 24 --out results/dataset.jsonl

    uv run python tools/oracle_dataset.py CONFIG \
        --networks results/gpu_stage_a.json --workers 24 --out results/gpu.jsonl
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from factorio_solar import chart as chartmod                # noqa: E402
from factorio_solar import config as cfgmod                 # noqa: E402
from factorio_solar import network as netmod                # noqa: E402
from factorio_solar.geometry import Torus                   # noqa: E402

# The decoded legacy tiles, both proven optimal for their own cell. These are
# the only networks the project knows to pack, so they are where a walk has to
# start.
LEGACY = {
    "legacy": (
        [(5, 38), (21, 12), (21, 30), (38, 8), (39, 30)],
        [(5, 2), (5, 9), (5, 16), (6, 23), (6, 30),
         (10, 46), (17, 46), (24, 46), (31, 44), (40, 44)],
    ),
}

_STATE: dict = {}


def _setup(config_path):
    """One config and one cell per worker process, built once."""
    config = cfgmod.load(config_path)
    settings = config.network
    _STATE["config"] = config
    _STATE["cell"] = chartmod.cell(config, int(settings["panels"]),
                                   int(settings["substations"]))


def exact_conditions(config, substations, poles):
    """Every necessary condition the project can state, cheaply.

    Returns ``(ok, reason)``. This is the filter the oracle sits behind: a
    network that fails here is refuted without a solve.
    """
    sub_roots = [r * config.cols + c for r, c in substations]
    pole_roots = [r * config.cols + c for r, c in poles]
    if len(set(sub_roots)) != len(sub_roots) or len(set(pole_roots)) != len(pole_roots):
        return False, "duplicate position"
    try:
        netmod._reject_overlaps(config, tuple(sub_roots), tuple(pole_roots))
    except netmod.NetworkError:
        return False, "overlap"

    torus = Torus(config.rows, config.cols, config.periodic)
    reached = set()
    for roots, spec in ((sub_roots, config.substation),
                        (pole_roots, config.medium_pole)):
        lo, hi = netmod.placement_window(config, spec)
        for root in roots:
            reached.update(int(t) for t in torus.window(root, lo, hi))
    if len(reached) != torus.area:
        return False, "reach"

    picked = ([(root, config.substation) for root in sub_roots]
              + [(root, config.medium_pole) for root in pole_roots])
    certificate = netmod.periodic_certificate(config, picked)
    if not certificate["one_network"]:
        return False, "periodic"
    if not netmod.admits_colour_completion(
            netmod.colour_pattern(config, pole_roots)):
        return False, "colour"
    return True, "ok"


def _judge(job):
    """Run the oracle on one network. Executed in a worker process."""
    from ortools.sat.python import cp_model
    from factorio_solar.backends import cpsat

    substations, poles, seconds = job
    config, cell = _STATE["config"], _STATE["cell"]
    ok, reason = exact_conditions(config, substations, poles)
    if not ok:
        return {"substations": substations, "medium_poles": poles,
                "packs": False, "proof": f"refuted by the {reason} condition",
                "seconds": 0.0}

    sub_roots = tuple(r * config.cols + c for r, c in substations)
    pole_roots = tuple(r * config.cols + c for r, c in poles)
    started = time.perf_counter()
    try:
        model, _ = cpsat.build_stage_b(
            config, substations=sub_roots, medium_poles=pole_roots,
            exact_cover=True, standalone=False,
            fix_panels=cell.panels, fix_accumulators=cell.accumulators)
    except ValueError:
        return {"substations": substations, "medium_poles": poles,
                "packs": False, "proof": "a tile no building can cover",
                "seconds": time.perf_counter() - started}

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.max_time_in_seconds = seconds
    status = solver.solve(model)
    elapsed = time.perf_counter() - started
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        proof, packs = "exact cover found", True
    elif status == cp_model.INFEASIBLE:
        proof, packs = "proved infeasible", False
    else:
        proof, packs = "undecided", None
    return {"substations": substations, "medium_poles": poles,
            "packs": packs, "proof": proof, "seconds": elapsed}


def perturb(config, network, moves, rng):
    """Move `moves` distributors of `network` to random legal positions."""
    substations, poles = [list(x) for x in network[0]], [list(x) for x in network[1]]
    for _ in range(moves):
        if rng.random() < len(poles) / (len(poles) + len(substations)):
            target, size = poles, config.medium_pole.size
        else:
            target, size = substations, config.substation.size
        slot = rng.randrange(len(target))
        target[slot] = [rng.randrange(config.rows), rng.randrange(config.cols)]
    return ([tuple(x) for x in substations], [tuple(x) for x in poles])


def nudge(config, network, span, rng):
    """Move ONE distributor by at most `span` tiles on each axis.

    The local walk. A teleport asks whether a random network packs; this asks
    whether a network that packs still packs after the smallest change the
    board allows, which is the sharper question.
    """
    substations, poles = [list(x) for x in network[0]], [list(x) for x in network[1]]
    target = poles if rng.random() < len(poles) / (len(poles) + len(substations)) \
        else substations
    slot = rng.randrange(len(target))
    row, column = target[slot]
    target[slot] = [(row + rng.randint(-span, span)) % config.rows,
                    (column + rng.randint(-span, span)) % config.cols]
    return ([tuple(x) for x in substations], [tuple(x) for x in poles])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path)
    parser.add_argument("--seed", choices=sorted(LEGACY),
                        help="walk outwards from a network known to pack")
    parser.add_argument("--networks", type=Path,
                        help="label the networks in a gpu_stage_a.py file")
    parser.add_argument("--samples", type=int, default=500)
    parser.add_argument("--moves", type=int, default=1,
                        help="teleport this many distributors per sample")
    parser.add_argument("--span", type=int, default=0,
                        help="if set, nudge ONE distributor by at most this "
                             "much instead of teleporting")
    parser.add_argument("--seconds", type=float, default=20.0)
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--rng", type=int, default=0)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    config = cfgmod.load(args.config)
    settings = config.network
    cell = chartmod.cell(config, int(settings["panels"]),
                         int(settings["substations"]))
    rng = random.Random(args.rng)

    jobs = []
    if args.networks:
        data = json.loads(args.networks.read_text())
        for net in data["networks"]:
            jobs.append(([tuple(x) for x in net["substations"]],
                         [tuple(x) for x in net["medium_poles"]],
                         args.seconds))
    if args.seed:
        base = LEGACY[args.seed]
        jobs.append((base[0], base[1], args.seconds))     # the control
        for _ in range(args.samples):
            network = (nudge(config, base, args.span, rng) if args.span
                       else perturb(config, base, args.moves, rng))
            jobs.append((network[0], network[1], args.seconds))

    print(f"cell        {cell.describe()}")
    print(f"jobs        {len(jobs)}")
    print(f"workers     {args.workers}\n", flush=True)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    tally = {True: 0, False: 0, None: 0}
    refuted = 0
    started = time.perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers, initializer=_setup,
                             initargs=(args.config,)) as pool, \
            args.out.open("w") as handle:
        for index, row in enumerate(pool.map(_judge, jobs, chunksize=4), 1):
            tally[row["packs"]] += 1
            refuted += row["proof"].startswith("refuted")
            handle.write(json.dumps(row) + "\n")
            if row["packs"]:
                print(f"  [{index}] PACKS  {row['substations']} "
                      f"{row['medium_poles']}", flush=True)
            elif index % 200 == 0:
                print(f"  [{index}/{len(jobs)}] {tally[True]} pack, "
                      f"{tally[False]} refuted, {tally[None]} undecided, "
                      f"{time.perf_counter() - started:.0f}s", flush=True)

    elapsed = time.perf_counter() - started
    print(f"\nlabelled    {len(jobs)} network(s) in {elapsed:.1f}s "
          f"({len(jobs) / elapsed:.1f}/s)")
    print(f"packs       {tally[True]}")
    print(f"refuted     {tally[False]} "
          f"({refuted} by a cheap condition before any solve)")
    print(f"undecided   {tally[None]}")
    print(f"written     {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
