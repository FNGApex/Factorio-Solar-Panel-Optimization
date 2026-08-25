"""The colour cut is a theorem, so it is tested as one.

docs/02-model.md 2.7 derives a condition on where the medium poles sit that
every exact cover must satisfy. These tests pin three things: that it accepts
the networks we have proofs for, that it refutes the one Stage B refuted, and
that the two cheap modulo constraints are equivalent to solving the whole 4x4
system exactly.
"""

from fractions import Fraction
from pathlib import Path

import pytest

from factorio_solar import config as cfg
from factorio_solar import network as net

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "config" / "runs"

# The solar panel's colour contribution matrix (docs/02-model.md 2.7).
SOLAR = [[4, 2, 2, 1],
         [2, 4, 1, 2],
         [2, 1, 4, 2],
         [1, 2, 2, 4]]

# Decoded from the published blueprints by tools/verify_legacy_tile.py.
LEGACY_8316_POLES = [(5, 2), (5, 9), (5, 16), (6, 23), (6, 30),
                     (10, 46), (17, 46), (24, 46), (31, 44), (40, 44)]
LEGACY_8358_POLES = [(22, 37), (24, 45), (38, 23), (42, 15), (45, 24)]
# The network Stage A produced for cell (198p, 5s), which Stage B then proved
# could not exceed 8255.9 kW against the cell's 8316.
REFUTED_STAGE_A_POLES = [(9, 25), (17, 25), (22, 29), (23, 22), (23, 37),
                         (23, 47), (25, 5), (25, 14), (30, 30), (34, 24)]


@pytest.fixture
def config():
    return cfg.load(RUNS / "nauvis_normal_permanent_8316kw.toml")


def _pattern(config, coordinates):
    """Row-major index is how the rest of the package addresses a tile."""
    roots = [r * config.cols + c for r, c in coordinates]
    return net.colour_pattern(config, roots)


def test_colour_of_a_tile():
    assert net.tile_colour(0, 0) == 0
    assert net.tile_colour(0, 1) == 1
    assert net.tile_colour(1, 0) == 2
    assert net.tile_colour(1, 1) == 3


def test_both_proven_networks_are_admitted(config):
    """Neither legacy tile may be excluded - both are proven optimal."""
    for name, poles in (("8316", LEGACY_8316_POLES),
                        ("8358", LEGACY_8358_POLES)):
        pattern = _pattern(config, poles)
        assert net.admits_colour_completion(pattern), f"{name} rejected"


def test_the_legacy_8316_pattern_is_the_measured_one(config):
    assert _pattern(config, LEGACY_8316_POLES) == (4, 1, 4, 1)
    assert _pattern(config, LEGACY_8358_POLES) == (0, 4, 1, 0)


def test_the_refuted_stage_a_network_is_rejected(config):
    """The one network we have a Stage B refutation for must fail the cut.

    This is the whole point of the rule: it costs two integer witnesses and it
    would have thrown this network out before the oracle ever ran.
    """
    pattern = _pattern(config, REFUTED_STAGE_A_POLES)
    assert pattern == (2, 1, 2, 5)
    assert not net.admits_colour_completion(pattern)


def _exact_completion_exists(pattern, panels, poles):
    """Solve the 4x4 system in exact arithmetic; nonnegative integers only."""
    total = 9 * panels + poles
    if total % 4:
        return False
    share = total // 4
    rows = [[Fraction(v) for v in row] + [Fraction(share - pattern[i])]
            for i, row in enumerate(SOLAR)]
    for col in range(4):
        pivot = next((r for r in range(col, 4) if rows[r][col] != 0), None)
        if pivot is None:
            return False
        rows[col], rows[pivot] = rows[pivot], rows[col]
        scale = rows[col][col]
        rows[col] = [v / scale for v in rows[col]]
        for r in range(4):
            if r != col and rows[r][col] != 0:
                factor = rows[r][col]
                rows[r] = [v - factor * w for v, w in zip(rows[r], rows[col])]
    solution = [rows[i][4] for i in range(4)]
    return all(v.denominator == 1 and v >= 0 for v in solution)


def test_the_modulo_pair_equals_the_full_system():
    """Every one of the 286 ten-pole patterns, both ways, must agree.

    If the cheap test ever diverged from the exact one it would either admit
    an impossible network (harmless, Stage B catches it) or exclude a possible
    one (fatal - it could hide the answer).
    """
    patterns = [(m0, m1, m2, 10 - m0 - m1 - m2)
                for m0 in range(11) for m1 in range(11 - m0)
                for m2 in range(11 - m0 - m1)]
    assert len(patterns) == 286
    cheap = [p for p in patterns if net.admits_colour_completion(p)]
    exact = [p for p in patterns if _exact_completion_exists(p, 198, 10)]
    assert cheap == exact
    assert len(cheap) == 30          # 10.5% of the space survives


def test_the_cut_holds_for_a_different_pole_count():
    """The derivation never mentions the panel count, so neither may the test.

    The 8358 tile spends 5 poles against the 8316 tile's 10.
    """
    patterns = [(m0, m1, m2, 5 - m0 - m1 - m2)
                for m0 in range(6) for m1 in range(6 - m0)
                for m2 in range(6 - m0 - m1)]
    cheap = [p for p in patterns if net.admits_colour_completion(p)]
    exact = [p for p in patterns if _exact_completion_exists(p, 199, 5)]
    assert cheap == exact
