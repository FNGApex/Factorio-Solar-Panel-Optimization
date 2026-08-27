"""`factorio_solar.standalone` must reproduce known tiles before it judges any.

The handoff rule this file exists to enforce: *any checker must reproduce the
in-game electric network counts on a tile known to be good BEFORE it is used to
judge anything*. An earlier checker gave medium poles a 6x6 supply area instead
of 7x7 and called both of the author's healthy tiles broken, which led to
arguing against a correct in-game observation.

The table below is the calibration. It spans both quality tiers and both
failure modes - unpowered buildings, and a tile that is fully powered but
splits into several electric grids - so a constant that drifts in either
direction breaks a row.

Nothing here reads the environment. The three scripts this module replaced took
their supply areas and wire reaches from `SUB_SUPPLY` / `POLE_SUPPLY` /
`SUB_WIRE` / `POLE_WIRE` with defaults that disagreed between scripts; see
docs/15-status.md 15.6 lesson 8.
"""

from pathlib import Path

import pytest

from factorio_solar import config as cfg
from factorio_solar import standalone as sa

NORMAL = "config/runs/nauvis_normal_permanent_target8316kw_stage-b.toml"
LEGENDARY = "config/runs/nauvis_legendary_replaceable_25000kw.toml"

# tile, config, unpowered, electric grids
CALIBRATION = [
    # The author's two tiles: the reference for "correct".
    ("legacy/blueprints/nauvis_normal_permanent_8316kw.txt", NORMAL, 0, 1),
    ("legacy/blueprints/nauvis_normal_replaceable_8358kw.txt", NORMAL, 0, 1),
    # Ours, invented under the torus power rule: powered in a field, and split
    # into separate grids when a single copy is pasted.
    ("blueprints/nauvis_normal_permanent_8316kw_invented.txt", NORMAL, 42, 3),
    ("blueprints/nauvis_normal_replaceable_8358kw_invented.txt", NORMAL, 39, 4),
    # Legendary, before and after the two entities were redrawn across the
    # seam (docs/15-status.md 15.9.1). One grid throughout; only power changes.
    ("blueprints/nauvis_legendary_replaceable_25000kw.txt", LEGENDARY, 2, 1),
    ("blueprints/nauvis_legendary_replaceable_25000kw_standalone.txt",
     LEGENDARY, 0, 1),
]


@pytest.mark.parametrize("tile,config_path,unpowered,grids", CALIBRATION)
def test_calibration(tile, config_path, unpowered, grids):
    path = Path(tile)
    if not path.exists():
        pytest.skip(f"{tile} is not in this checkout")
    result = sa.judge(path.read_text().strip(), cfg.load(config_path))
    assert result["unpowered"] == unpowered, tile
    assert result["grids"] == grids, tile
    assert result["standalone"] == (unpowered == 0 and grids == 1), tile


def test_power_and_connectivity_are_different_questions():
    """A tile can be fully powered and still be several electric grids.

    This is the distinction that made the invented normal tiles look finished
    when they were not: `wrap_fix` can cure darkness, and cannot cure a split,
    because a split is wire topology rather than which side of the seam an
    entity is drawn on.
    """
    path = Path("blueprints/nauvis_normal_permanent_8316kw_invented.txt")
    if not path.exists():
        pytest.skip("invented 8316 tile is not in this checkout")
    result = sa.judge(path.read_text().strip(), cfg.load(NORMAL))
    assert result["grids"] > 1
    assert not result["standalone"]


def test_constants_come_from_the_config_not_the_environment(monkeypatch):
    """Exporting the old variables must change nothing."""
    path = Path("legacy/blueprints/nauvis_normal_permanent_8316kw.txt")
    if not path.exists():
        pytest.skip("author's 8316 tile is not in this checkout")
    config = cfg.load(NORMAL)
    before = sa.judge(path.read_text().strip(), config)
    for name in ("SUB_SUPPLY", "POLE_SUPPLY", "SUB_WIRE", "POLE_WIRE"):
        monkeypatch.setenv(name, "1")
    after = sa.judge(path.read_text().strip(), config)
    assert before == after


def test_supply_and_wire_are_read_per_quality():
    """Legendary medium poles have supply 17 but wire 19 - one is not the other."""
    normal, legendary = cfg.load(NORMAL), cfg.load(LEGENDARY)
    assert sa.supply_areas(normal) == {"substation": 18,
                                       "medium-electric-pole": 7}
    assert sa.wire_reaches(normal) == {"substation": 18.0,
                                       "medium-electric-pole": 9.0}
    assert sa.supply_areas(legendary) == {"substation": 28,
                                          "medium-electric-pole": 17}
    assert sa.wire_reaches(legendary) == {"substation": 28.0,
                                          "medium-electric-pole": 19.0}


def test_wrap_fix_shifts_by_the_configured_grid_size():
    """The shift is the grid, not a hard-coded 50.

    `tools/wrap_fix.py` hard-coded ``GRID = 50``, which is wrong for the
    100x100 run. The replacement takes it from the configuration.
    """
    from factorio_solar import blueprint as bpmod

    path = Path("blueprints/nauvis_legendary_replaceable_25000kw.txt")
    if not path.exists():
        pytest.skip("pre-fix 25 000 kW tile is not in this checkout")
    config = cfg.load(LEGENDARY)
    decoded = bpmod.decode(path.read_text().strip())
    moves = sa.wrap_fix(decoded["blueprint"], config)

    assert len(moves) == 2, "exactly two entities were dark on this tile"
    for move in moves:
        shift = (move["to"][0] - move["from"][0],
                 move["to"][1] - move["from"][1])
        assert shift in {(-config.rows, 0), (config.rows, 0),
                         (0, -config.cols), (0, config.cols),
                         (-config.rows, -config.cols)}, move
