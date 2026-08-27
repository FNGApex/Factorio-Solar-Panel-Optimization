"""A graded distance-to-packability: the fractional unsupported-cover penalty.

`backends.cpsat.presolve_refutes` answers pack/refute. It is sound and fast and
**binary**, and a binary signal that is false almost everywhere carries no
gradient - which is why 4315 unseeded networks could all be refuted without the
search learning anything from it (docs/08-status.md §8.3 item 8).

This module computes the measure the original author's own solver descended,
generalised to any planet, quality tier and grid. Given a network, solve the LP

    minimise    sum over placements of  cost(placement) * x(placement)
    subject to  every FREE tile is covered exactly once (fractionally)
                the panel and accumulator counts are exactly the cell's
                0 <= x <= 1

where `cost` is 0 for a placement some distributor powers and 1 for one it does
not (panels scaled by ``solar_penalty``). The optimum is the smallest fractional
mass that any exact cover is forced to put on unpowered ground. It is **zero
exactly when the network can be packed with every building powered**, and grows
with how far the network is from that - so it is an ordered signal that a local
search can descend, and it is also a sound refuter (a positive minimum proves no
integer packing exists).

Calibrated against the author's own implementation
(`legacy/staged_core/highs_evaluators.py::ExactCoverPenaltyLPHighs`): his
packable network scores 0.00 and his 24 shipped seeds score 5.27 to 25.52.
Unlike his, nothing here is hard-coded - his carries ``TARGET_SOLAR = 198``,
``TARGET_ACCUMULATORS = 168`` and ``GRID = 50`` as module constants and has no
model of quality or planet at all, so it can only ever answer for Nauvis at
normal quality.
"""

from __future__ import annotations

import math

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import csc_matrix

from . import chart as chartmod
from .backends import cpsat
from .geometry import Torus


def _footprints(torus: Torus, size: int) -> list[np.ndarray]:
    """Tiles covered by a placement at each root, wrapping on the torus."""
    return [torus.footprint(root, size) for root in range(torus.area)]


def occupied_tiles(config, substations, medium_poles) -> np.ndarray:
    """Tiles taken by the network and the roboports - not available to pack."""
    torus = Torus(config.rows, config.cols, config.periodic)
    taken = np.zeros(torus.area, dtype=bool)
    for root in substations:
        taken[torus.footprint(root, config.substation.size)] = True
    for root in medium_poles:
        taken[torus.footprint(root, config.medium_pole.size)] = True
    for row, column in config.roboport_positions:
        taken[torus.footprint(torus.index(row, column), config.roboport.size)] = True
    return taken


def powered_tiles(config, substations, medium_poles, *,
                  standalone: bool) -> np.ndarray:
    """Tiles a distributor supplies.

    ``standalone`` picks the rule the packing will be judged under: where the
    building is DRAWN (either side of the seam), rather than where it wraps to
    on the torus. Passing the wrong one makes the penalty answer a different
    question from the solve it is meant to guide.
    """
    torus = Torus(config.rows, config.cols, config.periodic)
    lit = np.zeros(torus.area, dtype=bool)
    windows = ([(root, config.substation.supply_window) for root in substations]
               + [(root, config.medium_pole.supply_window)
                  for root in medium_poles])
    if not standalone:
        # The lenient rule is the torus one, so the supply window WRAPS - this
        # is the same mask `build_stage_b` builds. Using the physical-extent
        # test here instead scores the author's own packable network at 3.0
        # rather than 0, because his tile is powered across the seam.
        for root in substations:
            lit[torus.window(root, *config.substation.supply_window)] = True
        for root in medium_poles:
            lit[torus.window(root, *config.medium_pole.supply_window)] = True
        return lit
    for root in range(torus.area):
        lit[root] = cpsat._lit_in_some_drawing(torus, root, 1, windows)
    return lit


def penalty(config, substations, medium_poles, **kwargs) -> float:
    """Fractional unsupported-cover penalty. See :func:`_solve`."""
    return _solve(config, substations, medium_poles, **kwargs)[0]


