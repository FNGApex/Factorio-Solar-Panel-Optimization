"""CP-SAT backend.

Why CP-SAT rather than a MILP: every variable here is boolean, the core
constraint is an exact cover, and CP-SAT is the one open-source solver that is
genuinely multi-core (a portfolio of workers sharing learned clauses). The
objective is integral after one exact rescaling, so nothing is lost.

The Stage-B model takes the electric network as given and packs what is left.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np
from ortools.sat.python import cp_model

from ..geometry import Torus
from ..runlog import get as get_logger

LOG = get_logger("cpsat")


@dataclass
class Solution:
    status: str
    power_kw: Fraction
    panels: tuple[int, ...]
    accumulators: tuple[int, ...]
    substations: tuple[int, ...]
    medium_poles: tuple[int, ...]
    roboports: tuple[int, ...]
    wall_time_s: float
    proven_optimal: bool
    covered_tiles: int
    total_tiles: int

    @property
    def is_exact_cover(self) -> bool:
        return self.covered_tiles == self.total_tiles

    def describe(self, config) -> str:
        return (
            f"status           {self.status}"
            f"{' (proven optimal)' if self.proven_optimal else ''}\n"
            f"power            {float(self.power_kw):.4f} kW "
            f"({float(self.power_kw) / self.total_tiles:.4f} kW/tile)\n"
            f"solar panels     {len(self.panels)}\n"
            f"accumulators     {len(self.accumulators)}\n"
            f"substations      {len(self.substations)}\n"
            f"medium poles     {len(self.medium_poles)}\n"
            f"roboports        {len(self.roboports)}\n"
            f"tiles used       {self.covered_tiles}/{self.total_tiles}"
            f"{'  EXACT COVER' if self.is_exact_cover else ''}\n"
            f"solve time       {self.wall_time_s:.2f}s"
        )


def _placements(torus: Torus, size: int, blocked: np.ndarray,
                powered: np.ndarray) -> dict[int, np.ndarray]:
    """Roots whose footprint is free and touches powered ground.

    Filtering here rather than in the model is the single biggest win: the MILP
    formulation carried a column per root per type plus a full coverage block to
    express the same thing.
    """
    usable = {}
    for root in range(torus.area):
        tiles = torus.footprint(root, size)
        if blocked[tiles].any():
            continue
        if not powered[tiles].any():
            continue
        usable[root] = tiles
    return usable


def build_stage_b(
    config,
    *,
    substations=(),
    medium_poles=(),
    exact_cover: bool = False,
    fix_panels: int | None = None,
    fix_accumulators: int | None = None,
    require_power: bool = True,
    colour_cuts: bool = False,
):
    """Model the packing around a fixed electric network.

    ``require_power=False`` drops the rule that a building must touch powered
    ground. With no network passed it leaves the bare packing question - can
    these counts physically fit around the roboport? - which is a RELAXATION:
    infeasible here means infeasible for every network, so it can close a
    target outright, while a solution is only a witness that the area works.
    """
    torus = Torus(config.rows, config.cols, config.periodic)
    area = torus.area

    blocked = np.zeros(area, dtype=bool)
    powered = np.zeros(area, dtype=bool)

    for root in substations:
        blocked[torus.footprint(root, config.substation.size)] = True
        powered[torus.window(root, *config.substation.supply_window)] = True
    for root in medium_poles:
        blocked[torus.footprint(root, config.medium_pole.size)] = True
        powered[torus.window(root, *config.medium_pole.supply_window)] = True

    roboports = tuple(config.index(r, c) for r, c in config.roboport_positions)
    for root in roboports:
        blocked[torus.footprint(root, config.roboport.size)] = True

    if not require_power:
        powered[:] = True

    model = cp_model.CpModel()
    covers: list[list] = [[] for _ in range(area)]
    panel_vars, accumulator_vars = {}, {}

    LOG.info("grid %dx%d = %d tiles, %d blocked by network, %d powered%s",
             config.rows, config.cols, area, int(blocked.sum()),
             int(powered.sum()),
             "  [power rule relaxed]" if not require_power else "")

    for bag, size, prefix, label in (
        (panel_vars, config.solar.size, "s", "solar"),
        (accumulator_vars, config.accumulator.size, "a", "accumulator"),
    ):
        usable = _placements(torus, size, blocked, powered)
        for root, tiles in usable.items():
            var = model.new_bool_var(f"{prefix}{root}")
            bag[root] = var
            for tile in tiles:
                covers[int(tile)].append(var)
        LOG.debug("%s placements: %d of %d roots survive the free+powered filter",
                  label, len(usable), area)

    for tile in range(area):
        if blocked[tile]:
            continue
        if not covers[tile]:
            if exact_cover:
                raise ValueError(
                    f"tile {torus.coordinate(tile)} cannot be covered by any "
                    f"building, so an exact cover is impossible"
                )
            continue
        if exact_cover:
            model.add_exactly_one(covers[tile])
        else:
            model.add_at_most_one(covers[tile])

    if colour_cuts:
        _add_colour_cuts(model, config, torus, panel_vars, covers, blocked,
                         medium_poles)

    panels = sum(panel_vars.values())
    accumulators = sum(accumulator_vars.values())
    if fix_panels is not None:
        model.add(panels == fix_panels)
    if fix_accumulators is not None:
        model.add(accumulators == fix_accumulators)

    panel_coeff, accumulator_coeff, scale = config.power.integer_objective
    substitution = config.power.roboport_substitution
    if substitution.denominator != 1:
        raise ValueError("roboport substitution must be an integer for CP-SAT")
    credited = accumulators + int(substitution) * len(roboports)

    LOG.info("model: %d booleans, %s tile constraints, objective %d*z = "
             "min(%d*Np, %d*Na)",
             len(panel_vars) + len(accumulator_vars),
             "exactly-one" if exact_cover else "at-most-one",
             scale, panel_coeff, accumulator_coeff)

    ceiling = panel_coeff * (area // config.solar.size**2 + 1)
    scaled_power = model.new_int_var(0, ceiling, "scaled_power")
    model.add(scaled_power <= panel_coeff * panels)
    model.add(scaled_power <= accumulator_coeff * credited)
    model.maximize(scaled_power)

    return model, {
        "torus": torus,
        "panels": panel_vars,
        "accumulators": accumulator_vars,
        "substations": tuple(substations),
        "medium_poles": tuple(medium_poles),
        "roboports": roboports,
        "scaled_power": scaled_power,
        "scale": scale,
        "blocked": blocked,
    }


def _add_colour_cuts(model, config, torus, panel_vars, covers, blocked,
                     medium_poles=()):
    """Redundant colour-balance equations, valid on an even grid.

    Colour each tile ``c(i,j) = 2*(i%2) + (j%2)``. A 2x2 accumulator or
    substation covers one tile of each colour, a 4x4 roboport four of each -
    both neutral. A 3x3 panel anchored at colour k covers ``(4, 2, 2, 1)``,
    the 4 on its own colour and the 1 on the colour with both parities
    flipped. Every remaining 1x1 tile - pole or bare ground - carries its own
    colour. Differencing the four balances leaves

        3*(a - d) + m0 - m3 = 0
        3*(b - c) + m1 - m2 = 0

    with ``a..d`` the panels by anchor colour and ``m`` the leftover tiles by
    colour. Both are implied by the tile constraints, but CP-SAT reasons
    poorly about mod-3 structure, so stating them prunes anchor parities that
    the leftover budget cannot pay for.

    Only valid while both sides are even: a wrapping 3x3 keeps its parities
    on an even grid, which a mod-3 argument would not survive.
    """
    if config.rows % 2 or config.cols % 2:
        LOG.debug("colour cuts skipped: %dx%d is not even",
                  config.rows, config.cols)
        return

    def colour(index):
        row, column = torus.coordinate(index)
        return 2 * (row % 2) + (column % 2)

    anchors = [[] for _ in range(4)]
    for root, var in panel_vars.items():
        anchors[colour(root)].append(var)

    # A leftover tile is one no building covers. Bare ground and a pole tile
    # are the same thing to the colouring - a 1x1 of its own colour - so a
    # fixed pole enters the balance as a constant. Omitting them was a real
    # bug: it made the proven-optimal 18x18 report INFEASIBLE.
    #
    # The 2x2 substation and 4x4 roboport need no term at all: each covers its
    # colours evenly, so they cancel when the balances are differenced.
    leftover = [[] for _ in range(4)]
    fixed = [0, 0, 0, 0]
    for root in medium_poles:
        for tile in torus.footprint(int(root), config.medium_pole.size):
            fixed[colour(int(tile))] += 1
    for tile in range(torus.area):
        if blocked[tile] or not covers[tile]:
            continue
        empty = model.new_bool_var(f"e{tile}")
        model.add(sum(covers[tile]) + empty == 1)
        leftover[colour(tile)].append(empty)

    if not any(leftover) and not any(fixed):
        return
    a, b, c, d = (sum(group) for group in anchors)
    m0, m1, m2, m3 = (sum(group) + fixed[k]
                      for k, group in enumerate(leftover))
    model.add(3 * (a - d) + m0 - m3 == 0)
    model.add(3 * (b - c) + m1 - m2 == 0)
    LOG.info("colour cuts: 2 balance equations over %d leftover indicators",
             sum(len(g) for g in leftover))


class _Progress(cp_model.CpSolverSolutionCallback):
    """One log line per improving incumbent - the useful middle ground between
    silence and the solver's full search log."""

    def __init__(self, scaled_power, scale, total_tiles, min_interval=1.0):
        super().__init__()
        self._scaled_power = scaled_power
        self._scale = scale
        self._total_tiles = total_tiles
        self._min_interval = min_interval
        self._last_logged = -1e9
        self.count = 0

    def on_solution_callback(self):
        self.count += 1
        power = self.value(self._scaled_power) / self._scale
        message = ("  incumbent %-3d %10.2f kW  (%.4f kW/tile)  "
                   "bound %.2f kW  %6.1fs")
        arguments = (self.count, power, power / self._total_tiles,
                     self.best_objective_bound / self._scale, self.wall_time)
        # Every incumbent reaches the log file; the console gets a rate-limited
        # view so a fast solve does not scroll past.
        LOG.debug(message, *arguments)
        if self.wall_time - self._last_logged >= self._min_interval:
            self._last_logged = self.wall_time
            LOG.info(message, *arguments)

    def log_final(self):
        """Make sure the last incumbent is visible even if it was throttled."""
        if self.count and self._last_logged < self.wall_time:
            LOG.info("  incumbent %-3d %10.2f kW  (%.4f kW/tile)  final  %6.1fs",
                     self.count, self.value(self._scaled_power) / self._scale,
                     self.value(self._scaled_power) / self._scale / self._total_tiles,
                     self.wall_time)


