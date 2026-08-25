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

import numpy as np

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


def corner_positions(config):
    """The three corner substations the author forces for tileability.

    ``legacy/coverage_objectives.py`` pins them at ``(8, 8)``,
    ``(8, grid-10)`` and ``(grid-10, 8)`` - on a 50-tile axis that is (8,8),
    (8,40) and (40,8). Substation wire reach is 18 and the gap between (8,8)
    and (8,40) is 50-32 = 18 across the seam, so the pair bridges the wrap
    exactly. The decoded 8358 tile carries substations at all three.
    """
    lo = 8
    hi_row, hi_col = config.rows - 10, config.cols - 10
    return [(lo, lo), (lo, hi_col), (hi_row, lo)]


def placement_window(config, spec) -> tuple[int, int]:
    """Offsets of the tiles a distributor can POWER A BUILDING ON.

    ``minimum_cover`` asks that every tile be powered. The packing never needs
    that: a building is legal when ONE of its tiles is powered, so what matters
    for tile ``t`` is whether SOME placement covering ``t`` touches the supply.

    For a building of side ``s`` the anchors covering ``t`` run over
    ``[t-s+1, t]``, and their footprints span ``[t-s+1, t+s-1]``. A powered tile
    ``p`` shares a placement with ``t`` exactly when ``|t-p| <= s-1`` on both
    axes, so the reachable set is the supply window grown by ``s-1``.

    With the largest building 3x3 this grows an 18x18 substation area to 22x22
    and a 7x7 pole area to 11x11 - and for a bare tile it is the 5x5 box the
    legacy Stage A tested, which is where that 5x5 comes from.

    This is a NECESSARY condition for an exact cover, not a sufficient one.
    """
    lo, hi = spec.supply_window
    reach = max(config.solar.size, config.accumulator.size) - 1
    return lo - reach, hi + reach


def _wire_graph(config, chosen):
    """Adjacency over chosen distributors, linked when both wire reaches span.

    ``chosen`` is ``[(root, spec), ...]``. Distance is measured centre to
    centre, which is why each distributor carries a ``wire_offset``; a link
    needs the gap to sit inside BOTH endpoints' reach, so the binding figure is
    the smaller of the two.
    """
    torus = Torus(config.rows, config.cols, config.periodic)
    centres = []
    for root, spec in chosen:
        row, col = torus.coordinate(int(root))
        centres.append((row + spec.wire_offset, col + spec.wire_offset,
                        float(spec.wire_reach)))
    adjacency = {index: set() for index in range(len(centres))}
    for i, (ri, ci, reach_i) in enumerate(centres):
        for j in range(i + 1, len(centres)):
            rj, cj, reach_j = centres[j]
            dr, dc = abs(ri - rj), abs(ci - cj)
            if config.periodic:
                dr, dc = min(dr, config.rows - dr), min(dc, config.cols - dc)
            if (dr * dr + dc * dc) ** 0.5 <= min(reach_i, reach_j):
                adjacency[i].add(j)
                adjacency[j].add(i)
    return adjacency


def _link_map(config, chosen):
    """``(name, root) -> [(name, root), ...]`` pairs that can share a wire.

    A wire needs the centre-to-centre gap to sit inside BOTH endpoints'
    reach, so a substation-to-pole link is bounded by the pole's shorter one.
    Built with numpy because the naive double loop over ~5000 candidates of
    each type is the slowest thing in Stage A by a wide margin.
    """
    import numpy as np

    torus = Torus(config.rows, config.cols, config.periodic)
    specs = {"substation": config.substation, "medium_pole": config.medium_pole}
    roots = {name: np.fromiter(bag, dtype=int, count=len(bag))
             for name, bag in chosen.items()}
    centre = {}
    for name, spec in specs.items():
        rows, cols = np.divmod(roots[name], config.cols)
        centre[name] = (rows + spec.wire_offset, cols + spec.wire_offset)

    links: dict[tuple[str, int], list[tuple[str, int]]] = {
        (name, int(root)) for name in chosen for root in roots[name]
    }
    links = {key: [] for key in links}

    for a in specs:
        for b in specs:
            reach = min(float(specs[a].wire_reach), float(specs[b].wire_reach))
            ra, ca = centre[a]
            rb, cb = centre[b]
            dr = np.abs(ra[:, None] - rb[None, :])
            dc = np.abs(ca[:, None] - cb[None, :])
            if config.periodic:
                dr = np.minimum(dr, config.rows - dr)
                dc = np.minimum(dc, config.cols - dc)
            near = (dr * dr + dc * dc) <= reach * reach
            if a == b:
                np.fill_diagonal(near, False)
            for i, root_a in enumerate(roots[a]):
                hits = roots[b][np.flatnonzero(near[i])]
                links[(a, int(root_a))].extend((b, int(r)) for r in hits)
    return links


