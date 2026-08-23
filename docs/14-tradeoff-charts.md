# 14. Trade-off charts

The original project's video includes a heatmap sweeping solar-panel count
against substation count, with each cell showing the accumulators, the
resulting power, and the leftover tiles. `tools/tradeoff_chart.py` reproduces
that analysis and generalises it to any quality, planet and network type.

```bash
uv run python tools/tradeoff_chart.py     # writes light + dark PNGs to docs/images/
```

## 14.1 The formula

For a fixed panel count and network size, the rest of the tile is filled
optimally:

```
R  = 2500 - 9*Np - net_size*Nnet - reserved
Na = min( floor(R/4), max(0, ceil(Np * ratio) - free) )
Nm = R - 4*Na
P  = min( alpha*Np, beta*(Na + free) )
```

* `ratio` is the accumulator:panel balance point (§11.3).
* `reserved` is floor the network cannot use — 16 tiles for a roboport.
* `free` credits storage the layout gets without spending floor on it: a
  temporary roboport later swapped for accumulators contributes 4, because a
  4x4 footprint is exactly four 2x2 accumulators.
* `Na` is capped at the balance point because extra accumulators past it add no
  power and only consume tiles.

**The formula was validated against the original chart**, reproducing all eight
cells legible in the video exactly — including the highlighted 198 panels /
8316 kW / 14 leftover tiles.

## 14.2 What the legendary charts show

![Legendary trade-off, roboport as dead area](images/tradeoff_legendary_nauvis_dark.png)

Peak 24 885 kW at 237 panels. The striking feature is the **flat ridge**: the
optimum holds across 10 to 15 poles. At legendary a medium pole costs one tile
and powers 289, so network size is almost free until it displaces a panel. This
is structurally different from the original chart, where 4-tile substations
visibly cost power as they are added — at legendary the whole problem collapses
to "how many panels fit".

![Legendary trade-off, temporary roboport](images/tradeoff_legendary_nauvis_temp_roboport_dark.png)

Crediting the roboport as 4 accumulators moves the peak to **25 000 kW at 239
panels**, and shifts the whole surface right: with 4 accumulators free, the
balance point needs fewer built accumulators, so more floor goes to panels.

Light-mode versions of both are in `docs/images/`.

## 14.3 Reading a cell

Each cell stacks three numbers:

```
        accumulators built
        power in kW
        leftover tiles
```

A red outline marks the solver-verified optimum. Everything else is an **area
bound**: what a mix delivers *if it packs*. Whether it packs is a separate
question answered by CP-SAT, and the two can disagree. 25 000 kW is on the
chart and is provably the ceiling; the packing exists once the network is
relaxed away, and whether a buildable version exists is open — see
[15-status.md](15-status.md) §15.3.

## 14.4 The substation trade-off chart

`tools/substation_tradeoff.py` answers the companion question: what does the
network itself cost?

```bash
uv run python tools/substation_tradeoff.py   # writes light + dark PNGs to docs/images/
```

Every tile a distributor stands on is a tile no panel can use, so the network
is drawn as waste rather than infrastructure. Each panel shows how much usable
ground remains after a given network and the most power that ground could hold.
The power figure is the same **area bound** as §14.3: it says what the leftover
ground could deliver if it packs.

## 14.5 Design notes

The chart uses a single perceptually-uniform sequential ramp (viridis) rather
than the original's blue→cyan→green two-hue rainbow. A sequential scale should
be one hue light→dark so magnitude reads monotonically, and viridis is
colourblind-safe. Cell text switches between near-black and near-white by the
cell's luminance so every label stays legible.
