"""Local search over hole positions, with CP-SAT repair as the move primitive.

    uv run python -u tools/hole_anneal.py [seed] [minutes] [step] [margin]

Why not aim at a fixed cover
----------------------------
`hole_relocation.py` picks a cover first and walks each hole to an exact tile.
That fails whenever one particular tile is unreachable, even though a slightly
different arrangement of the same holes would power the tile just as well.

Here nothing is fixed. The objective is simply how many buildings are dark if
every hole were a pole, and any hole may move anywhere that reduces it. A
solution is reached when darkness hits zero: at that point the holes power
every building, so they can be poles and the tile is a real 25 000 kW layout.

Two properties make this cheap. Darkness depends only on where the holes are,
so a move can be scored arithmetically without touching the solver. And the
packing only has to be repaired for moves that scored well, which keeps the
CP-SAT calls rare and small.

Area conservation is why this is a walk and not a placement: freed pieces must
fit back into the tiles they vacated, so a window ends with exactly as many
holes as it began. Holes migrate; they are never created.
"""

from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

from factorio_solar import config as cfg

from hole_relocation import (CONFIG, Tile, _box, _resolve_window, load_witness,
                             verify)

OUT = Path("results/anneal")


def _window(conf, root: int, lo: int, hi: int) -> set[int]:
    r, c = divmod(root, conf.cols)
    out = set()
    for dr in range(lo, hi + 1):
        rr = r + dr
        if not 0 <= rr < conf.rows:
            continue
        base = rr * conf.cols
        for dc in range(lo, hi + 1):
            cc = c + dc
            if 0 <= cc < conf.cols:
                out.add(base + cc)
    return out


def powered_tiles(conf, holes, substations: bool = True) -> set[int]:
    """Tiles reached if the holes held distributors. No wrapping.

    Any 2x2 block of holes may hold a substation instead of four poles, and a
    legendary substation supplies 28x28 against a pole's 17x17 - so a cluster
    that looks wasteful as four poles can be the most valuable thing on the
    tile. Both readings are unioned because the choice is ours at build time:
    four poles there would also be legal.
    """
    lo, hi = conf.medium_pole.supply_window
    out: set[int] = set()
    for hole in holes:
        out |= _window(conf, hole, lo, hi)

    if substations:
        slo, shi = conf.substation.supply_window
        holeset = set(holes)
        for hole in holes:
            r, c = divmod(hole, conf.cols)
            block = [hole,
                     r * conf.cols + (c + 1) % conf.cols,
                     ((r + 1) % conf.rows) * conf.cols + c,
                     ((r + 1) % conf.rows) * conf.cols + (c + 1) % conf.cols]
            if all(t in holeset for t in block):
                out |= _window(conf, hole, slo, shi)
    return out


def darkness(conf, tile: Tile, holes, substations: bool = True) -> int:
    """Buildings with no powered tile. Zero means the tile is buildable."""
    powered = powered_tiles(conf, holes, substations)
    dark = 0
    for size, roots in ((conf.solar.size, tile.panels),
                        (conf.accumulator.size, tile.accumulators)):
        for root in roots:
            if not any(t in powered for t in tile.foot(root, size)):
                dark += 1
    return dark


def candidate_moves(conf, tile: Tile, holes, step, rng):
    """Score every single-hole move arithmetically, best first."""
    current = darkness(conf, tile, holes)
    occupied = set(tile.occupancy())
    scored = []
    hole_list = list(holes)
    for index, hole in enumerate(hole_list):
        r, c = divmod(hole, conf.cols)
        for dr in range(-step, step + 1):
            for dc in range(-step, step + 1):
                if not dr and not dc:
                    continue
                target = ((r + dr) % conf.rows) * conf.cols + (c + dc) % conf.cols
                if target not in occupied:
                    continue           # already a hole; nothing to gain
                trial = hole_list[:index] + hole_list[index + 1:] + [target]
                score = darkness(conf, tile, trial)
                if score <= current:
                    scored.append((score, rng.random(), hole, target))
    scored.sort()
    return current, scored


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    minutes = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0
    step = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    margin = int(sys.argv[4]) if len(sys.argv) > 4 else 8

    conf = cfg.load(CONFIG)
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    tile = load_witness(conf)

    holes = tile.holes()
    best = darkness(conf, tile, holes)
    print(f"seed {seed}: {len(tile.panels)} panels, {len(tile.accumulators)} "
          f"accumulators, {len(holes)} holes, darkness {best}", flush=True)

    deadline = time.monotonic() + minutes * 60
    stalls = 0
    moves = 0
    # Snapshot of the best layout seen. Kicks deliberately accept a worse
    # position, so without this the run can end worse than it once was.
    best_state = (set(tile.panels), set(tile.accumulators))
    while time.monotonic() < deadline:
        holes = tile.holes()
        current, scored = candidate_moves(conf, tile, holes, step, rng)
        if current == 0:
            break

        applied = False
        # Try the most promising moves first; stop at the first the packing
        # can actually accommodate.
        for score, _, hole, target in scored[:40]:
            if time.monotonic() > deadline:
                break
            if score == current and rng.random() > 0.3:
                continue               # take plateau moves only sometimes
            box = _box(tile, hole, target, margin)
            if _resolve_window(tile, box, target, set(), 20.0):
                moves += 1
                applied = True
                new = darkness(conf, tile, tile.holes())
                if new < best:
                    best = new
                    best_state = (set(tile.panels), set(tile.accumulators))
                    print(f"  move {moves}: darkness {current} -> {new} "
                          f"({time.strftime('%H:%M:%S')})", flush=True)
                break

        if not applied:
            stalls += 1
            # Kick: shove a random hole somewhere legal, accepting a worse
            # position, then carry on descending from there.
            holes = tile.holes()
            hole = rng.choice(holes)
            r, c = divmod(hole, conf.cols)
            for _ in range(20):
                dr, dc = rng.randint(-step, step), rng.randint(-step, step)
                target = (((r + dr) % conf.rows) * conf.cols
                          + (c + dc) % conf.cols)
                if target in set(tile.occupancy()) and _resolve_window(
                        tile, _box(tile, hole, target, margin), target,
                        set(), 20.0):
                    moves += 1
                    break
            if stalls % 10 == 0:
                print(f"  {stalls} stalls, darkness {current}, "
                      f"{moves} moves", flush=True)

    # Restore the best layout before reporting or verifying.
    tile.panels, tile.accumulators = best_state
    holes = tile.holes()
    final = darkness(conf, tile, holes)
    print(f"seed {seed}: best darkness {final} after {moves} moves",
          flush=True)

    if final == 0:
        pure = darkness(conf, tile, holes, substations=False)
        print(f"  coverage with poles only: "
              f"{'yes' if pure == 0 else f'no, {pure} dark - needs a substation'}",
              flush=True)
        problems = verify(conf, tile, holes)
        if problems:
            print("darkness zero but verification failed:", flush=True)
            for line in problems[:10]:
                print(f"   {line}", flush=True)
            return
        payload = {
            "panels": sorted(divmod(p, conf.cols) for p in tile.panels),
            "accumulators": sorted(divmod(a, conf.cols)
                                   for a in tile.accumulators),
            "medium_poles": sorted(divmod(h, conf.cols) for h in holes),
            "roboports": sorted(divmod(r, conf.cols) for r in tile.roboports),
        }
        path = OUT / f"FOUND_25000_seed{seed}.json"
        path.write_text(json.dumps(payload, indent=2))
        print(f"*** 25 000 kW TILE FOUND AND VERIFIED -> {path} ***", flush=True)


if __name__ == "__main__":
    main()
