# 2. The MILP model

> **Legacy.** This document describes the original HiGHS/scipy pipeline, which
> now lives unmaintained under [`legacy/`](../legacy/README.md) and is kept for
> provenance only. Its scripts must be run from inside `legacy/` because their
> imports are relative to that directory. The maintained solver is the
> config-driven package in `src/factorio_solar/` — see
> [13-architecture.md](13-architecture.md).

Every constructor in `legacy/` returns the same 8-tuple, which the entry
scripts hand straight to `scipy.optimize.milp` (or to `highspy` via
`legacy/staged_core/highs_evaluators.build_highs_model`):

```python
(A, b_lb, b_ub, n, c, lb, ub, integrality)
```

| Element | Meaning |
| --- | --- |
| `A` | constraint matrix, rows = constraints (dense `ndarray` or CSR) |
| `b_lb`, `b_ub` | row bounds; `b_lb == b_ub` is an equality, `-inf` a one-sided cut |
| `n` | number of columns (variables) |
| `c` | objective coefficients; the model always **minimizes** |
| `lb`, `ub` | column bounds; fixing a variable means `lb[i] == ub[i]` |
| `integrality` | 1 = integer/binary column, 0 = continuous |

Note the transposes: most constructors build `A` as `(variables, rows)` and
return `A.T`, because blocks are appended with `np.hstack` of column vectors.

## 2.1 Variable layout

With `d = grid`, `dd = d*d = 2500`, the canonical Stage-B / A+B vector is:

```
x[0      : dd    ]   solar panel anchors      (binary)
x[dd     : 2*dd  ]   accumulator anchors      (binary)
x[2*dd   : 3*dd  ]   substation anchors       (binary)
x[3*dd   : 4*dd  ]   roboport anchors         (binary)
x[4*dd   : 5*dd  ]   medium pole anchors      (binary)
x[5*dd            ]  z, sustained power       (continuous, ub = inf)
```

Stage-A models drop the packing blocks entirely:

```
x[0    : dd  ]   substation anchors
x[dd   : 2*dd]   medium pole anchors
x[2*dd : ... ]   auxiliaries: root selectors, color witnesses,
                 pattern selectors, bridge selectors, damage variables
```

The staged search adds a fixed 6-value tail — see §8.1.

## 2.2 Placement / non-overlap block

The workhorse. For each building type, a matrix maps *anchor* variables to the
*tiles* they occupy, then each tile row is bounded:

```python
for i in range(dd):
    A[i,        util.block_indices(i, 0, 2, grid)] = 1   # solar 3x3
    A[dd + i,   util.block_indices(i, 0, 1, grid)] = 1   # accumulator 2x2
    A[2*dd + i, util.block_indices(i, 0, 1, grid)] = 1   # substation 2x2
    A[3*dd + i, util.block_indices(i, 0, 3, grid)] = 1   # roboport 4x4
    A[4*dd + i, util.block_indices(i, 0, 0, grid)] = 1   # medium pole 1x1
```

`util.block_indices(k, n_left, n_right, size, consider_wrapping=True)` returns
the wrapped indices of a `(n_left+n_right+1)^2` window around `k`. Called with
`(0, s-1)` it yields exactly the `s x s` footprint anchored at `k`.

Row bounds decide the flavor of the problem:

- `b_lb = b_ub = 1` — **exact cover**, every tile used
  (`construct_packing_problem`, `construct_matrix_coverage_system`,
  `construct_prefix_coverage_system` — all three removed in the fork's
  cleanup; see [09-known-issues.md](09-known-issues.md)).
- `b_lb = 0, b_ub = 1` — **packing**, empty tiles allowed
  (`construct_restrictive_solver`, `construct_matrix_coverage_fixed_network`).

In the exact-cover variants the medium-pole block doubles as a "1x1 filler":
a selected `x[4*dd+k]` may mean either a real pole or a declared-empty tile.
That ambiguity is why the later formulations moved to `b_lb = 0` plus explicit
network variables.

## 2.3 Roboport pinning

Two rows, always:

```
sum(roboport)                      == roboport_count       # 1 for grid 50
sum(roboport except allowed roots) == 0                    # pins the location
```

`roboport_count` is `1` for `grid == 50` (root `1173 == (23,23)`) and `2`
otherwise (roots `2323`, `7373`).

## 2.4 Electric coverage block

