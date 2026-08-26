"""A temporary roboport can be credited as the accumulators that replace it.

A 4x4 roboport occupies exactly the area of four 2x2 accumulators, so once the
farm has finished building itself the roboport can be removed and its tiles
refilled. Crediting it as 4 accumulators is a modelling choice about how the
blueprint is used, so it lives in the run config, not in game data.
"""

from fractions import Fraction
from pathlib import Path

import pytest

from factorio_solar import config as cfg

ROOT = Path(__file__).resolve().parents[1]
PLAIN = ROOT / "config" / "runs" / "nauvis_legendary_permanent_24885kw.toml"
CREDITED = ROOT / "config" / "runs" / "nauvis_legendary_replaceable_25000kw.toml"


def test_default_is_no_credit():
    assert cfg.load(PLAIN).power.roboport_substitution == 0


def test_run_config_can_credit_the_roboport():
    assert cfg.load(CREDITED).power.roboport_substitution == 4


def test_credit_is_area_neutral():
    """A 4x4 roboport is exactly four 2x2 accumulators of floor."""
    config = cfg.load(CREDITED)
    assert config.roboport.size ** 2 == 4 * config.accumulator.size ** 2


def test_credited_roboport_adds_storage_not_panels():
    config = cfg.load(CREDITED)
    without = config.power.power(panels=239, accumulators=84, roboports=0)
    with_robo = config.power.power(panels=239, accumulators=80, roboports=1)
    # 80 + 4 == 84, so the two are the same power for four fewer built accumulators
    assert without == with_robo


def test_the_credited_optimum_beats_the_plain_one():
    plain, credited = cfg.load(PLAIN), cfg.load(CREDITED)
    assert plain.power.power(panels=237, accumulators=84) == 24885
    assert credited.power.power(panels=239, accumulators=80, roboports=1) == 25000


def test_credit_does_not_change_the_ratio():
    """The ratio is a property of the hardware, not of how many are free."""
    assert (cfg.load(PLAIN).power.accumulator_ratio
            == cfg.load(CREDITED).power.accumulator_ratio
            == Fraction(441, 1250))


@pytest.mark.parametrize("panels,accumulators,expected", [
    (239, 80, 25000),      # the arithmetic optimum, and the tile that is built
    (238, 80, 24990),      # one panel short - an arithmetic point, not a tile
    (237, 80, 24885),
])
def test_known_points(panels, accumulators, expected):
    config = cfg.load(CREDITED)
    assert config.power.power(panels=panels, accumulators=accumulators,
                              roboports=1) == expected


def test_credited_layout_fits_the_tile():
    config = cfg.load(CREDITED)
    used = config.exact_cover_area(panels=239, accumulators=80,
                                   substations=0, medium_poles=10)
    assert used <= config.area
    assert config.area - used == 3      # three spare tiles
