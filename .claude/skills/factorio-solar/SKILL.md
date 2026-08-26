---
name: factorio-solar
description: Run, extend or validate the config-driven Factorio solar tile optimizer. Use when asked to solve a tile, add a quality tier or planet, change the grid or network, search a network jointly with the packing, add a solver backend, or confirm game data. Covers the TOML config contract, the CP-SAT models and the verification rules.
---

# Factorio solar tile optimizer

Optimizes a periodic tile of solar panels + accumulators + electric network,
for any quality mix, driven entirely by TOML.

## Golden rules

0. **The grid is 50x50 and is not negotiable.** A roboport's logistic area is
   exactly 50x50 tiles at every quality, and roboport networks join when those
   areas touch, so only a 50x50 tile with one central roboport tiles into a
   single continuous logistic network. `constraints.roboport_logistics = true`
   enforces it — it accepts any whole multiple of 50 with one centred roboport
   per cell. Other sizes exist in `config/runs/` only as reference points.
1. **Never hardcode a game constant.** Every number lives in
   `config/game_data.toml`. Code reads it. (`tools/tradeoff_chart.py` still
   transcribes `alpha = 105` and the accumulator arithmetic — it is wrong to
   copy that pattern, and the fix has a working template in
   `tools/substation_tradeoff.py`, which loads the config.)
2. **Never add an unsourced number.** New values start `verified = false`.
   The loader refuses them unless the run sets `allow_unverified = true`, and
   `tests/test_config.py::test_shipped_game_data_is_fully_verified` fails if a
   shipped run depends on one. Confirm against wiki.factorio.com,
   lua-api.factorio.com or github.com/wube/factorio-data, then flip the flag
   and fill in `source`/`quote`. Bare scalars already in the file (entity
   footprints, `[quality.level]`) are human verified.
3. **Keep power arithmetic exact.** `PowerModel` uses `fractions.Fraction`
   throughout so CP-SAT gets an exact integer objective. Do not introduce
   floats into the ratio or objective path.
4. **Legendary is quality level 5, not 4.** Multipliers are functions of the
   level; getting this wrong makes every legendary number wrong.

## Commands

```bash
uv run factorio-solar config config/runs/nauvis_legendary_permanent_24885kw.toml    # validate + show derived model
uv run factorio-solar solve  config/runs/nauvis_legendary_permanent_24885kw.toml --blueprint -v
uv run factorio-solar solve  config/runs/nauvis_legendary_permanent_24885kw.toml \
    --seconds 300 --workers 32 -v --log-file results/run.log --output results/run.json
# blueprint from an already-saved solution, no re-solve
uv run factorio-solar blueprint config/runs/nauvis_legendary_permanent_24885kw.toml results/run.json \
    --output results/run.txt
uv run factorio-solar sweep --dry-run -v          # validate every planet x preset
uv run pytest -q
```

Set `--workers` to the host's core count. Override any run setting without
editing files: `--set solver.workers=8`. (`--set grid.rows=36` is rejected by
the roboport-logistics constraint.)

`solve --output` embeds the blueprint string in the JSON under `"blueprint"`,
and `solve --blueprint` prints it. The separate `blueprint` subcommand exists
so a long solve never has to be repeated just to get one. Blueprints carry
absolute snap-to-grid at the tile pitch; entities whose footprint wraps the
torus seam are emitted outside the snap box on purpose, because the tiles they
occupy belong to the neighbouring copy.

## Asking the right question

| flag | question it turns the solve into |
| --- | --- |
| *(none)* | maximise power for the config's network |
| `--fix-panels N --fix-accumulators N` | feasibility: does *this* build pack? |
| `--hint SOLUTION.JSON` | start from a known solution and try to improve it |
| `--search-poles N` / `--search-substations N` | place the network as variables (joint model) |
| `--search-allow-wrap` | joint model may lean on periodic copies for power |
| `--relax-network` | drop the network and the power rule entirely |
| `--exact-cover` | require every tile used |
| `--colour-cuts` | add the colour balance equations as redundant constraints |

`--relax-network` and `--search-*` are mutually exclusive.

**Try a relaxation before a hard search.** "Does it pack at all, ignoring the
network?" settled in 350 s what pinned-count searches had failed to answer in
hours. INFEASIBLE on a relaxation rules the target out for every network;
FEASIBLE proves the packing is not the obstacle and localises the difficulty.

**Pinned counts give no partial credit.** With both counts fixed the solver
emits nothing until a complete solution lands, so silence is not evidence —
not of difficulty, not of infeasibility. Do not read a quiet log as a result.

