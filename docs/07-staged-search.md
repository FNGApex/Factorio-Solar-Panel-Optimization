# 7. The staged search (`legacy/staged_solver_highs.py` + `legacy/staged_core/`)

> **Legacy.** This document describes the *original* HiGHS/scipy pipeline, which
> now lives unmaintained under [`legacy/`](../legacy/README.md) and is kept for
> provenance only. Its scripts must be run from inside `legacy/` because their
> imports are relative to that directory. The maintained solver is the
> config-driven package in `src/factorio_solar/` — see
> [13-architecture.md](13-architecture.md).

This is the machinery that found the 8316 kW permanent-roboport tile. It gives
up on solving the A+B MILP monolithically and instead runs a **population
search over networks**, where each network is scored by two cheap LPs.

Module docstring, verbatim:

> Stage A proposes physically valid periodic 5-substation, 10-medium-pole
> networks. Stage B evaluates every proposal twice: once with the continuous
> power bound and once with the unsupported-cover penalty for an exact
> 198-solar, 168-accumulator packing. Penalty is guidance, never a hard filter.

## 7.1 The search state: `FreeCoordinateLayout`

30 integers — five substation anchors and ten pole anchors on the 50x50 torus.
Frozen dataclass in `legacy/staged_core/network_highs.py`.

| Member | Meaning |
| --- | --- |
| `.substations` / `.medium_poles` | `(row, col)` tuples |
| `.key` | the 15 indices; identity for dedup |
| `.relative_key` | canonical key **modulo a toroidal translation** — collapses the 2500 translates of one design into one identity |
| `.network_vector()` | the 5000-length 0/1 vector Stage B wants |
| `.distance(other)` | number of objects replaced (0..15) |
| `.relative_distance(other)` | that distance minimized over all whole-layout shifts |

`relative_distance` is the diversity metric everywhere: basins, donor
selection, and the "nearest basin" column in the progress CSV.

## 7.2 The feasibility oracle: `FreePeriodicOracle`

Replaces every MILP feasibility constraint with a direct check on 2500-bit
integer masks, precomputed once per process at construction (footprints,
supply masks, floor-coverage masks per index). `diagnose(layout)` returns an
`OracleResult` and checks:

| Check | Failure counter |
| --- | --- |
| exactly 5 subs + 10 poles, no duplicates | `duplicate_positions` |
| all indices in grid, none overlapping the central 4x4 | `forbidden_positions` |
| no two network footprints share a tile | `physical_conflicts` |
| every wrapped 5x5 root is floor-covered | `floor_holes` |
| the central roboport is powered by **at least one** tile | `central_holes` |
| pole colors admit a panel completion | `color_defect` |
| the wire graph is connected and truly periodic | `certificate` |

Two documented semantic corrections live here:

- The roboport needs *one* powered tile, not all sixteen. Older runs required
  all 16 and are therefore over-constrained; `MODEL_SEMANTICS_VERSION = 2`
  and `progress_matches_model_semantics()` exist to stop you resuming a v1 run
  under v2 rules.
- Wire ranges use **physical building centers**. Internally coordinates are
  *doubled* so the half-tile pole offset becomes an integer:
  `_doubled_center` returns `2*row + 2` for substations and `2*row + 1` for
  poles, and the range test uses `36` (sub↔sub) or `18` (anything else) in
  doubled units — i.e. 18 and 9 real tiles. `--legacy-binary-wire-offsets`
  reproduces the historical reversed convention for audits.

### The periodicity certificate

Connectivity on a torus is subtler than "one connected component". The oracle
builds the **quotient graph**: nodes are the 15 objects in one cell, and each
edge carries the cell shift `(dr, dc) ∈ {-1,0,1}²` of the copy it reaches
(`pair_edge` returns that shift, `_wrapped_component` derives it). Then:

- `quotient_components` — components of the quotient graph.
- `cell_components` — components using only zero-shift edges, i.e. is the
  network connected *within a single copy*? Required unless
  `--periodic-only-connectivity`.
- `winding_rank`, `lattice_index` — assign each node a potential by spanning
  tree, read off the winding vector of every non-tree edge, and compute the
  gcd of the 2x2 determinants of those windings (`_winding_lattice`).

```python
exact_periodic = quotient_components == 1 and winding_rank == 2 and lattice_index == 1
```

Rank 2 with index 1 means the windings generate all of ℤ², i.e. the infinite
tiling is one single connected electric network — not two interleaved grids,
not a set of disconnected diagonal stripes. This is the property that fixed
corner substations bought cheaply in the MILP and that a free layout must
prove.