Coverage is expressed as a product of two 0/1 matrices, then clipped:

```python
E_sub[i, block_indices(i, 8, 9, grid)] = 1   # 18x18 supply area
E_med[i, block_indices(i, 3, 3, grid)] = 1   # 7x7  supply area
Cs[i,    block_indices(i, 0, 2, grid)] = 1   # solar footprint
Cc[i,    block_indices(i, 0, 1, grid)] = 1   # accumulator footprint

M1 = clip(Cs @ E_sub.T, 0, 1)   # solar root k reachable by substation root j
M3 = clip(Cs @ E_med.T, 0, 1)   # ... by medium pole
M2 = clip(Cc @ E_sub.T, 0, 1)   # accumulator ... by substation
M4 = clip(Cc @ E_med.T, 0, 1)   # ... by medium pole
```

`(Cs @ E_sub.T)[k, j]` counts how many tiles of the solar panel at `k` fall in
the supply area of a substation at `j`; clipping to 1 turns it into "is
covered". The constraint block is then

```
solar_k       - sum_j M1[k,j] * sub_j - sum_j M3[k,j] * med_j <= 0
accumulator_k - sum_j M2[k,j] * sub_j - sum_j M4[k,j] * med_j <= 0
```

written as the block matrix

```
[ I  0  -M1  0  -M3  0 ]
[ 0  I  -M2  0  -M4  0 ]
```

This block is dense and is by far the largest part of the model. The
alternative `construct_prefix_coverage_system` used 2-D prefix sums (`P[i,j]` =
number of substations in the rectangle `0..i, 0..j`) plus inclusion–exclusion
via `util.add_prefix_rect_terms`, trading nonzeros for extra variables. Its
docstring declared it possibly broken, nothing called it, and the fork removed
it (see [09-known-issues.md](09-known-issues.md) §9.5). The formulation is
recorded here because it is reused in
[10-parallel-and-gpu.md](10-parallel-and-gpu.md) §10.6.

The `periodic_electric_coverage` flag in
`construct_matrix_coverage_fixed_network` switches `block_indices` wrapping off
so supply areas are clipped at the tile border. That is an audit mode; the
default `True` lets power continue across the seam.

## 2.5 Connectivity: lower-rank parents

Real Factorio connectivity is a circular wire range between building
*centers*, not their anchors. `util.circle_indices_mixed_offsets` handles the
half-tile mismatch:

| Edge | Range | Source offset | Target offset |
| --- | --- | --- | --- |
| substation → substation | 18 | (1.0, 1.0) | (1.0, 1.0) |
| substation → medium | 9 | (1.0, 1.0) | (0.5, 0.5) |
| medium → substation | 9 | (0.5, 0.5) | (1.0, 1.0) |
| medium → medium | 9 | (0.5, 0.5) | (0.5, 0.5) |

Connectivity itself is enforced without flow variables, using a **rank
argument**: fix a total order on grid indices, designate one root, and require
that every selected node has at least one selected neighbor of *strictly lower
rank*:

```
node_j - sum_{p in parents(j), rank[p] < rank[j]} node_p <= 0     (j != root)
```

Every selected node then has a strictly descending chain to the root, and the
chain must terminate — at the root, because that is the only node exempt from
the rule. This costs `2*dd` rows and zero extra variables.

Three variants exist:

- **Fixed root** — `rank[root] = -1`, root forced on
  (`construct_restrictive_solver`, using the lower-left corner substation).
- **Free root** — a compact block of root-selector binaries, `sum(root) == 1`,
  `root_i <= sub_i`, and the root term appears on the right side of its own
  connectivity row. The selector block is truncated at the lowest fixed
  substation index, since no root above it could ever be the minimum
  (`coverage_objectives` free-root constructors and
  `construct_matrix_coverage_connectivity_ensured_variable_root_color_target`,
  all removed in the fork's cleanup; see
  [09-known-issues.md](09-known-issues.md)).
- **Exact graph oracle** — the staged search abandons MILP connectivity and
  checks the wire graph directly (§7.2).

`consider_wrapping=False` is passed to `circle_indices_mixed_offsets` for the
connectivity matrices: within one tile the parent chain is non-periodic, and
periodicity is instead guaranteed by the fixed corner bridges.

## 2.6 Tileability

Two mechanisms:

