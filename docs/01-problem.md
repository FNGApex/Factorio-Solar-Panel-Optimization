# 1. The problem

## 1.1 Physical setting

Factorio's planet Nauvis has a day/night cycle. A self-sufficient solar farm
must generate enough energy during the day to both run the base and charge
accumulators that carry it through the night. The "solar ratio" question — how
many accumulators per panel — has a closed form. The question this repository
attacks is geometric: how much sustained power fits into a fixed area once the
electric network (substations, medium poles) and a roboport must go inside that
same area?

The optimization domain is one 50x50 tile with periodic (toroidal) boundaries.
Everything wraps: a substation near the right edge supplies power to buildings
near the left edge, because in the game the next copy of the tile is there.
Tileability is a hard constraint.

## 1.2 Buildings and footprints

| Building | Footprint | Supply area | Wire reach | Blueprint center offset |
| --- | --- | --- | --- | --- |
| Solar panel | 3x3 | — | — | (1.5, 1.5) |
| Accumulator | 2x2 | — | — | (1.0, 1.0) |
| Substation | 2x2 | 18x18 | 18 tiles | (1.0, 1.0) |
| Medium electric pole | 1x1 | 7x7 | 9 tiles | (0.5, 0.5) |
| Roboport | 4x4 | — | — | (2.0, 2.0) |

These are the normal-quality values. Quality changes the supply area and the
wire reach; the maintained package reads every one of them, per tier, from
`config/game_data.toml`. See [04-legendary-data.md](04-legendary-data.md).

In `legacy/`, footprints come from `util.block_indices(k, 0, size-1, grid)`.
Supply areas come from `block_indices(k, 8, 9, …)` for substations (an 18x18
window offset so the 2x2 substation sits centered) and `block_indices(k, 3, 3, …)`
for medium poles (7x7). Wire reach is a circular range measured between
building centers — see
[`legacy/support/utilities.py:circle_indices_mixed_offsets`](../legacy/support/utilities.py)
and §2.5 of the archived `02-model.md`.

A grid index `k` is the lower-left anchor tile of a building, with
`(i, j) = divmod(k, 50)`. Coordinates are converted with `util.index_grid` in
`legacy/`, and with `Config.index` / `Config.coordinate` in the maintained
package.

## 1.3 Power model

The normal-quality Nauvis constants, as they appear in
[`legacy/parameters.py`](../legacy/parameters.py):

```python
GRID_SIZE = 50            # tile side
SOLAR_SIZE = 3            # solar panel footprint
ACCUMULATOR_SIZE = 2
SUBSTATION_SIZE = 2
ROBOPORT_SIZE = 4

DAY_DURATION = 7*60       # 420 s of "not fully lit" time to bridge
ETA_S = 0.70              # effective daily solar duty factor
C_ON = 0.24               # share of the cycle the accumulators must carry
ACCUMULATOR_CHARGE = 5e3  # kJ stored per accumulator
SOLAR_PANEL_POWER = 60    # kW peak per panel
```

The maintained package holds no such constants. It derives the same quantities
from `config/game_data.toml`, where each value carries a source and a quote and
the loader rejects anything unverified. `factorio_solar.config.PowerModel`
computes them as exact `Fraction`s.

Sustained power `z` (kW) is the minimum of two linear expressions:

```
z <= SOLAR_PANEL_POWER * ETA_S * N_solar
   = 42 kW per panel

z <= ACCUMULATOR_CHARGE / DAY_DURATION / C_ON
       * (N_accumulator + f * N_roboport)
   = 49.6031746... kW per accumulator-equivalent
```

`f` is the roboport substitution factor. A roboport occupies 16 tiles — the
area of four accumulators — so `f = 4` prices a roboport as if it were four
accumulators, on the reasoning that it is removed once the farm is built and
its tiles are refilled with accumulators. `f = 0` charges it in full. Both
conventions are in use. In `legacy/` it is the `roboport_substitution_factor`
argument of each constructor; in the maintained package it is
`[roboports] accumulator_substitution` in the run TOML, defaulting to 0.

In the MILP both constraints are written as `z - (coefficients) · x <= 0` with
`z` continuous and the objective `minimize -z`. The CP-SAT backend scales the
same two expressions to integers (`PowerModel.integer_objective`) and maximizes
`z` directly.

`legacy/plot_solution.py` recomputes the same quantity in plain Python for its
title:

```python
power = min(N_solar * 60 * 0.70,
            (N_acc + 4 * N_robo) * 5e3 / 420 / 0.24)
```

## 1.4 The 8316 target

The record configuration of the original project:

| Quantity | Count | Tiles |
| --- | --- | --- |
| Solar panels | 198 | 1782 |
| Accumulators | 168 | 672 |
| Roboport | 1 | 16 |
| Substations | 5 | 20 |
| Medium poles | 10 | 10 |
| **Total** | | **2500** |

That is an exact cover of the 50x50 tile. Power:

```
solar side:        198 * 42            = 8316.0 kW
accumulator side:  168 * 49.6031746... = 8333.3 kW
z = min(...)                           = 8316.0 kW
```

The panel count binds. These constants appear as `TARGET_SOLAR = 198`,
`TARGET_ACCUMULATORS = 168`, `TARGET_POWER = 8316.0` in
[`legacy/staged_core/target_highs.py`](../legacy/staged_core/target_highs.py).
The roboport is pinned at root `(23, 23)` (index 1173) — `ROBOT_ROOT` there,
and hardcoded as index `1173` in `legacy/objectives.py`.

For a 100x100 grid the legacy code pins two roboports at indices `2323` and
`7373`, the centers of the bottom-left and top-right 50x50 quadrants.

At legendary quality the ratios change and the target moves. See
[05-legendary-geometry.md](05-legendary-geometry.md) and
[08-status.md](08-status.md).

## 1.5 What "feasible" means

A layout is admissible when all of the following hold:

1. **Non-overlap** — every tile is claimed by at most one building footprint
   (exactly one, in the exact-cover variants).
2. **Electric coverage** — every solar panel and accumulator has at least one
   of its tiles inside the supply area of some substation or medium pole.
3. **Connectivity** — the network forms one connected wire graph. Modeled
   either by lower-rank parent constraints in the MILP (archived `02-model.md`
   §2.5) or by an exact graph oracle in the staged search (archived
   `07-staged-search.md` §7.2).
4. **Tileability** — copies of the tile must connect to each other. In the
   MILP this is forced by fixing corner substations 18 tiles apart across the
   seam; in the staged search it is verified with a winding-lattice
   certificate.
5. **Roboport clearance** — the central 4x4 is reserved and must receive
   power.
6. **Color feasibility** (staged and Stage-A models only) — see the archived `02-model.md` §2.7.