`OracleResult.damage` collapses all the counters into a scalar with large
hand-tuned weights (physical conflicts 5000, duplicates 10000, lattice damage
up to 1500, floor holes 10 each, …). It is used to steer repair, never as an
acceptance test — acceptance is `feasible == True`.

`MediumGeometry` classifies each pole–pole edge as `axial` / `shallow` /
`moderate` / `deep` by the smaller coordinate offset (0, ≤2, ≤4, else) and
counts degrees; its `signature` is the topology fingerprint used for archive
diversity.

## 7.3 The two scores

Both are warm-started HiGHS models in
[`legacy/staged_core/highs_evaluators.py`](../staged_core/highs_evaluators.py), each
thread holding its own instance via `threading.local`.

**Stage-B bound** — `ExactStageBLPHighs`. Builds
`construct_matrix_coverage_fixed_network(50, …, min_power=8000,
roboport_substitution_factor=0)` once, relaxes integrality entirely
(`integrality = 0`), and per evaluation rewrites the 5000 network column
bounds. Returns `-objective` = the LP upper bound on sustained power for that
network. A network whose LP bound is below 8316 can never host the target.

**Unsupported-cover penalty** — `ExactCoverPenaltyLPHighs`. A pure packing LP
on `2*dd` columns (solar roots, accumulator roots):

```
placement rows:  SOLAR_PLACEMENT @ s + ACC_PLACEMENT @ a  ==  free
count rows:      sum(s) == 198,   sum(a) == 168
cost:            solar_penalty for roots with no electric coverage,
                 1.0 for uncovered accumulator roots, 0 otherwise
```

`free` is 1 on tiles not occupied by the network or roboport (exactly
`2500 - 46 = 2454` of them; `packing_parameters` raises if the network does not
occupy exactly 46 tiles). The objective therefore measures **how much of the
198/168 exact cover has to be placed on unpowered ground** — a smooth,
fractional distance to the target that survives being zero. Penalty 0 means
"there is a fractional exact cover using only powered roots".

**Exact verification** — `ExactTargetPackingHighs` is the same matrix with
binary columns and upper bounds zeroing out ineligible roots. It runs *only*
for penalty-zero layouts. If it returns a solution, that is a genuine 198+168
exact cover and the run has hit 8316.

`legacy/staged_core/target_highs.py` used to contain the Gurobi-era twins of these
three classes (`TargetDefectLP`, `ParallelTargetEvaluator`, `ExactTargetPacking`).
They were dead code and were removed in the fork's cleanup (see
[09-known-issues.md](09-known-issues.md) §9.1). They are worth knowing about
because they document the earlier *defect* formulation, which added explicit ±
slack columns per tile instead of pricing ineligible roots; recover them from
git history if you want the details.

## 7.4 The move engine

Two layers, both in `legacy/staged_core`.

**Structured macros** (`target_highs.structured_candidates`), tried first:

1. *Segment translation* — take a connected subset of poles (2..6, via
   `connected_subsets`) and translate the whole subset by an offset within
   `radius`. Preserves internal geometry while relocating it.
2. *Path shear* — take a simple path of poles (`simple_paths`, ≥3 nodes),
   and displace its members by `linspace(-2, 2)` levels perpendicular to the
   path's overall direction. Turns straight runs into doglegs and snakes.
3. *Substation-with-branch move* — translate one substation together with 2–3
   poles wired to it.
4. *Donor splice* — replace 3–7 poles (and with probability 0.45 also 1–3
   substations) with the corresponding objects from a structurally distant
   donor layout.

Every candidate is filtered through `oracle.diagnose(...).feasible` before it
is kept (`add_feasible`).

**Destroy/repair** (`network_highs.CoordinateDestroyRepair`), the ~900-line
core of the search, fills the remaining quota. It destroys part of a layout
and rebuilds it greedily under the oracle, guided by:

- *color compatibility* — retained poles restrict which color patterns can
  still complete, so replacements are drawn from `medium_indices_by_color`;
- *geometry preferences* — bonuses/penalties per edge shape
  (`shallow_edge_bonus=14`, `axial_edge_penalty=6`, `deep_edge_penalty=16`,
  `degree_two_bonus=8`, `leaf_penalty=6`, target 4 axial + 4 shallow edges);
- *seam roles* — which objects are carrying the periodic bridges, so a repair
  does not accidentally sever tileability;
- *specialized walks* — `_exact_skew_walk_candidate` marches 3–6 poles through
  successive exactly-feasible skew states; `_shallow_snake_candidate` rebuilds
  a segment into a zig-zag; `_balanced_skew_pair_candidates` moves poles in
  pairs that preserve color counts exactly;
