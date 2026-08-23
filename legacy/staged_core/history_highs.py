"""Exhaust exact distance-three neighborhoods of strong distinct basins."""

from __future__ import annotations

import math
from pathlib import Path
import re

from staged_core.network_highs import FreeCoordinateLayout


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_COVERAGE_ROOT = ROOT / "staged_seeds"
BOUND_PREFIX = "# Exact Stage-B LP bound = "
SUBSTATION_PREFIX = "# Substations = "
MEDIUM_PREFIX = "# Medium poles = "
COORDINATE = re.compile(r"\((\d+),\s*(\d+)\)")
REPRESENTATIVE_NAMES = {
    "best_free_coordinate.sol",
    "best_free_coordinate_refined.sol",
    "best_free_coordinate_triple_refined.sol",
    "best_free_coordinate_distance_refined.sol",
    "best_exact_cover_penalty_network.sol",
}


def coordinates(line: str) -> tuple[tuple[int, int], ...]:
    return tuple(
        (int(row), int(column))
        for row, column in COORDINATE.findall(line)
    )


def read_header(
    path: Path,
) -> tuple[float, FreeCoordinateLayout] | None:
    bound = None
    substations = None
    medium_poles = None
    try:
        with path.open(encoding="utf-8") as handle:
            for _ in range(12):
                line = handle.readline()
                if not line:
                    break
                if line.startswith(BOUND_PREFIX):
                    bound = float(line[len(BOUND_PREFIX):].strip())
                elif line.startswith(SUBSTATION_PREFIX):
                    substations = coordinates(line)
                elif line.startswith(MEDIUM_PREFIX):
                    medium_poles = coordinates(line)
    except (OSError, UnicodeError, ValueError):
        return None
    if bound is None or substations is None or medium_poles is None:
        return None
    try:
        layout = FreeCoordinateLayout.create(substations, medium_poles)
    except ValueError:
        return None
    return bound, layout


def candidate_layouts(
    coverage_root: Path,
    minimum_bound: float,
) -> list[tuple[float, FreeCoordinateLayout, Path]]:
    distinct: dict[
        tuple[int, ...],
        tuple[float, FreeCoordinateLayout, Path],
    ] = {}
    paths = (
        path
        for path in coverage_root.rglob("*.sol")
        if (
            path.name in REPRESENTATIVE_NAMES
            or path.name.startswith("seed_")
        )
    )
    for path in paths:
        parsed = read_header(path)
        if parsed is None:
            continue
        bound, layout = parsed
        if not math.isfinite(bound):
            continue
        if bound + 1e-9 < minimum_bound:
            continue
        previous = distinct.get(layout.key)
        if previous is None or bound > previous[0]:
            distinct[layout.key] = (bound, layout, path)
    return sorted(distinct.values(), key=lambda item: item[0], reverse=True)


def select_basins(
    candidates: list[tuple[float, FreeCoordinateLayout, Path]],
    separation: int,
    count: int,
) -> list[tuple[float, FreeCoordinateLayout, Path, int]]:
    selected = []
    for bound, layout, path in candidates:
        nearest = min(
            (
                layout.relative_distance(other_layout)
                for _, other_layout, _, _ in selected
            ),
            default=15,
        )
        if nearest < separation:
            continue
        selected.append((bound, layout, path, nearest))
        if count and len(selected) >= count:
            break
    return selected


