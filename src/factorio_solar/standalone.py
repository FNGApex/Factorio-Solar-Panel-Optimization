"""Standalone-tile geometry, judged from a blueprint and a configuration.

Every constant here - entity sizes, supply areas, wire reach, grid size,
quality - is read from the loaded :class:`~factorio_solar.config.Config`. That
is the whole point of the module.

The three scripts this replaces each carried their own copy of the numbers
behind an environment variable, and the copies disagreed:

    tools/wrap_fix.py                SUB_SUPPLY=28  POLE_SUPPLY=17   legendary
    tools/verify/standalone_power.py SUB_SUPPLY=18  POLE_SUPPLY=7    normal
    tools/verify/network_grids.py    SUB_WIRE=18    POLE_WIRE=9      normal

So on a normal-quality tile with nothing exported, `wrap_fix` used legendary
supply areas, decided every building was already lit, reported ``moved 0
entities`` and exited 0. That is the dangerous direction: a supply area that is
too LARGE produces a silent false pass. It cost a full debugging detour on
2026-08-26, on a tile that was in fact 17 buildings short of standalone.

`tools/wrap_fix.py` also hard-coded ``GRID = 50``, which is simply wrong for
`nauvis_100x100_legendary_replaceable_96600kw`.

Two rules worth keeping straight, because they are different questions:

* **power** - is every building's footprint touched by some distributor's
  supply area, at the coordinates the blueprint actually names?
* **connectivity** - do the distributors form ONE electric network by wire
  reach? A tile can be fully powered and still have three grids.

A tile is standalone only if it passes both.
"""

from __future__ import annotations

import math

from . import blueprint as bpmod

#: Blueprint entity name -> the config attribute describing that building.
_BUILDINGS = {
    "solar-panel": "solar",
    "accumulator": "accumulator",
    "substation": "substation",
    "medium-electric-pole": "medium_pole",
    "roboport": "roboport",
}

#: The two entities that distribute power. Roboports consume it and do not
#: relay it, so they never join the wire graph.
_DISTRIBUTORS = ("substation", "medium-electric-pole")


def sizes(config) -> dict[str, int]:
    """``{entity name: footprint side}``, from the configuration."""
    return {name: getattr(config, attribute).size
            for name, attribute in _BUILDINGS.items()}


def supply_areas(config) -> dict[str, int]:
    """``{distributor name: supply area side}``, from the configuration."""
    return {"substation": config.substation.supply_area,
            "medium-electric-pole": config.medium_pole.supply_area}


def wire_reaches(config) -> dict[str, float]:
    """``{distributor name: wire reach}``, from the configuration."""
    return {"substation": float(config.substation.wire_reach),
            "medium-electric-pole": float(config.medium_pole.wire_reach)}


def anchor(name: str, x: float, y: float, size: int) -> tuple[int, int]:
    """Top-left tile of an entity drawn centred on ``(x, y)``.

    Blueprint positions are centres, so an odd-sided entity sits on a .5 and an
    even-sided one on an integer. Rounding after the shift recovers the tile.
    """
    return int(round(y - size / 2)), int(round(x - size / 2))


def entities(blueprint: dict, config) -> list[dict]:
    """Every placed entity with its literal anchor and footprint.

    Coordinates are used exactly as the blueprint names them - including the
    negative ones. An entity drawn above or left of the tile box is a normal
    part of a standalone tile, not an error: the author's own 8316 kW tile
    hangs 20 entities off its top and left edges.
    """
    side = sizes(config)
    out = []
    for entity in blueprint["entities"]:
        name = entity["name"]
        if name not in side:
            continue
        size = side[name]
        row, column = anchor(name, entity["position"]["x"],
                             entity["position"]["y"], size)
        out.append({
            "name": name, "size": size, "row": row, "column": column,
            "tiles": [(row + dr, column + dc)
                      for dr in range(size) for dc in range(size)],
            "entity": entity,
        })
    return out


def powered_tiles(placed: list[dict], config) -> set[tuple[int, int]]:
    """Every tile lit by some distributor, at literal coordinates.

    A supply area of side ``S`` on an entity of side ``n`` is centred on the
    entity, so it runs from ``top - (S - n) // 2`` to ``top + n - 1 + (S - n) // 2``.
    """
    area = supply_areas(config)
    lit: set[tuple[int, int]] = set()
    for item in placed:
        side = area.get(item["name"])
        if side is None:
            continue
        pad = (side - item["size"]) // 2
        for dr in range(-pad, item["size"] + pad):
            for dc in range(-pad, item["size"] + pad):
                lit.add((item["row"] + dr, item["column"] + dc))
    return lit


