"""The solar array design chart, from the original video's methodology.

Before any solver runs, the whole design space collapses to a small table. Its
two axes are **solar panels and substations**; everything else is derived:

    accumulators   from the perfect ratio
    spare tiles    whatever is left after panels, accumulators, substations
                   and the roboport have taken their tiles
    medium poles   placed INTO the spare tiles

The author's own words for the derivation:

    "the number of panels and the number of substations we can use our formulas
     to compute the optimal number of accumulators for each case and the
     available spare tiles if any which could be potentially used to place
     medium poles to help substations or just left as empty"

Two consequences that are easy to get backwards, and which this module exists
to make impossible to get backwards:

* **The network tile count is an output, not an input.** It equals
  ``area - 9*panels - 4*accumulators - roboport``. Asking a solver for "a
  30-tile network" inverts the derivation - 30 is simply what 198 panels and
  168 accumulators leave behind.
* **Substations and medium poles are not interchangeable at 4:1.** The
  substation count is a chart axis and carries coverage and the long-range
  connectivity that makes a network tileable; poles are 1x1 filler that
  "help substations". Trading all five substations for twenty more poles is a
  different cell, not the same cell rearranged.

Feasibility is judged on **spare tiles**, not on network size. One of the three
rules is a theorem, the other two are the author's heuristics, and they are
labelled as such in :class:`Verdict`.

Reproduces both worked examples in the transcript exactly - see
``tests/test_chart.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from math import ceil


class Verdict(str, Enum):
    """How likely a chart cell is to survive contact with a real packing."""

    DOABLE = "doable"
    """>= 10 spare tiles. "basically guaranteed to be doable in some way or
    another." Heuristic."""

    TIGHT = "tight"
    """5..9 spare tiles. Between the author's two stated thresholds; buildable
    but not promised. Heuristic."""

    RED_HERRING = "red herring"
    """2..4 spare tiles. "when we get below five, some configurations displayed
    here might be just red herrings which cannot exist in practice."
    Heuristic."""

    IMPOSSIBLE_REACH = "impossible (reach bound)"
    """Fewer network tiles than the reach rule can possibly need. PROVEN, not
    guessed - see ``reach_floor``."""

    IMPOSSIBLE = "impossible (parity)"
    """Exactly 1 spare tile. PROVEN, not guessed: colour the grid in a repeating
    4-colour pattern. Accumulators, substations and roboports have even (2x2 or
    4x4) footprints and are four-way parity neutral. A single leftover 1x1 tile
    - pole or bare ground - shifts one colour by one, and the solar panels would
    have to cancel that. Writing the four colour-count equations and
    differencing gives ``D - A = 1/3``, which no two integers satisfy. Holds for
    any even-sided square grid, so for 50x50."""

    NO_FIT = "does not fit"
    """Negative spare: the pieces cannot even be counted into the area."""


@dataclass(frozen=True)
class Cell:
    """One (panels, substations) square of the design chart."""

    panels: int
    substations: int
    accumulators: int
    """Physically placed accumulators."""
    credited_accumulators: int
    """``accumulators`` plus whatever the roboport is credited as."""
    spare_tiles: int
    """Left over once panels, accumulators, substations and the roboport are
    placed. These are the tiles medium poles have to come out of."""
    network_tiles: int
    """Tiles the electric network ends up occupying: substations plus every
    spare tile spent on a pole. An OUTPUT of the cell, never an input."""
    power_kw: Fraction
    verdict: Verdict

    @property
    def max_medium_poles(self) -> int:
        """Poles fit in the spare tiles, one tile each."""
        return self.spare_tiles

    @property
    def panel_bound(self) -> bool:
        return self.verdict is not Verdict.NO_FIT and self._panel_bound

    _panel_bound: bool = True

    def describe(self) -> str:
        return (
            f"{self.panels}p {self.substations}s -> {self.accumulators}a "
            f"({self.credited_accumulators} credited), {self.spare_tiles} spare "
            f"-> {float(self.power_kw):.1f} kW  [{self.verdict.value}]"
        )


def reach_floor(config) -> int:
    """The fewest network tiles that could possibly satisfy the reach rule.

    Every tile must lie in some distributor's placement window, so the windows
    must cover the whole tile. A union is never larger than the sum, which
    gives a bound that needs no search:

        network_tiles * (best coverage per tile spent)  >=  area

    The striking part is that both distributors buy exactly the same coverage
    per tile spent on this grid. A substation occupies 4 tiles and reaches a
    22x22 window - 484/4 = 121 per tile - and a medium pole occupies 1 tile and
    reaches 11x11 - 121/1 = 121. So the bound does not depend on the
    composition at all, only on the tile count:

        50x50:  ceil(2500 / 121) = 21 network tiles

    It refutes the two best-looking cells above the author's answer. At normal
    quality with a replaced roboport, 200 panels at 4 or 5 substations leave 20
    network tiles - one short of the floor - so the 8400 kW those cells advertise
    is unreachable, proven rather than guessed.

    It does NOT refute the whole row. 200 panels at 6 substations leaves 24
    tiles, clears the floor, and is worth 8382.9 kW - above the 8358 the author
    published. The author's own heuristic calls that a red herring for having
    fewer than five spare tiles; the heuristic is not a proof.

    Necessary, not sufficient: it counts area and ignores where the windows
    actually fall.
    """
    from .network import placement_window

    best = 0
    for spec in (config.substation, config.medium_pole):
        low, high = placement_window(config, spec)
        window = (high - low + 1) ** 2
        best = max(best, window / spec.size ** 2)
    return ceil(config.area / best)


