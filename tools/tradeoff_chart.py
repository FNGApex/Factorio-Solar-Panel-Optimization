"""Panels-vs-network trade-off heatmap, in the style of the original video.

Run:
    uv run python tools/tradeoff_chart.py

Writes light and dark PNGs to docs/images/. See docs/14-tradeoff-charts.md.

Original form: a 50x50 periodic tile.

Reproduces the analysis from the original project's video, generalised to any
quality and planet. Each cell fixes a panel count and a network size, then fills
the remaining area optimally:

    R  = 2500 - 9*Np - net_size*Nnet - reserved
    Na = min(floor(R/4), ceil(Np * ratio))     # never more than the balance point
    Nm = R - 4*Na                              # leftover tiles
    P  = min(alpha*Np, beta*Na)

The formula was validated against eight cells read off the original chart and
reproduces all of them exactly.

This is an AREA bound: it says how much power a mix could deliver if it packs.
Whether it actually packs is a separate question, answered by the CP-SAT solver.
"""

from __future__ import annotations

from fractions import Fraction as F
from math import ceil
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import to_rgb

AREA = 2500

THEMES = {
    "light": dict(bg="#ffffff", ink="#16191d", muted="#5b6570",
                  grid="#c8ced6", accent="#b3261e"),
    "dark":  dict(bg="#12151a", ink="#e8ecf1", muted="#98a2b0",
                  grid="#39414d", accent="#ff8a80"),
}


