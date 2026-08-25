"""The video's optimality argument, recreated as a test suite.

`legacy/solar_vs_substation.py` is the closed-form sweep that fixed the
original 8316 kW design: for every (panels, substations) pair it packs in as
many accumulators as the floor still holds, scores the sustained power, and
picks the strongest cell that still leaves bare floor for the pole network.
These tests re-derive that argument from `config/`, assert it reproduces the
legacy numbers exactly, and then run it as a benchmark against what the CP-SAT
solver actually shipped.

Nothing here imports from `legacy/` -- the legacy constants are written out as
literals so a drift in either tree fails loudly rather than cancelling out.
"""

from __future__ import annotations

import json
import sys
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from factorio_solar import config as cfgmod  # noqa: E402
import video_bench  # noqa: E402

RUNS = ROOT / "config" / "runs"
RESULTS = ROOT / "results" / "archive"

# legacy/parameters.py and legacy/solar_vs_substation.py, transcribed.
LEGACY_KW_PER_PANEL = 42.0            # SOLAR_PANEL_POWER * ETA_S = 60 * 0.70
LEGACY_STORAGE_SECONDS = 100.8        # C_ON * DAY_DURATION = 0.24 * 420
LEGACY_KW_PER_ACCUMULATOR = 5000 / 100.8
LEGACY_RATIO = 0.84672
LEGACY_DESIGN = dict(panels=198, accumulators=168, substations=5,
                     medium_poles=10, power_kw=8316.0)


@pytest.fixture(scope="module")
def normal():
    return cfgmod.load(RUNS / "nauvis_normal_permanent_8316kw.toml")


@pytest.fixture(scope="module")
def normal_board(normal):
    return video_bench.build(normal, distributor="substation",
                             panel_window=5, distributor_range=(5, 10))


# --------------------------------------------------------------------------
# 1. the constants the video's arithmetic rests on
# --------------------------------------------------------------------------


def test_power_constants_match_the_legacy_hardcoded_numbers(normal):
    """42 kW a panel and 5000/100.8 kW an accumulator, from sourced data."""
    power = normal.power
    assert float(power.kw_per_panel) == pytest.approx(LEGACY_KW_PER_PANEL)
    assert float(power.kw_per_accumulator_effective) == pytest.approx(
        LEGACY_KW_PER_ACCUMULATOR)
    assert not power.flow_is_binding, (
        "a normal accumulator empties in 5000/300 = 16.7 s, well inside the "
        "100.8 s the cycle asks of it, so energy and not flow is the limit")


def test_accumulator_ratio_is_the_videos_0_84672(normal):
    ratio = normal.power.accumulator_ratio
    assert float(ratio) == pytest.approx(LEGACY_RATIO)
    # exact, not approximate: the sweep decrements integers off it
    assert ratio == Fraction(2646, 3125)


def test_storage_seconds_are_c_on_times_the_day(normal):
    assert float(normal.power.storage_seconds) == pytest.approx(
        LEGACY_STORAGE_SECONDS)


# --------------------------------------------------------------------------
# 2. the sweep reproduces the video's grid cell for cell
# --------------------------------------------------------------------------


@pytest.mark.parametrize("panels,substations,accumulators,power_kw,free", [
    (196, 5, 166, 8232.0, 36),
    (197, 5, 167, 8274.0, 23),
    (198, 5, 168, 8316.0, 10),   # the design
    (198, 8, 167, 8283.7, 2),    # substations start eating accumulators
    (199, 5, 168, 8333.3, 1),    # more power on paper, nowhere to put a pole
    (200, 5, 166, 8234.1, 0),
    (201, 10, 158, 7837.3, 3),
])
def test_cells_match_the_legacy_sweep(normal_board, panels, substations,
                                      accumulators, power_kw, free):
    cell = normal_board.cell(panels, substations)
    assert cell.accumulators == accumulators
    assert float(cell.power_kw) == pytest.approx(power_kw, abs=0.05)
    assert cell.free_tiles == free


def test_the_window_is_the_one_the_video_swept(normal_board):
    """`solar_max = ceil(usable / (9 + 4*ratio))`, five counts below it."""
    assert normal_board.panels == (196, 197, 198, 199, 200, 201)
    assert normal_board.usable_area == 2500 - 16


