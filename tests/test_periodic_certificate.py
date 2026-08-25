"""A tile that works alone is not the same as a tile that works in a field.

`periodic_certificate` answers the second question. Torus connectivity says the
distributors form one network INSIDE the tile; the certificate says the copies
join up when the tile is repeated. These tests pin the distinction against the
three networks the project holds proofs for.
"""

import json
from pathlib import Path

import pytest

from factorio_solar import config as cfg
from factorio_solar import network as net

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "config" / "runs"

LEGACY_8316 = (
    [(5, 38), (21, 12), (21, 30), (38, 8), (39, 30)],
    [(5, 2), (5, 9), (5, 16), (6, 23), (6, 30),
     (10, 46), (17, 46), (24, 46), (31, 44), (40, 44)],
)
LEGACY_8358 = (
    [(7, 22), (8, 8), (8, 40), (22, 8), (22, 29), (36, 36), (40, 8)],
    [(22, 37), (24, 45), (38, 23), (42, 15), (45, 24)],
)
# Stage A's own output for cell (198p, 5s). Torus-connected, passed every rule
# Stage A could state, and Stage B then capped it at 8255.9 kW.
STAGE_A = (
    [(8, 8), (8, 40), (37, 44), (40, 8), (42, 22)],
    [(9, 25), (17, 25), (22, 29), (23, 22), (23, 37),
     (23, 47), (25, 5), (25, 14), (30, 30), (34, 24)],
)


@pytest.fixture
def config():
    return cfg.load(RUNS / "nauvis_normal_permanent_8316kw.toml")


def _picked(config, network):
    substations, poles = network
    return ([(r * config.cols + c, config.substation) for r, c in substations]
            + [(r * config.cols + c, config.medium_pole) for r, c in poles])


@pytest.mark.parametrize("name,network", [("8316", LEGACY_8316),
                                          ("8358", LEGACY_8358)])
def test_both_legacy_tiles_stay_one_network_when_repeated(config, name, network):
    certificate = net.periodic_certificate(config, _picked(config, network))
    assert certificate["components"] == 1
    assert certificate["winding_rank"] == 2
    assert certificate["lattice_index"] == 1
    assert certificate["one_network"]


def test_the_stage_a_network_is_torus_connected_but_does_not_tile(config):
    """The measured failure: connected here, a field of islands out there."""
    picked = _picked(config, STAGE_A)
    certificate = net.periodic_certificate(config, picked)
    assert certificate["components"] == 1        # passes the old test
    assert certificate["winding_rank"] == 0      # and fails the real one
    assert not certificate["one_network"]


def test_the_stage_a_network_matches_the_saved_run(config):
    """Guard the fixture against drifting from the artefact it came from."""
    saved = ROOT / "results" / "nauvis_normal_permanent_target8316kw_stage-a.json"
    if not saved.exists():
        pytest.skip("results/ is gitignored; nothing to compare against")
    data = json.loads(saved.read_text())
    assert [tuple(x) for x in data["substations"]] == STAGE_A[0]
    assert [tuple(x) for x in data["medium_poles"]] == STAGE_A[1]


def test_winding_lattice_reads_the_index_off_pairwise_determinants():
    assert net.winding_lattice([]) == (0, None)
    assert net.winding_lattice([(1, 0)]) == (1, None)
    assert net.winding_lattice([(2, 0), (4, 0)]) == (1, None)
    assert net.winding_lattice([(1, 0), (0, 1)]) == (2, 1)
    # both axes bridged, but only every second copy joins
    assert net.winding_lattice([(2, 0), (0, 1)]) == (2, 2)
    assert net.winding_lattice([(2, 0), (0, 2), (1, 1)]) == (2, 2)
