"""Run Stage A alone and check the network it produces is usable.

Stage A picks the electric network; Stage B packs the floor around it. This
runs only the first half, and then audits the result against the four things a
network must satisfy before the packing is even worth attempting:

  reach        every tile can be covered by SOME building that touches supply
  roboport     the fixed roboport is itself powered
  overlap      no two distributors share a tile
  connectivity the whole network is one electric network

The first is the rule this Stage A exists to enforce. `minimum_cover` demanded
that every TILE be powered, which is far stricter than the packing needs and
provably cannot fit inside the 30 network tiles the legacy 8316 tile spends:
covering 2500 tiles at 81 tiles-per-tile-spent needs 31. Under the reach rule a
substation serves 22x22 for 4 tiles - 121 per tile spent - so 21 suffice.

    uv run python tools/stage_a.py config/runs/nauvis_normal_permanent_target8316kw_stage-a.toml \
        --out results/nauvis_normal_permanent_target8316kw_stage-a.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from factorio_solar import config as cfgmod       # noqa: E402
from factorio_solar import network as netmod      # noqa: E402
from factorio_solar.geometry import Torus         # noqa: E402
from factorio_solar.runlog import configure       # noqa: E402

# legacy/blueprints/nauvis_normal_permanent_8316kw.txt, decoded
LEGACY_8316 = {
    "substations": [(5, 38), (21, 12), (21, 30), (38, 8), (39, 30)],
    "medium_poles": [(5, 2), (5, 9), (5, 16), (6, 23), (6, 30),
                     (10, 46), (17, 46), (24, 46), (31, 44), (40, 44)],
    "tiles": 30,
}


def audit(config, substations, poles) -> dict:
    torus = Torus(config.rows, config.cols, config.periodic)
    area = torus.area
    powered = set()
    for roots, spec in ((substations, config.substation),
                        (poles, config.medium_pole)):
        lo, hi = spec.supply_window
        for root in roots:
            powered.update(int(t) for t in torus.window(int(root), lo, hi))

    reachable = set()
    for roots, spec in ((substations, config.substation),
                        (poles, config.medium_pole)):
        lo, hi = netmod.placement_window(config, spec)
        for root in roots:
            reachable.update(int(t) for t in torus.window(int(root), lo, hi))

    occupied = {}
    clash = []
    for roots, spec in ((substations, config.substation),
                        (poles, config.medium_pole)):
        for root in roots:
            for tile in torus.footprint(int(root), spec.size):
                if int(tile) in occupied:
                    clash.append(torus.coordinate(int(tile)))
                occupied[int(tile)] = root

    robo_lit = []
    for row, column in config.roboport_positions:
        tiles = torus.footprint(torus.index(row, column), config.roboport.size)
        robo_lit.append(any(int(t) in powered for t in tiles))

    picked = ([(r, config.substation) for r in substations]
              + [(r, config.medium_pole) for r in poles])
    groups = netmod._components(netmod._wire_graph(config, picked))

    cost = (len(substations) * config.substation.size ** 2
            + len(poles) * config.medium_pole.size ** 2)
    return {
        "substations": [torus.coordinate(int(r)) for r in substations],
        "medium_poles": [torus.coordinate(int(r)) for r in poles],
        "network_tiles": cost,
        "powered_tiles": len(powered),
        "unreachable_tiles": sorted(set(range(area)) - reachable),
        "overlaps": clash,
        "roboports_powered": robo_lit,
        "components": len(groups),
        "distributors": len(picked),
        "colour_pattern": list(netmod.colour_pattern(config, poles)),
    }


def report(config, result: dict) -> bool:
    area = config.rows * config.cols
    ok = True

    def line(label, good, detail):
        nonlocal ok
        ok = ok and good
        print(f"  {'PASS' if good else 'FAIL'}  {label:<14} {detail}")

    print(f"\nnetwork      {len(result['substations'])} substations, "
          f"{len(result['medium_poles'])} medium poles  ->  "
          f"{result['network_tiles']} tiles of {area}")
    print(f"powered      {result['powered_tiles']}/{area} tiles "
          f"({100 * result['powered_tiles'] / area:.1f}%) -- full coverage is "
          f"NOT required")
    print("audit")
    line("reach", not result["unreachable_tiles"],
         "every tile can host a powered building"
         if not result["unreachable_tiles"]
         else f"{len(result['unreachable_tiles'])} tiles out of reach")
    line("roboport", all(result["roboports_powered"]),
         f"{sum(result['roboports_powered'])}/{len(result['roboports_powered'])} powered")
    line("overlap", not result["overlaps"],
         "no shared tiles" if not result["overlaps"]
         else f"{len(result['overlaps'])} clashes")
    line("connectivity", result["components"] == 1,
         f"{result['distributors']} distributors in "
         f"{result['components']} component(s)")
    line("budget", result["network_tiles"] <= LEGACY_8316["tiles"],
         f"{result['network_tiles']} tiles vs the legacy tile's "
         f"{LEGACY_8316['tiles']}")
    # The colour cut is the one audit line that can refute a network outright
    # rather than describe it: an exact cover over these pole colours is
    # impossible, whatever the packer does. Necessary, not sufficient - see
    # docs/02-model.md 2.7.
    pattern = tuple(result["colour_pattern"])
    line("colour", netmod.admits_colour_completion(pattern),
         f"poles per colour {pattern}, "
         f"(m0-m3)%3={(pattern[0] - pattern[3]) % 3}, "
         f"(m1-m2)%3={(pattern[1] - pattern[2]) % 3}")
    return ok


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--budget", type=int, default=None,
                        help="override network.budget")
    parser.add_argument("--seconds", type=float, default=None)
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("-v", "--verbose", action="count", default=1)
    args = parser.parse_args(argv)

    configure(args.verbose)
    overrides = {}
    for key, value in (("network.budget", args.budget),
                       ("network.seconds", args.seconds),
                       ("network.workers", args.workers)):
        if value is not None:
            overrides[key] = value
    config = cfgmod.load(args.config, overrides=overrides or None)

    print(f"run          {config.name}")
    print(f"grid         {config.rows}x{config.cols}, periodic={config.periodic}")
    print(f"mode         {config.network.get('mode')}"
          f"  budget={config.network.get('budget')}")
    print(f"substation   supply {config.substation.supply_area} -> reach window "
          f"{netmod.placement_window(config, config.substation)}"
          f"  wire {config.substation.wire_reach}")
    print(f"medium pole  supply {config.medium_pole.supply_area} -> reach window "
          f"{netmod.placement_window(config, config.medium_pole)}"
          f"  wire {config.medium_pole.wire_reach}")

    started = time.perf_counter()
    substations, poles = netmod.build(config)
    elapsed = time.perf_counter() - started

    result = audit(config, substations, poles)
    result["stage_a_seconds"] = elapsed
    result["run"] = config.name
    good = report(config, result)
    print(f"\nStage A finished in {elapsed:.2f}s")
    print(f"substations  {sorted(result['substations'])}")
    print(f"medium poles {sorted(result['medium_poles'])}")

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2))
        print(f"wrote {args.out}")
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
