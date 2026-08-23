"""Substation-count trade-off: what does the network cost, and what is left?

    uv run python tools/substation_tradeoff.py

Writes light and dark PNGs to docs/images/, beside the other charts.

Every tile a distributor stands on is a tile no panel can use, so the network
is drawn as WASTE rather than as infrastructure - medium poles especially,
since a 1x1 hole is worth exactly as much lost area as it is worth ugliness in
the packing. The question each panel answers is: after this network, how much
usable ground remains, and what is the most power it could hold?

The power figure is an AREA bound in the sense of tools/tradeoff_chart.py: it
says what the leftover ground could deliver if it packs, not that it packs.
"""

from __future__ import annotations

from fractions import Fraction as F
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import patches
from ortools.sat.python import cp_model

from factorio_solar import config as cfg

THEMES = {
    "light": dict(bg="#ffffff", ink="#16191d", muted="#5b6570",
                  grid="#c8ced6", accent="#b3261e", free="#eef2f7",
                  waste="#d94f45", sub="#4d7ea8", robo="#8d4a63"),
    "dark":  dict(bg="#12151a", ink="#e8ecf1", muted="#98a2b0",
                  grid="#39414d", accent="#ff8a80", free="#1c2129",
                  waste="#ff6f61", sub="#6fa8d0", robo="#c06a86"),
}

CONFIG = "config/runs/legendary_50_temp_robo.toml"


# ---------------------------------------------------------------------------
# geometry
# ---------------------------------------------------------------------------

def _tiles(conf):
    R, C = conf.rows, conf.cols
    robo = {(r0 + dr) * C + (c0 + dc)
            for r0, c0 in conf.roboport_positions
            for dr in range(conf.roboport.size)
            for dc in range(conf.roboport.size)}
    return R, C, robo


def minimum_poles(conf, n_sub, *, seconds=240.0, workers=6):
    """Fewest medium poles that finish the cover alongside ``n_sub`` substations.

    Standalone rule: supply windows do not wrap, so the tile powers itself
    without a neighbour present.
    """
    R, C, robo = _tiles(conf)
    area = R * C

    def win(root, lo, hi):
        r, c = divmod(root, C)
        return [rr * C + cc
                for dr in range(lo, hi + 1) if 0 <= (rr := r + dr) < R
                for dc in range(lo, hi + 1) if 0 <= (cc := c + dc) < C]

    def foot(root, size):
        r, c = divmod(root, C)
        return [((r + dr) % R) * C + ((c + dc) % C)
                for dr in range(size) for dc in range(size)]

    slo, shi = conf.substation.supply_window
    plo, phi = conf.medium_pole.supply_window
    sub_roots = [t for t in range(area) if not set(foot(t, 2)) & robo]
    pole_roots = [t for t in range(area) if t not in robo]

    model = cp_model.CpModel()
    S = {t: model.new_bool_var(f"S{t}") for t in sub_roots}
    P = {t: model.new_bool_var(f"P{t}") for t in pole_roots}
    covers = [[] for _ in range(area)]
    for t in sub_roots:
        for tile in win(t, slo, shi):
            covers[tile].append(S[t])
    for t in pole_roots:
        for tile in win(t, plo, phi):
            covers[tile].append(P[t])
    for tile in range(area):
        model.add_bool_or(covers[tile])
    for t in sub_roots:
        for tile in foot(t, 2):
            if tile in P:
                model.add_bool_or([S[t].negated(), P[tile].negated()])
    for a in sub_roots:
        for b in sub_roots:
            if a < b and set(foot(a, 2)) & set(foot(b, 2)):
                model.add_bool_or([S[a].negated(), S[b].negated()])
    model.add(sum(S.values()) == n_sub)
    # Fewest poles first, then lowest indices, so the picture is reproducible.
    weight = area * len(pole_roots) + 1
    model.minimize(weight * sum(P.values())
                   + sum(r * v for r, v in P.items()))

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = workers
    solver.parameters.max_time_in_seconds = seconds
    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    return (
        [divmod(t, C) for t in sub_roots if solver.value(S[t])],
        [divmod(t, C) for t in pole_roots if solver.value(P[t])],
        status == cp_model.OPTIMAL,
    )


