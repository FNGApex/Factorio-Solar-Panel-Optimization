# Factorio Solar Panel Optimization

**This repository is a fork.** It began as
[a MILP optimizer for a 50x50 periodic Factorio solar tile](#the-original-project),
and it is now a configuration-driven, quality-aware CP-SAT solver for the same
problem. The original code is preserved, unmaintained, under
[`legacy/`](legacy/README.md), with its attribution kept in full.

## The problem

Find the densest **periodic 50x50 tile** of a Factorio solar farm: solar panels
and accumulators, plus the electric network that powers them, arranged so that
copies of the tile stitch together seamlessly in every direction.

The 50x50 grid is fixed, and that is not an arbitrary choice. A roboport's
logistic area is **exactly 50x50 tiles**, and two roboports join the same
logistic network when their areas touch. So a 50x50 tile with one central
roboport is the only geometry whose copies link into one continuous logistic
network — which is what makes the result usable as an infinitely tileable,
self-constructing power block rather than a pretty screenshot.

## The original project

The original solved this as a mixed-integer linear program over binary
placement variables, split into a Stage A that chose the electric network and a
Stage B that packed the leftover floor, solved with HiGHS through
`scipy.optimize.milp` and `highspy`. Its headline result, at **normal quality**,
is a tile producing **8316 kW**: 198 solar panels, 168 accumulators, 5
substations, 10 medium poles and 1 roboport, an exact cover of all 2500 tiles.

That code still works. It lives in [`legacy/`](legacy/README.md) and must be run
from inside that directory; its README says what runs, what was removed and why.
Its problem statement, its two-stage formulation and its 50x50 geometry are the
foundation everything here is built on.

## What this fork changes

- **External TOML configuration.** No game constants live in code. A run is a
  file: grid, planet, per-entity quality, roboport placement, network mode,
  solver limits. See `config/runs/nauvis_legendary_permanent_24885kw.toml`.
- **Sourced and verified game data.** `config/game_data.toml` carries every
  number together with its source URL and the quoted text it came from. The
  loader **refuses** any value marked `verified = false` unless the run
  explicitly opts in with `allow_unverified`. Guessed numbers cannot silently
  enter a result.
- **Space Age quality support.** Quality is per entity, and the multipliers are
  modelled properly: solar-panel output follows `1 + 0.3 x level` while
  accumulator capacity follows `1 + level`, and legendary is level **5**, not 4.
  The two attributes are on different curves, which changes the optimal
  panel-to-accumulator ratio, not just the score.
- **A multi-core CP-SAT backend.** OR-Tools CP-SAT replaces single-threaded
  HiGHS; `--workers` scales across cores.
- **Per-planet support.** Nauvis, Vulcanus, Gleba, Fulgora and Aquilo each have
  their own solar multiplier and day/night cycle, all in the data file.
- **A sweep runner.** `factorio-solar sweep` solves every planet x quality
  preset in turn and collects the results.
- **Blueprint output for Factorio 2.0**, including quality tags, so a legendary
  layout pastes in as legendary.
- **Rendering**, with optional periodic neighbours and supply-area overlays.
- **Tests and packaging.** A `uv` project, a committed lockfile, and a `pytest`
  suite.

## Headline result

A 50x50 **all-legendary** tile:

| | permanent roboport | temporary roboport |
| --- | --- | --- |
| Sustained power | 24,885 kW | **25,000 kW** |
| Per tile | 9.9540 | **10.0000 kW/tile** |
| Solar panels | 237 | **239** |
| Accumulators | 84 | **80** (+4 from the roboport) |
| Medium poles | 10 | 10 |
| Roboports | 1 (central) | 1 (central) |
| Substations | 0 | 0 |

Both are verified in game: they tile, and every building is powered before a
neighbour is placed. Each picture shades the pole supply areas and would mark
in red any building left unpowered with the tile standing on its own.

**24,885 kW — permanent roboport.** 237 solar panels, 84 accumulators, 10
medium poles, 1 roboport. Blueprint:
`nauvis_legendary_permanent_24885kw` — <https://factoriobin.com/post/l7zj6e>

![24,885 kW tile, permanent roboport](docs/images/nauvis_legendary_permanent_24885kw_standalone.png)

**25,000 kW — replaceable roboport.** 239 solar panels, 80 accumulators, 10
medium poles, 1 roboport removed after construction and replaced by four
accumulators. This is the arithmetic ceiling for a credited 50x50 tile, and it
is standalone after the two-entity correction described below. Blueprint:
`nauvis_legendary_replaceable_25000kw` — <https://factoriobin.com/post/svqz2y>

![25,000 kW tile, fully standalone](docs/images/nauvis_legendary_replaceable_25000kw_ingame_standalone.png)

An earlier 24,990 kW tile from the same cell is superseded by this one and no
longer shipped: same quality, same roboport policy, one panel fewer.

The original solved the same 50x50 problem at normal quality and produced 8316
kW; this tile is that method carried into Space Age quality, where the different
component ratios apply.

The two columns differ only in how the roboport is accounted. It is needed
while the farm builds itself; afterwards it can be removed and its 16 tiles
refilled with exactly four accumulators, so the right-hand column credits it as
4 accumulators of storage. See
[`docs/12`](docs/12-legendary-geometry.md#128-crediting-a-temporary-roboport).

## The 25,000 kW question

**25,000 kW is the arithmetic ceiling** for a credited 50x50 tile: it is
reachable only at 239 panels and 80 accumulators, which leaves exactly 13 tiles
for the electric network.

**A 239-panel layout reaches it, and it is standalone.** It was not, at first:
two entities sat below the tile box — a solar panel at (49, 41) and an
accumulator at (49, 39) — in the ground the next copy occupies, so a single
pasted tile ran two buildings short.

![25,000 kW tile before the fix, two warning icons at the bottom edge](docs/images/nauvis_legendary_replaceable_25000kw_ingame_before.png)

The fix costs nothing, and it is worth understanding because the same trap
applies to any tile solved on a torus. An entity anchored at row 49 spanning
rows 49–51, and the same entity anchored at row −1 spanning rows −1–1, are the
**same entity**: the blueprint only chooses which copy to draw. The solver had
no reason to prefer either, because its power rule allowed wrapping. One choice
sits inside the tile's own supply areas; the other does not. Moving both
entities up by 50 gives 239 of 239 panels and 80 of 80 accumulators connected,
with no change to the packing, the power or the tiling.

![25,000 kW tile after the fix, fully standalone](docs/images/nauvis_legendary_replaceable_25000kw_ingame_standalone.png)

> **This tile is a hand modification of a solver result, not a solver result.**
> The packing came from a run whose power rule permitted wrapping, and the
> correction was applied afterwards with `tools/wrap_fix.py`. The solver has
> never been asked for a standalone tile at this cell. Everything else in this
> README is machine-produced.

Runs now set `constraints.standalone_power`, which judges power at the tile a
building actually occupies, and `tools/standalone_check.py` reports and draws
any building that fails. A 25,095 kW cell (9 poles, 239 panels + 81
accumulators) is not refuted by the counting bounds below and has a search in
flight — standalone already proven INFEASIBLE, tiled still UNKNOWN — see
`docs/15-status.md` §15.3.

## Normal quality is closed, and two ceilings are now proven

The original project's own problem — normal quality, a 50x50 tile — is now
fully closed. Two counting bounds, `chart.reach_floor` and
`chart.axis_span_floor` (`docs/18-stage-a-conditions.md` §18.0), refute every
chart cell above 8358 kW at every substation count, and Stage B was already
proven optimal given the 8358 network. So **8358.0 kW is PROVEN the ceiling
for a 50x50 normal-quality tile with a replaced roboport** — no network and
no packing can beat it.

Getting there required finding the condition a Stage A network needs and
neither doc had stated: **cover propagation**
(`docs/19-packability-hypotheses.md`). A network can satisfy every rule this
project could state — reach, roboport power, no overlap, connectivity, the
colour cut — and still fail to pack, because a tile with one legal covering
forces it, the forced placement removes options from its neighbours, and a
cascade of such steps can leave some tile with none. Screened by that rule
before the solver ever sees a candidate, generating networks from scratch
stopped being hopeless: of 20,256 generated networks for the 8358 cell,
2,215 survived screening and 34 packed.

That screening produced **two tiles this project invented**, both proven
optimal, both an exact 2500/2500 tile cover, and both sharing zero
distributor positions with the tiles the original author published:

| | `nauvis_normal_permanent_8316kw_invented` | `nauvis_normal_replaceable_8358kw_invented` |
| --- | --- | --- |
| Power | 8,316 kW | 8,358 kW |
| Panels / accumulators | 198 / 168 | 199 / 165 |
| Substations / poles | 7 / 2 | 7 / 5 |
| Roboport | permanent, no swap | replaceable |

The permanent-roboport tile is the practically important one: a design that
is only optimal after the roboport is swapped out for accumulators asks the
player to do surgery on every copy of the tile, and this one needs none. See
`docs/18-stage-a-conditions.md` and `docs/19-packability-hypotheses.md` for
the full derivation and measurements.

> **These two are TILED designs, not standalone tiles.** Measured at their
> literal blueprint coordinates: every building is powered, but the
> distributors form **three** separate electric grids for the 8316 tile and
> **four** for the 8358 one when a single copy is pasted with no neighbour. In
> a field they are one grid, which is what the solver was asked for — Stage A
> enforced connectivity on the torus, and the wires joining those groups cross
> the seam. The author's published tiles are one grid either way, so on this
> axis his are stronger. Moving entities cannot fix it: it is wire topology,
> not drawing. See `docs/sessions/2026-08-26-standalone.md`.

## Benchmark: from nothing to a tile

**MEASURED**, on the machine below, with `tools/bench_cold_start.py`. Cold means
cold: no seed network, no hint, no packable example to perturb. The clock starts
on a random board and stops when a pasteable blueprint exists.

| | |
| --- | --- |
| CPU | AMD Ryzen 9 9950X3D, 16 cores / 32 threads |
| GPU | NVIDIA RTX 5080, 16 GB (generation only) |
| Solver | 28 CP-SAT workers, 60 s budget per candidate |

### Permanent roboport — 8316.0 kW

```text
generate     608 networks                                       202.7 s
screen       62 survive cover propagation (10.2%)                 2.3 s
solve        first packing network after 3 candidates            120.2 s
blueprint    8316.0 kW, 2500/2500 tiles                            1.1 s
                                                          ------------
TOTAL                                                          326.3 s
```

### Replaceable roboport — 8358.0 kW

```text
generate     2883 networks                                       37.0 s
screen       261 survive cover propagation (9.1%)                10.7 s
solve        first packing network after 2 candidates           123.8 s
blueprint    8358.0 kW, 2500/2500 tiles                           2.5 s
                                                          ------------
TOTAL                                                          174.0 s
```

So **under three minutes for the replaceable tile and about five and a half for
the permanent one**, on one desktop, starting from nothing.

### What the numbers say

**The permanent-roboport cell is roughly twice the work**, and the difference is
entirely in generation. Its cell spends 7 substations and 2 poles where the
replaceable one spends 7 and 5, and the generator finds valid networks for it far
more slowly — 3 networks/s against 78/s. Screening and solving cost about the
same for both.

**Under-generating fails outright.** The same permanent-roboport run at half the
generator steps produced 168 networks, 15 survivors, and **no packing network at
all** in the solve budget. The pool has to be large enough that ~10% survival
still leaves dozens of candidates; a handful is not enough.

**Over-generating is merely wasteful.** The replaceable run at the permanent
run's settings generated 40 762 networks and spent 167 s screening them to find a
tile it could have found from 261. That is where the 605 s in the project's first
measurement of this went, and it is why the tuned figure above is the honest one.

**The screen is what makes any of this work.** Roughly one candidate in ten
survives cover propagation, and only survivors are worth a solve. Without it the
same search spends its entire budget on networks that a 30 ms proof would have
refused — which is exactly how this project spent a day concluding, wrongly, that
cold generation never produces a packable network.

## Quickstart

Requires [`uv`](https://docs.astral.sh/uv/) and Python 3.12+.

```bash
uv sync
```

Then:

```bash
# validate a run config and print the model it describes
uv run factorio-solar config config/runs/nauvis_legendary_permanent_24885kw.toml

# solve it
uv run factorio-solar solve config/runs/nauvis_legendary_permanent_24885kw.toml \
    --workers 30 --seconds 1800 --output results/nauvis_legendary_permanent_24885kw.json

# emit a Factorio 2.0 blueprint string (quality tags included)
uv run factorio-solar blueprint config/runs/nauvis_legendary_permanent_24885kw.toml results/nauvis_legendary_permanent_24885kw.json

# render it
uv run factorio-solar plot config/runs/nauvis_legendary_permanent_24885kw.toml results/nauvis_legendary_permanent_24885kw.json \
    --out results/nauvis_legendary_permanent_24885kw.png

# solve every planet x quality preset
uv run factorio-solar sweep --out results/sweep

# tests
uv run pytest -q
```

The suite is the record of what is verified, so its state is logged rather than
assumed. Last full green run: **2026-08-25**, `131 passed`, on the
`stage-a-design-chart` branch after the hop-indexed connectivity change and the
`network.max_depth` wiring. Every run config in `config/runs/` is now covered by
a test that actually builds its network - a gap that let `nauvis_normal_permanent_8316kw.toml` ship
an unbuildable one.

Useful flags: `--set SECTION.KEY=VALUE` overrides any run setting from the
command line and is repeatable; `-v` / `-vv` / `-vvv` control progress detail,
with `-vvv` surfacing the solver's own log; `--hint solution.json` warm-starts
from a previous solution; `--exact-cover` demands that every tile be used.
Each subcommand's `--help` lists the rest.

## Repository layout

| Path | Contents |
| --- | --- |
| `src/factorio_solar/` | The maintained package: CLI, config loader, geometry, network, CP-SAT backend, blueprint, plot, sweep |
| `config/game_data.toml` | Every game constant, with its source and quote |
| `config/runs/` | One TOML per run |
| `tests/` | The pytest suite |
| `docs/` | Reference documentation: 01, 03, 10–15, 17–19 (02, 04–09, 16 are archived), plus `docs/sessions/` for point-in-time session records |
| `tools/` | Analysis scripts: trade-off charts, Stage A generation and search, the packability oracle and its learned surrogate, standalone-power checks |
| `blueprints/` | Ready-to-paste Factorio blueprint strings |
| `results/` | Solver output — local, gitignored |
| `legacy/` | The original optimizer, unmaintained, kept for provenance |

## Documentation

[`docs/`](docs/README.md) is a full reference, written from the source.
[`docs/01-problem.md`](docs/01-problem.md) covers the problem and the game
physics, [`docs/13-architecture.md`](docs/13-architecture.md) how this fork is
put together. [`docs/11-legendary-data.md`](docs/11-legendary-data.md) is the
research dossier behind every number in `game_data.toml`, and
[`docs/12-legendary-geometry.md`](docs/12-legendary-geometry.md) explains why
the legendary tile looks the way it does.
[`docs/15-status.md`](docs/15-status.md) records what is proven, what is open,
and what was tried and failed. [`docs/18-stage-a-conditions.md`](docs/18-stage-a-conditions.md)
and [`docs/19-packability-hypotheses.md`](docs/19-packability-hypotheses.md)
cover what a Stage A network must satisfy to pack, including the ceiling proof
and the cover-propagation condition above. Docs 02, 04–09 and 16 documented
the legacy pipeline; they have been archived to `archive/docs/` now that the
maintained package covers the same ground, and are no longer part of what an
assistant reads in this repository.

## Licence

MIT. See [`LICENSE`](LICENSE).
