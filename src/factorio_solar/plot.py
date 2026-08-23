"""Render a solution, including its periodic neighbours.

Drawing the eight surrounding copies is the point: it shows how the tile meets
itself at the seam, which is where packing bugs hide.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
from matplotlib import patches

# name -> (footprint side, fill colour)
STYLE = {
    "solar_panel": (3, (0.467, 0.710, 0.996)),
    "accumulator": (2, (0.200, 0.700, 0.300)),
    "substation": (2, (0.600, 0.650, 0.700)),
    "roboport": (4, (0.600, 0.100, 0.300)),
    "medium_pole": (1, (1.000, 0.700, 0.300)),
}
SUPPLY_COLOUR = (0.75, 0.75, 0.75)


def _add(axes, coordinates, size, colour, *, alpha=0.55, edge=True):
    for row, column in coordinates:
        axes.add_patch(patches.Rectangle(
            (column, row), size, size,
            linewidth=1.0 if edge else 0.0,
            edgecolor=tuple(0.6 * c for c in colour) if edge else "none",
            facecolor=(*colour, alpha),
        ))


def draw(config, placements: dict[str, list[tuple[int, int]]], *,
         show_supply: bool = False, neighbours: bool = True, title: str = ""):
    """Draw one tile plus, optionally, its eight periodic copies."""
    figure, axes = plt.subplots(figsize=(10, 10))
    rows, cols = config.rows, config.cols
    shifts = ([-1, 0, 1] if neighbours else [0])

    for row_shift in shifts:
        for column_shift in shifts:
            centre = row_shift == 0 and column_shift == 0
            offset = (row_shift * rows, column_shift * cols)
            if show_supply:
                for kind, spec in (("substation", config.substation),
                                   ("medium_pole", config.medium_pole)):
                    lo, _ = spec.supply_window
                    _add(axes,
                         [(r + offset[0] + lo, c + offset[1] + lo)
                          for r, c in placements.get(kind, [])],
                         spec.supply_area, SUPPLY_COLOUR,
                         alpha=0.30 if centre else 0.12, edge=False)
            for kind, (size, colour) in STYLE.items():
                _add(axes,
                     [(r + offset[0], c + offset[1])
                      for r, c in placements.get(kind, [])],
                     size, colour, alpha=0.85 if centre else 0.25,
                     edge=centre)

    axes.add_patch(patches.Rectangle((0, 0), cols, rows, linewidth=2.0,
                                     edgecolor="k", facecolor="none"))
    margin = 0.35
    axes.set_xlim(-margin * cols, cols * (1 + margin))
    axes.set_ylim(rows * (1 + margin), -margin * rows)   # row 0 at the top
    axes.set_aspect("equal")
    axes.set_xticks([]); axes.set_yticks([])
    if title:
        axes.set_title(title)
    return figure, axes


def from_solution(config, saved: dict, *, show_supply: bool = False,
                  neighbours: bool = True):
    placements = {
        key: [tuple(pair) for pair in saved.get(field, [])]
        for key, field in (("solar_panel", "solar_panels"),
                           ("accumulator", "accumulators"),
                           ("substation", "substations"),
                           ("medium_pole", "medium_poles"),
                           ("roboport", "roboports"))
    }
    power = saved.get("power_kw", 0.0)
    title = (f"{saved.get('run', config.name)} - {power:g} kW "
             f"({power / (config.rows * config.cols):.4f} kW/tile)")
    return draw(config, placements, show_supply=show_supply,
                neighbours=neighbours, title=title)


def save(figure, path: str | Path, dpi: int = 160) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=dpi, bbox_inches="tight")
    plt.close(figure)
    return path
