"""The video's optimality test, recreated config-driven, and run as a benchmark.

`legacy/solar_vs_substation.py` is the argument from the video that fixed the
original 8316 kW design. It is not a solver: it is a closed-form sweep over
(solar panels, substations) that, for each pair, packs in as many accumulators
as the floor still holds and reports the sustained power that mix can carry.
The winning cell is not the one with the most power -- it is the best cell that
still leaves enough bare floor for the pole network. That feasibility rule is
what picks 198 panels / 168 accumulators / 5 substations out of the grid, and
its leftover is exactly the 10 tiles the 10 medium poles need.

The legacy script hardcodes normal-quality Nauvis (42 kW a panel, 100.8 s of
storage, a ratio of 0.84672) and can only answer for that. Everything here is
read from a run config instead, so the same test runs at any quality, on any
planet, with a permanent or a credited temporary roboport -- which is what
makes it a benchmark for the CP-SAT solver rather than a museum piece.

    # the video's own grid, reproduced from config/runs/nauvis_normal_permanent_8316kw.toml
    uv run python tools/video_bench.py config/runs/nauvis_normal_permanent_8316kw.toml

    # the same test at legendary, then score what the solver actually found
    uv run python tools/video_bench.py config/runs/nauvis_legendary_replaceable_24990kw.toml \
        --against results/archive/nauvis_legendary_replaceable_24990kw.json

    # draw it the way the video did
    uv run python tools/video_bench.py config/runs/nauvis_normal_permanent_8316kw.toml --plot out.png
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from factorio_solar import config as cfgmod  # noqa: E402


# --------------------------------------------------------------------------
# the sweep
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Cell:
    """One (panels, distributors) square of the video's grid."""

    panels: int
    distributors: int
    accumulators: int
    tiles_used: int
    free_tiles: int
    power_kw: Fraction
    panel_bound: bool

    def feasible(self, network_tiles: int) -> bool:
        """Does the leftover floor still house the pole network?"""
        return self.free_tiles >= network_tiles

    def network_score(self, area: int, distributor_area: int) -> float:
        """The video's bottom-row number when `show_network_score` is on.

        `tile_area / (free + distributor tiles)` -- how much floor one tile of
        electric network has to reach for the mix to be powerable at all. Low
        is comfortable; high means the network must be implausibly efficacious.
        """
        denominator = self.free_tiles + self.distributors * distributor_area
        return float("inf") if denominator == 0 else area / denominator


@dataclass(frozen=True)
class Board:
    """A whole grid of cells plus the geometry it was computed against."""

    cells: tuple[Cell, ...]
    panels: tuple[int, ...]
    distributors: tuple[int, ...]
    area: int
    usable_area: int
    roboport_tiles: int
    roboport_credit: Fraction
    distributor_name: str
    distributor_area: int
    kw_per_panel: Fraction
    kw_per_accumulator: Fraction
    ratio: Fraction

    def cell(self, panels: int, distributors: int) -> Cell:
        for candidate in self.cells:
            if candidate.panels == panels and candidate.distributors == distributors:
                return candidate
        raise KeyError(f"({panels}, {distributors}) is outside the swept window")

    def best(self, network_tiles: int) -> Cell:
        """The video's verdict: strongest cell that still fits the network.

        Ties on power break towards fewer distributors and then more free
        floor, which is the order the video reads the grid in.
        """
        feasible = [c for c in self.cells if c.feasible(network_tiles)]
        if not feasible:
            raise ValueError(
                f"no cell leaves {network_tiles} tiles for the network"
            )
        return max(feasible, key=lambda c: (c.power_kw, -c.distributors, c.free_tiles))

    def unconstrained_best(self) -> Cell:
        """Strongest cell ignoring the network entirely -- the paper ceiling."""
        return max(self.cells, key=lambda c: (c.power_kw, c.free_tiles))