def cell(panels, network, *, net_size, alpha, beta, ratio, reserved,
         free_accumulators=0):
    """Best fill for a fixed panel count and network size.

    ``free_accumulators`` credits storage the layout gets without spending
    floor on it - a temporary roboport that is later swapped for accumulators
    contributes 4, because its 4x4 footprint is exactly four 2x2 accumulators.
    """
    remaining = AREA - 9 * panels - net_size * network - reserved
    if remaining < 0:
        return None
    balance = max(0, ceil(panels * ratio) - free_accumulators)
    accumulators = min(remaining // 4, balance)
    if accumulators < 0:
        return None
    stored = accumulators + free_accumulators
    return (accumulators, remaining - 4 * accumulators,
            min(alpha * panels, beta * stored))


def _ink_for(rgb):
    """Near-black or near-white, whichever reads on this cell."""
    r, g, b = rgb[:3]
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return "#0d0f12" if luminance > 0.55 else "#ffffff"


def draw(*, panels_range, network_range, net_size, net_label, alpha, beta,
         ratio, reserved, title, subtitle, theme="light", best=None,
         free_accumulators=0):
    palette = THEMES[theme]
    columns = list(panels_range)
    rows = list(network_range)

    power = np.full((len(rows), len(columns)), np.nan)
    detail = {}
    for y, network in enumerate(rows):
        for x, panels in enumerate(columns):
            got = cell(panels, network, net_size=net_size, alpha=alpha,
                       beta=beta, ratio=ratio, reserved=reserved,
                       free_accumulators=free_accumulators)
            if got is None:
                continue
            accumulators, waste, watts = got
            power[y, x] = float(watts)
            detail[(y, x)] = (accumulators, waste, float(watts))

    figure, axes = plt.subplots(figsize=(1.30 * len(columns) + 4.6,
                                         1.06 * len(rows) + 2.9))
    figure.patch.set_facecolor(palette["bg"])
    axes.set_facecolor(palette["bg"])

    # Sequential, perceptually uniform, CVD-safe. Magnitude -> one ramp.
    colormap = plt.get_cmap("viridis").copy()
    colormap.set_bad(palette["bg"])
    finite = power[np.isfinite(power)]
    mesh = axes.imshow(power, cmap=colormap, origin="lower", aspect="auto",
                       vmin=finite.min(), vmax=finite.max(),
                       extent=(-0.5, len(columns) - 0.5, -0.5, len(rows) - 0.5))

    peak = max(detail.items(), key=lambda kv: kv[1][2])[0] if detail else None
    for (y, x), (accumulators, waste, watts) in detail.items():
        ink = _ink_for(colormap((watts - finite.min()) /
                                max(float(np.ptp(finite)), 1e-9)))
        weight = "bold" if (y, x) == peak else "normal"
        axes.text(x, y + 0.27, f"{accumulators}", ha="center", va="center",
                  color=ink, fontsize=10.5, fontweight=weight)
        axes.text(x, y, f"{watts:.0f}", ha="center", va="center",
                  color=ink, fontsize=12.5, fontweight="bold")
        axes.text(x, y - 0.27, f"{waste}", ha="center", va="center",
                  color=ink, fontsize=10.5, fontweight=weight)

    # grid lines between cells
    for x in np.arange(-0.5, len(columns), 1):
        axes.axvline(x, color=palette["grid"], linewidth=0.8)
    for y in np.arange(-0.5, len(rows), 1):
        axes.axhline(y, color=palette["grid"], linewidth=0.8)

    if best is not None and best in [(r, c) for r in rows for c in columns]:
        by, bx = rows.index(best[0]), columns.index(best[1])
        axes.add_patch(plt.Rectangle((bx - 0.5, by - 0.5), 1, 1, fill=False,
                                     edgecolor=palette["accent"], linewidth=3.0,
                                     zorder=5))

    axes.set_xticks(range(len(columns)), [str(c) for c in columns])
    axes.set_yticks(range(len(rows)), [str(r) for r in rows])
    axes.set_xlabel("Solar panels", color=palette["ink"], fontsize=12,
                    labelpad=8)
    axes.set_ylabel(net_label, color=palette["ink"], fontsize=12, labelpad=8)
    axes.tick_params(colors=palette["muted"], length=0)
    for spine in axes.spines.values():
        spine.set_color(palette["grid"])

    bar = figure.colorbar(mesh, ax=axes, pad=0.02, fraction=0.045)
    bar.set_label("Max continuous power (kW)", color=palette["ink"],
                  fontsize=11)
    bar.ax.tick_params(colors=palette["muted"], length=3)
    bar.outline.set_edgecolor(palette["grid"])

    figure.text(0.008, 0.985, title, color=palette["ink"], fontsize=16,
                fontweight="bold", ha="left", va="top")
    figure.text(0.008, 0.945, subtitle, color=palette["muted"], fontsize=10.5,
                ha="left", va="top")
    # Legend for the three stacked numbers, replacing the original's glyph key.
    figure.text(0.008, 0.028,
                "each cell:  accumulators  /  power kW  /  leftover tiles"
                "        red outline = solver-verified optimum",
                color=palette["muted"], fontsize=10, ha="left", va="bottom")
    figure.tight_layout(rect=(0, 0.045, 1, 0.925))
    return figure


def render(path_stem: Path, **kwargs):
    written = []
    for theme in ("light", "dark"):
        figure = draw(theme=theme, **kwargs)
        path = path_stem.with_name(f"{path_stem.name}_{theme}.png")
        figure.savefig(path, dpi=170, facecolor=figure.get_facecolor())
        plt.close(figure)
        written.append(path)
    return written


# ---------------------------------------------------------------------------
# The charts this project ships. Values come from config/game_data.toml.
# ---------------------------------------------------------------------------

LEGENDARY_NAUVIS = dict(
    alpha=F(105),                            # 0.70 * 60 kW * 2.5
    beta=F(30000) / (F(420) * F(6, 25)),     # 30 MJ / (420 s * 0.24)
)
LEGENDARY_NAUVIS["ratio"] = LEGENDARY_NAUVIS["alpha"] / LEGENDARY_NAUVIS["beta"]


def main():
    out = Path(__file__).resolve().parents[1] / "docs" / "images"
    out.mkdir(parents=True, exist_ok=True)
    common = dict(net_size=1, net_label="Legendary medium electric poles",
                  reserved=16, **LEGENDARY_NAUVIS)

    written = render(
        out / "tradeoff_legendary_nauvis",
        panels_range=range(232, 242), network_range=range(10, 19),
        title="Legendary 50x50 tile on Nauvis - panels vs network size",
        subtitle=("9*Np + 4*Na + Nm + 16 (roboport) <= 2500   |   "
                  "Na = min(area, balance point ceil(0.3528*Np))   |   "
                  "10 poles is the proven minimum cover"),
        best=(10, 237), **common)

    written += render(
        out / "tradeoff_legendary_nauvis_temp_roboport",
        panels_range=range(234, 244), network_range=range(10, 19),
        free_accumulators=4,
        title=("Legendary 50x50 on Nauvis - temporary roboport "
               "(credited as 4 accumulators)"),
        subtitle=("the roboport is removed after construction and its 16 tiles "
                  "refilled with 4 accumulators   |   "
                  "Na = min(area, ceil(0.3528*Np) - 4)"),
        best=(10, 239), **common)

    for path in written:
        print("wrote", path)


if __name__ == "__main__":
    main()
