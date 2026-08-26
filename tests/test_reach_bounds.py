"""Two counting bounds on what a Stage A network can possibly reach.

Both are proofs, so they are tested as proofs: they must admit every network
the project knows to work, and they must refuse the cells that motivated them.
Together they establish a ceiling for normal quality on a 50x50 tile.
"""

from pathlib import Path

import pytest

from factorio_solar import chart as chartmod
from factorio_solar import config as cfg

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "config" / "runs"


@pytest.fixture
def permanent():
    return cfg.load(RUNS / "nauvis_normal_permanent_8316kw.toml")


@pytest.fixture
def replaceable():
    return cfg.load(RUNS / "nauvis_normal_replaceable_target8358kw_stage-a.toml")


def test_the_area_bound_is_composition_free(permanent):
    """Both distributors buy the same reach per tile spent, so the floor is
    a tile count and nothing else: 484/4 = 121 = 121/1."""
    assert chartmod.reach_floor(permanent) == 21


def test_the_span_bound(permanent):
    """Every row needs ceil(50/22) = 3 windows across it, and a window of side
    w spans w rows, so the widths must sum to at least 50*3."""
    assert chartmod.axis_span_floor(permanent) == 150


def test_both_legacy_compositions_clear_both_bounds(permanent, replaceable):
    """A bound that refused either published tile would be wrong."""
    assert chartmod.window_span(permanent, 5, 10) == 220     # 8316: 5s + 10p
    assert chartmod.window_span(replaceable, 7, 5) == 209    # 8358: 7s + 5p
    for config, substations, poles in ((permanent, 5, 10), (replaceable, 7, 5)):
        assert (chartmod.window_span(config, substations, poles)
                >= chartmod.axis_span_floor(config))
        assert (substations * config.substation.size ** 2 + poles
                >= chartmod.reach_floor(config))


def test_the_span_bound_refutes_six_substations(replaceable):
    """The cell that survived the area bound and still cannot work.

    200 panels at 6 substations spends 24 tiles - above the 21-tile floor - and
    advertises 8382.9 kW. Six windows of width 22 supply 132 row-incidences
    against the 150 every row needs, so no arrangement of them covers the tile.
    """
    cell = chartmod.cell(replaceable, 200, 6)
    assert cell.network_tiles == 24
    assert cell.network_tiles >= chartmod.reach_floor(replaceable)
    assert chartmod.window_span(replaceable, 6, 0) == 132
    assert cell.verdict is chartmod.Verdict.IMPOSSIBLE_REACH


def test_8358_is_the_ceiling_for_normal_quality(replaceable):
    """Nothing above 8358 kW survives the two bounds, at any composition.

    The design chart's own verdicts are heuristics about how likely a packing
    is to exist. These two are not, so this is a statement about the whole
    design space rather than about one network: 8358.0 kW is the most a 50x50
    normal-quality tile with a replaced roboport can produce.
    """
    survivors = []
    for panels in range(190, 215):
        for substations in range(1, 13):
            cell = chartmod.cell(replaceable, panels, substations)
            if cell.spare_tiles < 0:
                continue
            if float(cell.power_kw) > 8358.0:
                survivors.append((cell.verdict, panels, substations))
    assert survivors, "the sweep must actually reach cells above 8358"
    assert all(verdict is chartmod.Verdict.IMPOSSIBLE_REACH
               for verdict, _, _ in survivors), survivors


def test_the_published_cell_itself_is_not_refuted(replaceable):
    cell = chartmod.cell(replaceable, 199, 7)
    assert float(cell.power_kw) == 8358.0
    assert cell.verdict is not chartmod.Verdict.IMPOSSIBLE_REACH


def test_the_ceiling_is_the_strongest_unrefuted_cell(replaceable, permanent):
    """`chart.ceiling` is what the sweep reports as remaining headroom.

    It must agree with what the bounds prove, and it must not be the author's
    heuristic answer: a cell the heuristics dislike still counts if no proof
    touches it.
    """
    assert float(chartmod.ceiling(replaceable).power_kw) == 8358.0
    assert float(chartmod.ceiling(permanent).power_kw) == 8316.0


def test_the_legendary_ceiling_is_above_the_verified_tile():
    """25095 kW survives every proof the project has, 24990 kW is built.

    This is the gap the sweep exists to surface. If a later session refutes the
    239-panel cell, this test is the one that should change.
    """
    config = cfg.load(RUNS / "nauvis_legendary_replaceable_24990kw.toml")
    top = chartmod.ceiling(config)
    assert float(top.power_kw) == 25095.0
    assert top.panels == 239
    assert top.verdict is not chartmod.Verdict.IMPOSSIBLE_REACH