def build(config: cfgmod.Config, *, distributor: str = "substation",
          panel_window: int = 5, distributor_range: tuple[int, int] | None = None,
          ) -> Board:
    """Run the video's sweep against a loaded run configuration."""
    power = config.power
    kw_panel = power.kw_per_panel
    kw_accumulator = power.kw_per_accumulator_effective
    ratio = power.accumulator_ratio

    solar_area = config.solar.size ** 2
    accumulator_area = config.accumulator.size ** 2
    dist = getattr(config, distributor)
    distributor_area = dist.size ** 2

    roboports = len(config.roboport_positions)
    roboport_tiles = roboports * config.roboport.size ** 2
    roboport_credit = power.roboport_substitution * roboports
    usable = config.area - roboport_tiles

    # The video's own window: the most panels the floor could hold if the
    # accumulators came in at the ideal ratio, and a few counts below it.
    panel_ceiling = math.ceil(usable / (solar_area + accumulator_area * float(ratio)))
    panels = tuple(range(max(0, panel_ceiling - panel_window), panel_ceiling + 1))

    if distributor_range is None:
        # Enough distributors to matter, capped where they crowd the floor out.
        distributor_range = (0, max(1, usable // (distributor_area * 100)) * 5)
    distributors = tuple(range(distributor_range[0], distributor_range[1] + 1))

    cells = []
    for n_panels in panels:
        for n_dist in distributors:
            fixed = n_panels * solar_area + n_dist * distributor_area
            n_acc = math.ceil(n_panels * float(ratio))
            while n_acc > 0 and fixed + n_acc * accumulator_area > usable:
                n_acc -= 1
            used = fixed + n_acc * accumulator_area
            if used > usable:
                continue
            stored = kw_accumulator * (n_acc + roboport_credit)
            generated = kw_panel * n_panels
            cells.append(Cell(
                panels=n_panels,
                distributors=n_dist,
                accumulators=n_acc,
                tiles_used=used + roboport_tiles,
                free_tiles=usable - used,
                power_kw=min(generated, stored),
                panel_bound=generated <= stored,
            ))

    return Board(
        cells=tuple(cells),
        panels=panels,
        distributors=distributors,
        area=config.area,
        usable_area=usable,
        roboport_tiles=roboport_tiles,
        roboport_credit=roboport_credit,
        distributor_name=distributor,
        distributor_area=distributor_area,
        kw_per_panel=kw_panel,
        kw_per_accumulator=kw_accumulator,
        ratio=ratio,
    )


# --------------------------------------------------------------------------
# scoring a real solution against the sweep
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Verdict:
    label: str
    distributor_name: str
    panels: int
    accumulators: int
    distributors: int
    poles: int
    achieved_kw: Fraction
    cell: Cell | None
    board_best: Cell
    paper_best: Cell
    network_tiles: int

    @property
    def gap_to_cell(self) -> Fraction | None:
        return None if self.cell is None else self.cell.power_kw - self.achieved_kw

    @property
    def gap_to_best(self) -> Fraction:
        return self.board_best.power_kw - self.achieved_kw


def score(board: Board, config: cfgmod.Config, solution: dict, *,
          network_tiles: int, label: str) -> Verdict:
    counts = {key: len(solution.get(key, ())) for key in
              ("solar_panels", "accumulators", "substations", "medium_poles",
               "roboports")}
    distributors = counts["substations" if board.distributor_name == "substation"
                          else "medium_poles"]
    achieved = config.power.power(
        counts["solar_panels"], counts["accumulators"], counts["roboports"])
    try:
        cell = board.cell(counts["solar_panels"], distributors)
    except KeyError:
        cell = None
    return Verdict(
        label=label,
        distributor_name=board.distributor_name,
        panels=counts["solar_panels"],
        accumulators=counts["accumulators"],
        distributors=distributors,
        poles=counts["medium_poles"],
        achieved_kw=achieved,
        cell=cell,
        board_best=board.best(network_tiles),
        paper_best=board.unconstrained_best(),
        network_tiles=network_tiles,
    )


# --------------------------------------------------------------------------
# reporting
# --------------------------------------------------------------------------


def render(board: Board, network_tiles: int) -> str:
    winner = board.best(network_tiles)
    head = (
        f"{'panels':>7} {'dist':>5} {'acc':>5} {'kW':>12} {'used':>6} "
        f"{'free':>5} {'net':>7}  bound"
    )
    lines = [head, "-" * len(head)]
    for panels in board.panels:
        for cell in (c for c in board.cells if c.panels == panels):
            mark = ""
            if cell is winner:
                mark = "  <-- the design"
            elif not cell.feasible(network_tiles):
                mark = "  (network does not fit)"
            lines.append(
                f"{cell.panels:>7} {cell.distributors:>5} {cell.accumulators:>5} "
                f"{float(cell.power_kw):>12.1f} {cell.tiles_used:>6} "
                f"{cell.free_tiles:>5} "
                f"{cell.network_score(board.area, board.distributor_area):>7.1f}"
                f"  {'panel' if cell.panel_bound else 'accum'}{mark}"
            )
        lines.append("")
    return "\n".join(lines)


def header(board: Board, config: cfgmod.Config, network_tiles: int) -> str:
    return "\n".join([
        f"run                {config.name} on {config.planet}",
        f"grid               {config.rows}x{config.cols} = {board.area} tiles",
        f"roboport           {board.roboport_tiles} tiles"
        + (f", credited as {board.roboport_credit} accumulators"
           if board.roboport_credit else ", permanent (no storage credit)"),
        f"floor to fill      {board.usable_area} tiles",
        f"kW per panel       {float(board.kw_per_panel):.6f}",
        f"kW per accumulator {float(board.kw_per_accumulator):.6f}",
        f"N_a / N_p          {board.ratio} = {float(board.ratio):.6f}",
        f"distributor        {board.distributor_name} "
        f"({board.distributor_area} tiles each)",
        f"network budget     {network_tiles} tiles must stay free for poles",
    ])


def verdict_lines(verdict: Verdict) -> list[str]:
    best = verdict.board_best
    lines = [
        f"  {verdict.label}",
        f"    solved       {verdict.panels} panels, {verdict.accumulators} acc, "
        f"{verdict.distributors} {verdict.distributor_name}(s), "
        f"{verdict.poles} poles  ->  {float(verdict.achieved_kw):.1f} kW",
    ]
    if verdict.cell is None:
        lines.append("    sweep cell   outside the swept window")
    else:
        gap = float(verdict.gap_to_cell)
        lines.append(
            f"    sweep cell   {float(verdict.cell.power_kw):.1f} kW ceiling at "
            f"{verdict.cell.panels}/{verdict.cell.distributors} "
            f"({verdict.cell.accumulators} acc)  ->  gap {gap:+.1f} kW"
        )
    lines.append(
        f"    video pick   {float(best.power_kw):.1f} kW at {best.panels} panels / "
        f"{best.accumulators} acc / {best.distributors} "
        f"{board_word(best.distributors)}  ->  gap {float(verdict.gap_to_best):+.1f} kW"
    )
    if verdict.gap_to_best <= 0:
        lines.append("    VERDICT      matches or beats the video's own optimum")
    else:
        share = float(verdict.achieved_kw / best.power_kw) * 100
        lines.append(f"    VERDICT      {share:.3f}% of the video's optimum")
    return lines


def board_word(n: int) -> str:
    return "distributors" if n != 1 else "distributor"


def plot(board: Board, path: Path, network_tiles: int) -> None:
    """The video's figure: power as colour, three numbers stacked per cell."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    grid = np.full((len(board.panels), len(board.distributors)), np.nan)
    for cell in board.cells:
        grid[board.panels.index(cell.panels),
             board.distributors.index(cell.distributors)] = float(cell.power_kw)

    fig, ax = plt.subplots(figsize=(11.52, 8.64))
    image = ax.imshow(
        grid.T, origin="lower", aspect="auto", cmap="winter",
        extent=[board.panels[0] - 0.5, board.panels[-1] + 0.5,
                board.distributors[0] - 0.5, board.distributors[-1] + 0.5],
    )
    ax.set_box_aspect(1)
    ax.set_xticks(board.panels)
    ax.set_yticks(board.distributors)
    ax.set_xticks(np.array(board.panels) - 0.5, minor=True)
    ax.set_yticks(np.array(board.distributors) - 0.5, minor=True)
    ax.grid(which="minor", color="black", linewidth=1)
    ax.set_xlabel("Solar panels", fontsize=16)
    ax.set_ylabel(board.distributor_name.replace("_", " ").title() + "s", fontsize=16)

    winner = board.best(network_tiles)
    for cell in board.cells:
        for text, offset in (
            (f"{cell.accumulators}", 14),
            (f"{float(cell.power_kw):.0f}", 0),
            (f"{cell.free_tiles}", -14),
        ):
            ax.annotate(text, (cell.panels, cell.distributors), xytext=(0, offset),
                        textcoords="offset points", ha="center", va="center",
                        fontsize=11,
                        color="black" if cell.feasible(network_tiles) else "#a00000",
                        fontweight="bold" if cell is winner else "normal")

    bar = fig.colorbar(image, ax=ax)
    bar.set_label("Max. Continuous Power (kW)", fontsize=14)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    print(f"wrote {path}")


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="The video's optimality sweep, run against a run config.")
    parser.add_argument("config", type=Path)
    parser.add_argument("--distributor", default="substation",
                        choices=("substation", "medium_pole"))
    parser.add_argument("--panel-window", type=int, default=5,
                        help="how many panel counts below the ceiling to sweep")
    parser.add_argument("--distributors", type=str, default=None,
                        metavar="LO:HI", help="distributor count range to sweep")
    parser.add_argument("--network-tiles", type=int, default=10,
                        help="tiles that must stay free for the pole network")
    parser.add_argument("--against", type=Path, action="append", default=[],
                        metavar="RESULT.json",
                        help="score a solved result against the sweep; repeatable")
    parser.add_argument("--plot", type=Path, default=None)
    parser.add_argument("--quiet", action="store_true",
                        help="skip the cell table, print only the verdict")
    args = parser.parse_args(argv)

    config = cfgmod.load(args.config)
    dist_range = None
    if args.distributors:
        lo, _, hi = args.distributors.partition(":")
        dist_range = (int(lo), int(hi))
    board = build(config, distributor=args.distributor,
                  panel_window=args.panel_window, distributor_range=dist_range)

    print(header(board, config, args.network_tiles))
    print()
    if not args.quiet:
        print(render(board, args.network_tiles))

    winner = board.best(args.network_tiles)
    paper = board.unconstrained_best()
    print(f"video's pick       {winner.panels} panels, {winner.accumulators} acc, "
          f"{winner.distributors} {board.distributor_name}(s), "
          f"{winner.free_tiles} tiles free  ->  {float(winner.power_kw):.1f} kW")
    print(f"paper ceiling      {paper.panels} panels, {paper.accumulators} acc, "
          f"{paper.distributors} {board.distributor_name}(s), "
          f"{paper.free_tiles} tiles free  ->  {float(paper.power_kw):.1f} kW"
          + ("" if paper.feasible(args.network_tiles)
             else "   (no room for the network)"))

    if args.against:
        print("\nbenchmark")
        for path in args.against:
            solution = json.loads(path.read_text())
            verdict = score(board, config, solution,
                            network_tiles=args.network_tiles, label=path.name)
            print("\n".join(verdict_lines(verdict)))

    if args.plot:
        plot(board, args.plot, args.network_tiles)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
