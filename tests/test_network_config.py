"""The [network] section must reach the solver it configures.

These tests solve nothing. They patch the Stage A entry points and assert the
keyword actually arrives, because the failure mode they guard against is
silent: a key that never leaves ``build()`` reads as configured and changes
nothing. ``max_depth`` did exactly that - hop-indexed connectivity was
unreachable from a config file while the TOML said otherwise.
"""

from pathlib import Path

import pytest

from factorio_solar import config as cfg
from factorio_solar import network as net

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "config" / "runs"


def _reach_config(extra):
    """A minimal reach-mode run, written next to the real ones.

    It has to live under ``config/runs`` because ``extends`` is resolved
    relative to the file.
    """
    source = (RUNS / "nauvis_normal_permanent_target8316kw_stage-a.toml").read_text()
    head, _, _ = source.partition("[network]")
    path = RUNS / ".test_reach.toml"
    path.write_text(head + "[network]\nmode = \"reach\"\n" + extra)
    try:
        yield cfg.load(path)
    finally:
        path.unlink()


@pytest.fixture
def chart_cell_config():
    yield from _reach_config("panels = 198\nsubstations = 5\nmax_depth = 8\n")


@pytest.fixture
def chart_cell_default():
    yield from _reach_config("panels = 198\nsubstations = 5\n")


@pytest.fixture
def budget_config():
    yield from _reach_config("budget = 31\nmax_depth = 6\n")


def _capture(monkeypatch, name):
    seen = {}

    def fake(config, **kwargs):
        seen.update(kwargs)
        return ((0,), (1,))

    monkeypatch.setattr(net, name, fake)
    return seen


def test_chart_cell_passes_max_depth(monkeypatch, chart_cell_config):
    seen = _capture(monkeypatch, "placement_cover")
    net.build(chart_cell_config)
    assert seen["max_depth"] == 8


def test_chart_cell_defaults_to_lazy_cuts(monkeypatch, chart_cell_default):
    """No key means the lazy-cut encoding, which is what 0 selects."""
    seen = _capture(monkeypatch, "placement_cover")
    net.build(chart_cell_default)
    assert seen["max_depth"] == 0


def test_budget_sweep_passes_max_depth(monkeypatch, budget_config):
    seen = _capture(monkeypatch, "sweep_placement_cover")
    net.build(budget_config)
    assert seen["max_depth"] == 6


def test_sweep_forwards_max_depth(monkeypatch, budget_config):
    """The sweep tries several compositions; each solve must carry the key."""
    seen = _capture(monkeypatch, "placement_cover")
    net.sweep_placement_cover(budget_config, budget=31, max_depth=6)
    assert seen["max_depth"] == 6


# --- every shipped run must be able to build its network -------------------

def _buildable_runs():
    """Every run config except the ones whose network is a CP-SAT search.

    ``reach`` runs are excluded because building them means solving Stage A,
    which takes minutes to hours. Everything else is a lookup or a small cover
    and belongs in the suite.
    """
    for path in sorted(RUNS.glob("*.toml")):
        config = cfg.load(path)
        if config.network.get("mode") != "reach":
            yield path.name


@pytest.mark.parametrize("name", list(_buildable_runs()))
def test_run_config_builds_its_network(name):
    """`nauvis_normal_permanent_8316kw.toml` shipped for months with a network that could not build.

    Nothing caught it: the tests that load this config only read `config.power`
    and never reach `network.build()`. This is that missing assertion.
    """
    substations, poles = net.build(cfg.load(RUNS / name))
    assert substations or poles


def test_nauvis_normal_permanent_8316kw_is_the_original_network():
    """The baseline must carry the decoded 8316 tile's own network.

    Coordinates come from tools/verify_legacy_tile.py over
    legacy/blueprints/nauvis_normal_permanent_8316kw.txt.
    """
    config = cfg.load(RUNS / "nauvis_normal_permanent_8316kw.toml")
    substations, poles = net.build(config)
    assert len(substations) == 5 and len(poles) == 10
    # 30 tiles is what 198 panels + 168 accumulators + the roboport leave over
    assert len(substations) * config.substation.size ** 2 + len(poles) == 30
