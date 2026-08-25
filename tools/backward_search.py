"""Search backwards: pack the tile first, then ask whether its holes are a network.

Every attempt so far has run the problem forwards - guess a network, then ask
Stage B whether it packs - and the measurements say that is the wrong end. The
GPU can produce networks satisfying every condition we can state at 20 000 a
minute and not one of them packs; the packable set around the published answer
is three networks wide.

Turn it round. Fix the SHAPE of the leftovers rather than their positions:

    2500 tiles = 198 panels (3x3) + 168 accumulators (2x2)
               + 5 substations (2x2) + 10 poles (1x1) + 1 roboport (4x4)

and ask CP-SAT for an exact cover in which five of the leftover blocks are 2x2
and ten are single tiles. The solver is free to put them anywhere. Then read the
network off the solution and test the electric conditions in Python, where they
cost microseconds.

Why this might work where the joint model did not
-------------------------------------------------
`cpsat.build_joint` couples the two halves through a power implication on every
placement: choosing this panel forces some distributor that reaches it, over
thousands of candidate distributors. That is the constraint that produced zero
incumbents in 1800 s.

Here there is no power constraint at all. The model is a pure exact cover with
fixed counts - the thing CP-SAT is good at, and the same shape as the decision
the oracle settles in hundredths of a second. Everything electrical is checked
afterwards, and a failure comes back as a no-good cut on the fifteen positions,
exactly as the Stage A loop already does for connectivity.

The order matters for a second reason. A packing is a certificate: it exists or
it does not. A network is a guess. Working backwards means every candidate the
loop considers is already half of a proven answer.

    uv run python tools/backward_search.py \
        config/runs/nauvis_normal_permanent_target8316kw_stage-a.toml \
        --rounds 200 --seconds 120 --workers 12 --out results/backward.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from ortools.sat.python import cp_model                     # noqa: E402

from factorio_solar import blueprint as blueprint_module     # noqa: E402
from factorio_solar import chart as chartmod                 # noqa: E402
from factorio_solar import config as cfgmod                  # noqa: E402
from factorio_solar import network as netmod                 # noqa: E402
from factorio_solar.backends import cpsat                    # noqa: E402
from factorio_solar.geometry import Torus                    # noqa: E402


def build(config, cell):
    """An exact cover with network-shaped holes, and nothing electrical in it.

    Returns the model and the handles needed to read a solution back.
    """
    torus = Torus(config.rows, config.cols, config.periodic)
    area = torus.area
    reserved = netmod.reserved_tiles(config)

    model = cp_model.CpModel()
    covers: list[list] = [[] for _ in range(area)]
    bags: dict[str, dict[int, object]] = {}

    for name, size, count in (
        ("panels", config.solar.size, cell.panels),
        ("accumulators", config.accumulator.size, cell.accumulators),
        ("substations", config.substation.size, cell.substations),
        ("medium_poles", config.medium_pole.size, cell.spare_tiles),
    ):
        bag: dict[int, object] = {}
        for root in range(area):
            tiles = [int(t) for t in torus.footprint(root, size)]
            if any(t in reserved for t in tiles):
                continue
            var = model.new_bool_var(f"{name[0]}{root}")
            bag[root] = var
            for tile in tiles:
                covers[tile].append(var)
        if not bag:
            raise ValueError(f"no legal position for {name}")
        model.add(sum(bag.values()) == count)
        bags[name] = bag

    for tile in range(area):
        if tile in reserved:
            continue
        if not covers[tile]:
            raise ValueError(f"tile {torus.coordinate(tile)} cannot be covered")
        model.add_exactly_one(covers[tile])

    # The colour cut belongs IN this model rather than in the check afterwards.
    # It is a statement about the pole positions that every exact cover must
    # satisfy (docs/18 18.2), it is linear in the pole variables, and it rules
    # out roughly nine tenths of the ways ten poles can be coloured - so it
    # prunes the search rather than merely rejecting its answers.
    buckets: list[list] = [[], [], [], []]
    for root, var in bags["medium_poles"].items():
        row, column = torus.coordinate(root)
        buckets[netmod.tile_colour(row, column)].append(var)
    counts = [sum(bucket) if bucket else 0 for bucket in buckets]
    span = len(bags["medium_poles"])
    first = model.new_int_var(-span, span, "colour_witness_a")
    second = model.new_int_var(-span, span, "colour_witness_b")
    model.add(counts[0] - counts[3] == 3 * first)
    model.add(counts[1] - counts[2] == 3 * second)

    return model, bags


def network_of(solver, bags):
    substations = tuple(sorted(root for root, var in bags["substations"].items()
                               if solver.value(var)))
    poles = tuple(sorted(root for root, var in bags["medium_poles"].items()
                         if solver.value(var)))
    return substations, poles


def electrically_valid(config, substations, poles):
    """Everything the packing model was not told about.

    Note what is NOT required here: the placement-reach rule. Reach asks that
    EVERY anchor position yield a powered building, which is what Stage A needs
    when the packing is unknown. Here the packing is known, so the honest
    question is the weaker one - is every building that was actually placed
    powered? A packing rejected by reach may still be perfectly legal.
    """
    torus = Torus(config.rows, config.cols, config.periodic)
    picked = ([(root, config.substation) for root in substations]
              + [(root, config.medium_pole) for root in poles])

    certificate = netmod.periodic_certificate(config, picked)
    if certificate["components"] != 1:
        return False, f"{certificate['components']} components"
    if not certificate["one_network"]:
        return False, (f"tiles into separate networks (rank "
                       f"{certificate['winding_rank']}, index "
                       f"{certificate['lattice_index']})")

    powered = set()
    for roots, spec in ((substations, config.substation),
                        (poles, config.medium_pole)):
        low, high = spec.supply_window
        for root in roots:
            powered.update(int(t) for t in torus.window(root, low, high))
    return powered, "ok"


def buildings_powered(config, solver, bags, powered):
    """Is every placed panel and accumulator touching a powered tile?"""
    torus = Torus(config.rows, config.cols, config.periodic)
    dark = 0
    for name, size in (("panels", config.solar.size),
                       ("accumulators", config.accumulator.size)):
        for root, var in bags[name].items():
            if not solver.value(var):
                continue
            tiles = [int(t) for t in torus.footprint(root, size)]
            if not any(t in powered for t in tiles):
                dark += 1
    for row, column in config.roboport_positions:
        root = row * config.cols + column
        tiles = [int(t) for t in torus.footprint(root, config.roboport.size)]
        if not any(t in powered for t in tiles):
            dark += 1
    return dark


def harvest(config, cell, solver, bags):
    chosen = lambda name: tuple(sorted(root for root, var in bags[name].items()
                                       if solver.value(var)))
    roboports = tuple(config.index(r, c) for r, c in config.roboport_positions)
    return cpsat.Solution(
        status="OPTIMAL", power_kw=cell.power_kw,
        panels=chosen("panels"), accumulators=chosen("accumulators"),
        substations=chosen("substations"), medium_poles=chosen("medium_poles"),
        roboports=roboports, wall_time_s=solver.wall_time,
        proven_optimal=False, covered_tiles=config.area,
        total_tiles=config.area)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path)
    parser.add_argument("--rounds", type=int, default=100,
                        help="how many packings to examine")
    parser.add_argument("--seconds", type=float, default=120.0,
                        help="per-packing solve limit")
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    config = cfgmod.load(args.config)
    settings = config.network
    cell = chartmod.cell(config, int(settings["panels"]),
                         int(settings["substations"]))

    print(f"run          {config.name}")
    print(f"cell         {cell.describe()}")
    print(f"holes        {cell.substations} blocks of "
          f"{config.substation.size}x{config.substation.size} + "
          f"{cell.spare_tiles} single tiles")
    print(f"model        exact cover, no power constraint at all\n", flush=True)

    model, bags = build(config, cell)
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = int(args.workers)
    solver.parameters.max_time_in_seconds = float(args.seconds)

    started = time.perf_counter()
    reasons: dict[str, int] = {}
    for round_index in range(args.rounds):
        status = solver.solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            print(f"\nno further packing after {round_index} "
                  f"({solver.status_name(status)})")
            break
        substations, poles = network_of(solver, bags)
        powered, reason = electrically_valid(config, substations, poles)
        if powered is not False:
            dark = buildings_powered(config, solver, bags, powered)
            if dark:
                reason = f"{dark} building(s) unpowered"
            else:
                elapsed = time.perf_counter() - started
                print(f"\nFOUND after {round_index + 1} packing(s), "
                      f"{elapsed:.1f}s")
                print(f"  substations  {[config.coordinate(r) for r in substations]}")
                print(f"  medium poles {[config.coordinate(r) for r in poles]}")
                solution = harvest(config, cell, solver, bags)
                if args.out:
                    args.out.parent.mkdir(parents=True, exist_ok=True)
                    args.out.write_text(json.dumps({
                        "run": config.name,
                        "power_kw": float(cell.power_kw),
                        "substations": [config.coordinate(r) for r in substations],
                        "medium_poles": [config.coordinate(r) for r in poles],
                        "blueprint": blueprint_module.from_solution(
                            solution, config, label=config.name),
                    }, indent=2) + "\n")
                    print(f"  written      {args.out}")
                return 0
        reasons[reason] = reasons.get(reason, 0) + 1

        # bar this network, not this packing: a different packing around the
        # same fifteen positions would fail for the same electrical reason
        model.add(sum([bags["substations"][r] for r in substations]
                      + [bags["medium_poles"][r] for r in poles])
                  <= len(substations) + len(poles) - 1)
        if (round_index + 1) % 10 == 0:
            print(f"  {round_index + 1} packing(s), "
                  f"{time.perf_counter() - started:.0f}s, "
                  f"most common refusal: "
                  f"{max(reasons, key=reasons.get)}", flush=True)

    print(f"\nexamined {sum(reasons.values())} packing(s) in "
          f"{time.perf_counter() - started:.1f}s")
    for reason, count in sorted(reasons.items(), key=lambda kv: -kv[1]):
        print(f"  {count:>5}  {reason}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
