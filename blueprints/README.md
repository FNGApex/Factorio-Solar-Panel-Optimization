# Blueprints

Ready-to-paste Factorio 2.0 blueprint strings. All carry **absolute 50x50
snap-to-grid**, so copies align into one continuous logistic network, and every
entity is tagged `legendary`.

| File | Power | Contents |
| --- | --- | --- |
| `legendary_50_temporary_roboport.txt` | **24,990 kW** | 238 solar panels, 80 accumulators, 10 medium poles, 1 roboport |
| `legendary_50_permanent_roboport.txt` | 24,885 kW | 237 solar panels, 84 accumulators, 10 medium poles, 1 roboport |
| `legendary_50_25000_kw.txt` | 25,000 kW, **needs a neighbour below** | 239 solar panels, 80 accumulators, 10 medium poles, 1 roboport |
| `swap_witness_239panels_84accs.txt` | — | 239 solar panels, 84 accumulators, **no network** — a packing proof, not a farm |

All entities are legendary quality. Nauvis figures; see
[`docs/11-legendary-data.md`](../docs/11-legendary-data.md) for the sourced
constants.

Each picture below shades the pole supply areas and marks in red any building
that would be unpowered with the tile placed on its own.

**`legendary_50_temporary_roboport`** — 24,990 kW, nothing dark

![24,990 kW tile](../docs/images/legendary_50_temp_robo_standalone.png)

**`legendary_50_permanent_roboport`** — 24,885 kW, nothing dark

![24,885 kW tile](../docs/images/legendary_50_permanent_standalone.png)

**`legendary_50_25000_kw`** — 25,000 kW, two entities below the box that light
when a tile is placed underneath

![25,000 kW tile with two dark entities](../docs/images/legendary_50_25000_standalone.png)

**`swap_witness_239panels_84accs`** — a packing proof with no network at all

![swappable-roboport witness](../docs/images/swap_witness.png)

## Which one to use

**`legendary_50_temporary_roboport`** is the one to paste. It is verified in
game, and it assumes you remove the roboport once construction finishes and
refill its 4x4 footprint with exactly four accumulators; until you do it is
four accumulators short of storage and will brown out before dawn.

**`legendary_50_25000_kw`** reaches the 25,000 kW ceiling and builds fine in a
field, with one inconvenience: a solar panel at (49, 41) and an accumulator at
(49, 39) sit below the tile box and stay dark until a tile is placed underneath
them. Tiled in two dimensions that costs nothing except along the bottom row of
the whole field; a single tile standing alone runs two buildings short, which
puts it behind the 24,990 kW blueprint until its neighbour arrives. A version
that needs no neighbour is still being searched for.

Check any layout yourself:

```bash
uv run python tools/standalone_check.py config/runs/legendary_50_temp_robo.toml \
    results/legendary_50_25000.json out.png
```

`swap_witness_239panels_84accs` is **not a farm**. It has no poles and no
roboport, so every building in it is dark. It exists to show that 239 panels
and 84 accumulators fit in a 50x50 at all, which is the fact the 25,000 kW tile
is built on.

**`permanent_roboport`** is the one to paste if the roboport stays. It has been
verified in game: it tiles, and every building is powered even before a
neighbour is placed.

**`temporary_roboport`** is worth 105 kW more, but only if you remove the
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
