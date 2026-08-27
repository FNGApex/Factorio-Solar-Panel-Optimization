"""A tile that only works once a neighbour is placed must not pass as powered.

The 25 000 kW blueprint shipped with two dark entities on its bottom edge: a
panel anchored at row 49 and an accumulator beside it. Both wrapped to row 0 on
the torus, where a pole at the top of the tile appeared to light them. In game
the entities are drawn below the box and stay there, so they were dark until a
second tile was placed underneath.
"""

from factorio_solar import config as cfg
from factorio_solar.backends import cpsat


def _config():
    return cfg.load("config/runs/nauvis_legendary_replaceable_25000kw.toml")


def test_physical_extent_does_not_wrap():
    conf = _config()
    torus = cpsat.Torus(conf.rows, conf.cols, conf.periodic)
    # a 3x3 anchored on the last row occupies rows 49..51, not 49, 0, 1
    root = torus.index(49, 41)
    assert cpsat.physical_extent(torus, root, 3) == (49, 41, 51, 43)


def test_a_pole_across_the_seam_does_not_power_a_hanging_building():
    conf = _config()
    torus = cpsat.Torus(conf.rows, conf.cols, conf.periodic)
    window = conf.medium_pole.supply_window
    hanging = torus.index(49, 41)          # rows 49..51
    far = torus.index(2, 43)               # a real pole from the shipped tile
    near = torus.index(45, 42)

    assert not cpsat._reaches(torus, far, window, hanging, 3)
    assert cpsat._reaches(torus, near, window, hanging, 3)

    # and the enumeration agrees with the predicate
    roots = set(cpsat.powering_roots(torus, window, hanging, 3))
    assert near in roots
    assert far not in roots


# REMOVED 2026-08-26: test_standalone_run_rejects_a_placement_the_torus_would_allow
#
# It asserted that the standalone filter must refuse a panel anchored at
# (49, 41) when the only pole is at (2, 43), on the grounds that the panel is
# physically at rows 49..51 and the pole is 47 rows away.
#
# That is true of ONE of the panel's two drawings. A torus root has two, and
# the same panel drawn at rows -1..1 is lit by that pole - which is precisely
# the move 15.9.1 records for shipping the 25 000 kW tile, verified in game.
# The test therefore pinned an over-strict rule, and that rule produced a FALSE
# OPTIMALITY CLAIM: asked for the author's own 8316 kW network under
# `standalone_power = true`, the model proved 8148 kW optimal while his real
# tile at that network is 8316 kW and passes both standalone checks.
#
# `tests/test_standalone_both_seam_sides.py` now pins the correct rule, and
# `cpsat._lit_in_some_drawing` implements it. The narrower question this test
# was really about - does a given distributor power a given DRAWING - is still
# pinned above by test_a_pole_across_the_seam_does_not_power_a_hanging_building.


def test_shipped_tiling_configs_demand_standalone_power():
    """Every config whose blueprint is meant to be pasted carries the flag."""
    for name in ("nauvis_legendary_permanent_24885kw", "nauvis_legendary_replaceable_25000kw",
                 "nauvis_legendary_none_target25000kw", "nauvis_100x100_legendary_replaceable_96600kw"):
        conf = cfg.load(f"config/runs/{name}.toml")
        assert conf.constraints.get("standalone_power") is True, name


def test_reference_tiles_stay_periodic():
    """The small reference tiles legitimately lean on their own copies."""
    for name in ("nauvis_18x18_legendary_none_3150kw", "nauvis_36x36_legendary_none_12915kw", "nauvis_54x54_legendary_none_29190kw"):
        conf = cfg.load(f"config/runs/{name}.toml")
        assert not conf.constraints.get("standalone_power", False), name
