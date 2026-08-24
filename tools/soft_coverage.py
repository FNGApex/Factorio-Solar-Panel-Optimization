"""Maximise how many buildings are powered, instead of demanding all of them.

    uv run python -u tools/soft_coverage.py [poles] [seconds] [workers] [hint] \
        [config] [panels] [accumulators]

The formulation problem
-----------------------
Every model tried so far made coverage a hard constraint with both counts
pinned. That combination gives the solver nothing to climb: a layout is either
complete and legal or it does not exist, so CP-SAT emits no incumbent at all
until it stumbles on a full answer. Eight hours produced exactly zero.

Yet the same packing without any coverage requirement is easy - proven optimal
in 350 s. So the packing is reachable and only the coverage is hard.

Here coverage becomes the objective. Each building carries a `lit` indicator
that may only be true when some pole reaches it, and the model maximises how
many are lit. Now every intermediate layout has a score, the solver reports
progress, and an objective of 319 (239 panels + 80 accumulators) is a complete
25 000 kW tile. Anything less is a measurement of how close the geometry can
get, which no previous run could produce.

Two details decide whether this works at all.

**Pole count is a budget.** 239*9 + 80*4 + 16 = 2487 leaves 13 tiles, and the
model may spend up to that many on poles. Spending all 13 makes the tile an
exact cover, the hardest form there is - a run pinned at exactly 13 produced no
incumbent in 7 200 s - so the bound is stated as `<=` and the solver stops
where the packing still breathes. Coverage needs ten at minimum.

**The witness is a feasible starting point.** `--relax-network` already found a
239-panel packing with 13 holes; ten of those holes can be poles. Hinting it in
means the search starts from a real layout with a real score instead of hunting
for its first incumbent.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
from ortools.sat.python import cp_model

from factorio_solar import config as cfg
from factorio_solar.backends.cpsat import powering_roots
from factorio_solar.geometry import Torus

CONFIG = "config/runs/legendary_50_temp_robo.toml"
PANELS, ACCUMULATORS = 239, 80
OUT = Path("results/soft")


def four_by_four_blocks(conf, accumulator_roots):
    """Accumulator quadruples forming a 4x4 square - a roboport slot.

    The swappable-roboport model needs one of these: build the roboport on it,
    then put the four accumulators back when the farm is finished.
    """
    roots = set(accumulator_roots)
    out = []
    for root in roots:
        r, c = divmod(root, conf.cols)
        quad = [root,
                r * conf.cols + (c + 2) % conf.cols,
                ((r + 2) % conf.rows) * conf.cols + c,
                ((r + 2) % conf.rows) * conf.cols + (c + 2) % conf.cols]
        if all(q in roots for q in quad):
            out.append(tuple(quad))
    return out


def build(conf, n_poles: int, panels: int, accumulators: int):
    torus = Torus(conf.rows, conf.cols, conf.periodic)
    flat = Torus(conf.rows, conf.cols, periodic=False)
    area = torus.area

    reserved = np.zeros(area, dtype=bool)
    roboports = tuple(conf.index(r, c) for r, c in conf.roboport_positions)
    for root in roboports:
        reserved[torus.footprint(root, conf.roboport.size)] = True

    model = cp_model.CpModel()
    covers: list[list] = [[] for _ in range(area)]
    powers: list[list] = [[] for _ in range(area)]

    lo, hi = conf.medium_pole.supply_window
    poles = {}
    for root in range(area):
        if reserved[root]:
            continue
        var = model.new_bool_var(f"P{root}")
        poles[root] = var
        covers[root].append(var)
        for tile in flat.window(root, lo, hi):
            powers[int(tile)].append(var)
    # A BUDGET, not a count. 239*9 + 80*4 + 16 = 2487 leaves 13 tiles, and a
    # pole costs one of them, so the solver may spend up to that many wherever
    # the geometry needs them. Pinning an exact count forces a choice the model
    # is better placed to make: an edge that will not light usually wants one
    # more pole, not a different arrangement of the same ten.
    model.add(sum(poles.values()) <= n_poles)

    lit_terms = []
    bags = {}
    for kind, size, count in (("panel", conf.solar.size, panels),
                              ("accumulator", conf.accumulator.size,
                               accumulators)):
        bag = {}
        for root in range(area):
            tiles = torus.footprint(root, size)
            if reserved[tiles].any():
                continue
            var = model.new_bool_var(f"{kind[0]}{root}")
            bag[root] = var
            for tile in tiles:
                covers[int(tile)].append(var)

            # Physical reach: a placement hanging over the seam is drawn
            # outside the box and must be lit by a pole in its own copy, not by
            # one that happens to sit at the opposite edge of the torus.
            reachable = {}
            for candidate in powering_roots(torus, (lo, hi), root, size):
                pole = poles.get(candidate)
                if pole is not None:
                    reachable[pole.index] = pole
            if reachable:
                lit = model.new_bool_var(f"lit_{kind[0]}{root}")
                # lit implies placed, and implies some pole reaches it. Nothing
                # forces lit to be true - that is the whole point.
                model.add_implication(lit, var)
                model.add_bool_or([lit.negated(), *reachable.values()])
                lit_terms.append(lit)
        model.add(sum(bag.values()) == count)
        bags[kind] = bag

    for tile in range(area):
        if reserved[tile]:
            continue
        if covers[tile]:
            model.add_at_most_one(covers[tile])

    model.maximize(sum(lit_terms))
    return model, {"poles": poles, "panels": bags["panel"],
                   "accumulators": bags["accumulator"],
                   "torus": torus, "target": panels + accumulators}


class Progress(cp_model.CpSolverSolutionCallback):
    """Log each improving incumbent and write it straight to disk.

    A long search is worth only what survives it. Writing the layout at the end
    means a run that is killed - a machine shutting down, a session ending -
    loses every hour it spent, and there is no way to resume a CP-SAT search
    from the middle. Saving on each improvement makes any interruption cost at
    most the progress since the last one.
    """

    def __init__(self, target, handles, conf, path):
        super().__init__()
        self.target = target
        self.handles = handles
        self.conf = conf
        self.path = path
        self.count = 0
        self.best = -1

    def on_solution_callback(self):
        self.count += 1
        lit = int(self.objective_value)
        print(f"  incumbent {self.count:>3}: {lit}/{self.target} powered "
              f"({self.target - lit} dark)  bound {self.best_objective_bound:.0f}"
              f"  {self.wall_time:6.1f}s", flush=True)
        if lit <= self.best:
            return
        self.best = lit
        cols = self.conf.cols
        chosen = lambda bag: sorted(divmod(r, cols) for r, v in bag.items()
                                    if self.value(v))
        self.path.write_text(json.dumps({
            "powered": lit,
            "dark": self.target - lit,
            "seconds": round(self.wall_time, 1),
            "solar_panels": chosen(self.handles["panels"]),
            "accumulators": chosen(self.handles["accumulators"]),
            "medium_poles": chosen(self.handles["poles"]),
        }, indent=2))


def greedy_poles(conf, holes, n_poles):
    """The n holes that between them power the most tiles."""
    lo, hi = conf.medium_pole.supply_window

    def window(root):
        r, c = divmod(root, conf.cols)
        return {rr * conf.cols + cc
                for dr in range(lo, hi + 1) if 0 <= (rr := r + dr) < conf.rows
                for dc in range(lo, hi + 1) if 0 <= (cc := c + dc) < conf.cols}

    chosen, covered = [], set()
    remaining = list(holes)
    while remaining and len(chosen) < n_poles:
        best = max(remaining, key=lambda h: len(window(h) - covered))
        chosen.append(best)
        covered |= window(best)
        remaining.remove(best)
    return chosen


def main():
    n_poles = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 3600.0
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 10
    hint_path = sys.argv[4] if len(sys.argv) > 4 else None
    config_path = sys.argv[5] if len(sys.argv) > 5 else CONFIG
    panels = int(sys.argv[6]) if len(sys.argv) > 6 else PANELS
    accumulators = int(sys.argv[7]) if len(sys.argv) > 7 else ACCUMULATORS

    conf = cfg.load(config_path)
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"{conf.name}: up to {n_poles} poles, {panels} panels, "
          f"{accumulators} accumulators, maximising powered buildings",
          flush=True)

    started = time.monotonic()
    model, handles = build(conf, n_poles, panels, accumulators)
    print(f"model built in {time.monotonic() - started:.1f}s", flush=True)

    if hint_path:
        witness = json.loads(Path(hint_path).read_text())
        panel_key = "solar_panels" if "solar_panels" in witness else "panels"
        panels = {conf.index(r, c) for r, c in witness[panel_key]}
        accumulators = {conf.index(r, c) for r, c in witness["accumulators"]}
        used = set()
        for roots, size in ((panels, conf.solar.size),
                            (accumulators, conf.accumulator.size)):
            for root in roots:
                used.update(int(t) for t in handles["torus"].footprint(root, size))
        for root in conf.roboport_positions:
            used.update(int(t) for t in handles["torus"].footprint(
                conf.index(*root), conf.roboport.size))
        holes = sorted(set(range(conf.rows * conf.cols)) - used)
        if witness.get("medium_poles"):
            # A finished tile carries its own network; re-deriving one from the
            # holes would throw away the part that took longest to find.
            pole_hint = {conf.index(r, c) for r, c in witness["medium_poles"]}
        else:
            pole_hint = set(greedy_poles(conf, holes, n_poles))
        for root, var in handles["panels"].items():
            model.add_hint(var, int(root in panels))
        for root, var in handles["accumulators"].items():
            model.add_hint(var, int(root in accumulators))
        for root, var in handles["poles"].items():
            model.add_hint(var, int(root in pole_hint))
        print(f"hinted from {hint_path}: {len(panels)} panels, "
              f"{len(accumulators)} accumulators, {len(holes)} holes, "
              f"{len(pole_hint)} of them poles", flush=True)

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = workers
    solver.parameters.max_time_in_seconds = seconds
    live = OUT / f"live_{conf.name}_{n_poles}poles.json"
    progress = Progress(handles["target"], handles, conf, live)
    print(f"best-so-far written to {live} on every improvement", flush=True)
    status = solver.solve(model, progress)
    name = solver.status_name(status)
    print(f"status {name} after {solver.wall_time:.1f}s", flush=True)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return

    lit = int(solver.objective_value)
    dark = handles["target"] - lit
    used_poles = sum(1 for v in handles["poles"].values() if solver.value(v))
    print(f"poles used: {used_poles} of a {n_poles} budget", flush=True)
    cols = conf.cols
    payload = {
        "poles": int(n_poles),
        "powered": lit,
        "dark": dark,
        "proven_optimal": status == cp_model.OPTIMAL,
        "panels": sorted(divmod(r, cols) for r, v in handles["panels"].items()
                         if solver.value(v)),
        "accumulators": sorted(divmod(r, cols)
                               for r, v in handles["accumulators"].items()
                               if solver.value(v)),
        "medium_poles": sorted(divmod(r, cols)
                               for r, v in handles["poles"].items()
                               if solver.value(v)),
    }
    blocks = four_by_four_blocks(
        conf, [r for r, v in handles["accumulators"].items() if solver.value(v)])
    payload["roboport_slots"] = [
        [divmod(t, cols) for t in quad] for quad in blocks[:5]]
    payload["roboport_slot_count"] = len(blocks)
    print(f"4x4 accumulator blocks that could host the roboport: {len(blocks)}",
          flush=True)
    path = OUT / f"soft_{conf.name}_{n_poles}poles.json"
    path.write_text(json.dumps(payload, indent=2))
    print(f"{lit}/{handles['target']} powered, {dark} dark -> {path}",
          flush=True)
    if dark == 0:
        print("*** every building powered: this is a 25 000 kW tile ***",
              flush=True)
    elif status == cp_model.OPTIMAL:
        print(f"*** PROVEN: with {n_poles} poles at least {dark} buildings "
              f"must be dark, so 25 000 kW is impossible this way ***",
              flush=True)


if __name__ == "__main__":
    main()
