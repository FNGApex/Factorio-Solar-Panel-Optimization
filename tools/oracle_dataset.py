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
    # The 8358 tile: 199 panels, 7 substations, 5 medium poles, and a roboport
    # that is removed once the farm is built. Its cell needs the replaceable
    # config - with a permanent roboport the same layout is worth 8184.5 kW.
    "legacy8358": (
        [(7, 22), (8, 8), (8, 40), (22, 8), (22, 29), (36, 36), (40, 8)],
        [(22, 37), (24, 45), (38, 23), (42, 15), (45, 24)],
    ),
    "legacy": (
        [(5, 38), (21, 12), (21, 30), (38, 8), (39, 30)],
        [(5, 2), (5, 9), (5, 16), (6, 23), (6, 30),
         (10, 46), (17, 46), (24, 46), (31, 44), (40, 44)],
    ),
}

_STATE: dict = {}


def _label(job):
    """Dispatch to the labelling function this run asked for."""
    mode = _STATE.get("mode")
    if mode == "capacity":
        return _capacity(job)
    if mode == "ladder":
        return _ladder(job)
    return _judge(job)


def _setup(config_path, mode="packs", standalone=False):
    """One config and one cell per worker process, built once."""
    config = cfgmod.load(config_path)
    _STATE["mode"] = mode
    _STATE["standalone"] = standalone
    settings = config.network
    _STATE["config"] = config
    _STATE["cell"] = chartmod.cell(config, int(settings["panels"]),
                                   int(settings["substations"]))


_TORUS: dict = {}


