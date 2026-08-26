# Blueprints

**The blueprint strings are not stored in this repository.** They live on
factoriobin, and this file is the index.

That is a deliberate choice rather than an oversight. A Factorio blueprint is a
base64-encoded zlib blob tens of kilobytes long: it diffs as one unreadable
line, bloats every clone that will never use it, and GitHub is not where the
Factorio community looks for one. factoriobin renders a blueprint, shows its
contents, and hands over a string in one click, which is what a person actually
wants.

`.gitignore` in this directory ignores `*.txt` so a locally generated blueprint
is never committed by accident.

## The tiles

| tile | power | quality | roboport | link |
| --- | ---: | --- | --- | --- |
| `nauvis_legendary_replaceable_25000kw` | 25 000 kW | legendary | replaceable | <https://factoriobin.com/post/svqz2y> |
| `nauvis_legendary_permanent_24885kw` | 24 885 kW | legendary | permanent | <https://factoriobin.com/post/l7zj6e> |
| `nauvis_normal_permanent_8316kw_invented` | 8 316 kW | normal | permanent | _not for release — tiled only_ |
| `nauvis_normal_replaceable_8358kw_invented` | 8 358 kW | normal | replaceable | _not for release — tiled only_ |

**Which one to build.** `nauvis_legendary_replaceable_25000kw` — 239 legendary
solar panels, 80 legendary accumulators, 10 legendary medium poles and one
central legendary roboport credited as four accumulators, at 10.0000 kW/tile.
That is the arithmetic ceiling for a credited 50x50, it is verified in game, and
it is standalone after a two-entity hand correction; see `docs/15-status.md`
§15.9.1, including the note that it is a hand modification of a solver result
rather than a solver result.

If you want a tile that keeps its roboport, build
`nauvis_legendary_permanent_24885kw` instead.

**Do not publish the two `_invented` normal-quality tiles yet.** Every building
in them is powered, but pasted alone their distributors form three and four
separate electric grids respectively — they are correct in a field and wrong on
their own. The author's tiles are one grid either way.

**Which ones are ours.** The legendary tiles and the two `_invented` normal
tiles were produced by this project. The normal-quality 8316 kW and 8358 kW
tiles published by the original author are decoded under `legacy/blueprints/`
and are his work, not ours.

## Regenerating a string

Nothing here is lost by not being committed. Any tile can be rebuilt from its
config:

```bash
# solve and print the string
uv run factorio-solar solve config/runs/<run>.toml --blueprint

# or emit from a saved solution, without re-solving
uv run factorio-solar blueprint config/runs/<run>.toml results/<run>.json \
    --output blueprints/<name>.txt
```

If a tile was solved under a power rule that allows wrapping, check it before
pasting — an entity hanging over the seam can be dark when the tile stands
alone, and `tools/wrap_fix.py` moves it to its other wrapped position at no
cost. `tools/standalone_check.py` reports and draws any building that fails.