def axis_span_floor(config) -> int:
    """The total window width the reach rule needs, summed over distributors.

    Sharper than ``reach_floor``, and it comes from looking at one row at a
    time instead of at the whole area.

    Fix a row. The distributors whose placement window spans that row must
    between them cover all of its columns, and a distributor with a window of
    side w covers exactly w columns of it. The widest window on this grid is 22
    against 50 columns, so no two distributors can finish a row: at least
    ``ceil(cols / w_max)`` of them must span every row.

    Count the (row, distributor) incidences both ways. A distributor with a
    window of side w spans w rows, so the incidences available are the sum of
    the widths; the incidences required are ``rows * ceil(cols / w_max)``.
    Hence

        sum of window widths  >=  rows * ceil(cols / w_max)

    On 50x50 that is 150, and it is what kills the last cell standing above the
    published answer. 200 panels at 6 substations clears the area bound with 24
    tiles, but 6 windows of width 22 supply only 132 incidences against 150
    required - so six substations cannot cover the tile no matter where they
    are put, and the 8382.9 kW that cell advertises is unreachable.

    Necessary, not sufficient: it still ignores where the windows fall.
    """
    from .network import placement_window

    widths = []
    for spec in (config.substation, config.medium_pole):
        low, high = placement_window(config, spec)
        widths.append(high - low + 1)
    widest = max(widths)
    return max(config.rows * ceil(config.cols / widest),
               config.cols * ceil(config.rows / widest))


def window_span(config, substations: int, poles: int) -> int:
    """Total window width the given composition supplies."""
    from .network import placement_window

    total = 0
    for count, spec in ((substations, config.substation),
                        (poles, config.medium_pole)):
        low, high = placement_window(config, spec)
        total += count * (high - low + 1)
    return total


def _verdict(spare: int) -> Verdict:
    if spare < 0:
        return Verdict.NO_FIT
    if spare == 1:
        return Verdict.IMPOSSIBLE
    if spare >= 10:
        return Verdict.DOABLE
    if spare >= 5:
        return Verdict.TIGHT
    return Verdict.RED_HERRING


def _full_verdict(config, substations: int, spare: int,
                  network_tiles: int) -> Verdict:
    """The spare-tile verdict, then the reach bounds.

    Order matters only for reporting. A cell can fail the parity theorem AND a
    reach bound, and both are proofs, but parity is the older and more specific
    statement so it keeps the name it had. The reach bounds are consulted where
    the spare-tile rule would otherwise return one of the author's heuristics,
    which is exactly where a proof is worth having.
    """
    verdict = _verdict(spare)
    if verdict in (Verdict.NO_FIT, Verdict.IMPOSSIBLE):
        return verdict
    if (network_tiles < reach_floor(config)
            or window_span(config, substations, spare)
            < axis_span_floor(config)):
        return Verdict.IMPOSSIBLE_REACH
    return verdict