def _wrapped_links(config, picked):
    """``(i, j, (wr, wc))`` for every pair that can wire through some image.

    ``_wire_graph`` folds the wrap away by taking the shortest distance on each
    axis, which is all connectivity needs. The periodic certificate needs the
    opposite: WHICH image a link reaches, because that is what a cycle winds
    around.
    """
    import math

    torus = Torus(config.rows, config.cols, config.periodic)
    centres = []
    for root, spec in picked:
        row, column = torus.coordinate(int(root))
        centres.append((row + spec.wire_offset, column + spec.wire_offset,
                        float(spec.wire_reach)))
    images = (0,) if not config.periodic else (-1, 0, 1)
    out = []
    for i, (ri, ci, reach_i) in enumerate(centres):
        for j in range(i, len(centres)):
            rj, cj, reach_j = centres[j]
            reach = min(reach_i, reach_j)
            for wr in images:
                for wc in images:
                    if i == j and (wr, wc) == (0, 0):
                        continue
                    if math.hypot(ri - (rj + wr * config.rows),
                                  ci - (cj + wc * config.cols)) <= reach:
                        out.append((i, j, (wr, wc)))
    return out


def winding_lattice(windings) -> tuple[int, int | None]:
    """Rank of the winding lattice in Z^2, and its index when the rank is 2.

    The index of a rank-2 sublattice of Z^2 is the gcd of the determinants of
    every pair of generators, which is why no basis reduction is needed here.
    An index of 1 means the lattice IS Z^2.
    """
    from math import gcd

    vectors = [v for v in windings if v != (0, 0)]
    if not vectors:
        return 0, None
    determinant = 0
    for index, (ar, ac) in enumerate(vectors):
        for br, bc in vectors[index + 1:]:
            determinant = gcd(determinant, abs(ar * bc - ac * br))
    if determinant == 0:
        return 1, None
    return 2, determinant


def periodic_certificate(config, picked) -> dict:
    """Is this network still ONE network once the tile is repeated?

    Torus connectivity is NOT enough, and the difference is not academic. The
    quotient graph can be connected while every cycle in it stays inside the
    tile: the wires then never cross a seam, and a field of these tiles is a
    field of separate networks, each powered on its own.

    The certificate is the pair (rank, index) of the lattice generated by the
    cycles' winding vectors, following
    ``legacy/staged_core/network_highs.py``'s ``PeriodicCertificate``:

    * rank 0 - no cycle leaves the tile. Every copy is its own network.
    * rank 1 - the copies join in a single direction, into infinite stripes.
    * rank 2, index k - the copies join in both directions but only every kth
      one, so the field splits into k interleaved networks.
    * rank 2, index 1 - one network across the whole field. The only good case.

    Measured on the networks we hold proofs for: both decoded legacy tiles
    return rank 2, index 1. The network Stage A produced for the (198p, 5s)
    cell returns rank 0 - it is torus-connected and would still have paved a
    field of isolated tiles. The original author's three forced corner
    substations are a crude sufficient proxy for this test: substations at
    (8,8), (8,40) and (40,8) with wire reach 18 bridge both seams by
    construction. This is the necessary condition they were standing in for.
    """
    links = _wrapped_links(config, picked)
    count = len(picked)
    adjacency: dict[int, list[tuple[int, tuple[int, int]]]] = {}
    for i, j, winding in links:
        adjacency.setdefault(i, []).append((j, (-winding[0], -winding[1])))
        adjacency.setdefault(j, []).append((i, winding))

    potential = {0: (0, 0)} if count else {}
    seen = set(potential)
    stack = list(seen)
    tree = set()
    while stack:
        node = stack.pop()
        for neighbour, winding in adjacency.get(node, ()):
            if neighbour in seen:
                continue
            seen.add(neighbour)
            base = potential[node]
            potential[neighbour] = (base[0] + winding[0], base[1] + winding[1])
            edge = ((node, neighbour, winding) if node < neighbour
                    else (neighbour, node, (-winding[0], -winding[1])))
            tree.add(edge)
            stack.append(neighbour)

    windings = []
    for i, j, winding in links:
        if (i, j, winding) in tree or i not in potential or j not in potential:
            continue
        cycle = (potential[i][0] - potential[j][0] - winding[0],
                 potential[i][1] - potential[j][1] - winding[1])
        if cycle != (0, 0):
            windings.append(cycle)

    rank, index = winding_lattice(windings)
    return {
        "components": len(_components(_wire_graph(config, picked))),
        "winding_rank": rank,
        "lattice_index": index,
        "one_network": (len(seen) == count and rank == 2 and index == 1),
    }


