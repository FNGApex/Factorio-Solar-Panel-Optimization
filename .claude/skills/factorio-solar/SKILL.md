---
name: factorio-solar
description: Run, extend or validate the config-driven Factorio solar tile optimizer. Use when asked to solve a tile, add a quality tier or planet, change the grid or network, add a solver backend, or confirm game data. Covers the TOML config contract, the CP-SAT backend and the verification rules.
---

# Factorio solar tile optimizer

Optimizes a periodic tile of solar panels + accumulators + electric network,
for any quality mix, driven entirely by TOML.

## Golden rules

0. **The grid is 50x50 and is not negotiable.** A roboport's logistic area is
   exactly 50x50 tiles at every quality, and roboport networks join when those
   areas touch, so only a 50x50 tile with one central roboport tiles into a
   single continuous logistic network. `constraints.roboport_logistics = true`
   enforces it; other sizes exist in `config/runs/` only as reference points.
1. **Never hardcode a game constant.** Every number lives in
   `config/game_data.toml` with a `source` URL and a `quote`. Code reads it.
2. **Never add an unsourced number.** New values start `verified = false`.
   The loader refuses them unless the run sets `allow_unverified = true`, and
   `tests/test_config.py::test_shipped_game_data_is_fully_verified` fails if a
   shipped run depends on one. Confirm against wiki.factorio.com,
   lua-api.factorio.com or github.com/wube/factorio-data, then flip the flag
   and fill in `source`/`quote`.
3. **Keep power arithmetic exact.** `PowerModel` uses `fractions.Fraction`
   throughout so CP-SAT gets an exact integer objective. Do not introduce
   floats into the ratio or objective path.
4. **Legendary is quality level 5, not 4.** Multipliers are functions of the
   level; getting this wrong makes every legendary number wrong.

## Commands

```bash
uv run factorio-solar config config/runs/legendary_50.toml    # validate + show derived model
uv run factorio-solar solve  config/runs/legendary_50.toml --blueprint -v
uv run factorio-solar solve  config/runs/legendary_50.toml \
    --seconds 300 --workers 28 -v --log-file results/run.log --output results/run.json
# blueprint from an already-saved solution, no re-solve
uv run factorio-solar blueprint config/runs/legendary_50.toml results/run.json \
    --output results/run.txt
uv run factorio-solar sweep --dry-run -v          # validate every planet x preset
uv run factorio-solar sweep --seconds 900 --workers 28 -v
uv run pytest -q
```

`solve --output` now embeds the blueprint string in the JSON under
`"blueprint"`, and `solve --blueprint` prints it. The separate `blueprint`
subcommand exists so a long solve never has to be repeated just to get one.
Blueprints carry absolute snap-to-grid at the tile pitch; entities whose
footprint wraps the torus seam are emitted outside the snap box on purpose,
because the tiles they occupy belong to the neighbouring copy.

Override any run setting without editing files: `--set solver.workers=8`.
(`--set grid.rows=36` is rejected by the roboport-logistics constraint.)

### Verbosity

| flag | console |
| --- | --- |
| *(none)* | result block only |
| `-v` | phase lines + rate-limited incumbents |
| `-vv` | every incumbent + detail |
| `-vvv` | + CP-SAT's own search log |
| `--log-file PATH` | everything at DEBUG, whatever the console shows |

Watch the `bound` column: when incumbent meets bound the answer is proven
optimal. Under ~0.5% gap, more time buys certainty rather than power.

## Layout

| Path | Purpose |
| --- | --- |
| `config/game_data.toml` | game constants + provenance (data, not code) |
| `config/runs/*.toml` | one file per run: grid, qualities, network, solver |
| `src/factorio_solar/config.py` | load, validate, derive exact power model |
| `src/factorio_solar/geometry.py` | torus windows, footprints, supply masks |
| `src/factorio_solar/network.py` | build the network (lattice or explicit) |
| `src/factorio_solar/backends/cpsat.py` | CP-SAT model + solve |
| `src/factorio_solar/blueprint.py` | Factorio 2.0 blueprint, quality-aware |

## Sweeping planets and presets

`factorio-solar sweep` runs one job per (planet, preset), sequentially, writing
a standalone config + solution + blueprint per job and a `summary.md`. Presets
are in `sweep.PRESETS`; planets in `sweep.PLANETS` = nauvis, vulcanus, gleba.
**Fulgora and Aquilo are excluded** and `plan()` raises if passed either.

`--dry-run` builds and validates every job without solving — use it to check a
sweep before committing hours to it. A planet whose data is unverified is
skipped with a reason, never defaulted.

The network is chosen automatically per quality:
`pitch = min(supply_area + smallest_building - 1, wire_reach)`, then the
cheaper of pole/substation lattice wins. This is provably covering but **not
proven minimal** — hand-optimised networks beat it below legendary quality, so
non-legendary sweep results are a lower bound.

## Adding a quality tier or planet

Add the tier to `[quality.tiers]` and `[quality.level]`, add a row to every
`[quality.multiplier.*]` family and every `[entity.*.supply_area]` /
`[wire_reach]` table. Cycle constants live in `[planet.<name>]`: `day_duration_s`, `eta_bar`, `c_on`
and `solar_multiplier`. Do **not** copy Nauvis's `eta_bar = 0.70` /
`c_on = 0.24` to another planet without confirming its cycle shape — those two
follow from the 50/20/10/20 shape, and the shape must be verified per planet.

A planet with a short night can make accumulator discharge *rate* binding
rather than stored energy; `PowerModel.kw_per_accumulator_effective` handles
this and feeds the objective.

## Choosing a network pitch

A building needs only one powered tile, so poles may sit further apart than
their supply area. The unpowered gap must be narrower than the **smallest**
building (the 2x2 accumulator), and the pitch must be within wire reach:

```
pitch <= supply_area + 1        and        pitch <= wire_reach
```

For legendary medium poles (supply 17, wire 19) that makes **pitch 18** the
unique optimum, so tile sides should be multiples of 18. `network.build()`
enforces this and explains any rejection.

## Known obstructions

* **Colour rule.** With `c(i,j) = 2*(i%2) + (j%2)`, an exact cover requires the
  pole colour counts to satisfy `m0-m3 = 0 (mod 3)` and `m1-m2 = 0 (mod 3)`.
  A single pole can therefore never give an exact cover.
* The colour rule is necessary but **not sufficient** — 54x54 with 9 poles
  passes it and is still infeasible. Prefer `--exact-cover` off unless you
  know a cover exists.

## Reference results

| run | kW | kW/tile | status | solve time |
| --- | --- | --- | --- | --- |
| `normal_50` (original problem) | 8 316 | 3.3264 | published reference | — |
| **`legendary_50`** (canonical) | **24 885** | **9.9540** | **proven optimal** | 208 s |
| `legendary_18` (reference) | 3 150 | 9.7222 | proven optimal | 0.7 s |
| `legendary_36` (reference) | 12 915 | 9.9653 | proven optimal | 10.7 s |
| `legendary_54` (reference) | 29 190 | 10.0103 | proven optimal | 349 s |

Ceilings: 10.0853 kW/tile unconstrained; 9.9844 once the 9 poles and the
central roboport are paid for on a 50x50 grid.

Runtime scales super-polynomially in tile area (x4 area cost x14.5 time, x2.25
area cost x32.7 time). The *proof* is what costs — a solution within 1% of
final appears in under a tenth of the total time. Always pass `--seconds`.
