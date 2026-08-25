"""The design chart must reproduce the video's own worked examples.

Both are stated in the transcript with all their numbers, and they pin down
different halves of the model: the first fixes the roboport CREDIT (the
roboport counted as four accumulators), the second fixes the permanent case.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from factorio_solar import config as cfgmod
from factorio_solar.chart import (Verdict, cell, chart, panel_window,
                                  substation_window, viable)

RUNS = Path(__file__).resolve().parent.parent / "config" / "runs"


@pytest.fixture(scope="module")
def permanent():
    """Permanent roboport: it occupies 16 tiles and stores nothing."""
    return cfgmod.load(RUNS / "nauvis_normal_permanent_8316kw.toml")


@pytest.fixture(scope="module")
def replaced(tmp_path_factory):
    """Roboport pulled after construction and refilled with 4 accumulators."""
    source = (RUNS / "nauvis_normal_permanent_8316kw.toml").read_text()
    source = source.replace("extends = \"../game_data.toml\"",
                            f"extends = \"{RUNS.parent / 'game_data.toml'}\"")
    source = source.replace("[roboports]",
                            "[roboports]\naccumulator_substitution = 4.0")
    path = tmp_path_factory.mktemp("chart") / "replaced.toml"
    path.write_text(source)
    return cfgmod.load(path)


def test_transcript_example_198_panels_8_substations(replaced):
    """"198 panels and reserved space for eight substations" -> 168
    accumulators and 14 spare, "making up for the robot port with four of
    those accumulators"."""
    got = cell(replaced, panels=198, substations=8)
    assert got.credited_accumulators == 168
    assert got.accumulators == 164          # 168 credited minus the roboport's 4
    assert got.spare_tiles == 14


def test_transcript_example_8316_easy_cell(replaced):
    """"nine substations are more than enough ... we have 10 tiles to spare"."""
    got = cell(replaced, panels=198, substations=9)
    assert got.spare_tiles == 10
    assert got.verdict is Verdict.DOABLE
    assert float(got.power_kw) == pytest.approx(8316.0)


def test_transcript_example_8316_hard_cell(permanent):
    """"that last one requires a five substation, 10 medium pole grid, which is
    really pushing the limits" - the shipped permanent-roboport tile."""
    got = cell(permanent, panels=198, substations=5)
    assert got.accumulators == 168
    assert got.spare_tiles == 10            # exactly the 10 medium poles
    assert got.network_tiles == 30          # an OUTPUT: 5*4 + 10
    assert float(got.power_kw) == pytest.approx(8316.0)


def test_five_is_the_most_substations_that_still_leaves_ten_spare(permanent):
    """Why 5 and not 4 or 6: the largest count keeping the >=10 spare rule."""
    spare = {s: cell(permanent, 198, s).spare_tiles for s in range(0, 8)}
    assert spare == {0: 30, 1: 26, 2: 22, 3: 18, 4: 14, 5: 10, 6: 6, 7: 2}
    ten_or_more = [s for s, n in spare.items() if n >= 10]
    assert max(ten_or_more) == 5


def test_network_tiles_are_an_output_not_an_input(permanent):
    """30 is what 198 panels and 168 accumulators leave, nothing more."""
    got = cell(permanent, panels=198, substations=5)
    roboport = 16
    assert got.network_tiles == (
        permanent.area - 9 * got.panels - 4 * got.accumulators - roboport)


def test_one_spare_tile_is_proven_impossible(permanent):
    """The four-colour parity argument: D - A = 1/3 has no integer solution.

    At 199 panels a five-substation network leaves exactly one tile, so the
    cheapest route to 8333 kW is closed off by the theorem, not by a solver.
    """
    got = cell(permanent, panels=199, substations=5)
    assert got.spare_tiles == 1
    assert got.verdict is Verdict.IMPOSSIBLE


def test_the_author_charted_5_to_10_substations(permanent):
    """legacy/solar_vs_substation.py: substation_min, substation_max = 5, 10."""
    assert substation_window(permanent) == range(5, 11)


def test_the_reach_bounds_replace_the_substation_floor(permanent):
    """The chart used to need the author's >=5 substation floor to stay honest.

    At zero substations, 199 panels and 169 accumulators leave 17 spare tiles
    and the arithmetic reports 8358 kW - for a network of 17 medium poles and
    nothing else, which cannot reach the whole tile. The floor was a heuristic
    that hid that cell.

    The reach bounds refute it outright now, so the chart is honest over the
    full substation axis rather than only over the author's window. 17 tiles is
    below the 21-tile area floor.
    """
    zero_substations = cell(permanent, 199, 0)
    assert zero_substations.spare_tiles == 17
    assert zero_substations.verdict is Verdict.IMPOSSIBLE_REACH

    unbounded = viable(chart(permanent, range(196, 201), range(0, 11)))
    assert float(unbounded[0].power_kw) == pytest.approx(8316.0)

    charted = viable(chart(permanent, range(196, 201),
                           substation_window(permanent)))
    assert float(charted[0].power_kw) == pytest.approx(8316.0)
    assert charted[0].substations == 5


def test_the_two_routes_above_8316(replaced):
    """"the only two potential improvements are 8,333 or 8,358 kW"."""
    top = viable(chart(replaced, range(196, 201), substation_window(replaced)))
    assert float(top[0].power_kw) == pytest.approx(8358.0)


def test_verdict_thresholds(permanent):
    """The spare-tile thresholds, on cells the reach bounds do not refute.

    A cell can fail both a threshold and a bound; where it does, the bound wins
    because it is a proof and the threshold is the author's rule of thumb. The
    thresholds themselves are unchanged, so this reads them off cells that
    clear the bounds.
    """
    spare_to_verdict = {}
    for c in chart(permanent, panel_window(permanent), range(0, 10)):
        if c.verdict is Verdict.IMPOSSIBLE_REACH:
            continue
        spare_to_verdict.setdefault(c.spare_tiles, c.verdict)
    assert spare_to_verdict[1] is Verdict.IMPOSSIBLE
    assert spare_to_verdict[6] is Verdict.TIGHT
    assert spare_to_verdict[14] is Verdict.DOABLE

    # 3 spare tiles is a red herring only where the network can reach at all
    red_herrings = [c for c in chart(permanent, panel_window(permanent),
                                     range(0, 10))
                    if c.spare_tiles == 3]
    assert red_herrings
    assert all(c.verdict in (Verdict.RED_HERRING, Verdict.IMPOSSIBLE_REACH)
               for c in red_herrings)