**Warm starts work when the hint solves the same model.** Reloading the
239-panel tile reaches 25 000 kW in 0.2 s instead of rediscovering it. Do not
hint a complete assignment into a *different* model: the 100x100 spent 18
minutes on hint repair for zero incumbents.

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
| `src/factorio_solar/network.py` | build a fixed network; minimum set cover |
| `src/factorio_solar/backends/cpsat.py` | `build_stage_b`, `build_joint`, solve |
| `src/factorio_solar/blueprint.py` | Factorio 2.0 blueprint, quality-aware |
| `src/factorio_solar/sweep.py` | planet x preset sweep |
| `src/factorio_solar/chart.py` | the design chart, the parity theorem, the two reach bounds |
| `tools/gpu_stage_a.py` | GPU stochastic local search over networks |
| `tools/oracle_dataset.py` | exact packability / capacity labels, in parallel |
| `tools/backward_search.py` | pack first, read the network off the holes |
| `tools/gpu_packability.py` | the CNN surrogate (trained; does not transfer) |
| `tools/` (rest) | trade-off charts and the standalone-25000 investigation |
| `legacy/` | pre-rewrite Gurobi/HiGHS code, unmaintained, imported by nothing |
| `archive/` | superseded material; agents are denied reads here |

## Two models

`build_stage_b` packs around a **fixed** network. Fast, and the right tool once
the distributor positions are known.

`build_joint` makes distributor positions **variables in the same model** as
the buildings: one boolean per legal root, `sum(...) == count` pinning the
budget, footprints competing for floor with the panels, and a placement legal
only when some distributor reaches it (`placement -> (d1 v d2 v ...)`).

Use it because a minimum cover is **not unique**. Every fixed-network mode
commits to whichever cover the lexicographic tie-break returned, so a negative
result is conditional on that one network. Not hypothetical: a mixed
1-substation network was recorded as refuted on an INFEASIBLE in 2.95 s, and
with positions searched the same shape yields an exact cover of all 2500 tiles.

Its weakness: with counts pinned it is poor at finding a *first* solution. Fix
the network and use `build_stage_b` when the pole positions are already known.

A building needs only **one** of its tiles powered. `_placements` enforces that
as a filter with a fixed network; `build_joint` as an implication. Requiring
every *tile* to be powered — what `network.minimum_cover` does — is stricter
than the game and rejects legal layouts.

## Network modes

`network.mode` is one of `explicit`, `lattice`, `auto`, `cover`, `reach`. All
five fix positions before the packer runs; `--search-*` bypasses them.

`reach` is Stage A: it solves for a network under the rule the packing actually
needs — every tile must be able to HOST a powered building — rather than the
stricter "every tile is powered" that `cover` enforces. That difference is worth
30 network tiles against 31, which is the whole margin the 8316 kW tile lives
in. See docs/18.

For a lattice, a building needs only one powered tile, so poles may sit further
apart than their supply area:

```
pitch <= supply_area + smallest_building - 1     and     pitch <= wire_reach
```

For legendary medium poles (supply 17, wire 19) that makes **pitch 18** the
unique optimum, so tile sides should be multiples of 18. `network.build()`
enforces this and explains any rejection. No lattice works on a 50-wide grid:
a 3-pole axis lands on row/column 24 or 25, inside a roboport spanning 23..26,
so the network must come from `cover` or a search.

## Sweeping planets and presets

`factorio-solar sweep` runs one job per (planet, preset), sequentially, writing
a standalone config + solution + blueprint per job and a `summary.md`. Presets
are in `sweep.PRESETS`; planets in `sweep.PLANETS` = nauvis, vulcanus, gleba.
**Fulgora and Aquilo are excluded** and `plan()` raises if passed either.

`--dry-run` builds and validates every job without solving — use it to check a
sweep before committing hours to it. A planet whose data is unverified is
skipped with a reason, never defaulted.

Sweep networks come from the automatic choice above: provably covering but
**not proven minimal**, so non-legendary sweep results are a lower bound.

## Adding a quality tier or planet

Add the tier to `[quality.tiers]` and `[quality.level]`, add a row to every
`[quality.multiplier.*]` family and every `[entity.*.supply_area]` /
`[wire_reach]` table. Cycle constants live in `[planet.<name>]`:
`day_duration_s`, `eta_bar`, `c_on` and `solar_multiplier`. Do **not** copy
Nauvis's `eta_bar = 0.70` / `c_on = 0.24` to another planet without confirming
its cycle shape — those two follow from the 50/20/10/20 shape, and the shape
must be verified per planet.

