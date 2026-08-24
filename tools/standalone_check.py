"""Check and draw whether a tile powers itself when placed alone.

    uv run python tools/standalone_check.py <config.toml> <solution.json> [out.png] [title]

A tile is judged where its entities actually sit. A 3x3 panel anchored on the
last row occupies rows 49..51: on the torus that wraps to rows 0 and 1, where a
pole at the top of the tile appears to light it, but a pasted blueprint draws
the panel below the box and it stays there. Such a building is dark until a
second copy is placed underneath - the failure this script exists to catch.

Everything reported here is derived from the solution file, independently of
the model that produced it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import patches

from factorio_solar import config as cfg

STYLE = {
    "solar_panels": (3, "#77b5fe"),
    "accumulators": (2, "#33b34d"),
    "substations": (2, "#99a6b3"),
    "medium_poles": (1, "#ffb24d"),
    "roboports": (4, "#99194d"),
}


def distributors(conf, solution):
    out = []
    for key, spec in (("medium_poles", conf.medium_pole),
                      ("substations", conf.substation)):
        for row, column in solution.get(key, []):
            out.append((row, column, spec.supply_window))
    return out


def dark_buildings(conf, solution):
    """Buildings no distributor reaches at their physical position."""
    reach = distributors(conf, solution)
    out = []
    for key, size in (("solar_panels", conf.solar.size),
                      ("accumulators", conf.accumulator.size)):
        for row, column in solution.get(key, []):
            row1, col1 = row + size - 1, column + size - 1
            lit = any(pr + hi >= row and pr + lo <= row1
                      and pc + hi >= column and pc + lo <= col1
                      for pr, pc, (lo, hi) in reach)
            if not lit:
                out.append((key, (row, column)))
    return out


def hanging(conf, solution):
    """Buildings drawn outside the tile box, in a neighbour's ground."""
    out = []
    for key, size in (("solar_panels", conf.solar.size),
                      ("accumulators", conf.accumulator.size)):
        for row, column in solution.get(key, []):
            if row + size - 1 >= conf.rows or column + size - 1 >= conf.cols:
                out.append((key, (row, column)))
    return out


def draw(conf, solution, dark, path, title=None):
    figure, axes = plt.subplots(figsize=(9, 9))
    dark_set = {(k, tuple(p)) for k, p in dark}

    for key, (size, colour) in STYLE.items():
        for row, column in solution.get(key, []):
            is_dark = (key, (row, column)) in dark_set
            axes.add_patch(patches.Rectangle(
                (column, row), size, size,
                facecolor="#e02f2f" if is_dark else colour,
                edgecolor="#111111" if is_dark else "#33465c",
                linewidth=2.0 if is_dark else 0.6,
                zorder=4 if is_dark else 2))

    # supply areas, so it is visible WHY a building is dark
    for prow, pcol, (lo, hi) in distributors(conf, solution):
        axes.add_patch(patches.Rectangle(
            (pcol + lo, prow + lo), hi - lo + 1, hi - lo + 1,
            facecolor="#ffd591", alpha=0.22, edgecolor="none", zorder=1))

    axes.add_patch(patches.Rectangle((0, 0), conf.cols, conf.rows,
                                     fill=False, edgecolor="#111111",
                                     linewidth=2.5, zorder=5))
    margin = 4
    axes.set_xlim(-margin, conf.cols + margin)
    axes.set_ylim(conf.rows + margin, -margin)
    axes.set_aspect("equal")
    axes.set_xticks([])
    axes.set_yticks([])
    verdict = (f"{len(dark)} building(s) unpowered when placed alone"
               if dark else "every building powered when placed alone")
    axes.set_title(f"{title}\n{verdict}" if title else verdict,
                   fontsize=13 if title else 12)
    figure.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def main():
    conf = cfg.load(sys.argv[1])
    solution = json.loads(Path(sys.argv[2]).read_text())
    # accept both the solver's own schema and a bare packing
    if "panels" in solution and "solar_panels" not in solution:
        solution["solar_panels"] = solution.pop("panels")

    dark = dark_buildings(conf, solution)
    over = hanging(conf, solution)
    print(f"{Path(sys.argv[2]).name}: "
          f"{len(solution.get('solar_panels', []))} panels, "
          f"{len(solution.get('accumulators', []))} accumulators, "
          f"{len(solution.get('medium_poles', []))} poles")
    print(f"  hanging over the box: {len(over)}")
    print(f"  dark when placed alone: {len(dark)}")
    for kind, root in dark:
        print(f"     {kind[:-1]} at {root}")

    if len(sys.argv) > 3:
        draw(conf, solution, dark, sys.argv[3],
             sys.argv[4] if len(sys.argv) > 4 else None)
        print(f"  drawn to {sys.argv[3]}")
    return 1 if dark else 0


if __name__ == "__main__":
    raise SystemExit(main())
