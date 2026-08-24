# Blueprints

Ready-to-paste Factorio 2.0 blueprint strings. Both carry **absolute 50x50
snap-to-grid**, so copies align into one continuous logistic network, and every
entity is tagged `legendary`.

| File | Power | Contents |
| --- | --- | --- |
| `legendary_50_25000_kw.txt` | **25,000 kW** | **239** solar panels, 80 accumulators, 10 medium poles, 1 roboport |
| `legendary_50_permanent_roboport.txt` | 24,885 kW | 237 solar panels, 84 accumulators, 10 medium poles, 1 roboport |
| `legendary_50_temporary_roboport.txt` | 24,990 kW | 238 solar panels, 80 accumulators, 10 medium poles, 1 roboport |
| `swap_witness_239panels_84accs.txt` | — | 239 solar panels, 84 accumulators, **no network** — a packing proof, not a farm |

All entities are legendary quality. Nauvis figures; see
[`docs/11-legendary-data.md`](../docs/11-legendary-data.md) for the sourced
constants.

## Which one to use

**`legendary_50_25000_kw`** is the one to paste. At 10.0000 kW/tile it is the
arithmetic ceiling for a 50x50 with the roboport credited, so nothing can beat
it at this size. Like `temporary_roboport` it assumes you remove the roboport
after construction and refill its 4x4 footprint with exactly four accumulators;
until you do, it is four accumulators short of storage and will brown out
before dawn. Unlike the other two it has **not yet been placed in game** - it is
verified against its decoded blueprint (no overlaps, nothing inside the
roboport, no unpowered building without relying on the wrap, all ten poles on
one wire network across the seam).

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
