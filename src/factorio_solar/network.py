"""Build the electric network described by a run configuration.

Three modes, all declared in TOML rather than in code:

    [network]
    mode = "lattice"      # poles on a regular lattice, pitch from the config
    pitch = 18
    entity = "medium_pole"

    [network]
    mode = "explicit"     # exact coordinates
    medium_poles = [[0, 0]]
    substations  = []
"""

from __future__ import annotations

from .geometry import Torus
from .runlog import get as get_logger

LOG = get_logger("network")


class NetworkError(ValueError):
    pass


def max_pitch(spec, config) -> int:
    """Largest spacing that still powers every placement and stays wired.

    A building needs only one powered tile, so the unpowered gap between supply
    squares may be up to one tile narrower than the smallest building. The
    spacing must also stay inside the distributor's wire reach.
    """
    smallest = min(config.solar.size, config.accumulator.size)
    return int(min(spec.supply_area + smallest - 1, spec.wire_reach))


def even_positions(length: int, pitch: int) -> list[int]:
    """Spread the fewest possible points over ``length`` with gaps <= ``pitch``.

    Used when the tile side is not a multiple of the pitch: 50 with pitch 18
    gives three rows at 0, 17, 33 (gaps 17, 16, 17), all within pitch.
    """
    if pitch <= 0:
        raise NetworkError("pitch must be positive")
    count = -(-length // pitch)          # ceil
    return [(index * length) // count for index in range(count)]


def contained_positions(length: int, lo: int, hi: int) -> list[int]:
    """Positions whose UNWRAPPED supply windows cover ``[0, length)``.

    ``even_positions`` spaces poles for a torus, which lets a pole near one edge
    power tiles at the opposite edge by wrapping. That is true of the infinite
    tiling but NOT of a single placed tile, whose far edge then has no power
    until a neighbour is built. Anchoring the first window flush with tile 0 and
    the last flush with tile ``length-1`` makes each tile self-sufficient at no
    extra cost - the same number of poles, merely shifted inward.
    """
    width = hi - lo + 1
    if width <= 0:
        raise NetworkError("supply window must be positive")
    count = -(-length // width)
    first, last = -lo, length - 1 - hi
    if count == 1:
        return [first]
    if last < first:
        raise NetworkError(
            f"a supply window of {width} cannot be centred inside a "
            f"{length}-tile axis"
        )
    span = last - first
    return [first + (index * span + (count - 1) // 2) // (count - 1)
            for index in range(count)]


def unpowered_tiles(config, substations, medium_poles, *, wrap: bool) -> list[int]:
    """Tiles no distributor reaches. ``wrap=False`` is the standalone check."""
    flat = Torus(config.rows, config.cols, periodic=wrap)
    covered = set()
    for roots, spec in ((substations, config.substation),
                        (medium_poles, config.medium_pole)):
        for root in roots:
            covered.update(int(t) for t in flat.window(int(root), *spec.supply_window))
    return sorted(set(range(config.rows * config.cols)) - covered)


def _lattice(torus: Torus, pitch: int) -> list[tuple[int, int]]:
    if pitch <= 0:
        raise NetworkError("network.pitch must be positive")
    if torus.rows % pitch or torus.cols % pitch:
        raise NetworkError(
            f"network.pitch = {pitch} does not divide the "
            f"{torus.rows}x{torus.cols} tile, so the lattice would not be periodic"
        )
    return [(r, c) for r in range(0, torus.rows, pitch)
            for c in range(0, torus.cols, pitch)]


def reserved_tiles(config) -> set[int]:
    """Tiles that fixed buildings occupy, which the network must not use."""
    torus = Torus(config.rows, config.cols, config.periodic)
    reserved = set()
    for row, column in config.roboport_positions:
        reserved.update(
            int(tile) for tile in
            torus.footprint(torus.index(row, column), config.roboport.size)
        )
    return reserved


def _reject_overlaps(config, substations, medium_poles) -> None:
    """A distributor may never be placed on top of a fixed building.

    Regression guard: a 3x3 product grid of poles on a 50-tile axis pins its
    middle pole to row/column 24 or 25, which lands inside a roboport spanning
    23..26. The blueprint then contains a pole inside the roboport.
    """
    reserved = reserved_tiles(config)
    torus = Torus(config.rows, config.cols, config.periodic)
    clashes = []
    for roots, spec in ((substations, config.substation),
                        (medium_poles, config.medium_pole)):
        for root in roots:
            footprint = {int(t) for t in torus.footprint(int(root), spec.size)}
            if footprint & reserved:
                clashes.append((spec.name, torus.coordinate(int(root))))
    if clashes:
        raise NetworkError(
            "network overlaps a fixed building: "
            + ", ".join(f"{name} at {coord}" for name, coord in clashes)
            + ". A distributor cannot share tiles with a roboport."
        )


def minimum_cover(config, spec, *, seconds: float = 120.0):
    """Fewest distributors that power every tile without wrapping or clashing.

    Solved as a set cover rather than assumed, because a regular lattice cannot
    always avoid the fixed buildings: on a 50-tile axis a 3-pole grid is forced
    onto row 24 or 25, which is inside a centred roboport.
    """
    from ortools.sat.python import cp_model

    torus = Torus(config.rows, config.cols, config.periodic)
    lo, hi = spec.supply_window
    reserved = reserved_tiles(config)
    flat = Torus(config.rows, config.cols, periodic=False)

    candidates = [
        root for root in range(torus.area)
        if not ({int(t) for t in torus.footprint(root, spec.size)} & reserved)
    ]
    model = cp_model.CpModel()
    chosen = {root: model.new_bool_var(f"d{root}") for root in candidates}
    covers = {tile: [] for tile in range(torus.area)}
    for root in candidates:
        for tile in flat.window(root, lo, hi):
            covers[int(tile)].append(chosen[root])
    for tile, options in covers.items():
        if not options:
            raise NetworkError(
                f"tile {torus.coordinate(tile)} cannot be powered by any "
                f"{spec.name} that avoids the fixed buildings"
            )
        model.add_bool_or(options)
    # Lexicographic: fewest units first, then the lowest indices, so the result
    # is reproducible rather than whichever optimum the solver reaches first.
    weight = torus.area * len(candidates) + 1
    model.minimize(
        weight * sum(chosen.values())
        + sum(root * variable for root, variable in chosen.items())
    )
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 8
    solver.parameters.max_time_in_seconds = float(seconds)
    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise NetworkError(
            f"no {spec.name} placement covers the tile while avoiding the "
            f"fixed buildings"
        )
    return tuple(sorted(root for root in candidates if solver.value(chosen[root])))


def build(config) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Return ``(substation_indices, medium_pole_indices)``."""
    settings = config.network
    mode = settings.get("mode", "explicit")
    torus = Torus(config.rows, config.cols, config.periodic)

    if mode == "lattice":
        entity = settings.get("entity", "medium_pole")
        pitch = int(settings.get("pitch", 0))
        spec = {"medium_pole": config.medium_pole,
                "substation": config.substation}.get(entity)
        if spec is None:
            raise NetworkError(f"network.entity = {entity!r} is not a distributor")

        # A lattice powers everything it needs to when the unpowered gap between
        # supply squares is too narrow for the SMALLEST building to hide in --
        # a building only needs one of its tiles powered, so it is the smallest
        # footprint that sets the limit, not the largest.
        smallest = min(config.solar.size, config.accumulator.size)
        gap = pitch - spec.supply_area
        if gap >= smallest:
            raise NetworkError(
                f"pitch {pitch} leaves a {gap}-tile unpowered gap between "
                f"{entity} supply areas, and a {smallest}x{smallest} building "
                f"fits entirely inside it (supply area {spec.supply_area}); "
                f"use pitch <= {spec.supply_area + smallest - 1}"
            )
        if pitch > spec.wire_reach:
            raise NetworkError(
                f"pitch {pitch} exceeds the {entity} wire reach "
                f"{spec.wire_reach}, so the tile would not connect to its images"
            )
        coordinates = _lattice(torus, pitch)
        LOG.info("network: %d %s on a pitch-%d lattice "
                 "(supply %d, gap %d, wire reach %g)",
                 len(coordinates), entity, pitch, spec.supply_area, gap,
                 spec.wire_reach)
        indices = tuple(torus.index(r, c) for r, c in coordinates)
        result = (indices, ()) if entity == "substation" else ((), indices)
        _reject_overlaps(config, *result)
        return result

    if mode == "auto":
        # Pick whichever distributor covers the tile with fewer tiles spent.
        wanted = settings.get("entity", "best")
        options = {"medium_pole": config.medium_pole,
                   "substation": config.substation}
        if wanted != "best":
            if wanted not in options:
                raise NetworkError(f"network.entity = {wanted!r} is not a distributor")
            options = {wanted: options[wanted]}

        self_contained = bool(settings.get("self_contained", True))
        best = None
        for name, spec in options.items():
            pitch = max_pitch(spec, config)
            if self_contained:
                lo, hi = spec.supply_window
                rows = contained_positions(torus.rows, lo, hi)
                cols = contained_positions(torus.cols, lo, hi)
            else:
                rows = even_positions(torus.rows, pitch)
                cols = even_positions(torus.cols, pitch)
            cost = len(rows) * len(cols) * spec.size ** 2
            LOG.debug("auto network: %s pitch %d -> %dx%d = %d units, %d tiles",
                      name, pitch, len(rows), len(cols),
                      len(rows) * len(cols), cost)
            if best is None or cost < best[0]:
                best = (cost, name, spec, rows, cols, pitch)

        cost, name, spec, rows, cols, pitch = best
        coordinates = [(r, c) for r in rows for c in cols]
        if self_contained:
            # Every gap, including the one across the seam, must stay inside
            # wire reach or the tile will not connect to its own copies.
            for axis, positions, length in (("row", rows, torus.rows),
                                            ("column", cols, torus.cols)):
                gaps = [positions[i + 1] - positions[i]
                        for i in range(len(positions) - 1)]
                gaps.append(positions[0] + length - positions[-1])
                if max(gaps) > spec.wire_reach:
                    raise NetworkError(
                        f"self-contained {name} lattice needs a {max(gaps)}-tile "
                        f"{axis} gap, beyond the {spec.wire_reach} wire reach"
                    )
        LOG.info("network: %d %s at pitch <=%d (supply %d, wire reach %g), "
                 "%d tiles of %d",
                 len(coordinates), name, pitch, spec.supply_area,
                 spec.wire_reach, cost, torus.area)
        indices = tuple(torus.index(r, c) for r, c in coordinates)
        result = (indices, ()) if name == "substation" else ((), indices)
        _reject_overlaps(config, *result)
        return result

    if mode == "cover":
        wanted = settings.get("entity", "best")
        options = {"medium_pole": config.medium_pole,
                   "substation": config.substation}
        if wanted != "best":
            options = {wanted: options[wanted]}
        best = None
        for name, spec in options.items():
            roots = minimum_cover(config, spec,
                                  seconds=float(settings.get("seconds", 120.0)))
            cost = len(roots) * spec.size ** 2
            LOG.debug("cover: %d %s = %d tiles", len(roots), name, cost)
            if best is None or cost < best[0]:
                best = (cost, name, spec, roots)
        cost, name, spec, roots = best
        LOG.info("network: %d %s from a minimum cover, %d tiles of %d",
                 len(roots), name, cost, torus.area)
        result = (roots, ()) if name == "substation" else ((), roots)
        _reject_overlaps(config, *result)
        return result

    if mode == "explicit":
        substations = tuple(
            torus.index(r, c) for r, c in settings.get("substations", [])
        )
        poles = tuple(
            torus.index(r, c) for r, c in settings.get("medium_poles", [])
        )
        LOG.info("network: %d substations, %d medium poles (explicit)",
                 len(substations), len(poles))
        if not substations and not poles:
            raise NetworkError(
                "network.mode = 'explicit' needs substations or medium_poles"
            )
        _reject_overlaps(config, substations, poles)
        return substations, poles

    raise NetworkError(f"unknown network.mode {mode!r}")
