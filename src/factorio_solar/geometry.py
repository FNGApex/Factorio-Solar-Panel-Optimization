"""Torus geometry for a periodic tile.

Everything the models need about *where things go* lives here, parameterised by
the grid in the configuration rather than by module-level constants.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Torus:
    rows: int
    cols: int
    periodic: bool = True

    @property
    def area(self) -> int:
        return self.rows * self.cols

    def index(self, row: int, col: int) -> int:
        return (row % self.rows) * self.cols + (col % self.cols)

    def coordinate(self, index: int) -> tuple[int, int]:
        return divmod(int(index), self.cols)

    # -- windows ---------------------------------------------------------

    def window(self, index: int, lo: int, hi: int) -> np.ndarray:
        """Tile indices of the offset window ``[lo, hi]^2`` around ``index``.

        Wraps when ``periodic``; clipped at the border otherwise. ``lo`` is
        normally negative. ``window(k, 0, s-1)`` is the ``s x s`` footprint
        anchored at ``k``.
        """
        row, col = self.coordinate(index)
        rows = np.arange(row + lo, row + hi + 1)
        cols = np.arange(col + lo, col + hi + 1)
        if self.periodic:
            rows %= self.rows
            cols %= self.cols
        else:
            rows = rows[(rows >= 0) & (rows < self.rows)]
            cols = cols[(cols >= 0) & (cols < self.cols)]
        return (rows[:, None] * self.cols + cols[None, :]).ravel()

    def footprint(self, index: int, size: int) -> np.ndarray:
        return self.window(index, 0, size - 1)

    # -- masks over all roots at once ------------------------------------

    def footprint_masks(self, size: int) -> np.ndarray:
        """``(area, area)`` boolean matrix: ``[root, tile]`` occupancy."""
        return self._masks(0, size - 1)

    def window_masks(self, lo: int, hi: int) -> np.ndarray:
        """``(area, area)`` boolean matrix: ``[root, tile]`` coverage."""
        return self._masks(lo, hi)

    def _masks(self, lo: int, hi: int) -> np.ndarray:
        masks = np.zeros((self.area, self.area), dtype=bool)
        for root in range(self.area):
            masks[root, self.window(root, lo, hi)] = True
        return masks

    def union_mask(self, roots, lo: int, hi: int) -> np.ndarray:
        """Boolean ``(area,)`` union of one window over the given roots."""
        mask = np.zeros(self.area, dtype=bool)
        for root in roots:
            mask[self.window(int(root), lo, hi)] = True
        return mask

    # -- distances -------------------------------------------------------

    def wire_reachable(
        self,
        source: int,
        targets: np.ndarray,
        radius: float,
        source_offset: float,
        target_offset: float,
    ) -> np.ndarray:
        """Targets within ``radius`` of ``source``, measured centre to centre.

        Offsets are the wire connection points inside each footprint, which is
        why a 2x2 substation uses 1.0 and a 1x1 pole uses 0.5.
        """
        source_row, source_col = self.coordinate(source)
        target_rows, target_cols = np.divmod(np.asarray(targets, dtype=int), self.cols)
        drow = (target_rows + target_offset) - (source_row + source_offset)
        dcol = (target_cols + target_offset) - (source_col + source_offset)
        if self.periodic:
            drow = np.where(np.abs(drow) > self.rows / 2,
                            drow - np.sign(drow) * self.rows, drow)
            dcol = np.where(np.abs(dcol) > self.cols / 2,
                            dcol - np.sign(dcol) * self.cols, dcol)
        return drow * drow + dcol * dcol <= radius * radius


def build_masks(config) -> dict:
    """Precompute every mask a model needs, from the configuration."""
    torus = Torus(config.rows, config.cols, config.periodic)
    substation_window = config.substation.supply_window
    pole_window = config.medium_pole.supply_window
    return {
        "torus": torus,
        "solar_footprint": torus.footprint_masks(config.solar.size),
        "accumulator_footprint": torus.footprint_masks(config.accumulator.size),
        "substation_footprint": torus.footprint_masks(config.substation.size),
        "pole_footprint": torus.footprint_masks(config.medium_pole.size),
        "substation_supply": torus.window_masks(*substation_window),
        "pole_supply": torus.window_masks(*pole_window),
    }
