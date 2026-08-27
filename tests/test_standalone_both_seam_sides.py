"""A standalone tile may draw an entity on EITHER side of the seam.

`test_standalone_power.py` pins the rule that power is judged where an entity
is drawn, not where it wraps. That rule is right. What is missing is that a
torus root has TWO physical drawings, not one: a footprint whose torus anchor
is row 49 can be drawn at rows 49..51 (below the box) or at rows -1..1 (above
it). They are the same entity on the torus, and §15.9.1 records that choosing
the other one is exactly what made the 25 000 kW tile standalone - it is what
`tools/wrap_fix.py` does mechanically.

`cpsat.physical_extent` returns only the downward/rightward drawing, because
`Torus.coordinate` always reports a row in [0, rows-1]. So the standalone
placement filter judges every entity at one arbitrary lift and rejects it if
that lift is dark, even when the other lift is lit.

The consequence is not a missed optimisation, it is a FALSE OPTIMALITY CLAIM.
Asked for the author's own 8316 kW network under `standalone_power = true`, the
model proves 8148 kW optimal - while the author's real tile at that very
network is 8316 kW and passes both standalone checks (0 unpowered, 1 electric
grid) at its literal blueprint coordinates. 18 of its buildings sit at negative
anchors, which is precisely the drawing the model never considers.
"""

import base64
import json
import zlib

from factorio_solar import config as cfg
from factorio_solar.backends import cpsat

AUTHOR_BLUEPRINT = "legacy/blueprints/nauvis_normal_permanent_8316kw.txt"
AUTHOR_SUBSTATIONS = [(5, 38), (21, 12), (21, 30), (38, 8), (39, 30)]
AUTHOR_POLES = [(5, 2), (5, 9), (5, 16), (6, 23), (6, 30),
                (10, 46), (17, 46), (24, 46), (31, 44), (40, 44)]
SIZE = {"solar-panel": 3, "accumulator": 2,
        "substation": 2, "medium-electric-pole": 1, "roboport": 4}


def _config():
    return cfg.load("config/runs/nauvis_normal_permanent_target8316kw_stage-b.toml")


def _author_entities():
    raw = open(AUTHOR_BLUEPRINT).read().strip()[1:]
    blueprint = json.loads(zlib.decompress(base64.b64decode(raw)))["blueprint"]
    out = []
    for entity in blueprint["entities"]:
        name = entity["name"]
        if name not in SIZE or name in ("substation", "medium-electric-pole",
                                        "roboport"):
            continue
        size = SIZE[name]
        row = int(round(entity["position"]["y"] - size / 2))
        column = int(round(entity["position"]["x"] - size / 2))
        out.append((name, row, column, size))
    return out


def test_the_author_tile_is_drawn_on_both_sides_of_the_seam():
    """Not a claim about the model - a fact about the reference tile."""
    entities = _author_entities()
    negative = [e for e in entities if e[1] < 0 or e[2] < 0]
    assert negative, "the reference tile should hang entities off two edges"
    # 20 buildings hang off the top or left edge. Only 18 of them are refused
    # by the filter below: two happen to be reachable in the downward lift as
    # well, so a negative anchor is the cause of the defect but not a proxy
    # for it.
    assert len(negative) == 20


def test_standalone_filter_accepts_every_building_of_a_standalone_tile():
    """The author's tile is verified standalone, so no placement may be refused.

    The one-sided test refused 18 of them, all at a negative anchor, because
    `physical_extent` only ever offers the downward/rightward drawing.
    `_lit_in_some_drawing` offers both and must refuse none.
    """
    conf = _config()
    torus = cpsat.Torus(conf.rows, conf.cols, conf.periodic)
    distributors = (
        [(torus.index(r, c), conf.substation.supply_window)
         for r, c in AUTHOR_SUBSTATIONS]
        + [(torus.index(r, c), conf.medium_pole.supply_window)
           for r, c in AUTHOR_POLES])

    refused = []
    for name, row, column, size in _author_entities():
        root = torus.index(row % conf.rows, column % conf.cols)
        if not cpsat._lit_in_some_drawing(torus, root, size, distributors):
            refused.append((name, row, column))

    assert refused == [], (
        f"{len(refused)} building(s) of a tile that is verified standalone "
        f"were refused by the standalone placement filter: {refused[:5]}")
