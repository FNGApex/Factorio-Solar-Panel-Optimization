# 5. `legacy/objectives.py` — Stage-B and Stage-A+B constructors

> **Legacy.** This document describes the *original* HiGHS/scipy pipeline, which
> now lives unmaintained under [`legacy/`](../legacy/README.md) and is kept for
> provenance only. Its scripts must be run from inside `legacy/` because their
> imports are relative to that directory. The maintained solver is the
> config-driven package in `src/factorio_solar/` — see
> [13-architecture.md](13-architecture.md).
>
> Sections 5.1–5.4, 5.6 and 5.7 document constructors that were **removed** as
> provably unreachable during the fork's cleanup. They are described here as a
> record of the original design; recover them from git history if needed.
>

Originally eight constructors, roughly in order of the author's development; two
survive the cleanup (§5.5 and §5.8). All share
the variable layout and building blocks of [02-model.md](02-model.md).

---

## 5.1 `construct_max_building_problem(grid, n_solar)`

Toy warm-up. Variables are solar (`0:dd`) and accumulators (`dd:2*dd`) only.
Non-overlap rows are `<= 1`, solar count is pinned to `n_solar`, and the
roboport area is *blanked* by setting `b_ub = 0` on the 4x4's tiles. Objective
`c = -1` everywhere, i.e. maximize total buildings. Answers "with this many
panels, how many accumulators fit?"

## 5.2 `construct_packing_problem(grid, n_solar, n_accumulator, n_substations, n_roboports, n_medium)`

Pure feasibility exact cover. Refuses to build unless the counts tile the area
exactly:

```python
area = 9*n_solar + 4*n_accumulator + 16*n_roboports + 4*n_substations + n_medium
if area != grid**2: print("Numbers not adding up to square area"); return
```

(Note it returns `None` rather than raising — a caller unpacking the result
gets a `TypeError`.) Every tile row is an equality, every count is pinned, and
the roboport is pinned by location. No electric constraints at all. This is
the model that answers "does a 198/168/5/1/10 arrangement exist at all?"

## 5.3 `construct_prefix_coverage_system(grid)`

Exact-cover packing plus electric coverage expressed through 2-D prefix sums
`P[i,j]` over substation placements (`5*dd:6*dd`), with rectangle sums built by
inclusion–exclusion (`util.add_prefix_rect_terms`) over the wrapped rectangles
returned by `util.substation_rectangles_for_object`. Fewer nonzeros than the
matrix form, more variables.

The docstring carries the author's own verdict: *"This might be kind of broken
by some refactoring elsewhere. I never got anything too great with this
formulation either."* Nothing calls it.

## 5.4 `construct_matrix_coverage_system(grid)`

Same idea as 5.3 but with the `M1`/`M2` coverage matrices of §2.4. Exact cover
(`b_lb = b_ub = 1`), fixed roboport, both power constraints, objective
`minimize -z`. Substations only — no medium poles in the coverage block, no
connectivity, no tileability. The direct ancestor of `construct_restrictive_solver`.

## 5.5 `construct_restrictive_solver(grid, roboport_substitution_factor=4, *, min_substations=None, max_substations=None, min_medium_poles=None, max_medium_poles=None)` ⭐

The full simultaneous Stage-A+B model, used by `legacy/solve_system_highs.py`.

Contents, in row order:

1. **Placement** rows, `0 <= tile <= 1` (empty tiles allowed).
2. **Roboport** count and location pinned.
3. **Three corner substations** forced on (`(8,8)`, `(8,grid-10)`,
   `(grid-10,8)`), summing to exactly 3 — this is the tileability guarantee.
   The lowest-index corner also serves as the connectivity root.
4. Optional **count limits** on substations and medium poles. Validated:
   integers, in `[0, dd]`, min ≤ max, and a maximum below the 3 forced corners
   raises.
5. **Power** rows for solar and accumulator sides.
6. **Roboport electrification**: for each pinned roboport, one row demanding at
   least one covering substation or pole. Note the deliberate weakening — only
   *one* of the 16 tiles must be powered, not all of them.
7. **Coverage** block `[I 0 -M1 0 -M3 | 0]`, `[0 I -M2 0 -M4 | 0]`.
8. **Connectivity**: fixed-root lower-rank rows, `dd-1` for substations plus
   `dd` for medium poles.

Objective: `c[-1] = -1`. Integrality on everything but `z`.

`legacy/solve_system_highs.py` calls it with `max_substations=7, max_medium_poles=5`.

## 5.6 `construct_matrix_coverage_connectivity_ensured_variable_root_color_target(grid, roboport_substitution_factor=4, min_power=8316.0, allowed_medium_totals=(2,5,6,9,10,14))`

Takes 5.5, **discards its fixed-root connectivity tail** (the last `2*dd - 1`
rows) and rebuilds it with a free root, then adds:

- `lb[z] = min_power` — only layouts at or above the target are feasible.
- A one-hot **color-pattern selector** over the concatenation of
  `MEDIUM_COLOR_PATTERNS_<total>` for each allowed total, with four equality
  rows tying the per-color pole counts to the selected pattern. This
  simultaneously restricts the pole total to one of the allowed values and
  forces a color-feasible pattern, while leaving the choice to the solver.

Root selectors are truncated at index `8*grid + 8` (the lowest fixed corner),
since no higher index can be the minimum selected substation. Returns a sparse
matrix.

## 5.7 `construct_matrix_coverage_connectivity_ensured_fixed_root_color_target(grid, roboport_substitution_factor=4, min_power=8316.0)`

The compact alternative: reuse 5.5 *unchanged* (fixed root and all) and add
only **two general-integer witnesses** encoding the mod-3 characterization of
§2.7, plus three redundant strengthening rows the LP would otherwise have to
derive from thousands of constraints:

```
sum(solar)                  >= ceil(min_power / 42)
sum(accumulator)            >= ceil(min_power / 49.603 - f * n_robo)
4*sum(sub) + sum(medium)    <= dd - 9*min_solar - 4*min_acc - 16*n_robo
```

`z` is pinned to exactly `min_power` (`lb = ub`), making the model a pure
feasibility question; the objective is replaced by a light network-size
preference (`1.0` per substation, `0.25` per pole) purely to give branching a
direction. Witness bounds are tightened from the residual-area argument
(`|q| <= (max_network_area - 12) // 3`).

## 5.8 `construct_matrix_coverage_fixed_network(grid, substation_slice, medium_pole_slice, min_power=inf, roboport_substitution_factor=4, periodic_electric_coverage=True)` ⭐

The Stage-B workhorse, used by `legacy/solve_system_highs_fixed_network.py` and by
`legacy/staged_core/highs_evaluators.ExactStageBLPHighs`.

Identical to 5.5's placement / roboport / power / coverage blocks, but:

- No connectivity rows and no corner substations — the network is an input, so
  its validity is the caller's problem.
- Substations and medium poles are **pinned by bounds**:
  `lb[2*dd:3*dd] = ub[2*dd:3*dd] = substation_slice`, same for poles at
  `4*dd:5*dd`.
- `lb[z] = min_power`: if the LP bound falls under `min_power` the model is
  reported infeasible immediately, which is how a bad network is discarded
  cheaply.
- `periodic_electric_coverage=False` clips supply areas at the tile border
  (audit mode).

Because only the network bounds change between calls, the staged search builds
this model **once** and then rewrites 5000 column bounds per evaluation
(`changeColsBounds`) — that is the whole reason Stage-B evaluation is fast
enough to sit inside a population loop.

Note the default `min_power=np.inf`, which makes the model infeasible unless
the caller overrides it. Both real callers do (`0` and `8000` respectively).
