"""Descend the fractional unsupported-cover penalty to zero, from a cold start.

This is the experiment that decides whether the project can INVENT a packable
network or only reproduce one. The unseeded annealer already emits networks that
satisfy every structural condition; docs/08-status.md §8.3 item 8 records that
all 4315 of them were refuted, because the only packability signal available at
generation time is binary and false almost everywhere.

`factorio_solar.penalty` supplies the missing gradient. It reproduces the
original author's own LP exactly - his packable network scores 0.0000 and his
`seed_00` 16.0861 against his recorded 16.086 - while reading every constant from
the run config, so unlike his Nauvis-only code it works at any quality, planet
and grid.

The move set is deliberately the author's: relocate ONE distributor at a time,
keeping the composition fixed. Each step proposes many neighbours, screens them
with the cheap exact conditions (overlap, placement reach, periodic certificate,
colour completion), scores the survivors' penalty in parallel, and takes the
best strict improvement. A penalty of zero is not the end: it is then confirmed
with the exact oracle, which is the claim that actually matters.

    uv run python tools/penalty_descent.py <config.toml> <ranked.json> \
        --starts 8 --steps 200 --neighbours 60 --workers 30
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from factorio_solar import chart as chartmod          # noqa: E402
from factorio_solar import config as cfgmod           # noqa: E402
from factorio_solar import network as netmod          # noqa: E402
from factorio_solar import penalty as penmod          # noqa: E402
from factorio_solar.backends import cpsat             # noqa: E402
from factorio_solar.geometry import Torus             # noqa: E402


def _unreached(config, sub_roots, pole_roots) -> int:
    """Tiles no distributor could place a building on. Same test as Stage A."""
    torus = Torus(config.rows, config.cols, config.periodic)
    reached = set()
    for roots, spec in ((sub_roots, config.substation),
                        (pole_roots, config.medium_pole)):
        lo, hi = netmod.placement_window(config, spec)
        for root in roots:
            reached.update(int(t) for t in torus.window(root, lo, hi))
    return torus.area - len(reached)


def exact_conditions(config, substations, poles):
    """The cheap exact tests, lifted out of tools/gpu_stage_a.verify.

    Copied rather than imported because that module imports torch, which lives
    only in the separate GPU venv; this tool runs under the project interpreter.
    """
    cols = config.cols
    sub_roots = [r * cols + c for r, c in substations]
    pole_roots = [r * cols + c for r, c in poles]
    try:
        netmod._reject_overlaps(config, tuple(sub_roots), tuple(pole_roots))
    except netmod.NetworkError as error:
        return False, f"overlap: {error}"
    if _unreached(config, sub_roots, pole_roots):
        return False, "out of placement reach"
    picked = ([(root, config.substation) for root in sub_roots]
              + [(root, config.medium_pole) for root in pole_roots])
    certificate = netmod.periodic_certificate(config, picked)
    if certificate["components"] != 1 or not certificate["one_network"]:
        return False, "not one network on the torus"
    if not netmod.admits_colour_completion(netmod.colour_pattern(config,
                                                                 pole_roots)):
        return False, "colour pattern admits no completion"
    return True, "ok"

_STATE: dict = {}


def _init(config_path: str, standalone: bool) -> None:
    _STATE["config"] = cfgmod.load(config_path)
    _STATE["standalone"] = standalone


def _score(job):
    """Penalty of one candidate, or None when a cheap condition refuses it."""
    subs, poles = job
    config = _STATE["config"]
    ok, _reason = exact_conditions(config, [tuple(x) for x in subs],
                                   [tuple(x) for x in poles])
    if not ok:
        return None
    cols = config.cols
    try:
        return penmod.penalty(config,
                              [r * cols + c for r, c in subs],
                              [r * cols + c for r, c in poles],
                              standalone=_STATE["standalone"])
    except Exception:
        return None


def neighbours(subs, poles, rows, cols, count, span, rng):
    """Relocate one distributor. Small nudges mostly, occasional teleports."""
    out = []
    for _ in range(count):
        new_subs = [tuple(p) for p in subs]
        new_poles = [tuple(p) for p in poles]
        if rng.random() < len(new_subs) / (len(new_subs) + len(new_poles)):
            target, index = new_subs, rng.randrange(len(new_subs))
        else:
            target, index = new_poles, rng.randrange(len(new_poles))
        row, column = target[index]
        if rng.random() < 0.75:
            row = (row + rng.randint(-span, span)) % rows
            column = (column + rng.randint(-span, span)) % cols
        else:
            row, column = rng.randrange(rows), rng.randrange(cols)
        target[index] = (row, column)
        out.append((new_subs, new_poles))
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path)
    parser.add_argument("ranked", type=Path,
                        help="output of tools/rank_penalty.py")
    parser.add_argument("--starts", type=int, default=8)
    parser.add_argument("--steps", type=int, default=200)
    parser.add_argument("--neighbours", type=int, default=60)
    parser.add_argument("--span", type=int, default=3)
    parser.add_argument("--workers", type=int, default=30)
    parser.add_argument("--patience", type=int, default=25,
                        help="stop a start after this many steps with no gain")
    parser.add_argument("--power", choices=("standalone", "torus"),
                        default="standalone")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    config = cfgmod.load(args.config)
    standalone = args.power == "standalone"
    cell = chartmod.cell(config, int(config.network["panels"]),
                         int(config.network["substations"]))
    ranked = json.loads(args.ranked.read_text())["ranked"]
    starts = ranked[:args.starts]

    print(f"config      {config.name}")
    print(f"cell        {cell.describe()}")
    print(f"power rule  {args.power}")
    print(f"starts      {len(starts)}  (penalties "
          f"{', '.join(f'{s['penalty']:.2f}' for s in starts)})")
    print(f"budget      {args.steps} steps x {args.neighbours} neighbours, "
          f"{args.workers} workers\n", flush=True)

    rng = random.Random(args.seed)
    began = time.perf_counter()
    winners, trails = [], []

    with ProcessPoolExecutor(max_workers=args.workers, initializer=_init,
                             initargs=(str(args.config), standalone)) as pool:
        for order, entry in enumerate(starts, 1):
            subs = [tuple(x) for x in entry["network"]["substations"]]
            poles = [tuple(x) for x in entry["network"]["medium_poles"]]
            best = entry["penalty"]
            trail = [best]
            stale = 0
            print(f"--- start {order}: penalty {best:.4f} ---", flush=True)

            for step in range(1, args.steps + 1):
                cands = neighbours(subs, poles, config.rows, config.cols,
                                   args.neighbours, args.span, rng)
                scores = list(pool.map(_score, cands, chunksize=1))
                scored = [(s, c) for s, c in zip(scores, cands)
                          if s is not None]
                if scored:
                    value, (cand_subs, cand_poles) = min(scored,
                                                         key=lambda t: t[0])
                    if value < best - 1e-9:
                        best, subs, poles = value, cand_subs, cand_poles
                        stale = 0
                        trail.append(best)
                        print(f"  step {step:>4}  penalty {best:9.4f}  "
                              f"({len(scored)}/{len(cands)} valid)  "
                              f"{time.perf_counter() - began:.0f}s", flush=True)
                        if best <= 1e-9:
                            break
                        continue
                stale += 1
                if stale >= args.patience:
                    print(f"  stalled after {step} steps at {best:.4f}",
                          flush=True)
                    break

            trails.append(trail)
            if best <= 1e-9:
                print(f"  PENALTY ZERO - confirming with the exact oracle",
                      flush=True)
                sub_roots = tuple(r * config.cols + c for r, c in subs)
                pole_roots = tuple(r * config.cols + c for r, c in poles)
                refuted = cpsat.presolve_refutes(
                    config, substations=sub_roots, medium_poles=pole_roots,
                    panels=cell.panels, accumulators=cell.accumulators)
                print(f"  cover propagation: "
                      f"{'REFUTES' if refuted else 'does not refute'}",
                      flush=True)
                winners.append({"substations": [list(p) for p in subs],
                                "medium_poles": [list(p) for p in poles],
                                "penalty": best,
                                "refuted_by_propagation": bool(refuted)})

    print(f"\nfinished in {time.perf_counter() - began:.0f}s")
    print(f"starts that reached zero: {len(winners)}/{len(starts)}")
    for index, trail in enumerate(trails, 1):
        print(f"  start {index}: {trail[0]:.3f} -> {trail[-1]:.3f} "
              f"in {len(trail) - 1} improving step(s)")

    out = args.out or Path("results/penalty/descent.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(
        {"run": config.name,
         "cell": {"panels": cell.panels, "accumulators": cell.accumulators,
                  "substations": cell.substations, "poles": cell.spare_tiles,
                  "power_kw": float(cell.power_kw)},
         "networks": winners,
         "trails": trails}, indent=2) + "\n")
    print(f"written {out}")
    return 0 if winners else 1


if __name__ == "__main__":
    raise SystemExit(main())