def _components(adjacency):
    seen, groups = set(), []
    for start in adjacency:
        if start in seen:
            continue
        group, stack = {start}, [start]
        seen.add(start)
        while stack:
            node = stack.pop()
            for neighbour in adjacency[node]:
                if neighbour not in seen:
                    seen.add(neighbour)
                    group.add(neighbour)
                    stack.append(neighbour)
        groups.append(group)
    return groups


def tile_colour(row: int, column: int) -> int:
    """The checkerboard class of a tile, `2*(row%2) + (column%2)`.

    Four classes of equal size on an even-sided torus. See
    docs/02-model.md 2.7 - this colouring is what makes the packing's parity
    structure visible.
    """
    return 2 * (row % 2) + (column % 2)


def colour_pattern(config, poles) -> tuple[int, int, int, int]:
    """How many medium poles sit on each colour, as `(m0, m1, m2, m3)`.

    Only 1x1 poles and 3x3 panels can shift the colour balance: a 2x2
    accumulator or substation covers one tile of each colour, and a 4x4
    roboport four of each, so every other building is neutral.
    """
    counts = [0, 0, 0, 0]
    for root in poles:
        row, column = config.coordinate(int(root))
        counts[tile_colour(row, column)] += 1
    return tuple(counts)


def admits_colour_completion(pattern) -> bool:
    """Can panels finish an exact cover over this pole colour pattern?

    With `a,b,c,d` panels per anchor colour and `X` the per-colour share left
    to panels and poles, an exact cover forces

        4a + 2b + 2c +  d + m0 = X
        2a + 4b +  c + 2d + m1 = X
        2a +  b + 4c + 2d + m2 = X
         a + 2b + 2c + 4d + m3 = X

    Subtracting the first row from the last gives 3(a-d) + m0 - m3 = 0, and
    the middle pair gives 3(b-c) + m1 - m2 = 0. Both differences are therefore
    multiples of 3, whatever the panel count - the derivation never mentions
    it.

    NECESSARY, NOT SUFFICIENT for packability: it constrains the colours only.
    A network can satisfy it and still admit no exact cover, which is what
    Stage B is for.
    """
    m0, m1, m2, m3 = pattern
    return (m0 - m3) % 3 == 0 and (m1 - m2) % 3 == 0


