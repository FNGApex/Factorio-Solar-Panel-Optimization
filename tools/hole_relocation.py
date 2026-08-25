"""Reach 25 000 kW by moving the holes of a valid packing, not by searching for one.

    uv run python tools/hole_relocation.py [radius] [seconds]

The idea
--------
`--relax-network` already produces a genuine 239-panel, 80-accumulator packing
of the 50x50 around the roboport, proven optimal in 350 s. It is not buildable
only because its 13 leftover tiles sit where they cannot power anything - they
cluster, covering 1 609 of 2 500 tiles and leaving 82 panels dark.

Searching for a packing whose holes happen to land on a cover has failed at
every time limit tried, because both counts are pinned and the solver earns no
partial credit until an entire 99.5%-density layout is correct.

So: keep the packing and relocate its holes one at a time. Pick a target cover,
then for each target tile, free a small window around it, hold everything
outside fixed, and re-solve that window with the same piece counts and the
target tile forced empty. Each step is a few hundred booleans and settles in
seconds. Counts never drift, because every window solve preserves exactly what
it freed.

When every target tile is a hole, the holes ARE a cover, every building is
powered, and the tile is a real 25 000 kW solution.

A window that will not re-solve is informative in its own right: it localises
the obstruction to one neighbourhood instead of leaving a global UNKNOWN.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from ortools.sat.python import cp_model

from factorio_solar import config as cfg

CONFIG = "config/runs/nauvis_legendary_replaceable_24990kw.toml"
WITNESS = Path("results/archive/overnight/relax_239.json")
OUT = Path("results/relocation")


class Tile:
    """The packing as a mutable set of placed pieces."""

    def __init__(self, conf):
        self.conf = conf
        self.rows, self.cols = conf.rows, conf.cols
        self.area = self.rows * self.cols
        self.panels: set[int] = set()
        self.accumulators: set[int] = set()
        self.roboports = {conf.index(r, c) for r, c in conf.roboport_positions}

    # -- geometry ---------------------------------------------------------
    def foot(self, root: int, size: int) -> list[int]:
        r, c = divmod(root, self.cols)
        return [((r + dr) % self.rows) * self.cols + (c + dc) % self.cols
                for dr in range(size) for dc in range(size)]

    def occupancy(self) -> dict[int, tuple[str, int]]:
        """tile -> (kind, root) for every occupied tile."""
        out: dict[int, tuple[str, int]] = {}
        for root in self.panels:
            for tile in self.foot(root, self.conf.solar.size):
                out[tile] = ("panel", root)
        for root in self.accumulators:
            for tile in self.foot(root, self.conf.accumulator.size):
                out[tile] = ("accumulator", root)
        for root in self.roboports:
            for tile in self.foot(root, self.conf.roboport.size):
                out[tile] = ("roboport", root)
        return out

    def holes(self) -> list[int]:
        occupied = set(self.occupancy())
        return sorted(set(range(self.area)) - occupied)

    def window(self, centre: int, radius: int) -> set[int]:
        r, c = divmod(centre, self.cols)
        return {((r + dr) % self.rows) * self.cols + (c + dc) % self.cols
                for dr in range(-radius, radius + 1)
                for dc in range(-radius, radius + 1)}


def load_witness(conf) -> Tile:
    tile = Tile(conf)
    data = json.loads(WITNESS.read_text())
    for r, c in data["solar_panels"]:
        tile.panels.add(conf.index(r, c))
    for r, c in data["accumulators"]:
        tile.accumulators.add(conf.index(r, c))
    return tile


# ---------------------------------------------------------------------------
# choose where the holes should go
# ---------------------------------------------------------------------------

def target_cover(conf, tile: Tile, n_poles: int, seconds: float = 60.0):
    """A cover whose poles sit as close as possible to the existing holes.

    Minimising relocation distance matters: every tile a hole has to travel is
    a window that has to re-solve, and each one can fail.
    """
    rows, cols = conf.rows, conf.cols
    area = rows * cols
    robo = set()
    for root in tile.roboports:
        robo.update(tile.foot(root, conf.roboport.size))
    lo, hi = conf.medium_pole.supply_window

    def supply(root):
        r, c = divmod(root, cols)
        return [rr * cols + cc
                for dr in range(lo, hi + 1) if 0 <= (rr := r + dr) < rows
                for dc in range(lo, hi + 1) if 0 <= (cc := c + dc) < cols]

    holes = tile.holes()

    def distance(root):
        r, c = divmod(root, cols)
        best = 10**6
        for h in holes:
            hr, hc = divmod(h, cols)
            dr = min(abs(r - hr), rows - abs(r - hr))
            dc = min(abs(c - hc), cols - abs(c - hc))
            best = min(best, max(dr, dc))
        return best

    roots = [t for t in range(area) if t not in robo]
    model = cp_model.CpModel()
    chosen = {t: model.new_bool_var(f"p{t}") for t in roots}
    covered = [[] for _ in range(area)]
    for root in roots:
        for t in supply(root):
            covered[t].append(chosen[root])
    for t in range(area):
        model.add_bool_or(covered[t])
    model.add(sum(chosen.values()) == n_poles)
    model.minimize(sum(distance(t) * v for t, v in chosen.items()))

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 8
    solver.parameters.max_time_in_seconds = seconds
    if solver.solve(model) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    return sorted(t for t in roots if solver.value(chosen[t]))


# ---------------------------------------------------------------------------
# the local repair
# ---------------------------------------------------------------------------

def _resolve_window(tile: Tile, window: set[int], target: int,
                    protected: set[int], seconds: float) -> bool:
    """Re-solve ``window`` so ``target`` ends up empty, counts preserved.

    Pieces that stick out of the window stay exactly where they are; only
    pieces wholly inside it are freed and replaced. That keeps the rest of the
    tile untouched, so a success here cannot break anything elsewhere.

    Because the freed pieces must fit back into the same area, the window can
    only ever end up with as many holes as it started with. A window holding
    no hole therefore cannot gain one - which is why holes have to be walked
    in from wherever they already are rather than conjured where they are
    wanted.
    """
    conf = tile.conf
    occupancy = tile.occupancy()

    freed_panels, freed_accumulators = set(), set()
    for t in window:
        entry = occupancy.get(t)
        if entry is None:
            continue
        kind, root = entry
        if kind == "roboport":
            continue
        size = conf.solar.size if kind == "panel" else conf.accumulator.size
        if set(tile.foot(root, size)) <= window:
            (freed_panels if kind == "panel" else freed_accumulators).add(root)

    fixed_tiles = set()
    for t in window:
        entry = occupancy.get(t)
        if entry is None:
            continue
        kind, root = entry
        if kind == "panel" and root in freed_panels:
            continue
        if kind == "accumulator" and root in freed_accumulators:
            continue
        fixed_tiles.add(t)

    free_area = window - fixed_tiles
    if target in fixed_tiles:
        return False                      # target held by a piece crossing the edge

    model = cp_model.CpModel()
    covers = {t: [] for t in free_area}
    bags = {}
    for kind, size, roots in (("panel", conf.solar.size, freed_panels),
                              ("accumulator", conf.accumulator.size,
                               freed_accumulators)):
        bag = {}
        for root in free_area:
            tiles = tile.foot(root, size)
            if not set(tiles) <= free_area:
                continue
            if target in tiles:
                continue                  # the whole point: leave it empty
            if any(t in protected for t in tiles):
                continue                  # never re-cover an earlier hole
            var = model.new_bool_var(f"{kind}{root}")
            bag[root] = var
            for t in tiles:
                covers[t].append(var)
        model.add(sum(bag.values()) == len(roots))
        bags[kind] = bag

    for t, options in covers.items():
        if options:
            model.add_at_most_one(options)

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 4
    solver.parameters.max_time_in_seconds = seconds
    if solver.solve(model) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return False

    tile.panels -= freed_panels
    tile.accumulators -= freed_accumulators
    for root, var in bags["panel"].items():
        if solver.value(var):
            tile.panels.add(root)
    for root, var in bags["accumulator"].items():
        if solver.value(var):
            tile.accumulators.add(root)
    return True


def _box(tile: Tile, a: int, b: int, margin: int) -> set[int]:
    """Tiles in the bounding box of a and b, grown by ``margin``.

    Built by walking the torus from a toward b rather than from raw
    coordinates, so a box that crosses the seam stays connected.
    """
    rows, cols = tile.rows, tile.cols
    ar, ac = divmod(a, cols)
    br, bc = divmod(b, cols)
    dr = (br - ar + rows // 2) % rows - rows // 2
    dc = (bc - ac + cols // 2) % cols - cols // 2
    out = set()
    for step_r in range(min(0, dr) - margin, max(0, dr) + margin + 1):
        for step_c in range(min(0, dc) - margin, max(0, dc) + margin + 1):
            out.add(((ar + step_r) % rows) * cols + (ac + step_c) % cols)
    return out


def migrate(tile: Tile, source: int, target: int, protected: set[int],
            step: int, margin: int, seconds: float) -> bool:
    """Walk the hole at ``source`` to ``target`` a few tiles at a time.

    Each step re-solves a box holding both the hole's current position and the
    next waypoint, so the box always contains a hole to move and the move stays
    local. One long jump would need a box the size of the tile, which is the
    global problem again.
    """
    rows, cols = tile.rows, tile.cols
    current = source
    guard = 0
    while current != target:
        guard += 1
        if guard > 60:
            return False
        cr, cc = divmod(current, cols)
        tr, tc = divmod(target, cols)
        dr = (tr - cr + rows // 2) % rows - rows // 2
        dc = (tc - cc + cols // 2) % cols - cols // 2

        # Candidate hops, best first: the diagonal that closes both axes, then
        # single-axis moves, then shorter versions of each. A hop that will not
        # re-solve is a local obstruction, not a dead end - going round it on
        # one axis usually works.
        candidates = []
        for size in range(step, 0, -1):
            hop_r = max(-size, min(size, dr))
            hop_c = max(-size, min(size, dc))
            if hop_r or hop_c:
                candidates.append((hop_r, hop_c))
            if hop_r and hop_c:
                candidates.append((hop_r, 0))
                candidates.append((0, hop_c))

        moved = False
        for hop_r, hop_c in candidates:
            waypoint = ((cr + hop_r) % rows) * cols + (cc + hop_c) % cols
            if waypoint in protected or waypoint == current:
                continue
            for extra in (0, 4, 8):
                box = _box(tile, current, waypoint, margin + extra)
                if _resolve_window(tile, box, waypoint,
                                   protected - {current}, seconds):
                    current = waypoint
                    moved = True
                    break
            if moved:
                break
        if not moved:
            return False
    return True


# ---------------------------------------------------------------------------

def verify(conf, tile: Tile, poles: list[int]) -> list[str]:
    """Independent check of the finished tile. Trust this, not the solver."""
    problems = []
    occupancy = tile.occupancy()
    if len(tile.panels) != 239:
        problems.append(f"{len(tile.panels)} panels, expected 239")
    if len(tile.accumulators) != 80:
        problems.append(f"{len(tile.accumulators)} accumulators, expected 80")

    seen: dict[int, str] = {}
    for kind, size, roots in (("panel", conf.solar.size, tile.panels),
                              ("accumulator", conf.accumulator.size,
                               tile.accumulators),
                              ("roboport", conf.roboport.size, tile.roboports)):
        for root in roots:
            for t in tile.foot(root, size):
                if t in seen:
                    problems.append(f"overlap at {divmod(t, conf.cols)}: "
                                    f"{seen[t]} and {kind}")
                seen[t] = kind

    for pole in poles:
        if pole in occupancy:
            problems.append(f"pole at {divmod(pole, conf.cols)} is occupied by "
                            f"{occupancy[pole][0]}")

    lo, hi = conf.medium_pole.supply_window
    powered = set()
    for pole in poles:
        r, c = divmod(pole, conf.cols)
        for dr in range(lo, hi + 1):
            rr = r + dr
            if not 0 <= rr < conf.rows:
                continue
            for dc in range(lo, hi + 1):
                cc = c + dc
                if 0 <= cc < conf.cols:
                    powered.add(rr * conf.cols + cc)
    for kind, size, roots in (("panel", conf.solar.size, tile.panels),
                              ("accumulator", conf.accumulator.size,
                               tile.accumulators)):
        for root in roots:
            if not any(t in powered for t in tile.foot(root, size)):
                problems.append(f"{kind} at {divmod(root, conf.cols)} is dark")
    return problems


def main():
    radius = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0
    conf = cfg.load(CONFIG)
    OUT.mkdir(parents=True, exist_ok=True)

    tile = load_witness(conf)
    print(f"witness: {len(tile.panels)} panels, {len(tile.accumulators)} "
          f"accumulators, {len(tile.holes())} holes")

    for n_poles in (10, 11, 12, 13):
        poles = target_cover(conf, tile, n_poles)
        if poles is None:
            print(f"{n_poles} poles: no cover")
            continue
        print(f"\n=== target: {n_poles}-pole cover "
              f"{[divmod(p, conf.cols) for p in poles]}")

        work = load_witness(conf)
        protected: set[int] = set()
        failures = []
        started = time.monotonic()

        # Pair each target with its own hole, nearest first, so no two targets
        # compete for the same one and the total walking distance stays small.
        def torus_distance(a: int, b: int) -> int:
            ar, ac = divmod(a, conf.cols)
            br, bc = divmod(b, conf.cols)
            return max(min(abs(ar - br), conf.rows - abs(ar - br)),
                       min(abs(ac - bc), conf.cols - abs(ac - bc)))

        available = set(work.holes())
        pairs = []
        for pole in sorted(poles, key=lambda p: min(
                (torus_distance(p, h) for h in available), default=0)):
            if not available:
                break
            source = min(available, key=lambda h: torus_distance(pole, h))
            available.discard(source)
            pairs.append((pole, source))

        for index, (pole, source) in enumerate(pairs, 1):
            label = f"  {index:>2}. {divmod(pole, conf.cols)}"
            if pole == source:
                protected.add(pole)
                print(f"{label} already a hole")
                continue
            distance = torus_distance(pole, source)
            if migrate(work, source, pole, protected, radius, radius,
                       seconds):
                protected.add(pole)
                print(f"{label} <- {divmod(source, conf.cols)} "
                      f"walked {distance} tiles")
            else:
                failures.append(pole)
                print(f"{label} <- {divmod(source, conf.cols)} "
                      f"FAILED after {distance} tiles")

        elapsed = time.monotonic() - started
        if failures:
            print(f"  -> {len(failures)} of {n_poles} could not be relocated "
                  f"({elapsed:.0f}s)")
            continue

        problems = verify(conf, work, poles)
        if problems:
            print(f"  -> all relocated but verification failed ({elapsed:.0f}s):")
            for line in problems[:10]:
                print(f"       {line}")
            continue

        print(f"  -> *** 25 000 kW TILE FOUND AND VERIFIED *** ({elapsed:.0f}s)")
        payload = {
            "panels": sorted(divmod(p, conf.cols) for p in work.panels),
            "accumulators": sorted(divmod(a, conf.cols)
                                   for a in work.accumulators),
            "medium_poles": sorted(divmod(p, conf.cols) for p in poles),
            "roboports": sorted(divmod(r, conf.cols) for r in work.roboports),
        }
        (OUT / "FOUND_25000.json").write_text(json.dumps(payload, indent=2))
        print(f"  written to {OUT / 'FOUND_25000.json'}")
        return

    print("\nno relocation succeeded")


if __name__ == "__main__":
    main()
