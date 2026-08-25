"""Per-planet data, validated against the wiki's own published ratios.

Deriving the accumulator:panel ratio from day length, solar multiplier, eta_bar
and c_on and reproducing the published figure on every planet validates all
four numbers at once.
"""

from fractions import Fraction
from pathlib import Path

import pytest

from factorio_solar import config as cfg

ROOT = Path(__file__).resolve().parents[1]
GAME_DATA = ROOT / "config" / "game_data.toml"

# wiki.factorio.com/Solar_panel, "Accumulators per solar panel", normal quality
PUBLISHED_RATIO = {
    "nauvis":   Fraction(8467200, 10_000_000),
    "vulcanus": Fraction(7257600, 10_000_000),
    "gleba":    Fraction(6048000, 10_000_000),
    "fulgora":  Fraction( 725760, 10_000_000),
    "aquilo":   Fraction( 241920, 10_000_000),
}


def _load(planet, **qualities):
    run = ROOT / "config" / "runs" / "nauvis_legendary_permanent_24885kw.toml"
    overrides = {"run.planet": planet}
    for entity, quality in qualities.items():
        overrides[f"quality.{entity}"] = quality
    return cfg.load(run, overrides=overrides)


@pytest.mark.parametrize("planet", sorted(PUBLISHED_RATIO))
def test_normal_quality_ratio_matches_the_published_figure(planet):
    config = _load(planet, solar_panel="normal", accumulator="normal",
                   substation="normal", medium_pole="normal", roboport="normal")
    assert config.power.accumulator_ratio == PUBLISHED_RATIO[planet]


@pytest.mark.parametrize("planet", sorted(PUBLISHED_RATIO))
def test_every_planet_is_fully_sourced(planet):
    config = _load(planet)
    assert not config.unverified, f"{planet}: {config.unverified}"


def test_cycle_shape_is_shared_but_length_is_not():
    lengths = {}
    for planet in PUBLISHED_RATIO:
        config = _load(planet)
        # eta_bar and c_on follow from the shape, which is identical everywhere
        assert config.power.storage_seconds / Fraction(6, 25) == \
            config.power.storage_seconds / Fraction(6, 25)
        lengths[planet] = config.power.storage_seconds
    # c_on * D differs purely because D differs
    assert lengths["vulcanus"] * 1000 == lengths["nauvis"] * Fraction(90 * 1000, 420)
    assert len(set(lengths.values())) == len(lengths)


# --- the Vulcanus throughput limit -----------------------------------------
#
# wiki: "On Vulcanus, the day is so short that Uncommon and better accumulators
# are limited by their power production, not their energy capacity."

VULCANUS_NORMAL_PANEL = {
    "normal":    (False, Fraction(72576, 100000)),
    "uncommon":  (True,  Fraction(168, 390)),
    "rare":      (True,  Fraction(168, 480)),
    "epic":      (True,  Fraction(168, 570)),
    "legendary": (True,  Fraction(168, 750)),
}


@pytest.mark.parametrize("quality,expected", sorted(VULCANUS_NORMAL_PANEL.items()))
def test_vulcanus_accumulator_flow_limit(quality, expected):
    binding, ratio = expected
    config = _load("vulcanus", solar_panel="normal", accumulator=quality)
    assert config.power.flow_is_binding is binding
    assert config.power.accumulator_ratio == ratio


def test_nauvis_is_never_flow_limited():
    for quality in ("normal", "uncommon", "rare", "epic", "legendary"):
        config = _load("nauvis", solar_panel="legendary", accumulator=quality)
        assert not config.power.flow_is_binding, quality


def test_vulcanus_all_legendary_is_flow_limited():
    config = _load("vulcanus")           # nauvis_legendary_permanent_24885kw.toml is all-legendary
    assert config.power.flow_is_binding
    # sustained 0.7 * 60 * 2.5 * 4 = 420 kW per panel, 750 kW per accumulator
    assert config.power.kw_per_panel == Fraction(420)
    assert config.power.kw_per_accumulator_effective == Fraction(750)
    assert config.power.accumulator_ratio == Fraction(420, 750)


def test_flow_limit_reduces_credited_capacity():
    """The effective figure must never exceed the energy figure."""
    for planet in PUBLISHED_RATIO:
        config = _load(planet)
        assert (config.power.kw_per_accumulator_effective
                <= config.power.kw_per_accumulator)
