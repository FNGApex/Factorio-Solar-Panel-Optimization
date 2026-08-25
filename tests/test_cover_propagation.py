"""Cover propagation refutes a network without searching, and must never lie.

docs/18 had the first step of this argument - a free tile no building can cover
refutes the network - and stopped there. Run to a fixpoint it accounts for
essentially every refusal Stage B produces, in a fraction of the time.

The tests that matter are the ones that guard against a filter which is too
strong: a condition that refuses a network known to pack would hide the answer.
"""

from pathlib import Path

import pytest

from factorio_solar import chart as chartmod
from factorio_solar import config as cfg
from factorio_solar.backends import cpsat

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "config" / "runs"

PACKING = [
    ([(5, 38), (21, 12), (21, 30), (38, 8), (39, 30)],
     [(5, 2), (5, 9), (5, 16), (6, 23), (6, 30),
      (10, 46), (17, 46), (24, 46), (31, 44), (40, 44)]),
    ([(5, 38), (21, 12), (21, 30), (38, 8), (39, 30)],
     [(5, 2), (5, 9), (5, 16), (6, 23), (4, 30),
      (10, 46), (17, 46), (24, 46), (31, 44), (40, 44)]),
    ([(5, 38), (21, 12), (21, 30), (38, 8), (39, 30)],
     [(5, 2), (5, 9), (5, 16), (6, 23), (8, 30),
      (10, 46), (17, 46), (24, 46), (31, 44), (40, 44)]),
]
# Stage A's own output, which Stage B proved cannot host the cell.
REFUTED = ([(8, 8), (8, 40), (37, 44), (40, 8), (42, 22)],
           [(9, 25), (17, 25), (22, 29), (23, 22), (23, 37),
            (23, 47), (25, 5), (25, 14), (30, 30), (34, 24)])


@pytest.fixture
def setup():
    config = cfg.load(RUNS / "nauvis_normal_permanent_target8316kw_stage-a.toml")
    settings = config.network
    cell = chartmod.cell(config, int(settings["panels"]),
                         int(settings["substations"]))
    return config, cell


def _refutes(config, cell, network):
    substations, poles = network
    return cpsat.presolve_refutes(
        config,
        substations=[r * config.cols + c for r, c in substations],
        medium_poles=[r * config.cols + c for r, c in poles],
        panels=cell.panels, accumulators=cell.accumulators)


@pytest.mark.parametrize("index", range(len(PACKING)))
def test_it_never_refuses_a_network_that_packs(setup, index):
    """The only failure mode that would matter. All three must survive."""
    config, cell = setup
    assert not _refutes(config, cell, PACKING[index])


def test_it_refuses_the_network_stage_b_refused(setup):
    config, cell = setup
    assert _refutes(config, cell, REFUTED)


def test_a_refutation_needs_no_search(setup):
    """It is propagation, not solving: the budget can be tiny and still work."""
    config, cell = setup
    substations, poles = REFUTED
    assert cpsat.presolve_refutes(
        config,
        substations=[r * config.cols + c for r, c in substations],
        medium_poles=[r * config.cols + c for r, c in poles],
        panels=cell.panels, accumulators=cell.accumulators, seconds=2.0)