def cell(config, panels: int, substations: int) -> Cell:
    """Derive one chart cell from its two axes.

    ``accumulators`` is the ratio's answer, capped by the tiles actually left.
    The roboport is credited through ``config.power.roboport_substitution``,
    which is what makes the same power figure appear at different substation
    counts in the permanent and replaced-roboport charts.
    """
    power = config.power
    solar_area = config.solar.size ** 2
    accumulator_area = config.accumulator.size ** 2
    substation_area = config.substation.size ** 2
    roboports = len(config.roboport_positions)
    roboport_tiles = roboports * config.roboport.size ** 2
    credit = int(power.roboport_substitution) * roboports

    available = (config.area - roboport_tiles
                 - panels * solar_area - substations * substation_area)
    if available < 0:
        return Cell(panels, substations, 0, credit, available, 0,
                    Fraction(0), Verdict.NO_FIT)

    wanted = max(0, ceil(panels * power.accumulator_ratio) - credit)
    placed = min(wanted, available // accumulator_area)
    spare = available - placed * accumulator_area

    generated = power.kw_per_panel * panels
    stored = power.kw_per_accumulator_effective * (placed + credit)
    return Cell(
        panels=panels,
        substations=substations,
        accumulators=placed,
        credited_accumulators=placed + credit,
        spare_tiles=spare,
        network_tiles=substations * substation_area + spare,
        power_kw=min(generated, stored),
        verdict=_full_verdict(config, substations, spare,
                              substations * substation_area + spare),
        _panel_bound=generated <= stored,
    )


def chart(config, panels, substations) -> list[Cell]:
    """Every cell over the two axes, row-major by panel count."""
    return [cell(config, p, s) for p in panels for s in substations]


def admissible(config, panels=None, substations=None) -> list[Cell]:
    """Every cell no PROOF rules out, strongest power first.

    ``viable`` filters on the author's heuristic verdicts, which is the right
    question when choosing what to hand a solver. This asks the harder one:
    what does the mathematics still permit? A cell survives here unless it does
    not fit, fails the parity theorem, or fails a reach bound - all three of
    which are proofs.

    The first entry is therefore a CEILING. Nothing above it is reachable by
    any network at any composition, so it says how much is still on the table
    for a given planet, quality and roboport policy without running a solver.
    """
    if panels is None:
        panels = range(1, config.area // config.solar.size ** 2 + 1)
    if substations is None:
        substations = range(0, config.area // config.substation.size ** 2 + 1)
    refuted = {Verdict.NO_FIT, Verdict.IMPOSSIBLE, Verdict.IMPOSSIBLE_REACH}
    kept = [c for c in chart(config, panels, substations)
            if c.verdict not in refuted]
    return sorted(kept, key=lambda c: (-c.power_kw, c.substations,
                                       -c.spare_tiles))


def ceiling(config) -> Cell | None:
    """The most powerful cell no proof rules out. `None` if none survives."""
    best = admissible(config)
    return best[0] if best else None


def viable(cells, *, allow_tight: bool = True) -> list[Cell]:
    """Cells worth handing to a solver, strongest power first.

    Drops what cannot fit and what the parity theorem forbids outright.
    ``allow_tight=False`` keeps only the ">= 10 spare" cells the author calls
    "basically guaranteed to be doable".
    """
    keep = {Verdict.DOABLE} | ({Verdict.TIGHT} if allow_tight else set())
    return sorted((c for c in cells if c.verdict in keep),
                  key=lambda c: (-c.power_kw, c.substations, -c.spare_tiles))


def substation_window(config) -> range:
    """The substation axis the author actually charted.

    Taken from ``legacy/solar_vs_substation.py``, which hardcodes
    ``substation_min, substation_max = 5, 10`` for a 50-tile grid and
    ``22, 32`` for a 100-tile one. The floor is not arbitrary: the author
    states of the six-substation cell that "I don't have mathematical proof
    here, but I'm almost certain that it is impossible to cover a 50x50 square
    with just six substations, let alone meet the connectivity or tileability
    requirements."

    This floor matters. Without it the chart cheerfully reports 8358 kW for a
    permanent-roboport tile at ZERO substations, because nothing in the
    arithmetic knows a network has to exist at all. The chart scores power and
    area; it has no idea what can carry an electric network.
    """
    cells = (config.rows // 50) * (config.cols // 50) or 1
    if cells == 1:
        return range(5, 11)
    if cells == 4:
        return range(22, 33)
    raise ValueError(
        f"no charted substation range for a {config.rows}x{config.cols} grid; "
        f"the video charts 50x50 and 100x100 only"
    )


def panel_window(config, substations: int = 0, width: int = 8) -> range:
    """Panel counts worth charting: the most that fit, and a few below.

    The ceiling is the count at which panels plus ratio-matched accumulators
    exactly fill the floor.
    """
    solar_area = config.solar.size ** 2
    accumulator_area = config.accumulator.size ** 2
    roboport_tiles = (len(config.roboport_positions)
                      * config.roboport.size ** 2)
    usable = (config.area - roboport_tiles
              - substations * config.substation.size ** 2)
    per_panel = solar_area + accumulator_area * float(
        config.power.accumulator_ratio)
    top = int(usable / per_panel) + 1
    return range(max(0, top - width), top + 1)


def render(cells: list[Cell]) -> str:
    """The chart as text, one line per cell."""
    head = (f"{'panels':>7} {'subs':>5} {'accs':>5} {'cred':>5} {'spare':>6} "
            f"{'net':>4} {'kW':>10}  bound  verdict")
    lines = [head, "-" * len(head)]
    last = None
    for c in sorted(cells, key=lambda c: (c.panels, c.substations)):
        if last is not None and c.panels != last:
            lines.append("")
        last = c.panels
        lines.append(
            f"{c.panels:>7} {c.substations:>5} {c.accumulators:>5} "
            f"{c.credited_accumulators:>5} {c.spare_tiles:>6} "
            f"{c.network_tiles:>4} {float(c.power_kw):>10.1f}  "
            f"{'panel' if c.panel_bound else 'accum':<6} {c.verdict.value}"
        )
    return "\n".join(lines)
