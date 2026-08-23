# 1. The problem

## 1.1 Physical setting

Factorio's planet Nauvis has a day/night cycle. A self-sufficient solar farm
must generate enough energy during the day to both run the base and charge
accumulators that carry it through the night. The classic "solar ratio"
question — how many accumulators per panel — has a closed form; the *hard*
question, and the one this repo attacks, is **geometric**: how much sustained
power can you fit into a fixed area once you also have to place the electric
network (substations, medium poles) and a roboport inside that same area?

The optimization domain is one **50x50 tile with periodic (toroidal)
boundaries**. Everything wraps: a substation near the right edge supplies
power to buildings near the left edge, because in the real game the next copy
of the tile is right there. Tileability is therefore a hard constraint, not a
nicety.

## 1.2 Buildings and footprints

| Building | Footprint | Supply area | Wire reach | Blueprint center offset |
| --- | --- | --- | --- | --- |
| Solar panel | 3x3 | — | — | (1.5, 1.5) |
| Accumulator | 2x2 | — | — | (1.0, 1.0) |
| Substation | 2x2 | 18x18 | 18 tiles | (1.0, 1.0) |
| Medium electric pole | 1x1 | 7x7 | 9 tiles | (0.5, 0.5) |
| Roboport | 4x4 | — | — | (2.0, 2.0) |

Footprints come from `util.block_indices(k, 0, size-1, grid)` calls in the
constructors. Supply areas come from `block_indices(k, 8, 9, …)` for
substations (an 18x18 window offset so the 2x2 substation sits centered) and
`block_indices(k, 3, 3, …)` for medium poles (7x7). Wire reach is a *circular*
range measured between building centers — see
[`legacy/support/utilities.py:circle_indices_mixed_offsets`](../support/utilities.py)
and §2.5.

A grid index `k` always means the **lower-left anchor tile** of a building,
with `(i, j) = divmod(k, 50)`. Coordinates are converted with
`util.index_grid`.

## 1.3 Power model

From [`legacy/parameters.py`](../parameters.py):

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

Sustained power `z` (kW) is the minimum of two linear expressions:

```
z <= SOLAR_PANEL_POWER * ETA_S * N_solar
   = 42 kW per panel

z <= ACCUMULATOR_CHARGE / DAY_DURATION / C_ON
       * (N_accumulator + f * N_roboport)
   = 49.6031746... kW per accumulator-equivalent
```

`f` is `roboport_substitution_factor`. A roboport occupies 16 tiles — the area
of four accumulators — so `f = 4` prices a roboport as if it were four
accumulators (i.e. "the roboport is free, it replaces accumulators you would
have placed anyway"), while `f = 0` charges it in full. Scripts set this
explicitly; both conventions appear in the repo.

Both constraints are written as `z - (coefficients) · x <= 0` with `z` a
continuous variable and the objective `minimize -z`.

`legacy/plot_solution.py` recomputes the same quantity in plain Python for its title:

```python
power = min(N_solar * 60 * 0.70,
            (N_acc + 4 * N_robo) * 5e3 / 420 / 0.24)
```

## 1.4 The 8316 target

The record configuration the repository is built around:

| Quantity | Count | Tiles |
| --- | --- | --- |
| Solar panels | 198 | 1782 |
| Accumulators | 168 | 672 |
| Roboport | 1 | 16 |
| Substations | 5 | 20 |
| Medium poles | 10 | 10 |
| **Total** | | **2500** |

That is an *exact cover* of the 50x50 tile — not one wasted square. Power:

```
solar side:        198 * 42            = 8316.0 kW
accumulator side:  168 * 49.6031746... = 8333.3 kW
z = min(...)                           = 8316.0 kW
```

So the panel count binds, and 198 panels is the whole game. These constants
appear as `TARGET_SOLAR = 198`, `TARGET_ACCUMULATORS = 168`,
`TARGET_POWER = 8316.0` in [`legacy/staged_core/target_highs.py`](../staged_core/target_highs.py).
The roboport is pinned at root `(23, 23)` (index 1173) — `ROBOT_ROOT` there,
and hardcoded as index `1173` throughout `legacy/objectives.py`.

For a 100x100 grid the code instead pins two roboports at indices `2323` and
`7373`, i.e. the centers of the bottom-left and top-right 50x50 quadrants.

## 1.5 What "feasible" means

A layout is admissible when all of the following hold:

1. **Non-overlap** — every tile is claimed by at most one building footprint
   (exactly one, in the exact-cover variants).
2. **Electric coverage** — every solar panel and accumulator has at least one
   of its tiles inside the supply area of some substation or medium pole.
3. **Connectivity** — the network forms one connected wire graph. Modeled
   either by lower-rank parent constraints in the MILP (§2.5) or by an exact
   graph oracle in the staged search (§7.2).
4. **Tileability** — copies of the tile must connect to each other. In the
   MILP this is forced by fixing corner substations 18 tiles apart across the
   seam; in the staged search it is verified exactly with a winding-lattice
   certificate.
5. **Roboport clearance** — the central 4x4 is reserved and must receive
   power.
6. **Color feasibility** (staged/Stage-A models only) — see §2.6.