def solve(config, model, handles, *, workers=None, seconds=None, log=None,
          hint=None) -> Solution:
    settings = config.solver
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = int(
        workers if workers is not None else settings.get("workers", 8)
    )
    limit = seconds if seconds is not None else settings.get("time_limit_s", 0.0)
    if limit:
        solver.parameters.max_time_in_seconds = float(limit)
    solver.parameters.log_search_progress = bool(
        log if log is not None else settings.get("log", False)
    )
    if hint:
        for root, var in handles["panels"].items():
            model.add_hint(var, int(root in hint.get("panels", ())))
        for root, var in handles["accumulators"].items():
            model.add_hint(var, int(root in hint.get("accumulators", ())))

    LOG.info("solving with %d workers%s", solver.parameters.num_workers,
             f", limit {limit:g}s" if limit else ", no time limit")
    progress = _Progress(handles["scaled_power"], handles["scale"],
                         handles["torus"].area)
    status = solver.solve(model, progress)
    progress.log_final()
    LOG.info("search finished in %.2fs after %d incumbent(s)",
             solver.wall_time, progress.count)
    names = {
        cp_model.OPTIMAL: "OPTIMAL",
        cp_model.FEASIBLE: "FEASIBLE",
        cp_model.INFEASIBLE: "INFEASIBLE",
        cp_model.MODEL_INVALID: "MODEL_INVALID",
        cp_model.UNKNOWN: "UNKNOWN",
    }
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return Solution(
            status=names.get(status, str(status)),
            power_kw=Fraction(0), panels=(), accumulators=(),
            substations=handles["substations"],
            medium_poles=handles["medium_poles"],
            roboports=handles["roboports"],
            wall_time_s=solver.wall_time, proven_optimal=False,
            covered_tiles=0, total_tiles=handles["torus"].area,
        )

    chosen = lambda bag: tuple(
        sorted(root for root, var in bag.items() if solver.value(var))
    )
    panels = chosen(handles["panels"])
    accumulators = chosen(handles["accumulators"])
    # In a joint solve the network is part of the solution, not part of the
    # input, so read it back out of the model like any other placement.
    substation_roots = (chosen(handles["substation_vars"])
                        if handles.get("joint") else handles["substations"])
    pole_roots = (chosen(handles["pole_vars"])
                  if handles.get("joint") else handles["medium_poles"])
    used = (
        len(panels) * config.solar.size**2
        + len(accumulators) * config.accumulator.size**2
        + len(substation_roots) * config.substation.size**2
        + len(pole_roots) * config.medium_pole.size**2
        + len(handles["roboports"]) * config.roboport.size**2
    )
    return Solution(
        status=names.get(status, str(status)),
        power_kw=Fraction(solver.value(handles["scaled_power"]), handles["scale"]),
        panels=panels,
        accumulators=accumulators,
        substations=substation_roots,
        medium_poles=pole_roots,
        roboports=handles["roboports"],
        wall_time_s=solver.wall_time,
        proven_optimal=status == cp_model.OPTIMAL,
        covered_tiles=used,
        total_tiles=handles["torus"].area,
    )


