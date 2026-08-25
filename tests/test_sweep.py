"""The sweep must plan correctly and fail safely, without solving anything."""

from fractions import Fraction
from pathlib import Path

import pytest

from factorio_solar import config as cfg
from factorio_solar import network as net
from factorio_solar import sweep

ROOT = Path(__file__).resolve().parents[1]
GAME_DATA = ROOT / "config" / "game_data.toml"


# --- scope -----------------------------------------------------------------


def test_fulgora_and_aquilo_are_out_of_scope():
    assert "fulgora" not in sweep.PLANETS
    assert "aquilo" not in sweep.PLANETS
    assert set(sweep.EXCLUDED_PLANETS) == {"fulgora", "aquilo"}


def test_planets_in_scope():
    assert sweep.PLANETS == ("nauvis", "vulcanus", "gleba")


@pytest.mark.parametrize("planet", ["fulgora", "aquilo"])
def test_plan_refuses_an_excluded_planet(planet):
    with pytest.raises(ValueError, match="excluded"):
        sweep.plan(planets=(planet,))


def test_plan_refuses_an_unknown_preset():
    with pytest.raises(ValueError, match="unknown preset"):
        sweep.plan(presets=("mythic_everything",))


def test_plan_covers_every_pair():
    jobs = sweep.plan()
    assert len(jobs) == len(sweep.PLANETS) * len(sweep.PRESETS)
    assert [job.name for job in jobs][:2] == [
        "nauvis_rare_power", "nauvis_all_legendary"
    ]


# --- presets ---------------------------------------------------------------


def test_rare_preset_is_rare_power_and_normal_infrastructure():
    preset = sweep.PRESETS["rare_power"]
    assert preset["solar_panel"] == preset["accumulator"] == "rare"
    assert preset["substation"] == preset["medium_pole"] == "normal"
    assert preset["roboport"] == "normal"


def test_legendary_preset_is_uniformly_legendary():
    assert set(sweep.PRESETS["all_legendary"].values()) == {"legendary"}


def test_every_preset_names_every_entity():
    for name, preset in sweep.PRESETS.items():
        assert set(preset) == set(sweep.ENTITIES), name


# --- generated configs -----------------------------------------------------


@pytest.fixture
def nauvis_config(tmp_path):
    job = sweep.Job("nauvis", "rare_power")
    path = sweep.write_config(job, tmp_path, game_data=GAME_DATA)
    return cfg.load(path)


def test_generated_config_is_loadable_and_canonical(nauvis_config):
    assert nauvis_config.planet == "nauvis"
    assert (nauvis_config.rows, nauvis_config.cols) == (50, 50)
    assert nauvis_config.constraints["roboport_logistics"] is True
    assert nauvis_config.roboport_positions == ((23, 23),)
    assert not nauvis_config.unverified


def test_generated_config_applies_the_preset(nauvis_config):
    assert nauvis_config.qualities["solar_panel"] == "rare"
    assert nauvis_config.qualities["accumulator"] == "rare"
    assert nauvis_config.qualities["substation"] == "normal"


def test_rare_ratio_is_normal_scaled_by_the_two_multipliers(nauvis_config):
    # panel output x1.6 (default), accumulator capacity x3.0 -> ratio x 1.6/3
    assert nauvis_config.power.accumulator_ratio == Fraction(2646, 3125) * Fraction(16, 30)


def test_a_job_can_be_rerun_standalone(tmp_path):
    """Each generated TOML must stand on its own, not depend on the sweep."""
    job = sweep.Job("nauvis", "all_legendary")
    path = sweep.write_config(job, tmp_path, game_data=GAME_DATA)
    assert cfg.load(path).qualities["medium_pole"] == "legendary"


# --- network selection adapts to quality -----------------------------------


def test_cover_picks_the_cheaper_distributor(tmp_path):
    chosen = {}
    for preset in ("rare_power", "all_legendary"):
        path = sweep.write_config(sweep.Job("nauvis", preset), tmp_path,
                                  game_data=GAME_DATA)
        substations, poles = net.build(cfg.load(path))
        chosen[preset] = "substation" if substations else "medium_pole"
    # normal-quality poles reach only 7 (64 of them, 64 tiles), so 10
    # substations at 40 tiles win; legendary poles reach 17 for one tile each.
    assert chosen["rare_power"] == "substation"
    assert chosen["all_legendary"] == "medium_pole"