# ---------------------------------------------------------------------------
# what the leftover ground can hold
# ---------------------------------------------------------------------------

def best_fill(conf, usable):
    """Most power the free tiles could hold, as an area bound.

    Panels and accumulators compete for the same ground, so walk the panel
    count and give every remaining tile to accumulators.
    """
    panel_area = conf.solar.size ** 2
    accumulator_area = conf.accumulator.size ** 2
    credit = int(conf.power.roboport_substitution) * len(conf.roboport_positions)
    best = None
    for panels in range(usable // panel_area + 1):
        rest = usable - panels * panel_area
        accumulators = rest // accumulator_area
        power = conf.power.power(panels, accumulators,
                                 len(conf.roboport_positions))
        if best is None or power > best[0]:
            best = (power, panels, accumulators)
    return best


def summarise(conf, n_sub, subs, poles):
    area = conf.rows * conf.cols
    robo_tiles = len(conf.roboport_positions) * conf.roboport.size ** 2
    sub_tiles = len(subs) * conf.substation.size ** 2
    pole_tiles = len(poles) * conf.medium_pole.size ** 2
    usable = area - robo_tiles - sub_tiles - pole_tiles
    power, panels, accumulators = best_fill(conf, usable)
    return dict(
        n_sub=n_sub, subs=subs, poles=poles,
        network=sub_tiles + pole_tiles, sub_tiles=sub_tiles,
        pole_tiles=pole_tiles, robo_tiles=robo_tiles, usable=usable,
        power=power, panels=panels, accumulators=accumulators,
        # the 25 000 kW question needs 239 panels + 80 accumulators = 2471 tiles
        fits_25000=usable >= 239 * 9 + 80 * 4,
    )


# ---------------------------------------------------------------------------
# drawing
# ---------------------------------------------------------------------------

def draw_design(axes, conf, item, theme):
    rows, cols = conf.rows, conf.cols
    axes.add_patch(patches.Rectangle((0, 0), cols, rows,
                                     facecolor=theme["free"], edgecolor="none"))
    for step in range(0, cols + 1, 5):
        axes.plot([step, step], [0, rows], color=theme["grid"], lw=0.4, zorder=1)
        axes.plot([0, cols], [step, step], color=theme["grid"], lw=0.4, zorder=1)

    for row, col in conf.roboport_positions:
        axes.add_patch(patches.Rectangle(
            (col, row), conf.roboport.size, conf.roboport.size,
            facecolor=theme["robo"], edgecolor=theme["ink"], lw=0.6, zorder=3))
    for row, col in item["subs"]:
        axes.add_patch(patches.Rectangle(
            (col, row), conf.substation.size, conf.substation.size,
            facecolor=theme["sub"], edgecolor=theme["ink"], lw=0.6, zorder=3))
    # poles: waste, drawn loud on purpose
    for row, col in item["poles"]:
        axes.add_patch(patches.Rectangle(
            (col, row), 1, 1, facecolor=theme["waste"],
            edgecolor=theme["ink"], lw=0.5, zorder=4))
        axes.add_patch(patches.Circle((col + 0.5, row + 0.5), 1.9,
                                      facecolor="none", edgecolor=theme["waste"],
                                      lw=0.8, alpha=0.75, zorder=4))

    axes.set_xlim(0, cols)
    axes.set_ylim(rows, 0)
    axes.set_aspect("equal")
    axes.set_xticks([])
    axes.set_yticks([])
    for spine in axes.spines.values():
        spine.set_color(theme["grid"])

    verdict = "fits 239 panels" if item["fits_25000"] else "cannot fit 239 panels"
    axes.set_title(
        f"{item['n_sub']} substation{'s' if item['n_sub'] != 1 else ''} "
        f"+ {len(item['poles'])} pole{'s' if len(item['poles']) != 1 else ''}\n"
        f"{item['network']} tiles of network  |  {verdict}",
        color=theme["ink"], fontsize=11, pad=10)


def draw(items, conf, theme_name, out):
    theme = THEMES[theme_name]
    figure = plt.figure(figsize=(15.5, 7.4), facecolor=theme["bg"])
    grid = figure.add_gridspec(2, len(items), height_ratios=[3.1, 1.0],
                               hspace=0.32, wspace=0.12)

    for column, item in enumerate(items):
        axes = figure.add_subplot(grid[0, column])
        axes.set_facecolor(theme["bg"])
        draw_design(axes, conf, item, theme)

    table = figure.add_subplot(grid[1, :])
    table.set_facecolor(theme["bg"])
    table.axis("off")

    labels = [f"{i['n_sub']} sub + {len(i['poles'])} poles" for i in items]
    x = np.arange(len(items))
    width = 0.26
    sub_tiles = [i["sub_tiles"] for i in items]
    pole_tiles = [i["pole_tiles"] for i in items]
    spare = [i["usable"] - (239 * 9 + 80 * 4) for i in items]

    bars = figure.add_axes([0.07, 0.08, 0.40, 0.24], facecolor=theme["bg"])
    bars.bar(x - width / 2, sub_tiles, width, label="substation tiles",
             color=theme["sub"])
    bars.bar(x + width / 2, pole_tiles, width, label="pole tiles (waste)",
             color=theme["waste"])
    bars.set_xticks(x)
    bars.set_xticklabels(labels, color=theme["ink"], fontsize=9)
    bars.set_ylabel("tiles", color=theme["ink"], fontsize=9)
    bars.tick_params(colors=theme["muted"], labelsize=8)
    bars.axhline(13, color=theme["accent"], lw=1.1, ls="--")
    bars.text(len(items) - 0.45, 13.6, "13-tile budget for 25 000 kW",
              color=theme["accent"], fontsize=8, ha="right")
    for spine in bars.spines.values():
        spine.set_color(theme["grid"])
    bars.legend(fontsize=8, facecolor=theme["bg"], edgecolor=theme["grid"],
                labelcolor=theme["ink"], loc="upper left")

    text = figure.add_axes([0.53, 0.06, 0.42, 0.27])
    text.axis("off")
    lines = [f"{'design':<20}{'net':>5}{'usable':>8}{'panels':>8}{'kW':>10}"]
    for item, label in zip(items, labels):
        lines.append(f"{label:<20}{item['network']:>5}{item['usable']:>8}"
                     f"{item['panels']:>8}{float(item['power']):>10.0f}")
    lines.append("")
    lines.append("poles counted as waste; 25 000 kW needs 239 panels + 80 accs")
    text.text(0, 1, "\n".join(lines), family="monospace", fontsize=9.5,
              va="top", color=theme["ink"], transform=text.transAxes)

    figure.suptitle(
        "Substation count trade-off on the 50x50 legendary tile "
        "- every network tile is lost ground",
        color=theme["ink"], fontsize=13, y=0.97)
    figure.savefig(out, dpi=170, facecolor=theme["bg"], bbox_inches="tight")
    plt.close(figure)
    return out


def main():
    conf = cfg.load(CONFIG)
    items = []
    for n_sub in (1, 2, 3):
        found = minimum_poles(conf, n_sub)
        if found is None:
            print(f"{n_sub} substations: no cover found")
            continue
        subs, poles, optimal = found
        item = summarise(conf, n_sub, subs, poles)
        items.append(item)
        print(f"{n_sub} sub + {len(poles):>2} poles: {item['network']:>2} network "
              f"tiles, {item['usable']} usable, {item['panels']} panels, "
              f"{float(item['power']):.0f} kW"
              f"{'' if optimal else '  (pole count not proven minimal)'}")

    out = Path(__file__).resolve().parents[1] / "docs" / "images"
    out.mkdir(parents=True, exist_ok=True)
    for theme in ("light", "dark"):
        path = draw(items, conf, theme, out / f"substation_tradeoff_{theme}.png")
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