def compositions_for(config, budget: int):
    """``(substations, poles)`` splits that spend exactly ``budget`` tiles.

    Ordered most-poles-first. A medium pole is the cheap relay - 1 tile for 9
    tiles of wire reach - so pole-heavy networks are the connectable ones,
    which is the opposite of what minimising the piece count produces.
    """
    sub_area = config.substation.size ** 2
    pole_area = config.medium_pole.size ** 2
    out = []
    for subs in range(budget // sub_area + 1):
        remainder = budget - subs * sub_area
        if remainder % pole_area:
            continue
        out.append((subs, remainder // pole_area))
    return out


def sweep_placement_cover(config, *, budget: int, seconds: float = 240.0,
                          workers: int = 8, max_rounds: int = 150,
                          max_depth: int = 0):
    """Try every composition at ``budget`` tiles until one wires up.

    Composition is a search parameter here rather than something the model
    optimises - see the note in ``placement_cover``. Each split gets its own
    solve; the first that yields a single electric network wins.
    """
    attempts = compositions_for(config, budget)
    LOG.info("stage A sweep: %d composition(s) at %d tiles: %s",
             len(attempts), budget, attempts)
    failures = []
    for subs, poles in attempts:
        LOG.info("stage A: trying %d substations + %d medium poles", subs, poles)
        try:
            return placement_cover(
                config, budget=budget, seconds=seconds, workers=workers,
                max_rounds=max_rounds, composition=(subs, poles),
                max_depth=max_depth,
            )
        except NetworkError as error:
            LOG.info("stage A: %d+%d failed - %s", subs, poles, error)
            failures.append(f"{subs} substations + {poles} poles: {error}")
    raise NetworkError(
        f"no composition at {budget} tiles produced a connected network:\n  "
        + "\n  ".join(failures)
    )


def iter_placement_covers(config, *, budget: int | None = None,
                          seconds: float = 300.0, workers: int = 8,
                          max_rounds: int = 60,
                          composition: tuple[int, int] | None = None,
                          corners: bool = True, max_depth: int = 0,
                          colour_cuts: bool = False,
                          require_periodic: bool = True):
    """Stage A under the rule the packing actually needs.

    Returns ``(substation_roots, medium_pole_roots)``.

    Four requirements, all of them things the real legacy networks satisfy:

    * every tile reachable in the ``placement_window`` sense;
    * the fixed roboport itself powered - it is a building too, and unlike a
      panel it cannot be moved to meet the supply;
    * no two distributors sharing a tile, and none on the roboport;
    * the whole network wired into ONE electric network - and, with
      ``require_periodic``, one that stays a single network once the tile is
      repeated. See ``periodic_certificate``: torus connectivity alone permits
      a network whose wires never cross a seam, which paves a field of
      separate networks.

    Connectivity is enforced by lazy cuts rather than modelled up front: a flow
    formulation over ~5000 candidates is far larger than the handful of rounds
    this needs in practice. Each round adds a generalised subtour cut for a
    component that is cut off from the rest.

    ``budget`` fixes the tile spend instead of minimising it. That matters:
    the CHEAPEST network under this rule is far too sparse to pack, because the
    rule is necessary and not sufficient. Asking for a specific budget is what
    lets Stage A aim at a network Stage B can actually use.
    """
    from ortools.sat.python import cp_model

    torus = Torus(config.rows, config.cols, config.periodic)
    reserved = reserved_tiles(config)
    specs = {"substation": config.substation, "medium_pole": config.medium_pole}

    model = cp_model.CpModel()
    chosen: dict[str, dict[int, object]] = {}
    occupies: list[list] = [[] for _ in range(torus.area)]
    reaches: list[list] = [[] for _ in range(torus.area)]
    powers: list[list] = [[] for _ in range(torus.area)]

    for name, spec in specs.items():
        lo, hi = placement_window(config, spec)
        slo, shi = spec.supply_window
        bag: dict[int, object] = {}
        for root in range(torus.area):
            footprint = torus.footprint(root, spec.size)
            if {int(t) for t in footprint} & reserved:
                continue
            var = model.new_bool_var(f"{name[0].upper()}{root}")
            bag[root] = var
            for tile in footprint:
                occupies[int(tile)].append(var)
            for tile in torus.window(root, lo, hi):
                reaches[int(tile)].append(var)
            for tile in torus.window(root, slo, shi):
                powers[int(tile)].append(var)
        chosen[name] = bag

    # every tile must be coverable by some powered building
    for tile in range(torus.area):
        if not reaches[tile]:
            raise NetworkError(
                f"tile {torus.coordinate(tile)} is out of reach of every "
                f"distributor position that avoids the fixed buildings"
            )
        model.add_bool_or(reaches[tile])

    # the roboport is a building too, and it cannot move to meet the supply
    for row, column in config.roboport_positions:
        root = torus.index(row, column)
        options = {v.index: v for tile in torus.footprint(root, config.roboport.size)
                   for v in powers[int(tile)]}
        if not options:
            raise NetworkError(
                f"no distributor position can power the roboport at "
                f"{(row, column)}"
            )
        model.add_bool_or(list(options.values()))

    # distributors may not overlap each other
    for tile in range(torus.area):
        if len(occupies[tile]) > 1:
            model.add_at_most_one(occupies[tile])

    cost = sum(spec.size ** 2 * sum(chosen[name].values())
               for name, spec in specs.items())
    if budget is not None:
        model.add(cost == int(budget))
    elif composition is None:
        # Only minimise when nothing else pins the shape. With a chart cell the
        # tile spend is already decided by the cell, and minimising would just
        # drift off it.
        model.minimize(cost)

    # -- the colour cut: a NECESSARY condition the reach rule misses --------
    #
    # Colour every tile c(r,k) = 2*(r%2) + (k%2), four classes of 625 on a
    # 50x50 torus. An exact cover must consume each colour exactly 625 times.
    # Accumulators, substations (2x2) and the roboport (4x4) take one of each
    # colour per unit, so they are neutral; only the 1x1 poles and the 3x3
    # panels can shift the balance. With `a,b,c,d` panels per anchor colour and
    # `m0..m3` poles per colour (docs/02-model.md 2.7):
    #
    #     4a + 2b + 2c +  d + m0 = X        X = (9*N_solar + M) / 4
    #     2a + 4b +  c + 2d + m1 = X
    #     2a +  b + 4c + 2d + m2 = X
    #      a + 2b + 2c + 4d + m3 = X
    #
    # Subtracting the first and last rows gives 3(a-d) + m0 - m3 = 0, and the
    # middle pair gives 3(b-c) + m1 - m2 = 0. So
    #
    #     (m0 - m3) % 3 == 0   and   (m1 - m2) % 3 == 0
    #
    # is forced for ANY panel count - the derivation never touches N_solar.
    # It is a property of the POLE POSITIONS alone, which is what makes it
    # usable here: Stage A knows the poles and knows nothing about the panels.
    #
    # This is the first condition we have that separates the networks Stage B
    # accepted from the one it refuted. Measured on the three networks we have
    # proofs for:
    #
    #     legacy 8316 (proven optimal)   m = [4,1,4,1]   ADMITS
    #     legacy 8358 (proven optimal)   m = [0,4,1,0]   ADMITS
    #     stage A, capped at 8255.9 kW   m = [2,1,2,5]   REFUTED
    #
    # and it is selective: of the 286 ways to colour 10 poles, 30 survive
    # (10.5%). Enumerating the full system over those 286 patterns - solving
    # for (a,b,c,d) exactly and demanding nonnegative integers - accepts the
    # same 30, so the two modulo constraints lose nothing against the complete
    # test while costing two integer witnesses.
    #
    # NECESSARY, STILL NOT SUFFICIENT. A network can satisfy this and remain
    # unpackable; only Stage B decides. It is also only valid where the
    # packing must cover every tile, which is why it is off by default and
    # switched on for a chart cell, where the tile spend is exact by
    # construction.
    if colour_cuts:
        poles = chosen["medium_pole"]
        buckets: list[list] = [[], [], [], []]
        for root, var in poles.items():
            row, column = torus.coordinate(root)
            buckets[tile_colour(row, column)].append(var)
        counts = [sum(bucket) if bucket else 0 for bucket in buckets]
        span = len(poles)
        witness_a = model.new_int_var(-span, span, "colour_witness_a")
        witness_b = model.new_int_var(-span, span, "colour_witness_b")
        model.add(counts[0] - counts[3] == 3 * witness_a)
        model.add(counts[1] - counts[2] == 3 * witness_b)
        LOG.info("stage A: colour cut on, %d pole candidate(s) in 4 classes",
                 span)

    # -- connectivity, part 1: every distributor needs a wired neighbour ----
    #
    # Necessary for a connected network of more than one piece, and cheap. On
    # its own the lazy cuts below never converged: the solver kept returning
    # perfectly valid reach-covers shattered into eight or more islands,
    # because with the budget fixed there is no objective pulling it towards
    # connected ones. This clause removes every isolated distributor up front.
    links = _link_map(config, chosen)
    for key, neighbours in links.items():
        if not neighbours:
            # nothing can ever wire to it, so it can never be part of the net
            model.add(chosen[key[0]][key[1]] == 0)
            continue
        model.add_bool_or(
            [chosen[key[0]][key[1]].negated()]
            + [chosen[n][r] for n, r in neighbours]
        )

    # -- connectivity, part 3: hop-indexed reachability ---------------------
    #
    # The lazy subtour cuts are only a bias; this is the real thing. `at[v][k]`
    # means "v is chosen and lies within k wire hops of the root". Exactly one
    # chosen distributor is the root at depth 0, a node may only be reached at
    # depth k if it was already reached at k-1 or some NEIGHBOUR was, and every
    # chosen node must be reached by depth `max_depth`. Chains therefore
    # terminate at the single root, which is connectivity by construction - no
    # cut loop, no rounds.
    #
    # Depth has to be a variable, not a static rank. A static rank ordered by
    # graph distance from a fixed reference collapses (substation reach is 18,
    # so almost everything is 2 hops from anywhere and ties fall back to index
    # order - which is exactly the flaw that orphans positions in the legacy
    # Stage A). Measured against the real 8316 network, hop-BFS depth admits it
    # from every possible root; ordering by geometric distance does not.
    #
    # `max_depth` must be generous: that network runs a five-pole chain
    # (5,2)-(5,9)-(5,16)-(6,23)-(6,30) before reaching a substation.
    if max_depth:
        keys = list(links)
        is_root = {k: model.new_bool_var(f"root{k[0][0]}{k[1]}") for k in keys}
        model.add_exactly_one(is_root.values())
        at = {}
        for depth in range(max_depth + 1):
            for key in keys:
                at[key, depth] = model.new_bool_var(
                    f"at{key[0][0]}{key[1]}_{depth}")
        literals = 0
        for key in keys:
            var = chosen[key[0]][key[1]]
            model.add_implication(is_root[key], var)
            model.add(at[key, 0] == is_root[key])
            for depth in range(1, max_depth + 1):
                here = at[key, depth]
                model.add_implication(at[key, depth - 1], here)
                model.add_implication(here, var)
                options = [at[key, depth - 1]] + [
                    at[(n, r), depth - 1] for n, r in links[key]]
                model.add_bool_or([here.negated(), *options])
                literals += len(options) + 1
            # everything chosen must have been reached by the last layer
            model.add_implication(var, at[key, max_depth])
        LOG.info("connectivity: hop-indexed to depth %d over %d candidates, "
                 "%d clause literals", max_depth, len(keys), literals)

    # -- connectivity, part 2: fix the composition, do not minimise pieces --
    #
    # Minimising the piece count was exactly backwards. It drove the search to
    # 7 substations + 2 poles, where the substations must spread so far to
    # satisfy reach (7 x 484 against 2500 tiles is only 1.35x redundancy) that
    # they fall outside each other's 18-tile wire reach: every solution came
    # back in 2 or 3 pieces and no amount of cutting fixed it.
    #
    # A medium pole is the cheap relay that makes a network connectable - 1
    # tile for 9 tiles of reach - which is why the legacy tile spends 10 of
    # them. So the composition is a search parameter, not something to
    # optimise: `composition` fixes (substations, poles) and the caller sweeps.
    if composition is not None:
        want_subs, want_poles = composition
        model.add(sum(chosen["substation"].values()) == int(want_subs))
        # Poles come OUT of the chart cell's spare tiles, so the count is a
        # ceiling rather than a quota: the cell says how many tiles are
        # available, not how many must be spent.
        model.add(sum(chosen["medium_pole"].values()) <= int(want_poles))

    # -- tileability, the author's device ----------------------------------
    #
    # Linear constraints for "this network connects to its own copies" are
    # harder than connectivity, and the author's answer was to stop looking:
    # force substations into three corners, which bridges both wrapped axes by
    # construction. Explicitly sufficient and not necessary - "there might be a
    # perfectly tileable network with substations away from the corners" - and
    # chosen, in their words, "because at this point, I was really tired".
    #
    # Kept because it is also an enormous search reduction, and because the
    # 8358 tile's network really does carry substations at (8,8), (8,40) and
    # (40,8), exactly where legacy/coverage_objectives.py pins them.
    if corners:
        for row, column in corner_positions(config):
            root = torus.index(row, column)
            var = chosen["substation"].get(root)
            if var is None:
                raise NetworkError(
                    f"the tileability corner substation at {(row, column)} "
                    f"clashes with a fixed building"
                )
            model.add(var == 1)

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = int(workers)
    solver.parameters.max_time_in_seconds = float(seconds)

    class _StopWhenWired(cp_model.CpSolverSolutionCallback):
        """Take the first incumbent that is already one electric network.

        The objective only biases towards connectable networks; it cannot
        express connectivity itself. Testing each incumbent as it arrives means
        a usable network is taken the moment the search stumbles on one,
        instead of waiting for the objective to prove optimality first.
        """

        def __init__(self):
            super().__init__()
            self.wired = None
            self.seen = 0

        def on_solution_callback(self):
            self.seen += 1
            picked = [(root, specs[name]) for name in specs
                      for root, var in chosen[name].items() if self.value(var)]
            if _accepts(picked):
                self.wired = picked
                self.stop_search()

    def _accepts(picked):
        """One network on the torus, and one network once the tile repeats.

        The second half is not a refinement of the first. A network can be
        perfectly connected here and still wind up rank 0 - every wire staying
        inside the tile - which pastes a field of isolated copies. Measured on
        Stage A's own output for the (198p, 5s) cell, so this is a defect we
        have seen and not one we are guarding against on principle.
        """
        if len(_components(_wire_graph(config, picked))) > 1:
            return False
        if not (require_periodic and config.periodic):
            return True
        return periodic_certificate(config, picked)["one_network"]

    def _forbid(picked):
        """Bar this exact set of positions from every later solve."""
        model.add(sum(chosen["substation" if spec is config.substation
                             else "medium_pole"][root]
                      for root, spec in picked) <= len(picked) - 1)

    def _emit(picked):
        """Split a solution into (substations, poles) and bar it from recurring.

        The no-good cut is what turns Stage A from "find a network" into "find
        networks": each accepted one is forbidden, so the next solve must find a
        different one. Stage B then decides which of them can actually be
        packed, because the reach rule this model enforces is necessary and not
        sufficient - passing it does not promise an exact cover exists.
        """
        _forbid(picked)
        substations = tuple(sorted(
            root for root, spec in picked if spec is config.substation))
        poles = tuple(sorted(
            root for root, spec in picked if spec is config.medium_pole))
        _reject_overlaps(config, substations, poles)
        return substations, poles

    found = 0
    for round_index in range(max_rounds):
        watcher = _StopWhenWired()
        status = solver.solve(model, watcher)
        if watcher.wired is not None:
            found += 1
            LOG.info("stage A: network %d wired after %d incumbent(s) in "
                     "round %d", found, watcher.seen, round_index + 1)
            yield _emit(watcher.wired)
            continue
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            if found:
                LOG.info("stage A: no further networks after %d (%s)",
                         found, solver.status_name(status))
                return
            raise NetworkError(
                f"no network satisfies the placement-reach rule"
                + (f" at a budget of {budget} tiles" if budget else "")
                + f" ({solver.status_name(status)} after {round_index} "
                f"connectivity round(s))"
            )
        picked = [(root, specs[name]) for name in specs
                  for root, var in chosen[name].items() if solver.value(var)]
        groups = _components(_wire_graph(config, picked))
        spent = sum(spec.size ** 2 for _, spec in picked)
        LOG.debug("stage A round %d: %d distributors, %d tiles, %d component(s)",
                  round_index + 1, len(picked), spent, len(groups))
        if len(groups) <= 1:
            if not _accepts(picked):
                # Connected here, but its wires never cross a seam in a way
                # that spans both axes, so a field of these tiles would not be
                # one network. Bar it and keep searching rather than hand back
                # a network that cannot be built as designed.
                certificate = periodic_certificate(config, picked)
                LOG.info("stage A round %d: rejected, tiles into %s "
                         "network(s) (winding rank %d, index %s)",
                         round_index + 1,
                         "separate" if certificate["winding_rank"] < 2
                         else certificate["lattice_index"],
                         certificate["winding_rank"],
                         certificate["lattice_index"])
                _forbid(picked)
                continue
            found += 1
            LOG.info("stage A: network %d wired in round %d",
                     found, round_index + 1)
            yield _emit(picked)
            continue

        # Generalised subtour cut per severed component: either drop one of its
        # members, or bring in a distributor that can reach it.
        for group in groups:
            inside = [picked[i] for i in group]
            inside_vars, neighbour_vars = [], {}
            for root, spec in inside:
                name = "substation" if spec is config.substation else "medium_pole"
                inside_vars.append(chosen[name][root])
            row_col = [(torus.coordinate(int(r)), spec) for r, spec in inside]
            for name, spec in specs.items():
                for root, var in chosen[name].items():
                    if any(var is v for v in inside_vars):
                        continue
                    rr, cc = torus.coordinate(root)
                    for (ir, ic), ispec in row_col:
                        dr = abs(rr + spec.wire_offset - (ir + ispec.wire_offset))
                        dc = abs(cc + spec.wire_offset - (ic + ispec.wire_offset))
                        if config.periodic:
                            dr, dc = min(dr, config.rows - dr), min(dc, config.cols - dc)
                        if (dr * dr + dc * dc) ** 0.5 <= min(
                                float(spec.wire_reach), float(ispec.wire_reach)):
                            neighbour_vars[var.index] = var
                            break
            model.add(sum(inside_vars) - sum(neighbour_vars.values())
                      <= len(inside_vars) - 1)

    if not found:
        raise NetworkError(
            f"connectivity did not close after {max_rounds} rounds; the last "
            f"network was still split"
        )
    LOG.info("stage A: round cap (%d) reached after %d network(s)",
             max_rounds, found)


def placement_cover(config, **kwargs):
    """The first network ``iter_placement_covers`` yields."""
    for network in iter_placement_covers(config, **kwargs):
        return network
    raise NetworkError("no network satisfied the placement-reach rule")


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

    if mode == "reach":
        # Stage A under the rule the packing needs, not full tile coverage.
        #
        # The preferred form names a CHART CELL - panels and substations - and
        # lets the spare tiles decide how many medium poles there is room for.
        # That is the author's own parameterisation; a bare tile budget is the
        # derivation run backwards and is kept only for exploration.
        #
        # `max_depth` selects the connectivity encoding for every branch
        # below. 0 - the default - is the lazy subtour-cut loop. A positive
        # value builds hop-indexed reachability up front instead, which was
        # measured intractable at full candidate density (34.9M clause
        # literals, no feasible point in 3600s) and is kept as an opt-in for
        # runs that prune the candidate pool first. It defaults off rather
        # than absent so that a config file is the only place the choice is
        # made; it used to be reachable from Python alone, which meant a TOML
        # naming it was silently ignored.
        max_depth = int(settings.get("max_depth", 0))

        panels = settings.get("panels")
        if panels is not None:
            from .chart import cell as chart_cell
            target = chart_cell(config, int(panels),
                                int(settings["substations"]))
            if target.spare_tiles < 0:
                raise NetworkError(
                    f"chart cell {panels}p/{settings['substations']}s does not "
                    f"fit: {target.spare_tiles} spare tiles"
                )
            LOG.info("stage A target cell: %s", target.describe())
            substations, poles = placement_cover(
                config,
                budget=None,
                seconds=float(settings.get("seconds", 600.0)),
                workers=int(settings.get("workers", 8)),
                max_rounds=int(settings.get("max_rounds", 400)),
                composition=(target.substations, target.spare_tiles),
                corners=bool(settings.get("corners", True)),
                max_depth=max_depth,
                # On by default here and nowhere else: a chart cell spends the
                # tile budget exactly, so the packing it feeds is an exact
                # cover and the colour cut is sound. A bare budget makes no
                # such promise.
                colour_cuts=bool(settings.get("colour_cuts", True)),
            )
            LOG.info("network: %d substations + %d medium poles for cell "
                     "%dp/%ds", len(substations), len(poles),
                     target.panels, target.substations)
            return substations, poles

        budget = settings.get("budget")
        if budget is None:
            substations, poles = placement_cover(
                config,
                seconds=float(settings.get("seconds", 300.0)),
                workers=int(settings.get("workers", 8)),
                max_depth=max_depth,
            )
        else:
            substations, poles = sweep_placement_cover(
                config,
                budget=int(budget),
                seconds=float(settings.get("seconds", 240.0)),
                workers=int(settings.get("workers", 8)),
                max_rounds=int(settings.get("max_rounds", 150)),
                max_depth=max_depth,
            )
        LOG.info("network: %d substations + %d medium poles from a "
                 "placement-reach cover, %d tiles of %d",
                 len(substations), len(poles),
                 len(substations) * config.substation.size ** 2
                 + len(poles) * config.medium_pole.size ** 2, torus.area)
        return substations, poles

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
