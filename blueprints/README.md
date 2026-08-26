# Blueprints

Ready-to-paste Factorio 2.0 blueprint strings. All carry **absolute 50x50
snap-to-grid**, so copies align into one continuous logistic network.

The legendary tiles below are the fork's own headline results (every entity
tagged `legendary`). The two plain normal-quality tiles decode and reproduce
the **original author's own published design**, summarised (from the video
transcript) in the archived `docs/16-original-methodology.md` and encoded in
[`docs/17-design-chart.md`](../docs/17-design-chart.md). The two `_invented`
tiles are networks this project found itself: same power, same tile budget as
the author's normal-quality answer, but zero shared distributor positions
with the published tile — see
[`docs/18-stage-a-conditions.md`](../docs/18-stage-a-conditions.md) §18.6–§18.7.

| File | Power | Contents | Origin |
| --- | --- | --- | --- |
| `nauvis_legendary_replaceable_24990kw.txt` | **24,990 kW** | 238 solar panels, 80 accumulators, 10 medium poles, 1 roboport | this fork |
| `nauvis_legendary_permanent_24885kw.txt` | 24,885 kW | 237 solar panels, 84 accumulators, 10 medium poles, 1 roboport | this fork |
| `nauvis_legendary_replaceable_25000kw.txt` | 25,000 kW, **needs a neighbour below** | 239 solar panels, 80 accumulators, 10 medium poles, 1 roboport | this fork |
| `nauvis_legendary_none_target25000kw_witness.txt` | — | 239 solar panels, 84 accumulators, **no network** — a packing proof, not a farm | this fork |
| `nauvis_normal_permanent_8316kw_pole_variant.txt` | 8,316 kW | 198 solar panels, 168 accumulators, 5 substations, 10 medium poles, 1 roboport | decoded from the original author's published blueprint |
| `nauvis_normal_permanent_8316kw_invented.txt` | 8,316 kW | 198 solar panels, 168 accumulators, **7 substations, 2 medium poles**, PERMANENT roboport, 2500/2500 exact cover | invented by this project — proven optimal, shares no distributor position with the published tile |
| `nauvis_normal_replaceable_8358kw_invented.txt` | 8,358 kW | 199 solar panels, 165 accumulators, 7 substations, 5 medium poles, replaceable roboport, 2500/2500 exact cover | invented by this project — **proven the ceiling for normal quality with a replaced roboport**, see `docs/15-status.md` §15.2 |

All entities are legendary quality on the four legendary rows; the four
normal-quality rows are normal quality throughout. Nauvis figures; see
[`docs/11-legendary-data.md`](../docs/11-legendary-data.md) for the sourced
constants.

Each picture below shades the pole supply areas and marks in red any building
that would be unpowered with the tile placed on its own.

**`nauvis_legendary_replaceable_24990kw`** — 24,990 kW, nothing dark

![24,990 kW tile](../docs/images/nauvis_legendary_replaceable_24990kw_standalone.png)

**`nauvis_legendary_permanent_24885kw`** — 24,885 kW, nothing dark

![24,885 kW tile](../docs/images/nauvis_legendary_permanent_24885kw_standalone.png)

**`nauvis_legendary_replaceable_25000kw`** — 25,000 kW, two entities below the box that light
when a tile is placed underneath

![25,000 kW tile with two dark entities](../docs/images/nauvis_legendary_replaceable_25000kw_standalone.png)

**`nauvis_legendary_none_target25000kw_witness`** — a packing proof with no network at all

![swappable-roboport witness](../docs/images/nauvis_legendary_none_target25000kw_witness.png)

## Which one to use

**`nauvis_legendary_replaceable_24990kw`** is the one to paste. It is verified in
game, and it assumes you remove the roboport once construction finishes and
refill its 4x4 footprint with exactly four accumulators; until you do it is
four accumulators short of storage and will brown out before dawn.

**`nauvis_legendary_replaceable_25000kw`** reaches the 25,000 kW ceiling and builds fine in a
field, with one inconvenience: a solar panel at (49, 41) and an accumulator at
(49, 39) sit below the tile box and stay dark until a tile is placed underneath
them. Tiled in two dimensions that costs nothing except along the bottom row of
the whole field; a single tile standing alone runs two buildings short, which
puts it behind the 24,990 kW blueprint until its neighbour arrives. A version
that needs no neighbour is still being searched for.

Check any layout yourself:

```bash
uv run python tools/standalone_check.py config/runs/nauvis_legendary_replaceable_24990kw.toml \
    results/nauvis_legendary_replaceable_25000kw.json out.png
```

`nauvis_legendary_none_target25000kw_witness` is **not a farm**. It has no poles and no
roboport, so every building in it is dark. It exists to show that 239 panels
and 84 accumulators fit in a 50x50 at all, which is the fact the 25,000 kW tile
is built on.

**`nauvis_legendary_permanent_24885kw`** is the one to paste if the roboport stays. It has been
verified in game: it tiles, and every building is powered even before a
neighbour is placed.

**`nauvis_legendary_replaceable_24990kw`** is worth 105 kW more, but only if you remove the
roboport once construction finishes and refill its 4x4 footprint with **exactly
four accumulators**. Until you do, it is short 4 accumulators of storage and
will brown out before dawn. The 16 tiles are exactly four 2x2 accumulators, so
the swap is area-neutral.

## Placing them

Use **absolute** snapping, already set in the string. Entities whose footprint
crosses the tile seam are deliberately drawn outside the 50x50 box — the tiles
they occupy belong to the neighbouring copy, which leaves exactly those tiles
empty. That is what makes the seam pack tight instead of wasting a border, and
it is why absolute snapping matters.

Regenerate either from its solution with:

```bash
uv run factorio-solar blueprint config/runs/<run>.toml results/<run>.json \
    --output blueprints/<name>.txt
```