def _solve(config, substations, medium_poles, *, panels=None,
           accumulators=None, solar_penalty: float = 1.0,
           standalone: bool | None = None):
    """Solve the penalty LP. Returns ``(value, eq_marginals, free_mask)``.

    0 means packable; inf means the LP itself is infeasible - the network leaves
    ground no exact cover can consume, and no solver time will help.

    ``substations`` and ``medium_poles`` are torus root indices.
    """
    if standalone is None:
        standalone = bool(config.constraints.get("standalone_power", False))
    if panels is None or accumulators is None:
        cell = chartmod.cell(config, int(config.network["panels"]),
                             int(config.network["substations"]))
        panels = cell.panels if panels is None else panels
        accumulators = cell.accumulators if accumulators is None else accumulators

    torus = Torus(config.rows, config.cols, config.periodic)
    area = torus.area
    free = ~occupied_tiles(config, substations, medium_poles)
    lit = powered_tiles(config, substations, medium_poles, standalone=standalone)

    panel_size = config.solar.size
    accumulator_size = config.accumulator.size
    panel_prints = _footprints(torus, panel_size)
    accumulator_prints = _footprints(torus, accumulator_size)

    # One column per (root, kind). A column whose footprint touches an occupied
    # tile is forced to zero by that tile's equality row, so it costs nothing to
    # carry it and the matrix stays uniform.
    rows, cols, data = [], [], []
    for column, tiles in enumerate(panel_prints):
        for tile in tiles:
            rows.append(int(tile)); cols.append(column); data.append(1.0)
    for index, tiles in enumerate(accumulator_prints):
        column = area + index
        for tile in tiles:
            rows.append(int(tile)); cols.append(column); data.append(1.0)
    # the two count rows
    for column in range(area):
        rows.append(area); cols.append(column); data.append(1.0)
    for column in range(area, 2 * area):
        rows.append(area + 1); cols.append(column); data.append(1.0)

    matrix = csc_matrix((data, (rows, cols)), shape=(area + 2, 2 * area))
    rhs = np.concatenate((free.astype(float), [panels, accumulators]))

    # A placement is eligible when some distributor lights ANY of its tiles -
    # the same test the packer applies.
    panel_lit = np.array([lit[tiles].any() for tiles in panel_prints])
    accumulator_lit = np.array([lit[tiles].any()
                                for tiles in accumulator_prints])
    cost = np.concatenate((solar_penalty * (~panel_lit).astype(float),
                           (~accumulator_lit).astype(float)))

    # Interior point, not simplex. This LP is an exact cover and therefore
    # massively degenerate, which is the worst case for simplex: measured on
    # three real networks, "highs" and "highs-ds" both take 3.92 s while
    # "highs-ipm" takes 0.36 s for identical objective values to four decimals.
    # The whole search is 99% LP time, so this is an 11x speedup of everything.
    result = linprog(cost, A_eq=matrix, b_eq=rhs, bounds=(0.0, 1.0),
                     method="highs-ipm")
    if not result.success:
        return math.inf, None, free
    marginals = getattr(getattr(result, "eqlin", None), "marginals", None)
    return float(result.fun), marginals, free


def penalty_with_duals(config, substations, medium_poles, **kwargs):
    """``(penalty, tile_duals)`` - the value AND where the pressure is.

    The dual on a tile's cover-exactly-once row prices how much the optimum
    would move if that tile were one unit easier to cover. High-dual tiles are
    the ones the packing is straining over, so a distributor moved to light them
    relieves the most pressure - which is what the original author's
    ``guidance_dual`` steers his destroy-and-repair with
    (`legacy/staged_core/network_highs.py`). Without it a repair is a blind
    redraw; with it the repair knows where to aim.

    Tiles occupied by the network have a right-hand side of zero and carry no
    useful price, so their duals are zeroed rather than left to the solver's
    arbitrary choice.
    """
    duals = kwargs.pop("_duals_out", None)
    value, marginals, free = _solve(config, substations, medium_poles, **kwargs)
    if marginals is None:
        return value, np.zeros(Torus(config.rows, config.cols,
                                     config.periodic).area)
    tile_duals = np.asarray(marginals[:len(free)], dtype=float)
    tile_duals[~free] = 0.0
    if duals is not None:
        duals.append(tile_duals)
    return value, tile_duals
