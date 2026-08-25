# Legacy blueprints

The two normal-quality 50x50 tiles the original optimizer produced. They are
kept here rather than in [`../../blueprints/`](../../blueprints/README.md)
because that directory is all-legendary by contract; these are **normal**
quality and belong to the provenance tree.

| File | Power | Contents | Network |
| --- | --- | --- | --- |
| `normal_50_temporary_roboport_8358.txt` | **8358 kW** | 199 solar panels, 165 accumulators, 1 roboport | 7 substations, 5 medium poles (33 tiles) |
| `normal_50_permanent_roboport_8316.txt` | 8316 kW | 198 solar panels, 168 accumulators, 1 roboport | 5 substations, 10 medium poles (30 tiles) |

Both **exact-cover all 2500 tiles of the torus** with zero overlap, verified by
`tools/verify_legacy_tile.py`. Entities whose footprint crosses the seam are
drawn outside the 50x50 box on purpose; the tiles they occupy belong to the
neighbouring copy.

`8358*` carries the asterisk the original author gave it: it is only worth 8358
kW once the roboport is removed after construction and its 4x4 footprint
refilled with exactly four accumulators. Judged with the roboport left in place
it is worth **8184.5 kW** - less than the permanent-roboport tile, because 165
accumulators alone cannot carry 199 panels through the night.

```
8358 with roboport credited as 4 accumulators:  min(42x199, 49.6032x169) = 8358.0 kW
8358 with the roboport left in place:           min(42x199, 49.6032x165) = 8184.5 kW
8316 permanent, no credit needed:               min(42x198, 49.6032x168) = 8316.0 kW
```

Verify either yourself:

```bash
uv run python tools/verify_legacy_tile.py \
    legacy/blueprints/normal_50_permanent_roboport_8316.txt
```
