"""Factorio 2.0 blueprint encoding, quality-aware.

Differences from the 1.1-era writer in ``support/blueprints.py``:

* entity quality is a top-level ``"quality"`` string, omitted when normal
* wires are a root-level ``wires`` array of ``[e1, c1, e2, c2]``
* connector id 5 is the copper (power) wire

See docs/11-legendary-data.md for the sourced format details.
"""

from __future__ import annotations

import base64
import json
import zlib

POLE_COPPER = 5

# (major << 48) | (minor << 32) | (patch << 16) | dev  -- 2.0.47.0
DEFAULT_VERSION = 562949956501504

# name -> (blueprint entity name, centre offset within the footprint)
ENTITIES = {
    "solar_panel": ("solar-panel", 1.5),
    "accumulator": ("accumulator", 1.0),
    "substation": ("substation", 1.0),
    "roboport": ("roboport", 2.0),
    "medium_pole": ("medium-electric-pole", 0.5),
}


def _entity(number, name, row, col, offset, quality):
    entity = {
        "entity_number": number,
        "name": name,
        "position": {"x": float(col + offset), "y": float(row + offset)},
    }
    # The game omits quality entirely for normal; only the entity's OWN quality
    # key is omitted this way - nested filter/recipe quality still writes it.
    if quality and quality != "normal":
        entity["quality"] = quality
    return entity


def encode(
    placements: dict[str, list[tuple[int, int]]],
    qualities: dict[str, str],
    *,
    label: str = "factorio-solar",
    wire_reach: dict[str, float] | None = None,
    version: int = DEFAULT_VERSION,
    snap: tuple[int, int] | None = None,
) -> str:
    """Build a blueprint string from ``{kind: [(row, col), ...]}``."""
    entities: list[dict] = []
    poles: list[tuple[int, float, float, str]] = []
    number = 1

    for kind, coordinates in placements.items():
        if kind not in ENTITIES:
            raise ValueError(f"unknown entity kind {kind!r}")
        name, offset = ENTITIES[kind]
        quality = qualities.get(kind, "normal")
        for row, col in coordinates:
            entities.append(_entity(number, name, row, col, offset, quality))
            if kind in ("substation", "medium_pole"):
                poles.append((number, col + offset, row + offset, kind))
            number += 1

    wires = []
    if wire_reach:
        for index, (n1, x1, y1, kind1) in enumerate(poles):
            for n2, x2, y2, kind2 in poles[index + 1:]:
                # a connection uses the smaller of the two wire reaches
                limit = min(wire_reach.get(kind1, 0.0), wire_reach.get(kind2, 0.0))
                if (x1 - x2) ** 2 + (y1 - y2) ** 2 <= limit * limit:
                    wires.append([n1, POLE_COPPER, n2, POLE_COPPER])

    icons = []
    for index, kind in enumerate(
        [k for k in ("solar_panel", "accumulator", "substation", "roboport")
         if placements.get(k)][:4],
        start=1,
    ):
        signal = {"name": ENTITIES[kind][0]}
        if qualities.get(kind, "normal") != "normal":
            signal["quality"] = qualities[kind]
        icons.append({"signal": signal, "index": index})

    body = {
            "icons": icons,
            "entities": entities,
            "wires": wires,
            "item": "blueprint",
            "label": label,
            "version": version,
    }
    if snap is not None:
        # Absolute snapping on the tile pitch is what makes copies line up.
        # Entities whose footprint wraps the torus seam are emitted outside the
        # snap box on purpose: the tiles they occupy belong to the neighbouring
        # copy, which leaves exactly those tiles empty.
        body["snap-to-grid"] = {"x": int(snap[0]), "y": int(snap[1])}
        body["absolute-snapping"] = True
    blueprint = {"blueprint": body}
    payload = json.dumps(blueprint, separators=(",", ":")).encode("utf-8")
    return "0" + base64.b64encode(zlib.compress(payload, 9)).decode("ascii")


def decode(blueprint_string: str) -> dict:
    """Inverse of :func:`encode`, returning the raw blueprint JSON."""
    text = blueprint_string.strip()
    if not text.startswith("0"):
        raise ValueError("a Factorio blueprint string must start with 0")
    return json.loads(zlib.decompress(base64.b64decode(text[1:])))


def from_solution(solution, config, *, label="factorio-solar") -> str:
    """Encode a solver :class:`Solution` for the given configuration."""
    coordinate = config.coordinate
    placements = {
        "solar_panel": [coordinate(i) for i in solution.panels],
        "accumulator": [coordinate(i) for i in solution.accumulators],
        "substation": [coordinate(i) for i in solution.substations],
        "medium_pole": [coordinate(i) for i in solution.medium_poles],
        "roboport": [coordinate(i) for i in solution.roboports],
    }
    placements = {k: v for k, v in placements.items() if v}
    return encode(
        placements,
        config.qualities,
        label=label,
        wire_reach={
            "substation": config.substation.wire_reach,
            "medium_pole": config.medium_pole.wire_reach,
        },
        snap=(config.cols, config.rows),
    )