# ---------------------------------------------------------------------------
# joint model: the network is searched, not given
# ---------------------------------------------------------------------------


def build_joint(
    config,
    *,
    substations: int = 0,
    medium_poles: int = 0,
    exact_cover: bool = False,
    fix_panels: int | None = None,
    fix_accumulators: int | None = None,
    self_contained: bool = True,
):
    """Place the network and pack the tile in one model.

    ``build_stage_b`` takes the electric network as given, which makes the
    result conditional on whichever network Stage A happened to pick. A
    minimum cover is not unique: the packing may exist under a cover the
    lexicographic tie-break never returns. Here the distributor positions are
    variables like any other placement, so the solver is free to move a pole
    two tiles sideways if that is what lets the last panel fit.

    Counts are fixed rather than minimised, because network tiles are only
    worth spending when they buy a building elsewhere: the question is always
    "does THIS budget pack?", not "what is the cheapest network".
    """
    torus = Torus(config.rows, config.cols, config.periodic)
    # Supply windows wrap only when the tile is allowed to lean on its own
    # copies. ``self_contained`` is the standalone rule the roboport runs use:
    # every tile powered without a neighbour present.
    supply = Torus(config.rows, config.cols,
                   periodic=config.periodic and not self_contained)
    area = torus.area

    reserved = np.zeros(area, dtype=bool)
    roboports = tuple(config.index(r, c) for r, c in config.roboport_positions)
    for root in roboports:
        reserved[torus.footprint(root, config.roboport.size)] = True

    model = cp_model.CpModel()
    covers: list[list] = [[] for _ in range(area)]
    powers: list[list] = [[] for _ in range(area)]

    # -- the network, as variables -----------------------------------------
    network_vars: dict[str, dict[int, object]] = {}
    for name, count, spec, prefix in (
        ("substations", substations, config.substation, "S"),
        ("medium_poles", medium_poles, config.medium_pole, "P"),
    ):
        bag: dict[int, object] = {}
        if count:
            lo, hi = spec.supply_window
            for root in range(area):
                tiles = torus.footprint(root, spec.size)
                if reserved[tiles].any():
                    continue
                var = model.new_bool_var(f"{prefix}{root}")
                bag[root] = var
                for tile in tiles:
                    covers[int(tile)].append(var)
                for tile in supply.window(root, lo, hi):
                    powers[int(tile)].append(var)
            if not bag:
                raise ValueError(
                    f"no {spec.name} position avoids the fixed buildings"
                )
            model.add(sum(bag.values()) == count)
        network_vars[name] = bag

    if not any(network_vars.values()):
        raise ValueError("a joint solve needs at least one distributor to place")

    # -- the buildings ------------------------------------------------------
    #
    # A building is legal when at least ONE of its tiles is powered - the same
    # rule ``_placements`` applies with a fixed network, except that here the
    # distributors are variables, so it becomes an implication rather than a
    # filter: choosing this placement forces some distributor that reaches it.
    panel_vars, accumulator_vars = {}, {}
    for bag, size, prefix in (
        (panel_vars, config.solar.size, "s"),
        (accumulator_vars, config.accumulator.size, "a"),
    ):
        for root in range(area):
            tiles = torus.footprint(root, size)
            if reserved[tiles].any():
                continue
            reachable = {}
            for tile in tiles:
                for var in powers[int(tile)]:
                    reachable[var.index] = var
            if not reachable:
                continue
            var = model.new_bool_var(f"{prefix}{root}")
            bag[root] = var
            for tile in tiles:
                covers[int(tile)].append(var)
            model.add_bool_or([var.negated(), *reachable.values()])

    # -- one occupant per tile ---------------------------------------------
    for tile in range(area):
        if reserved[tile]:
            continue
        if not covers[tile]:
            if exact_cover:
                raise ValueError(
                    f"tile {torus.coordinate(tile)} cannot be covered by any "
                    f"building, so an exact cover is impossible"
                )
            continue
        if exact_cover:
            model.add_exactly_one(covers[tile])
        else:
            model.add_at_most_one(covers[tile])

    panels = sum(panel_vars.values())
    accumulators = sum(accumulator_vars.values())
    if fix_panels is not None:
        model.add(panels == fix_panels)
    if fix_accumulators is not None:
        model.add(accumulators == fix_accumulators)

    panel_coeff, accumulator_coeff, scale = config.power.integer_objective
    substitution = config.power.roboport_substitution
    if substitution.denominator != 1:
        raise ValueError("roboport substitution must be an integer for CP-SAT")
    credited = accumulators + int(substitution) * len(roboports)

    LOG.info("joint model: %d substations + %d medium poles searched, "
             "%d booleans, %s tile constraints, power %s",
             substations, medium_poles,
             len(panel_vars) + len(accumulator_vars)
             + sum(len(b) for b in network_vars.values()),
             "exactly-one" if exact_cover else "at-most-one",
             "standalone" if self_contained else "wrapping")

    ceiling = panel_coeff * (area // config.solar.size**2 + 1)
    scaled_power = model.new_int_var(0, ceiling, "scaled_power")
    model.add(scaled_power <= panel_coeff * panels)
    model.add(scaled_power <= accumulator_coeff * credited)
    model.maximize(scaled_power)

    return model, {
        "torus": torus,
        "panels": panel_vars,
        "accumulators": accumulator_vars,
        "substation_vars": network_vars["substations"],
        "pole_vars": network_vars["medium_poles"],
        "substations": (),
        "medium_poles": (),
        "roboports": roboports,
        "scaled_power": scaled_power,
        "scale": scale,
        "blocked": reserved,
        "joint": True,
    }