def test_even_positions_never_leaves_too_wide_a_gap():
    for length in (36, 50, 54, 100):
        for pitch in range(2, 30):
            positions = net.even_positions(length, pitch)
            gaps = [
                (positions[(i + 1) % len(positions)] - positions[i]) % length
                for i in range(len(positions))
            ]
            assert max(gaps) <= pitch, (length, pitch, positions)
            assert len(positions) == -(-length // pitch)


# --- failure handling ------------------------------------------------------


def test_unverified_planet_is_skipped_not_crashed(tmp_path):
    """A planet whose data is not confirmed must be skipped, never invented."""
    data = GAME_DATA.read_text().replace(
        'day_duration_s   = { value = 90.0, verified = true,',
        'day_duration_s   = { value = 90.0, verified = false,',
    )
    demoted = tmp_path / "game_data.toml"
    demoted.write_text(data)
    job = sweep.Job("vulcanus", "all_legendary")
    path = sweep.write_config(job, tmp_path, game_data=demoted)
    outcome = sweep.execute(job, path, tmp_path, dry_run=True,
                            workers=None, seconds=None)
    assert outcome.status == "skipped"
    assert "not verified" in outcome.detail


def test_dry_run_plans_without_solving(tmp_path):
    job = sweep.Job("nauvis", "all_legendary")
    path = sweep.write_config(job, tmp_path, game_data=GAME_DATA)
    outcome = sweep.execute(job, path, tmp_path, dry_run=True,
                            workers=None, seconds=None)
    assert outcome.status == "planned"
    assert outcome.power_kw == 0.0
    assert not (tmp_path / f"{job.name}.json").exists()
    assert not (tmp_path / f"{job.name}.txt").exists()


def test_full_dry_sweep_reports_every_job(tmp_path):
    outcomes = sweep.run(tmp_path, game_data=GAME_DATA, dry_run=True)
    assert len(outcomes) == 6
    assert all(outcome.status == "planned" for outcome in outcomes), [
        (o.job.name, o.status, o.detail) for o in outcomes
    ]
    assert (tmp_path / "summary.md").exists()


def test_report_renders_all_rows(tmp_path):
    outcomes = sweep.run(tmp_path, game_data=GAME_DATA, dry_run=True)
    text = sweep.report(outcomes)
    assert text.count("\n") == len(outcomes) + 1   # header + separator + rows
    for planet in sweep.PLANETS:
        assert planet in text


# --- standalone (non-wrapped) electric coverage -----------------------------
#
# Regression: a lattice at {0,17,34} is valid on the torus but leaves columns
# 43-49 of a single placed tile unpowered until a neighbour is built. Observed
# in game as unpowered panels along the right and bottom edges.

CANON = ROOT / "config" / "runs" / "nauvis_legendary_permanent_24885kw.toml"


def test_canonical_tile_is_powered_without_a_neighbour():
    config = cfg.load(CANON)
    substations, poles = net.build(config)
    assert net.unpowered_tiles(config, substations, poles, wrap=False) == []


def test_canonical_tile_is_also_powered_on_the_torus():
    config = cfg.load(CANON)
    substations, poles = net.build(config)
    assert net.unpowered_tiles(config, substations, poles, wrap=True) == []


def test_the_old_wrapped_lattice_is_what_broke_in_game():
    """Documents the bug: the torus-only lattice leaves a standalone tile dark."""
    config = cfg.load(CANON)
    poles = tuple(config.index(r, c) for r in (0, 17, 34) for c in (0, 17, 34))
    missing = net.unpowered_tiles(config, (), poles, wrap=False)
    assert missing, "expected the wrapped lattice to leave tiles unpowered"
    columns = {config.coordinate(tile)[1] for tile in missing}
    assert columns >= {43, 44, 45, 46, 47, 48, 49}
    # ...yet it is perfectly valid once the neighbours exist
    assert net.unpowered_tiles(config, (), poles, wrap=True) == []


@pytest.mark.parametrize("preset", sorted(sweep.PRESETS))
def test_every_sweep_job_is_self_contained(tmp_path, preset):
    for planet in sweep.PLANETS:
        path = sweep.write_config(sweep.Job(planet, preset), tmp_path,
                                  game_data=GAME_DATA)
        config = cfg.load(path)
        substations, poles = net.build(config)
        assert net.unpowered_tiles(config, substations, poles, wrap=False) == [], \
            f"{planet}/{preset} leaves tiles unpowered when placed alone"


def test_contained_positions_cover_the_axis_without_wrapping():
    for length in (36, 50, 54, 100):
        for width in range(2, 30):
            lo = -(width // 2)
            hi = lo + width - 1
            positions = net.contained_positions(length, lo, hi)
            covered = set()
            for position in positions:
                covered |= {t for t in range(position + lo, position + hi + 1)
                            if 0 <= t < length}
            assert covered == set(range(length)), (length, width, positions)
            assert len(positions) == -(-length // width)


# --- the network must never overlap a fixed building ------------------------
#
# Regression: a 3x3 product grid of poles on a 50-tile axis pins its middle
# pole to 24 or 25, which is inside a roboport spanning 23..26. The blueprint
# then contained a medium electric pole sitting in the roboport.


def test_network_never_overlaps_the_roboport():
    config = cfg.load(CANON)
    substations, poles = net.build(config)
    reserved = net.reserved_tiles(config)
    for root in poles:
        assert root not in reserved, config.coordinate(root)


def test_overlap_is_rejected_loudly(tmp_path):
    config = cfg.load(CANON)
    colliding = (config.index(25, 25),)
    with pytest.raises(net.NetworkError, match="overlaps a fixed building"):
        net._reject_overlaps(config, (), colliding)


def test_a_three_pole_lattice_is_impossible_with_a_centred_roboport():
    """The collision is forced by arithmetic, not bad luck."""
    config = cfg.load(CANON)
    reserved = {config.coordinate(t) for t in net.reserved_tiles(config)}
    # a - 8 <= 0 and c + 8 >= 49 force the middle pole to 24 or 25
    for middle in (24, 25):
        assert (middle, middle) in reserved


def test_minimum_cover_needs_ten_poles_not_nine():
    config = cfg.load(CANON)
    _, poles = net.build(config)
    assert len(poles) == 10


def test_cover_is_complete_standalone_and_avoids_fixed_buildings():
    config = cfg.load(CANON)
    substations, poles = net.build(config)
    assert net.unpowered_tiles(config, substations, poles, wrap=False) == []
    assert not set(poles) & net.reserved_tiles(config)


def test_the_extra_pole_costs_no_power():
    """237 panels still bind, so 10 poles yields the same 24885 kW as 9."""
    config = cfg.load(CANON)
    usable = 2500 - 10 - config.roboport.size ** 2
    assert 9 * 237 + 4 * 84 <= usable
    assert config.power.power(panels=237, accumulators=84) == 24885
