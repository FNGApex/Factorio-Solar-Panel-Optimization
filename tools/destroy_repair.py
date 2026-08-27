"""Destroy-and-repair over networks, steered by the penalty LP's duals.

WHY NOT DESCENT
---------------
`tools/penalty_descent.py` moves one distributor at a time and does not work,
for a reason that was measured rather than guessed (docs/08-status.md §8.3
item 8). Sampling single-move neighbourhoods of the best unseeded network:

    span 1   20 / 200 valid, none better
    span 2    5 / 200 valid, none better
    span 3    7 / 200 valid, none better
    span 6    1 / 200 valid, none better

and the author's OWN packable network has 8 of 200 valid single-move
neighbours. At span 3, 68% of moves fail placement reach and 27% break the
one-network condition. The feasible set is not a landscape to walk down; it is a
needle-thin combinatorial set in which almost every single move lands outside.

WHAT THE AUTHOR DID INSTEAD
---------------------------
`legacy/staged_core/network_highs.py::generate` never perturbs-and-hopes. It
composes `_destroy_repair_candidate` (tear out `destroy_count` distributors and
reconstruct, `construction_attempts` retries, a minimum distance from the
parent), `_shallow_snake_candidate` and `_exact_skew_walk_candidate`
(coordinated moves along a chain - the spacing-7 pole chains his network is
built from), and `translation_candidates` (whole-network translation, free by
torus symmetry), scoring candidates with `guidance_dual` - the LP dual.

This module is that idea, ported and generic. Repair rebuilds INTO feasibility
by construction instead of landing outside it, and the duals say where to aim: a
tile's dual prices how much the optimum would improve if that tile were easier
to cover, so a distributor is placed where it lights the most expensive ground.

    uv run python tools/destroy_repair.py <config.toml> <ranked.json> \
        --starts 4 --iterations 300 --workers 30
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from concurrent.futures import (FIRST_COMPLETED, ProcessPoolExecutor, wait)
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from factorio_solar import chart as chartmod          # noqa: E402
from factorio_solar import config as cfgmod           # noqa: E402
from factorio_solar import network as netmod          # noqa: E402
from factorio_solar import penalty as penmod          # noqa: E402
from factorio_solar.backends import cpsat             # noqa: E402
from factorio_solar.geometry import Torus             # noqa: E402

from penalty_descent import exact_conditions          # noqa: E402

_STATE: dict = {}


def _init(config_path: str, standalone: bool) -> None:
    config = cfgmod.load(config_path)
    torus = Torus(config.rows, config.cols, config.periodic)
    _STATE.update(
        config=config, standalone=standalone, torus=torus,
        substation_window=netmod.placement_window(config, config.substation),
        pole_window=netmod.placement_window(config, config.medium_pole),
    )


def _reach_masks(torus, window):
    """Tiles each candidate root would bring into placement reach."""
    lo, hi = window
    return [torus.window(root, lo, hi) for root in range(torus.area)]


def _supply_masks(torus, window):
    lo, hi = window
    return [torus.window(root, lo, hi) for root in range(torus.area)]


def repair(config, kept_subs, kept_poles, need_subs, need_poles, duals, rng,
           *, top=12):
    """Place the missing distributors back so the result is feasible BY
    CONSTRUCTION, aiming at expensive ground.

    Three things are scored, in strict priority order, because two of them are
    hard conditions and only the third is preference:

    1. **Placement reach.** Every tile must lie in some distributor's window.
       This is what a blind repair gets wrong: greedily maximising "tiles newly
       reached" placed all `k` and still left holes 17 times in 30. So the
       last slots are restricted to candidates that can still finish the job,
       and a candidate covering none of the outstanding tiles is only allowed
       once nothing is outstanding.
    2. **Wire connectivity.** A distributor out of wire reach of the rest
       splits the network, which broke 12 of 30 repairs. Candidates that touch
       the existing network are preferred while any remain.
    3. **Dual mass**, the actual guidance: a tile's dual prices how much the
       optimum improves if that tile is easier to cover, so among positions
       that are legal and connected, take the one lighting the dearest ground.
    """
    torus = _STATE["torus"]
    sub_window = _STATE["substation_window"]
    pole_window = _STATE["pole_window"]

    subs = list(kept_subs)
    poles = list(kept_poles)

    def reached_mask():
        mask = np.zeros(torus.area, dtype=bool)
        for root in subs:
            mask[torus.window(root, *sub_window)] = True
        for root in poles:
            mask[torus.window(root, *pole_window)] = True
        return mask

    def occupied_mask():
        mask = np.zeros(torus.area, dtype=bool)
        for root in subs:
            mask[torus.footprint(root, config.substation.size)] = True
        for root in poles:
            mask[torus.footprint(root, config.medium_pole.size)] = True
        for row, column in config.roboport_positions:
            mask[torus.footprint(torus.index(row, column),
                                 config.roboport.size)] = True
        return mask

    def wire_ok(root, size, reach):
        """Is this root within wire reach of something already placed?"""
        row, column = torus.coordinate(root)
        centre = (row + size / 2.0, column + size / 2.0)
        for other, other_size, other_reach in (
                [(r, config.substation.size, config.substation.wire_reach)
                 for r in subs]
                + [(r, config.medium_pole.size, config.medium_pole.wire_reach)
                   for r in poles]):
            orow, ocolumn = torus.coordinate(other)
            ocentre = (orow + other_size / 2.0, ocolumn + other_size / 2.0)
            drow = abs(centre[0] - ocentre[0])
            dcolumn = abs(centre[1] - ocentre[1])
            drow = min(drow, config.rows - drow)
            dcolumn = min(dcolumn, config.cols - dcolumn)
            if math.hypot(drow, dcolumn) <= min(reach, other_reach):
                return True
        return False

    slots = ([("substation", sub_window, config.substation.size,
               config.substation.wire_reach)] * need_subs
             + [("pole", pole_window, config.medium_pole.size,
                 config.medium_pole.wire_reach)] * need_poles)
    rng.shuffle(slots)

    for position, (kind, window, size, reach) in enumerate(slots):
        remaining_slots = len(slots) - position
        reached = reached_mask()
        taken = occupied_mask()
        outstanding = int((~reached).sum())

        best, scores = [], {}
        for root in range(torus.area):
            footprint = torus.footprint(root, size)
            if taken[footprint].any():
                continue
            covered = torus.window(root, *window)
            gain = int((~reached)[covered].sum())
            # While tiles are outstanding, a candidate that covers none of them
            # cannot be part of a feasible finish - there are only so many slots
            # left and each must pull its weight.
            if outstanding and gain == 0:
                continue
            # Connectivity is a HARD condition, not a preference. Scoring it
            # as a bonus still let disconnected candidates win on reach gain,
            # and 21 of 60 repairs died on "not one network on the torus".
            if (subs or poles) and not wire_ok(root, size, reach):
                continue
            scores[root] = gain * 1_000_000.0 + float(duals[covered].sum())
            best.append(root)
        if not best:
            return None
        # On the final slot insist the hole actually closes.
        if remaining_slots == 1 and outstanding:
            closing = [r for r in best
                       if int((~reached)[torus.window(r, *window)].sum())
                       == outstanding]
            if not closing:
                return None          # this hole cannot be closed from here
            best = closing
        best.sort(key=lambda r: scores[r], reverse=True)
        choice = rng.choice(best[:top])
        (subs if kind == "substation" else poles).append(int(choice))

    return subs, poles


def _penalty_only(job):
    """Penalty of a candidate network, for ranking fresh GPU output."""
    index, subs, poles = job
    config = _STATE["config"]
    cols = config.cols
    try:
        return index, penmod.penalty(config,
                                     [r * cols + c for r, c in subs],
                                     [r * cols + c for r, c in poles],
                                     standalone=_STATE["standalone"])
    except Exception:
        return index, None


def _print(message: str) -> None:
    print(f"  {message}", flush=True)


def _pole_graph(config, poles):
    """Wire adjacency over the medium poles, with axial edges marked.

    An edge is *axial* when the two poles are wire-connected AND share a row or
    a column exactly. That is the author's own classification
    (`medium_edge_shape`: minor offset 0 -> "axial"), and it is what picks out
    the spacing-7 runs his network is built from - 7 being the pole supply
    width, so consecutive supply areas abut edge to edge.
    """
    torus = _STATE["torus"]
    reach = float(config.medium_pole.wire_reach)
    size = config.medium_pole.size
    coords = [torus.coordinate(root) for root in poles]
    adjacency = {i: set() for i in range(len(poles))}
    axial = {i: set() for i in range(len(poles))}
    for i, (ri, ci) in enumerate(coords):
        for j in range(i + 1, len(coords)):
            rj, cj = coords[j]
            drow = abs(ri - rj)
            dcolumn = abs(ci - cj)
            drow = min(drow, config.rows - drow)
            dcolumn = min(dcolumn, config.cols - dcolumn)
            if math.hypot(drow, dcolumn) > reach:
                continue
            adjacency[i].add(j)
            adjacency[j].add(i)
            if min(drow, dcolumn) == 0:
                axial[i].add(j)
                axial[j].add(i)
    return adjacency, axial


def _snake_destroy_set(config, poles, count, rng):
    """Indices of a CONNECTED run of poles, preferring axial ones.

    Random destruction scatters the hole across the tile, and the repair then
    has to restore reach and winding in several unrelated places at once - which
    is why tearing out 2-4 at random repaired 0 of 60. A connected axial run
    leaves ONE coherent hole shaped like the chain that was there, so the repair
    rebuilds a chain, and the periodic certificate is far more likely to survive.
    """
    if count > len(poles):
        return None
    adjacency, axial = _pole_graph(config, poles)

    components, unseen = [], set(range(len(poles)))
    while unseen:
        root = unseen.pop()
        component, stack = {root}, [root]
        while stack:
            current = stack.pop()
            for neighbour in adjacency[current]:
                if neighbour in unseen:
                    unseen.discard(neighbour)
                    component.add(neighbour)
                    stack.append(neighbour)
        if len(component) >= count:
            components.append(component)
    if not components:
        return None

    component = rng.choices(
        components,
        weights=[1 + sum(len(axial[i]) for i in c) for c in components],
        k=1)[0]
    seeds = [i for i in component for _ in range(1 + 2 * len(axial[i]))]
    selected = {rng.choice(seeds)}
    while len(selected) < count:
        frontier = {n for i in selected for n in axial[i]
                    if n in component and n not in selected}
        if not frontier:
            frontier = {n for i in selected for n in adjacency[i]
                        if n in component and n not in selected}
        if not frontier:
            break
        selected.add(rng.choice(sorted(frontier)))
    return sorted(selected) if len(selected) == count else None


def _attempt(job):
    """One destroy-and-repair, scored. Returns None when repair fails."""
    (subs, poles, duals, seed, destroy_min, destroy_max, attempts,
     snake_probability) = job
    config = _STATE["config"]
    torus = _STATE["torus"]
    rng = random.Random(seed)
    duals = np.asarray(duals)

    for _ in range(attempts):
        count = rng.randint(destroy_min, destroy_max)
        sub_roots = list(subs)
        pole_roots = list(poles)
        operator = "random"
        snake = None
        if rng.random() < snake_probability:
            snake = _snake_destroy_set(config, pole_roots, count, rng)
        if snake is not None:
            operator = "snake"
            drop_subs = []
            drop_poles = sorted(snake, reverse=True)
        else:
            # Tear out a mixed handful, never every substation at once.
            removable = ([("substation", i) for i in range(len(sub_roots))]
                         + [("pole", i) for i in range(len(pole_roots))])
            rng.shuffle(removable)
            chosen = removable[:count]
            drop_subs = sorted((i for k, i in chosen if k == "substation"),
                               reverse=True)
            drop_poles = sorted((i for k, i in chosen if k == "pole"),
                                reverse=True)
        if len(drop_subs) == len(sub_roots):
            continue
        for i in drop_subs:
            sub_roots.pop(i)
        for i in drop_poles:
            pole_roots.pop(i)

        rebuilt = repair(config, sub_roots, pole_roots,
                         len(drop_subs), len(drop_poles), duals, rng)
        if rebuilt is None:
            continue
        new_subs, new_poles = rebuilt
        coords_s = [tuple(torus.coordinate(r)) for r in new_subs]
        coords_p = [tuple(torus.coordinate(r)) for r in new_poles]
        ok, _reason = exact_conditions(config, coords_s, coords_p)
        if not ok:
            continue
        try:
            value = penmod.penalty(config, new_subs, new_poles,
                                   standalone=_STATE["standalone"])
        except Exception:
            continue
        if math.isfinite(value):
            # Hand back the duals this LP already produced. The main loop used
            # to re-solve the accepted network just to get them, and every
            # worker sat idle through that serial solve - visible as a dip on
            # all 32 cores once per iteration. The winner's duals are exactly
            # the ones the next iteration needs, so the extra solve was pure
            # waste.
            _v, duals_out = penmod.penalty_with_duals(
                config, new_subs, new_poles, standalone=_STATE["standalone"])
            return (value, new_subs, new_poles, duals_out.tolist(), operator)
    return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path)
    parser.add_argument("ranked", type=Path)
    parser.add_argument("--starts", type=int, default=4)
    parser.add_argument("--iterations", type=int, default=20000,
                        help="proposals per start (counted individually now, "
                             "not in batches)")
    parser.add_argument("--proposals", type=int, default=64,
                        help="destroy-repair attempts per iteration. Keep this "
                             "an exact multiple of --workers: a ragged last "
                             "wave leaves most cores idle at the barrier, "
                             "which showed up as every core sawtoothing "
                             "100%%-to-0 instead of staying busy")
    parser.add_argument("--attempts", type=int, default=6,
                        help="retries inside one proposal before giving up")
    parser.add_argument("--destroy-min", type=int, default=1)
    parser.add_argument("--snake-probability", type=float, default=0.0,
                        help="share of destroy sets that are a CONNECTED axial "
                             "run of poles rather than a random handful. "
                             "DEFAULT 0, because measured it does not pay off "
                             "with a greedy repair: at destroy 2-3 it cuts "
                             "'not one network' rejections from 48/80 to 29/80 "
                             "exactly as intended, but raises unrepairable "
                             "holes from 29 to 41, because tearing out a whole "
                             "chain removes a region's placement reach at once. "
                             "Net validity 0/80 against random's 1/80. The "
                             "author pairs it with a BEAM-SEARCH repair "
                             "(beam_width = max(12, snake_attempts)); until "
                             "that is ported, this is worth experimenting with "
                             "and not worth defaulting on")
    parser.add_argument("--destroy-max", type=int, default=2,
                        help="bigger tears cannot be repaired greedily: with "
                             "connectivity enforced, destroy 2-4 repaired 0 of "
                             "60 proposals while destroy 1-2 repaired 37")
    parser.add_argument("--patience", type=int, default=1200)
    parser.add_argument("--workers", type=int, default=32)
    parser.add_argument("--power", choices=("standalone", "torus"),
                        default="standalone")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--refill-dir", type=Path, default=None,
                        help="directory the GPU producer drops fresh pools "
                             "into (tools/gpu_stage_a.py --out). When a start "
                             "stalls, unseen networks from there are penalty-"
                             "ranked and queued as new starts, so the CPU never "
                             "runs out of diverse entry points while the GPU "
                             "keeps making them")
    parser.add_argument("--refill-take", type=int, default=4,
                        help="best N networks to queue from each fresh pool")
    parser.add_argument("--out", type=Path,
                        default=Path("results/penalty/destroy_repair.json"))
    args = parser.parse_args(argv)

    config = cfgmod.load(args.config)
    standalone = args.power == "standalone"
    cell = chartmod.cell(config, int(config.network["panels"]),
                         int(config.network["substations"]))
    ranked = json.loads(args.ranked.read_text())["ranked"][:args.starts]

    print(f"config      {config.name}")
    print(f"cell        {cell.describe()}")
    print(f"power rule  {args.power}")
    print(f"starts      {len(ranked)} "
          f"({', '.join(f'{r['penalty']:.2f}' for r in ranked)})")
    print(f"destroy     {args.destroy_min}-{args.destroy_max} distributors, "
          f"{args.attempts} repair attempts per proposal")
    print(f"snake       {args.snake_probability:.0%} of destroy sets are a "
          f"connected axial pole run")
    print(f"scheduling  asynchronous, rolling window of {args.workers * 2} "
          f"proposals on {args.workers} worker(s)")
    print(f"budget      {args.iterations} proposals per start, patience "
          f"{args.patience}")
    print(f"refill      {args.refill_dir or 'none - fixed starts only'}\n",
          flush=True)

    rng = random.Random(args.seed)
    began = time.perf_counter()
    winners, trails = [], []
    pending = list(ranked)
    consumed: set[str] = set()
    seen_networks = {(tuple(map(tuple, e["network"]["substations"])),
                      tuple(map(tuple, e["network"]["medium_poles"])))
                     for e in ranked}

    def refill(pool):
        """Queue fresh GPU output as new starts, best-penalty first."""
        if not args.refill_dir or not args.refill_dir.is_dir():
            return 0
        added = 0
        for path in sorted(args.refill_dir.glob("*.json")):
            if str(path) in consumed:
                continue
            try:
                fresh = json.loads(path.read_text())["networks"]
            except Exception:
                continue          # still being written; try again next stall
            consumed.add(str(path))
            novel = []
            for net in fresh:
                key = (tuple(map(tuple, net["substations"])),
                       tuple(map(tuple, net["medium_poles"])))
                if key not in seen_networks:
                    seen_networks.add(key)
                    novel.append(net)
            if not novel:
                continue
            cols = config.cols
            jobs = [(i, [tuple(x) for x in n["substations"]],
                     [tuple(x) for x in n["medium_poles"]])
                    for i, n in enumerate(novel)]
            scored = [(v, i) for i, v in pool.map(_penalty_only, jobs,
                                                  chunksize=4)
                      if v is not None and v < float("inf")]
            scored.sort()
            for value, index in scored[:args.refill_take]:
                pending.append({"penalty": value, "network": novel[index]})
                added += 1
            _print(f"refill: {path.name} -> {len(novel)} new, "
                   f"queued {min(len(scored), args.refill_take)} "
                   f"(best {scored[0][0]:.3f})" if scored else
                   f"refill: {path.name} -> nothing usable")
        return added

    with ProcessPoolExecutor(max_workers=args.workers, initializer=_init,
                             initargs=(str(args.config), standalone)) as pool:
        order = 0
        while pending:
            entry = pending.pop(0)
            order += 1
            cols = config.cols
            subs = [r * cols + c for r, c in entry["network"]["substations"]]
            poles = [r * cols + c for r, c in entry["network"]["medium_poles"]]
            best = entry["penalty"]
            trail, stale = [best], 0
            print(f"--- start {order}: penalty {best:.4f} ---", flush=True)

            _value, duals = penmod.penalty_with_duals(
                config, subs, poles, standalone=standalone)
            duals = duals.tolist()

            # Asynchronous, not lockstep. `pool.map` over a fixed batch made
            # every core wait on the slowest proposal in that batch, and
            # proposal cost varies a lot because the repair retries until it
            # lands something feasible. The barrier showed up as all 32 cores
            # dipping together, once per iteration. Here a rolling window of
            # futures is kept full: as each result lands, another is submitted
            # immediately, so no worker ever waits for a straggler.
            #
            # A proposal launched against an older parent is not wasted - it is
            # still a legal network, and it is judged on its own penalty. That
            # is the only thing being compared.
            window = args.workers * 2
            inflight = set()
            step = stale = 0
            by_operator: dict[str, int] = {}
            wins: dict[str, int] = {}

            def submit():
                return pool.submit(_attempt,
                                   (subs, poles, duals,
                                    rng.randrange(1 << 30),
                                    args.destroy_min, args.destroy_max,
                                    args.attempts, args.snake_probability))

            for _ in range(window):
                inflight.add(submit())

            repaired = attempted = 0
            while inflight and step < args.iterations and stale < args.patience:
                done, inflight = wait(inflight, return_when=FIRST_COMPLETED)
                for future in done:
                    step += 1
                    attempted += 1
                    try:
                        outcome = future.result()
                    except Exception:
                        outcome = None
                    if outcome is not None:
                        repaired += 1
                        (value, cand_subs, cand_poles, cand_duals,
                         operator) = outcome
                        by_operator[operator] = by_operator.get(operator, 0) + 1
                        if value < best - 1e-9:
                            best, subs, poles = value, cand_subs, cand_poles
                            duals = cand_duals
                            trail.append(best)
                            stale = 0
                            wins[operator] = wins.get(operator, 0) + 1
                            print(f"  step {step:>5}  penalty {best:9.4f}  "
                                  f"via {operator}  "
                                  f"({repaired}/{attempted} repaired)  "
                                  f"{time.perf_counter() - began:.0f}s",
                                  flush=True)
                            repaired = attempted = 0
                        else:
                            stale += 1
                    else:
                        stale += 1
                    if stale and stale % 400 == 0:
                        print(f"  step {step:>5}  no gain ({stale} stale), "
                              f"{repaired}/{max(1, attempted)} repaired",
                              flush=True)
                    if best <= 1e-9:
                        break
                    if step < args.iterations and stale < args.patience:
                        inflight.add(submit())
                if best <= 1e-9:
                    break

            for future in inflight:
                future.cancel()
            if by_operator:
                mix = ", ".join(f"{k} {v}" for k, v in sorted(by_operator.items()))
                won = ", ".join(f"{k} {v}" for k, v in sorted(wins.items())) or "none"
                print(f"  repairs by operator: {mix}; improvements: {won}",
                      flush=True)
            if best > 1e-9:
                print(f"  stalled at {best:.4f} after {step} proposals",
                      flush=True)

            trails.append(trail)
            if args.refill_dir:
                gained = refill(pool)
                if gained:
                    print(f"  queued {gained} fresh start(s) from the GPU; "
                          f"{len(pending)} waiting", flush=True)
            if best <= 1e-9:
                refuted = cpsat.presolve_refutes(
                    config, substations=tuple(subs), medium_poles=tuple(poles),
                    panels=cell.panels, accumulators=cell.accumulators)
                print(f"  PENALTY ZERO. cover propagation: "
                      f"{'REFUTES' if refuted else 'does not refute'}",
                      flush=True)
                torus = Torus(config.rows, config.cols, config.periodic)
                winners.append(
                    {"substations": [list(torus.coordinate(r)) for r in subs],
                     "medium_poles": [list(torus.coordinate(r)) for r in poles],
                     "penalty": best,
                     "refuted_by_propagation": bool(refuted)})

    print(f"\nfinished in {time.perf_counter() - began:.0f}s")
    print(f"starts reaching zero: {len(winners)}/{len(ranked)}")
    for index, trail in enumerate(trails, 1):
        print(f"  start {index}: {trail[0]:.3f} -> {trail[-1]:.3f} "
              f"({len(trail) - 1} improvement(s))")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(
        {"run": config.name,
         "cell": {"panels": cell.panels, "accumulators": cell.accumulators,
                  "substations": cell.substations, "poles": cell.spare_tiles,
                  "power_kw": float(cell.power_kw)},
         "networks": winners, "trails": trails}, indent=2) + "\n")
    print(f"written {args.out}")
    return 0 if winners else 1


if __name__ == "__main__":
    raise SystemExit(main())