def unpowered(placed: list[dict], config) -> list[dict]:
    """Entities with no lit tile under their footprint."""
    lit = powered_tiles(placed, config)
    return [item for item in placed
            if not any(tile in lit for tile in item["tiles"])]


def power_report(placed: list[dict], config) -> dict:
    """``{kind: (connected, total)}`` plus the total unpowered count."""
    lit = powered_tiles(placed, config)
    counts: dict[str, list[int]] = {}
    for item in placed:
        row = counts.setdefault(item["name"], [0, 0])
        row[1] += 1
        if any(tile in lit for tile in item["tiles"]):
            row[0] += 1
    return {"per_kind": {k: tuple(v) for k, v in counts.items()},
            "unpowered": sum(t - c for c, t in counts.values())}


def network_groups(blueprint: dict, config) -> tuple[int, dict[str, int]]:
    """Number of separate electric networks, by wire reach.

    Wire reach is centre-to-centre, Euclidean, and bounded by the SHORTER of
    the two ends - a substation's long reach does not help it grab a medium
    pole that cannot reach back.
    """
    reach = wire_reaches(config)
    nodes = [(e["name"], e["position"]["x"], e["position"]["y"])
             for e in blueprint["entities"] if e["name"] in reach]
    count = len(nodes)
    adjacency: dict[int, set[int]] = {i: set() for i in range(count)}
    for i, (name_i, xi, yi) in enumerate(nodes):
        for j in range(i + 1, count):
            name_j, xj, yj = nodes[j]
            if math.hypot(xi - xj, yi - yj) <= min(reach[name_i],
                                                   reach[name_j]):
                adjacency[i].add(j)
                adjacency[j].add(i)

    seen: set[int] = set()
    groups = 0
    for start in range(count):
        if start in seen:
            continue
        groups += 1
        stack = [start]
        seen.add(start)
        while stack:
            node = stack.pop()
            for neighbour in adjacency[node]:
                if neighbour not in seen:
                    seen.add(neighbour)
                    stack.append(neighbour)

    tally: dict[str, int] = {}
    for name, _, _ in nodes:
        tally[name] = tally.get(name, 0) + 1
    return groups, tally


def wrap_fix(blueprint: dict, config) -> list[dict]:
    """Redraw dark edge entities on their other side of the seam, in place.

    A footprint whose torus anchor is row 49 may be drawn at rows 49..51, below
    the box, or at rows -1..1, above it. They are the SAME entity on the torus
    and the blueprint merely chooses a side; only one choice may sit inside the
    tile's own supply areas. Choosing the other costs nothing and is what made
    the 25 000 kW tile standalone (docs/15-status.md 15.9.1).

    The shift is the grid size from the configuration, not a hard-coded 50.

    Collisions cannot arise between two entities that each pick a side: the
    packing is an exact cover of the torus, and two entities overlap in the
    plane only if they share a torus tile, which an exact cover forbids. The
    check below is kept anyway, because it is cheap and because it also guards
    against being handed a blueprint that is not an exact cover.
    """
    placed = entities(blueprint, config)
    lit = powered_tiles(placed, config)
    occupied = {tile: id(item["entity"])
                for item in placed for tile in item["tiles"]}

    moves = []
    for item in placed:
        if any(tile in lit for tile in item["tiles"]):
            continue
        for drow in (-config.rows, 0, config.rows):
            for dcolumn in (-config.cols, 0, config.cols):
                if (drow, dcolumn) == (0, 0):
                    continue
                row, column = item["row"] + drow, item["column"] + dcolumn
                tiles = [(row + dr, column + dc)
                         for dr in range(item["size"])
                         for dc in range(item["size"])]
                if any(occupied.get(t, id(item["entity"])) != id(item["entity"])
                       for t in tiles):
                    continue
                if not any(tile in lit for tile in tiles):
                    continue
                item["entity"]["position"]["x"] += dcolumn
                item["entity"]["position"]["y"] += drow
                moves.append({"name": item["name"],
                              "from": (item["row"], item["column"]),
                              "to": (row, column)})
                break
            else:
                continue
            break
    return moves


def judge(blueprint_string: str, config) -> dict:
    """Both standalone checks on one blueprint string.

    Returns the power report, the electric-network count, and ``standalone``,
    which is true only when nothing is unpowered AND there is exactly one grid.
    """
    blueprint = bpmod.decode(blueprint_string)["blueprint"]
    placed = entities(blueprint, config)
    report = power_report(placed, config)
    groups, tally = network_groups(blueprint, config)
    return {
        "per_kind": report["per_kind"],
        "unpowered": report["unpowered"],
        "grids": groups,
        "distributors": tally,
        "standalone": report["unpowered"] == 0 and groups == 1,
    }
