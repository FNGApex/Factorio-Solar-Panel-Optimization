# Blueprints

Ready-to-paste Factorio 2.0 blueprint strings. Both carry **absolute 50x50
snap-to-grid**, so copies align into one continuous logistic network, and every
entity is tagged `legendary`.

| File | Power | Contents |
| --- | --- | --- |
| `legendary_50_permanent_roboport.txt` | **24,885 kW** | 237 solar panels, 84 accumulators, 10 medium poles, 1 roboport |
| `legendary_50_temporary_roboport.txt` | **24,990 kW** | 238 solar panels, 80 accumulators, 10 medium poles, 1 roboport |

All entities are legendary quality. Nauvis figures; see
[`docs/11-legendary-data.md`](../docs/11-legendary-data.md) for the sourced
constants.

## Which one to use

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