# --------------------------------------------------------------------------
# 3. the verdict: the feasibility rule is what selects the design
# --------------------------------------------------------------------------


def test_the_feasible_optimum_is_the_8316_design(normal_board):
    winner = normal_board.best(network_tiles=LEGACY_DESIGN["medium_poles"])
    assert winner.panels == LEGACY_DESIGN["panels"]
    assert winner.accumulators == LEGACY_DESIGN["accumulators"]
    assert winner.distributors == LEGACY_DESIGN["substations"]
    assert float(winner.power_kw) == pytest.approx(LEGACY_DESIGN["power_kw"])


def test_the_winners_leftover_is_exactly_the_pole_network(normal_board):
    """10 free tiles, 10 medium poles: the design is an exact cover."""
    winner = normal_board.best(network_tiles=10)
    assert winner.free_tiles == LEGACY_DESIGN["medium_poles"]
    assert winner.tiles_used + winner.free_tiles == normal_board.area


def test_the_paper_ceiling_is_higher_and_unbuildable(normal_board):
    """199 panels score 8333 kW and leave one tile -- no room for a network."""
    paper = normal_board.unconstrained_best()
    assert paper.panels == 199
    assert float(paper.power_kw) == pytest.approx(8333.3, abs=0.05)
    assert paper.free_tiles == 1
    assert not paper.feasible(network_tiles=10)
    assert paper.power_kw > normal_board.best(network_tiles=10).power_kw


def test_the_design_is_panel_bound_not_storage_bound(normal_board):
    """168 accumulators carry 8333 kW; 198 panels only make 8316."""
    winner = normal_board.best(network_tiles=10)
    assert winner.panel_bound
    assert float(normal_board.kw_per_accumulator * winner.accumulators) > (
        float(winner.power_kw))


# --------------------------------------------------------------------------
# 4. benchmark: the same test, applied to the CP-SAT solver's output
# --------------------------------------------------------------------------


BENCHMARK = [
    # run config, solved result, distributor, expected kW, expected gap
    ("nauvis_legendary_permanent_24885kw.toml", "nauvis_legendary_permanent_24885kw.json", 24885.0, 0.0),
    ("nauvis_legendary_replaceable_24990kw.toml", "nauvis_legendary_replaceable_24990kw.json", 24990.0, 10.0),
    ("nauvis_legendary_replaceable_24990kw.toml", "nauvis_legendary_replaceable_25000kw.json", 25000.0, 0.0),
]


@pytest.mark.parametrize("run,result,expected_kw,expected_gap", BENCHMARK)
def test_solver_output_scored_against_the_sweep(run, result, expected_kw,
                                                expected_gap):
    config = cfgmod.load(RUNS / run)
    board = video_bench.build(config, distributor="medium_pole",
                              panel_window=8, distributor_range=(10, 10))
    solution = json.loads((RESULTS / result).read_text())
    verdict = video_bench.score(board, config, solution, network_tiles=0,
                                label=result)
    assert float(verdict.achieved_kw) == pytest.approx(expected_kw)
    assert float(verdict.gap_to_cell) == pytest.approx(0.0), (
        "the solver reached the closed-form ceiling for its own mix")
    assert float(verdict.gap_to_best) == pytest.approx(expected_gap)


def test_the_legendary_sweep_finds_the_25000_kw_ceiling():
    """The video's method, at legendary, derives the 239/80 tile on its own."""
    config = cfgmod.load(RUNS / "nauvis_legendary_replaceable_24990kw.toml")
    board = video_bench.build(config, distributor="medium_pole",
                              panel_window=8, distributor_range=(10, 10))
    winner = board.best(network_tiles=0)
    assert winner.panels == 239
    assert winner.accumulators == 80
    assert float(winner.power_kw) == pytest.approx(25000.0)
    assert not winner.panel_bound, (
        "at the ceiling storage binds, not generation -- which is why 239 is "
        "the last panel count that helps")


def test_legendary_ratio_differs_from_normal():
    """Quality moves the optimum, not just the score: 0.847 -> 0.353."""
    legendary = cfgmod.load(RUNS / "nauvis_legendary_permanent_24885kw.toml")
    assert float(legendary.power.accumulator_ratio) == pytest.approx(0.3528)
    assert legendary.power.accumulator_ratio < Fraction(2646, 3125)