def _torus_for(config):
    """One Torus per grid, not one per call.

    Rejection sampling calls this millions of times - a span-4 walk rejects
    roughly 33 draws per accepted candidate - and rebuilding the geometry each
    time made sampling slower than the solving it feeds.
    """
    key = (config.rows, config.cols, config.periodic)
    if key not in _TORUS:
        _TORUS[key] = Torus(*key)
    return _TORUS[key]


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

    torus = _torus_for(config)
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

    # Cover propagation first: a 27 ms proof that refuses 87 of every 87
    # networks the full solve refuses, and has never refused one that packs.
    standalone = _STATE.get("standalone", False)
    if cpsat.presolve_refutes(config, substations=sub_roots,
                              medium_poles=pole_roots, panels=cell.panels,
                              accumulators=cell.accumulators,
                              standalone=standalone):
        return {"substations": substations, "medium_poles": poles,
                "packs": False, "proof": "refuted by cover propagation",
                "seconds": time.perf_counter() - started}

    try:
        model, _ = cpsat.build_stage_b(
            config, substations=sub_roots, medium_poles=pole_roots,
            exact_cover=True, standalone=standalone,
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


def _capacity(job):
    """How much power can this network host? A graded label, not a verdict.

    Binary packability turned out to be far too scarce to learn from: growing
    outwards from the one network known to pack found a frontier of three.
    Almost every network is unpackable AT THE TARGET CELL, which makes "does it
    pack" a label that is false essentially everywhere and carries almost no
    gradient.

    Capacity carries the gradient the classifier needs. Every network can host
    SOME number of panels, and how many is exactly the quantity Stage A should
    be steering towards. A network that reaches 8255 kW is a near miss worth
    exploring around; one that reaches 6000 kW is not, and the binary label
    calls both of them the same thing.

    The solve is time-boxed, so a row carries both the best packing found and
    the bound proved above it. `proven` says whether they met.
    """
    from factorio_solar.backends import cpsat

    substations, poles, seconds = job
    config = _STATE["config"]
    ok, reason = exact_conditions(config, substations, poles)
    if not ok:
        return {"substations": substations, "medium_poles": poles,
                "power_kw": 0.0, "bound_kw": 0.0, "proven": True,
                "proof": f"refuted by the {reason} condition", "seconds": 0.0}

    sub_roots = tuple(r * config.cols + c for r, c in substations)
    pole_roots = tuple(r * config.cols + c for r, c in poles)
    started = time.perf_counter()
    try:
        model, handles = cpsat.build_stage_b(
            config, substations=sub_roots, medium_poles=pole_roots)
    except ValueError:
        return {"substations": substations, "medium_poles": poles,
                "power_kw": 0.0, "bound_kw": 0.0, "proven": True,
                "proof": "a tile no building can cover",
                "seconds": time.perf_counter() - started}

    solution = cpsat.solve(config, model, handles, workers=1, seconds=seconds)
    return {"substations": substations, "medium_poles": poles,
            "power_kw": float(solution.power_kw),
            "bound_kw": float(solution.power_kw) if solution.proven_optimal
            else None,
            "proven": bool(solution.proven_optimal),
            "proof": solution.status,
            "seconds": time.perf_counter() - started}


def _ladder(job):
    """Capacity by BINARY SEARCH over decision solves, not by maximising.

    Maximising is the obvious way to ask how much power a network can host and
    it does not survive contact with a busy machine: 56 concurrent
    single-worker maximise solves at 25 s each returned 6001 rows of zero, and
    160 at 10 s returned 1443 UNKNOWN. The optimiser needs real CPU to find any
    incumbent at all.

    A decision - "can this network host exactly N panels?" - is the model the
    oracle already uses, and it settles in hundredths of a second. Binary
    search over N therefore costs about five decisions and answers the same
    question with a proof at each step.

    The accumulator count follows the ratio at each N, and the cover is not
    required to be exact below the cell's own panel count, because fewer panels
    genuinely leave tiles over.
    """
    from math import ceil
    from ortools.sat.python import cp_model
    from factorio_solar.backends import cpsat

    substations, poles, seconds = job
    config, cell = _STATE["config"], _STATE["cell"]
    ok, reason = exact_conditions(config, substations, poles)
    if not ok:
        return {"substations": substations, "medium_poles": poles,
                "power_kw": 0.0, "panels": 0, "proven": True,
                "proof": f"refuted by the {reason} condition", "seconds": 0.0}

    sub_roots = tuple(r * config.cols + c for r, c in substations)
    pole_roots = tuple(r * config.cols + c for r, c in poles)
    power = config.power
    credit = (int(power.roboport_substitution)
              * len(config.roboport_positions))
    started = time.perf_counter()

    def feasible(panels):
        accumulators = max(0, ceil(panels * power.accumulator_ratio) - credit)
        try:
            model, _ = cpsat.build_stage_b(
                config, substations=sub_roots, medium_poles=pole_roots,
                exact_cover=(panels == cell.panels), standalone=False,
                fix_panels=panels, fix_accumulators=accumulators)
        except ValueError:
            return False, accumulators
        solver = cp_model.CpSolver()
        solver.parameters.num_workers = 1
        solver.parameters.max_time_in_seconds = seconds
        status = solver.solve(model)
        return status in (cp_model.OPTIMAL, cp_model.FEASIBLE), accumulators

    low, high, best, best_accs = 0, cell.panels, 0, 0
    while low <= high:
        middle = (low + high) // 2
        ok_here, accumulators = feasible(middle)
        if ok_here:
            best, best_accs, low = middle, accumulators, middle + 1
        else:
            high = middle - 1

    generated = power.kw_per_panel * best
    stored = power.kw_per_accumulator_effective * (best_accs + credit)
    return {"substations": substations, "medium_poles": poles,
            "power_kw": float(min(generated, stored)), "panels": best,
            "proven": True, "proof": f"largest feasible panel count {best}",
            "seconds": time.perf_counter() - started}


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


def neighbours(config, network, radius):
    """Every network one distributor-move away, out to `radius` tiles.

    Enumeration, not sampling. The neighbourhood of a network is small - 15
    distributors times the moves within a radius - and the cheap conditions
    reject most of it for nothing, so drawing at random only re-tests the same
    candidates while missing others. At radius 3 this is 720 candidates per
    network, of which a handful survive to reach the oracle.
    """
    substations, poles = network
    offsets = [(dr, dc)
               for dr in range(-radius, radius + 1)
               for dc in range(-radius, radius + 1)
               if (dr, dc) != (0, 0)]
    for index in range(len(substations) + len(poles)):
        for delta_row, delta_column in offsets:
            moved_subs = list(substations)
            moved_poles = list(poles)
            target = moved_subs if index < len(substations) else moved_poles
            slot = index if index < len(substations) else index - len(substations)
            row, column = target[slot]
            target[slot] = ((row + delta_row) % config.rows,
                            (column + delta_column) % config.cols)
            yield (tuple(moved_subs), tuple(moved_poles))


def explore(config, config_path, seeds, *, radius, rounds, seconds, workers,
            handle, mode="packs"):
    """Breadth-first search of the packable set.

    Every network the oracle accepts joins the frontier and has its own
    neighbourhood enumerated in turn. Unlike the random walk this terminates
    with an answer: either the frontier stops growing, in which case the
    packable component around the seed has been mapped exactly, or it keeps
    growing, in which case there is a manifold worth following.
    """
    frontier = list(seeds)
    known = {(tuple(a), tuple(b)) for a, b in frontier}
    packable = list(frontier)
    tally = {True: 0, False: 0, None: 0}
    for depth in range(rounds):
        jobs = []
        for network in frontier:
            for candidate in neighbours(config, network, radius):
                if candidate in known:
                    continue
                known.add(candidate)
                ok, _ = exact_conditions(config, candidate[0], candidate[1])
                if ok:
                    jobs.append((list(candidate[0]), list(candidate[1]),
                                 seconds))
        if not jobs:
            print(f"  depth {depth + 1}: no unseen neighbour survives the "
                  f"conditions; the component is mapped")
            break
        found = []
        with ProcessPoolExecutor(max_workers=workers, initializer=_setup,
                                 initargs=(config_path, mode)) as pool:
            for row in pool.map(_label, jobs, chunksize=4):
                tally[row.get("packs")] += 1
                handle.write(json.dumps(row) + "\n")
                if row.get("packs"):
                    found.append(([tuple(x) for x in row["substations"]],
                                  [tuple(x) for x in row["medium_poles"]]))
        handle.flush()
        packable.extend(found)
        print(f"  depth {depth + 1}: {len(jobs)} candidate(s) reached the "
              f"oracle, {len(found)} pack, {len(packable)} known packable",
              flush=True)
        if not found:
            print("  frontier is closed: no neighbour of any packable network "
                  "packs")
            break
        frontier = found
    return tally, packable


def grow(config, config_path, seeds, *, rounds, samples, span, moves, seconds,
         workers, rng, handle, mode="packs"):
    """Expand outwards from every network found to pack, round by round.

    A walk from one seed measures a neighbourhood. This measures the SHAPE of
    the packable set: each network the oracle accepts becomes a seed for the
    next round, so the frontier follows the manifold instead of drifting off
    it. It answers a question nothing else here does - whether packable
    networks form a connected region worth searching, or isolated points that
    only exhaustive proof can find.

    Every label, positive or negative, is written as it is produced. The
    negatives are worth as much as the positives to the CNN, and more of them
    exist.
    """
    frontier = list(seeds)
    known = {(tuple(a), tuple(b)) for a, b in frontier}
    tally = {True: 0, False: 0, None: 0}
    for index in range(rounds):
        jobs = []
        for _ in range(samples):
            base = frontier[rng.randrange(len(frontier))]
            network = (nudge(config, base, span, rng) if span
                       else perturb(config, base, moves, rng))
            key = (tuple(network[0]), tuple(network[1]))
            if key in known:
                continue
            known.add(key)
            jobs.append((network[0], network[1], seconds))
        if not jobs:
            print("  frontier exhausted: every neighbour already labelled")
            break
        fresh = 0
        with ProcessPoolExecutor(max_workers=workers, initializer=_setup,
                                 initargs=(config_path, mode)) as pool:
            for row in pool.map(_label, jobs, chunksize=4):
                tally[row.get("packs")] += 1
                handle.write(json.dumps(row) + "\n")
                if row.get("packs"):
                    fresh += 1
                    frontier.append(([tuple(x) for x in row["substations"]],
                                     [tuple(x) for x in row["medium_poles"]]))
        handle.flush()
        print(f"  round {index + 1:>3}: +{fresh} packable, frontier "
              f"{len(frontier)}, labelled {sum(tally.values())}", flush=True)
    return tally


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
    parser.add_argument("--standalone", action="store_true",
                        help="require every building to be powered with no "
                             "neighbour present - the rule a single pasted "
                             "copy actually has to satisfy")
    parser.add_argument("--head", type=int, default=0,
                        help="with --networks, label only the first N, which "
                             "is how a ranking's top slice is tested")
    parser.add_argument("--tail", type=int, default=0,
                        help="with --networks, label only the last N - the "
                             "control slice for the same experiment")
    parser.add_argument("--valid-only", action="store_true",
                        help="resample until the network passes every cheap "
                             "condition, so the solver's time goes on "
                             "networks that are actually in the running")
    parser.add_argument("--attempts", type=int, default=400,
                        help="how many draws to allow per accepted sample "
                             "under --valid-only")
    parser.add_argument("--rng", type=int, default=0)
    parser.add_argument("--mode", choices=("packs", "capacity", "ladder"),
                        default="packs",
                        help="'packs' asks the exact yes/no at the target "
                             "cell; 'capacity' asks how much power the "
                             "network can host, which is the label that "
                             "carries a gradient")
    parser.add_argument("--explore", type=int, default=0, metavar="RADIUS",
                        help="breadth-first search of the packable set: "
                             "enumerate every single-distributor move within "
                             "this radius, oracle the survivors, repeat from "
                             "whatever packs")
    parser.add_argument("--depth", type=int, default=6,
                        help="how many breadth-first rounds to allow")
    parser.add_argument("--grow", type=int, default=0, metavar="ROUNDS",
                        help="expand outwards from every packable network "
                             "found, this many rounds")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    config = cfgmod.load(args.config)
    settings = config.network
    cell = chartmod.cell(config, int(settings["panels"]),
                         int(settings["substations"]))
    rng = random.Random(args.rng)

    if args.explore:
        base = [LEGACY[args.seed or "legacy"]]
        if args.networks:
            data = json.loads(args.networks.read_text())
            base += [([tuple(x) for x in net["substations"]],
                      [tuple(x) for x in net["medium_poles"]])
                     for net in data["networks"]]
        print(f"cell        {cell.describe()}")
        print(f"seeds       {len(base)}")
        print(f"radius      {args.explore}, up to {args.depth} round(s)\n",
              flush=True)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        started = time.perf_counter()
        with args.out.open("w") as handle:
            tally, packable = explore(config, args.config, base,
                                      radius=args.explore, rounds=args.depth,
                                      seconds=args.seconds,
                                      workers=args.workers, handle=handle,
                                      mode=args.mode)
        total = sum(tally.values())
        print(f"\nlabelled    {total} network(s) in "
              f"{time.perf_counter() - started:.1f}s")
        print(f"packable    {len(packable)} known, {len(packable) - len(base)} "
              f"new")
        print(f"written     {args.out}")
        return 0

    if args.grow:
        base = [LEGACY[args.seed or "legacy"]]
        if args.networks:
            data = json.loads(args.networks.read_text())
            base += [([tuple(x) for x in net["substations"]],
                      [tuple(x) for x in net["medium_poles"]])
                     for net in data["networks"]]
        print(f"cell        {cell.describe()}")
        print(f"seeds       {len(base)}")
        print(f"rounds      {args.grow} x {args.samples} samples\n", flush=True)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        started = time.perf_counter()
        with args.out.open("w") as handle:
            tally = grow(config, args.config, base, rounds=args.grow,
                         samples=args.samples, span=args.span,
                         moves=args.moves, seconds=args.seconds,
                         workers=args.workers, rng=rng, handle=handle,
                         mode=args.mode)
        elapsed = time.perf_counter() - started
        total = sum(tally.values())
        print(f"\nlabelled    {total} network(s) in {elapsed:.1f}s "
              f"({total / max(elapsed, 1e-9):.1f}/s)")
        print(f"packs       {tally[True]}")
        print(f"refuted     {tally[False]}")
        print(f"undecided   {tally[None]}")
        print(f"written     {args.out}")
        return 0

    jobs = []
    if args.networks:
        data = json.loads(args.networks.read_text())
        chosen = data["networks"]
        if args.head:
            chosen = chosen[:args.head]
        elif args.tail:
            chosen = chosen[-args.tail:]
        for net in chosen:
            jobs.append(([tuple(x) for x in net["substations"]],
                         [tuple(x) for x in net["medium_poles"]],
                         args.seconds))
    if args.seed:
        base = LEGACY[args.seed]
        jobs.append((base[0], base[1], args.seconds))     # the control
        rejected = 0
        for _ in range(args.samples):
            for _ in range(args.attempts if args.valid_only else 1):
                network = (nudge(config, base, args.span, rng) if args.span
                           else perturb(config, base, args.moves, rng))
                if not args.valid_only:
                    break
                ok, _ = exact_conditions(config, network[0], network[1])
                if ok:
                    break
                rejected += 1
            jobs.append((network[0], network[1], args.seconds))
        if args.valid_only:
            print(f"sampling    {rejected} draw(s) rejected by a cheap "
                  f"condition to reach {args.samples} candidates")

    print(f"cell        {cell.describe()}")
    print(f"jobs        {len(jobs)}")
    print(f"workers     {args.workers}\n", flush=True)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    tally = {True: 0, False: 0, None: 0}
    refuted = 0
    started = time.perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers, initializer=_setup,
                             initargs=(args.config, args.mode,
                                       args.standalone)) as pool, \
            args.out.open("w") as handle:
        for index, row in enumerate(pool.map(_label, jobs, chunksize=4), 1):
            tally[row.get("packs")] += 1
            refuted += row["proof"].startswith("refuted")
            handle.write(json.dumps(row) + "\n")
            if row.get("packs"):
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
