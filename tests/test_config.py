"""The config layer must reproduce the original hardcoded model exactly."""

import re
from fractions import Fraction
from pathlib import Path

import pytest

from factorio_solar import config as cfg

ROOT = Path(__file__).resolve().parents[1]
NORMAL = ROOT / "config" / "runs" / "nauvis_normal_permanent_8316kw.toml"
LEGENDARY = ROOT / "config" / "runs" / "nauvis_legendary_permanent_24885kw.toml"


@pytest.fixture(scope="module")
def normal():
    return cfg.load(NORMAL)


def test_matches_original_power_constants(normal):
    # objectives.py: SOLAR_PANEL_POWER * ETA_S
    assert normal.power.kw_per_panel == Fraction(42)
    # objectives.py: ACCUMULATOR_CHARGE / DAY_DURATION / C_ON
    assert normal.power.kw_per_accumulator == Fraction(3125, 63)


def test_matches_video_ratio_formula(normal):
    # N_a/N_p = eta*c_on*q_p*D*P / (q_a*C)
    assert normal.power.accumulator_ratio == Fraction(2646, 3125)
    assert round(float(normal.power.accumulator_ratio), 5) == 0.84672


def test_reproduces_the_8316_target(normal):
    assert normal.power.power(panels=198, accumulators=168) == Fraction(8316)
    # 198 panels demand ceil(198 * 0.84672) = 168 accumulators
    needed = normal.power.accumulator_ratio * 198
    assert -(-needed.numerator // needed.denominator) == 168


def test_target_layout_is_an_exact_cover(normal):
    used = normal.exact_cover_area(
        panels=198, accumulators=168, substations=5, medium_poles=10
    )
    assert used == normal.area == 2500


def test_supply_windows_match_original_block_indices(normal):
    # objectives.py used block_indices(i, 8, 9) for substations, (i, 3, 3) for poles
    assert normal.substation.supply_window == (-8, 9)
    assert normal.medium_pole.supply_window == (-3, 3)


def test_integer_objective_is_exact(normal):
    panel, accumulator, scale = normal.power.integer_objective
    assert (panel, accumulator, scale) == (2646, 3125, 63)
    assert Fraction(panel, scale) == normal.power.kw_per_panel
    assert Fraction(accumulator, scale) == normal.power.kw_per_accumulator


def _unverified_game_data(tmp_path):
    """Copy the game data with one value demoted to unverified."""
    data = (ROOT / "config" / "game_data.toml").read_text()
    marker = "eta_bar          = { value = 0.70,  verified = true,"
    assert marker in data, "eta_bar entry moved; update this test"
    data = data.replace(marker, marker.replace("verified = true", "verified = false"))
    path = tmp_path / "game_data.toml"
    path.write_text(data)
    return path


def _run_using(tmp_path, game_data, allow):
    run = (NORMAL.read_text()
           .replace('extends = "../game_data.toml"', f'extends = "{game_data}"')
           )
    run = re.sub(r"allow_unverified = \w+",
                 f"allow_unverified = {str(allow).lower()}", run)
    path = tmp_path / "run.toml"
    path.write_text(run)
    return path


def test_strict_mode_refuses_unverified_data(tmp_path):
    run = _run_using(tmp_path, _unverified_game_data(tmp_path), allow=False)
    with pytest.raises(cfg.ConfigError, match="not verified"):
        cfg.load(run)


def test_unverified_values_are_reported_when_allowed(tmp_path):
    run = _run_using(tmp_path, _unverified_game_data(tmp_path), allow=True)
    loaded = cfg.load(run)
    assert "planet.nauvis.eta_bar" in loaded.unverified


def test_shipped_game_data_is_fully_verified():
    """Every value the shipped runs use must be sourced."""
    for run in ("nauvis_normal_permanent_8316kw.toml", "nauvis_legendary_permanent_24885kw.toml", "nauvis_18x18_legendary_none_3150kw.toml"):
        loaded = cfg.load(ROOT / "config" / "runs" / run)
        assert not loaded.unverified, f"{run} uses unverified data: {loaded.unverified}"


def test_supply_window_parity_is_validated():
    with pytest.raises(cfg.ConfigError, match="parity"):
        cfg.Distributor(
            name="bad", size=2, wire_offset=1.0,
            supply_area=17, wire_reach=18.0, quality="normal",
        ).supply_window


def test_unknown_quality_is_rejected(tmp_path):
    run = (NORMAL.read_text()
           .replace('solar_panel = "normal"', 'solar_panel = "mythic"')
           .replace('extends = "../game_data.toml"',
                    f'extends = "{ROOT / "config" / "game_data.toml"}"'))
    path = tmp_path / "bad.toml"
    path.write_text(run)
    with pytest.raises(cfg.ConfigError, match="mythic"):
        cfg.load(path)


# --- the 50x50 roboport-logistics constraint --------------------------------

CANONICAL = ROOT / "config" / "runs" / "nauvis_legendary_permanent_24885kw.toml"


def test_canonical_run_is_fifty_by_fifty_with_a_central_roboport():
    loaded = cfg.load(CANONICAL)
    assert (loaded.rows, loaded.cols) == (50, 50)
    assert loaded.constraints.get("roboport_logistics") is True
    assert loaded.roboport_positions == ((23, 23),)


@pytest.mark.parametrize("override", [{"grid.rows": 36}, {"grid.cols": 54}])
def test_roboport_logistics_rejects_other_grids(override):
    with pytest.raises(cfg.ConfigError, match="roboport logistic areas"):
        cfg.load(CANONICAL, overrides=override)


def test_a_grid_too_small_for_the_roboport_is_rejected_earlier():
    """18x18 fails on placement before it can fail on the logistics rule."""
    with pytest.raises(cfg.ConfigError, match="outside the grid"):
        cfg.load(CANONICAL, overrides={"grid.rows": 18, "grid.cols": 18})


def test_roboport_logistics_rejects_a_missing_roboport(tmp_path):
    run = CANONICAL.read_text().replace(
        "positions = [[23, 23]]", "positions = []"
    ).replace('extends = "../game_data.toml"',
              f'extends = "{ROOT / "config" / "game_data.toml"}"')
    path = tmp_path / "run.toml"
    path.write_text(run)
    with pytest.raises(cfg.ConfigError, match="exactly one roboport"):
        cfg.load(path)


def test_roboport_logistics_rejects_an_off_centre_roboport(tmp_path):
    run = CANONICAL.read_text().replace(
        "positions = [[23, 23]]", "positions = [[0, 0]]"
    ).replace('extends = "../game_data.toml"',
              f'extends = "{ROOT / "config" / "game_data.toml"}"')
    path = tmp_path / "run.toml"
    path.write_text(run)
    with pytest.raises(cfg.ConfigError, match="centred"):
        cfg.load(path)


def test_a_multiple_of_fifty_needs_one_roboport_per_cell(tmp_path):
    run = CANONICAL.read_text().replace("rows = 50", "rows = 100").replace(
        "positions = [[23, 23]]", "positions = [[23, 23], [73, 23]]"
    ).replace('extends = "../game_data.toml"',
              f'extends = "{ROOT / "config" / "game_data.toml"}"')
    path = tmp_path / "run.toml"
    path.write_text(run)
    loaded = cfg.load(path)
    assert loaded.rows == 100 and len(loaded.roboport_positions) == 2