1. **Fixed corner substations** at `(8, 8)`, `(8, grid-10)`, `(grid-10, 8)`.
   For `grid = 50` that is `(8,8)`, `(8,40)`, `(40,8)`. The wrapped distance
   between `8` and `40` is `8 + (50-40) = 18` — exactly the substation wire
   range — so each pair bridges a seam. Three corners cover both axes.
2. **Bridge selectors** (`use_substation_bridge_tileability`) — for each axis,
   a binary per seam coordinate, with `sum >= 1` and `selector <= sub_a`,
   `selector <= sub_b`. This keeps the bridge exact but lets it slide along the
   seam. Costs `2*grid` binaries at `substation_bridge_step = 1`.

`construct_network_floor_coverage_system_tileable_fixed_medium_corners_color_obstacle`
does the same with *medium poles* at `(4,4)`, `(4,grid-5)`, `(grid-5,4)`
(wrapped distance `4 + 5 = 9`, exactly the medium wire range).

## 2.7 The checkerboard color argument

Color a tile `c(i,j) = 2*(i%2) + (j%2)`, giving four classes of 625 tiles each
on a 50x50 torus. Count what each building contributes per color:

| Building | Contribution |
| --- | --- |
| Accumulator 2x2 | 1 of each color — neutral |
| Substation 2x2 | 1 of each color — neutral |
| Roboport 4x4 | 4 of each color — neutral |
| Medium pole 1x1 | 1 tile of its own color |
| Solar panel 3x3 | `(4,2,2,1)` permuted by its anchor color |

The solar contribution matrix (`coverage_objectives`, `legacy/staged_core/coloring.py`):

```
[[4, 2, 2, 1],
 [2, 4, 1, 2],
 [2, 1, 4, 2],
 [1, 2, 2, 4]]
```

For an exact cover, each color must be consumed exactly 625 times. With `a,b,c,d`
panels of each anchor color and `m0..m3` poles per color:

```
4a + 2b + 2c + 1d + m0 = X
2a + 4b + 1c + 2d + m1 = X
2a + 1b + 4c + 2d + m2 = X
1a + 2b + 2c + 4d + m3 = X
```

with `X = (9*N_solar + M) / 4` the per-color share left to panels and poles.
For the 198+10 target, `X = (1782 + 10)/4 = 448`, and the 168 accumulators, 5
substations and 1 roboport supply the remaining `168 + 5 + 4 = 177` per color:
`448 + 177 = 625`.

Two consequences follow:

- **Residue cut**: `M ≡ -9 * N_solar (mod 4)`. Added explicitly with an
  integer witness `q` (`M - 4q = residue`).
- **Exact characterization**: a pole color pattern `(m0,m1,m2,m3)` admits a
  nonnegative integer panel completion iff

  ```
  (m0 - m3) % 3 == 0   and   (m1 - m2) % 3 == 0
  ```

  This is used three ways: as an enumerated table of valid patterns
  (`MEDIUM_COLOR_PATTERNS_2/5/6/9/10/14` with a one-hot selector), as two
  general-integer modulo witnesses (`m0-m3-3q1 = 0`, `m1-m2-3q2 = 0`), and as
  the `FreePeriodicOracle.color_defect` scoring function in the staged search.

`legacy/staged_core/coloring.py:color_witness` inverts the 4x4 system for a
given 10-pole network and returns the six witness values `(a, b, c, d, X, q)`
appended to every saved Stage-A solution. It raises if no nonnegative integer
198-panel completion exists.

## 2.8 Objectives in use

| Constructor family | Objective | Status |
| --- | --- | --- |
| Stage B / A+B | `minimize -z` (maximize sustained power) | present |
| Stage A | `minimize N_sub + 0.25 * medium_weight * N_med` | present |
| Stage A "min damage" | weighted count of solar/accumulator roots the network kills | removed |
| Stage A "mae" | negative of a learned per-location score with McCormick pair terms | removed |
| Fixed-root color target | `minimize N_sub + 0.25 * N_med` with `z` pinned (feasibility model) | removed |

The removed rows are recorded for provenance; see
[05-stage-b-objectives.md](05-stage-b-objectives.md) and
[06-stage-a-coverage.md](06-stage-a-coverage.md).

The Stage-A objective is scaled so that the printed score reads as a
substation count: a substation costs 4 tiles and scores 1, a medium pole costs
1 tile and scores 0.25. "8.25" means 33 network tiles.