A planet with a short night can make accumulator discharge *rate* binding
rather than stored energy; `PowerModel.kw_per_accumulator_effective` handles
this and feeds the objective.

## Known obstructions

* **Colour rule.** With `c(i,j) = 2*(i%2) + (j%2)`, an exact cover requires the
  leftover colour counts to satisfy `m0-m3 = 0 (mod 3)` and `m1-m2 = 0 (mod 3)`.
  It counts **every leftover 1x1 tile** — a pole tile and bare ground are the
  same to the colouring. A single pole can therefore never give an exact cover.
  2x2 and 4x4 footprints are colour-neutral and cancel out.
* Necessary, **not sufficient**: 54x54 with 9 poles passes and is still
  infeasible. It also cannot refute the 50x50 at 239 panels — 60 legal vectors
  exist for 13 leftover tiles. Use it to kill candidate networks cheaply, never
  as a proof of impossibility.
* **A mod-3 row or column argument is invalid on a 50-wide periodic grid**: a
  3x3 panel wrapping the seam breaks it. The mod-2 colour rule survives only
  because 50 is even.
* Prefer `--exact-cover` off unless a cover is known to exist.

## Reference results

| run | kW | kW/tile | status | solve time |
| --- | --- | --- | --- | --- |
| `nauvis_normal_permanent_8316kw` (original problem) | 8 316 | 3.3264 | published reference | — |
| **`nauvis_legendary_replaceable_25000kw`** | **25 000** | **10.0000** | **best verified, in game; standalone after the 15.9.1 hand fix** | ~5 h |
| `nauvis_legendary_permanent_24885kw` (permanent roboport) | 24 885 | 9.9540 | proven optimal, verified in game | 208 s |
| `nauvis_18x18_legendary_none_3150kw` (reference) | 3 150 | 9.7222 | proven optimal | 0.7 s |
| `nauvis_36x36_legendary_none_12915kw` (reference) | 12 915 | 9.9653 | proven optimal | 10.7 s |
| `nauvis_54x54_legendary_none_29190kw` (reference) | 29 190 | 10.0103 | proven optimal | 349 s |

The ceiling on the 50x50 is **25 000 kW (10.0000 kW/tile)** with the roboport
credited as 4 accumulators, and a 239-panel layout attains it. Two of its
buildings sat below the tile box and were dark when the tile stood alone; moving
them to their other wrapped positions fixed that at no cost, so the tile is
standalone. See docs/15 15.9.1 - and note that it is a hand correction of a
solver result, not something the solver was asked for.

**Judge power where the entity sits, not where it wraps.** A 3x3 anchored on
the last row occupies rows 49..51; on the torus that wraps to rows 0..1 and a
pole at the top of the tile appears to light it. Runs whose blueprint gets
pasted set `constraints.standalone_power = true`; reference tiles that only
exist tiled must not. Check any layout with
`uv run python tools/standalone_check.py <config> <solution.json> [out.png]`.

What produced it, after four runs of the hard-constraint form returned nothing:

1. `--relax-network --fix-panels 239 --fix-accumulators 80` for the packing
   alone (OPTIMAL, 350 s).
2. `tools/soft_coverage.py`, which makes coverage the OBJECTIVE - each building
   gets a `lit` indicator that may only be true when a pole reaches it, and the
   model maximises how many are lit - warm started from that packing.

**When a pinned model reports nothing, make its hard requirement an objective.**
A layout that is either complete or nonexistent gives CP-SAT no gradient; the
same question scored per building climbs steadily. Watch also for a piece
budget that fills the area exactly: 239*9 + 80*4 + 13 + 16 = 2500 turns
at-most-one into an exact cover and kills the search.

`docs/15-status.md` is the live record of what is proven, open and already
tried; this file is the how-to. Check it before starting work.

Runtime scales super-polynomially in tile area (x4 area cost x14.5 time, x2.25
area cost x32.7 time). The *proof* is what costs — a solution within 1% of
final appears in under a tenth of the total time. Always pass `--seconds`.

## Running long solves

Use `tmux`, not `nohup`. Both `nohup ... &` and `setsid nohup ... < /dev/null &`
have been seen dying within a minute of the launching shell closing, silently:
no traceback, no OOM record. Verify a detached run survived by **reconnecting**
and checking, never from the session that launched it.

Beware `pkill -f <pattern>`: the pattern matches the issuing shell's own
command line and kills it mid-script. Kill by PID, or split the literal
(`"search-pole""s 13"`) so the pattern cannot match itself.