- *simulated-annealing-ish acceptance* (`repair_temperature=250`,
  `repair_steps=28`, `construction_noise=35`).

`discovery=True` widens the destroy set (`discovery_min_changes=4` …
`discovery_max_changes=9`) for basin hopping; `discovery=False` does local
improvement (`local_destroy=3`).

`target_highs.expanded_parent_candidates_process` is the multiprocessing entry
point: each worker builds its own `FreePeriodicOracle` once
(`_PROCESS_ORACLE`) and returns feasible proposals for one parent. It accepts
6-, 7- or 8-element task tuples for backward compatibility.

## 7.5 The generation loop

```
seeds ──> rescore under current semantics ──> archive
   │
   └─> loop:
         choose parents (discovery share from basins, exploit from population)
         choose donors
         fan out to ProcessPoolExecutor  → proposals
         dedup vs everything attempted, truncate to --candidates
         evaluate bound and penalty concurrently (two thread pools)
         update archive, Pareto front, basin representatives, population
         persist: CSVs, best_*.sol, pareto/, basins/, above_8316/
         verify every new penalty-0 layout with the binary exact-cover MIP
         if exact target found and not --continue-after-target: stop
```

Selection details:

- **Pareto front** over `(penalty ↓, bound ↑)`, computed in `O(n log n)` after
  deduplicating by layout key.
- **Basin representatives** — round-robin over four priority streams (front,
  bound-ranked, penalty-ranked, best-per-geometry-signature), greedily keeping
  only layouts at `relative_distance >= --basin-separation` from those already
  chosen. Capped at `--basin-archive`.
- **Population** — quota-based multi-stream fill: 35% basins, 25% front, 15%
  bound-ranked, 15% penalty-ranked, 10% "band" (best bound within each of the
  tracked penalty slacks `0, 2, 4, 8, 16, 32, 64`). Separation is relaxed
  `3 → 2 → 1 → 0` until the population is full. **No penalty cutoff is ever
  applied** — high-penalty layouts stay in the gene pool.
- **Parents** — `--discovery-share` (0.60) drawn from basins with discovery
  probability 0.82, the rest from the population at 0.25.
- **Stagnation** — a generation counts as meaningful if it improved the best
  penalty, the best bound, any tracked-slack tradeoff, or added a basin.
  Otherwise `stagnation += 1`, and the move radius grows as
  `min(8, radius + stagnation // 10)`.

## 7.6 Seeding

`legacy/staged_seeds/` ships 24 pre-validated networks. `historical_seed_candidates`
walks `--coverage-root` recursively for `.sol` files whose name or parent
directory marks them as a representative (`seed_*`, `incumbent_*`,
`best_penalty.sol`, `best_bound.sol`, or inside `seed_solutions/`, `pareto/`,
`basins/`, `above_8316/`), reads the `# Exact Stage-B LP bound` header, keeps
those at or above `--minimum-seed-bound`, and then **re-validates each one
against the current oracle** — historical scores are never trusted, only used
for ranking. `preselect_seed_candidates` then keeps a high-bound core plus a
topology- and distance-diverse shell.

`legacy/staged_core/history_highs.py` exposes the same header parsing plus
`candidate_layouts` / `select_basins` for standalone basin listing.

## 7.7 Run artifacts

Under `--output` (default `results/staged_highs_<timestamp>/`):

| Path | Contents |
| --- | --- |
| `bound_penalty_progress.csv` | one row per evaluation; the resume log |
| `state.json` | RNG seed, generation, evaluation id, stagnation, model semantics |
| `model_semantics.json` | written once; guards resumes |
| `pareto_front.csv`, `basin_archive.csv` | refreshed every generation |
| `best_penalty.sol`, `best_bound.sol` | global elites |
| `best_bound_penalty_plus_<slack>.sol` | best bound within each tracked penalty slack |
| `pareto/`, `basins/`, `above_8316/` | per-discovery snapshots |
| `target_checks.json` | per-token exact-cover verdicts: `exact`, `fractional_only`, `unresolved` |
| `exact_targets.csv` | every confirmed exact target |
| `targets/*_stage_a.sol`, `targets/*_stage_b.sol` | the payoff files |
| `target_8316_stage_a.sol`, `target_8316_stage_b.sol` | highest-bound exact target so far |

All JSON/CSV writes go through `_atomic_json` / `_atomic_csv` (temp file +
`os.replace`), and `.sol` writes through `_replace_with_retry`, which survives
transient filesystem locks — the search is designed to be Ctrl-C'd at any
moment and resumed.
