# 3. Repository map

The repository is a fork. The maintained code is the config-driven package in
`src/factorio_solar/`; the original HiGHS/scipy pipeline it grew out of is
preserved under `legacy/`.

```
.
├── src/factorio_solar/                  the maintained package
│   ├── __init__.py
│   ├── cli.py                           `factorio-solar` entry point
│   │                                    (config | solve | sweep | plot | blueprint)
│   ├── config.py                        TOML loading, game-data verification
│   ├── geometry.py                      grid, footprints, periodic index math
│   ├── network.py                       electric-network reachability / coverage
│   ├── chart.py                         the design chart: panels/substations -> derived cell,
│   │                                    plus the counting bounds (`reach_floor`, `axis_span_floor`)
│   ├── plot.py                          matplotlib rendering
│   ├── blueprint.py                     Factorio 2.0 blueprint emit (with quality tags)
│   ├── runlog.py                        structured run logging
│   ├── sweep.py                         planet x quality-preset sweep runner
│   └── backends/
│       ├── __init__.py
│       └── cpsat.py                     CP-SAT (OR-Tools) backend, multi-core
│
├── config/
│   ├── game_data.toml                   sourced-and-verified game constants
│   └── runs/                            run definitions (nauvis_legendary_permanent_24885kw.toml, …)
│
├── tests/                               pytest suite
│   ├── test_chart.py                    design chart against the video's own worked examples
│   ├── test_colour_cut.py               the colour-cut theorem (docs/18 §18.2)
│   ├── test_config.py                   config loading and verification rules
│   ├── test_cover_propagation.py        cover propagation as a fixpoint refutation filter
│   ├── test_joint.py                    joint network+packing model
│   ├── test_network_config.py           the `[network]` section reaches the solver it configures
│   ├── test_periodic_certificate.py     tileability of the network across the torus field
│   ├── test_planets.py                  per-planet power arithmetic
│   ├── test_reach_bounds.py             the two counting bounds in `chart.py`
│   ├── test_roboport_substitution.py    roboport crediting
│   ├── test_standalone_power.py         a tile must power itself without a neighbour
│   ├── test_sweep.py                    sweep job planning and reporting
│   └── test_video_bench.py              the video's own optimality argument, recreated as tests
│
├── tools/                               standalone analysis scripts
│   ├── backward_search.py               pack first, then ask whether the holes are a network
│   ├── gpu_packability.py               learned surrogate for Stage B's capacity, not its verdict
│   ├── gpu_stage_a.py                   Stage A on the GPU: parallel stochastic local search
│   ├── legacy_target_bench.py           time-to-reach the legacy 8316 kW result from scratch
│   ├── oracle_dataset.py                label networks pack/no-pack with the exact Stage B oracle
│   ├── overnight_arms.sh                multi-arm overnight run split for long standalone searches
│   ├── soft_coverage.py                 maximise buildings powered instead of demanding all of them
│   ├── stage_a.py                       run Stage A alone and audit the network it produces
│   ├── stage_loop.py                    the full cycle: chart cell -> Stage A networks -> Stage B oracle
│   ├── destroy_repair.py                dual-guided large-neighbourhood search
│   ├── generate_loop.sh                 keep the GPU making fresh pools
│   ├── penalty_descent.py               single-move descent (evidence that it fails)
│   ├── rank_penalty.py                  score and order a pool by the penalty LP
│   ├── run_pipeline.py                  the whole hunt from one TOML, no env vars
│   ├── standalone_check.py              check and draw whether a tile powers itself alone
│   ├── substation_tradeoff.py           substation-count trade-off chart
│   ├── tradeoff_chart.py                panels-vs-network trade-off heatmap
│   ├── verify_legacy_tile.py            check a legacy blueprint exact-covers the torus
│   └── video_bench.py                   the video's closed-form optimality sweep, config-driven
│
├── blueprints/                          committed blueprint strings
│
├── docs/                                this documentation set (01, 03, 10–15, 17–19, plus sessions/;
│                                        02, 04–09 and 16 are archived, see docs/README.md)
│
├── results/                             solver output — gitignored, local only
│
├── legacy/                              the unmaintained ancestor (see below)
│
├── pyproject.toml                       uv project, `factorio-solar` script
├── uv.lock                              committed lockfile
├── LICENSE                              MIT
└── README.md                            fork overview and quickstart
```

## 3.1 The `legacy/` tree

Everything here must be run with `cd legacy` first: its imports are flat and
relative to that directory (`import objectives`, `from support import …`).

```
legacy/
├── README.md                            what still works, what does not
├── parameters.py                        problem constants (mutable at runtime)
├── objectives.py                        Stage-B / Stage-A+B model constructors
├── coverage_objectives.py               Stage-A network model constructors
│
├── solve_system_highs_fixed_network.py  Stage-B runner
├── solve_system_highs_stage_A.py        Stage-A runner
├── solve_system_highs.py                full A+B runner (very slow)
├── staged_solver_highs.py               staged metaheuristic driver (the 8316 hunt)
│
├── plot_solution.py                     render a .sol or blueprint string
├── solar_vs_substation.py               optimality-proof charts (upstream, 2026-08-23)
│
├── staged_core/                         machinery for the staged search
│   ├── __init__.py
│   ├── coloring.py                      4-color witness completion
│   ├── network_highs.py                 layout type, feasibility oracle, destroy/repair
│   ├── highs_evaluators.py              reusable HiGHS LP/MIP evaluators
│   ├── target_highs.py                  exact-cover defect model + move generators
│   └── history_highs.py                 seed/basin discovery from past runs
│
├── staged_seeds/                        24 pre-validated 5+10 seed networks
│   └── seed_00.sol … seed_23.sol
│
└── support/
    ├── __init__.py
    ├── utilities.py                     index math, .sol IO, warm-start validation
    ├── blueprints.py                    Factorio blueprint encode/decode
    ├── panel_plot.py                    matplotlib rendering (periodic)
    ├── sample_network.txt               a good fixed network (8 subs, 2 poles)
    └── sample_solution.sol              a full Stage-B solution to plot
```

`print_blueprint.py` once sat alongside `plot_solution.py`. The fork deleted
it: its default path pointed into a gitignored directory, so it could not run
as shipped (recorded in the archived `09-known-issues.md` §9.3).

## 3.2 Legacy module dependency graph

```
parameters ──────────────┐
                         ├──> support/utilities ──┐
                         │                        ├──> objectives ────────┐
                         │                        └──> coverage_objectives│
                         │                                                │
support/panel_plot ──────┤                                                │
support/blueprints ──────┘                                                │
                                                                          │
solve_system_highs_fixed_network ─────────────────────────────────────────┤
solve_system_highs ───────────────────────────────────────────────────────┤
solve_system_highs_stage_A ──> coverage_objectives                        │
plot_solution ──> support/*                                               │
                                                                          │
staged_solver_highs ──> staged_core.history_highs                         │
                    ├──> staged_core.highs_evaluators ────────────────────┘
                    ├──> staged_core.network_highs ──> staged_core.coloring
                    └──> staged_core.target_highs ──> staged_core.network_highs
```

`legacy/staged_core/highs_evaluators.py` is the bridge back to the MILP layer: it
imports `objectives.construct_matrix_coverage_fixed_network` to build its
reusable Stage-B LP.

The maintained package imports nothing from `legacy/`; the two trees are
fully independent.

## 3.3 `parameters.GRID_SIZE` is captured at import time (legacy only)

`legacy/support/utilities.py` binds `parameters.GRID_SIZE` as a default
argument value in several helpers (`block_indices`, `circle_indices`,
`wrapped_block_counts`, `wrapped_distance`, `index_grid`, …). Default arguments
are evaluated at import time, so mutating `parameters.GRID_SIZE` after import
does not change those defaults. Every entry script therefore sets
`parameters.GRID_SIZE = grid` before constructing anything, and every model
constructor passes `grid` explicitly. A helper call that omits the explicit
`grid` argument silently uses 50.

The maintained package has no such global: the grid comes from the run's TOML
config and is threaded through explicitly.

## 3.4 What each file is for, in one line

### The maintained package

| File | Purpose |
| --- | --- |
| `src/factorio_solar/cli.py` | Argument parsing and dispatch for the five subcommands (`config`, `solve`, `sweep`, `plot`, `blueprint`). |
| `src/factorio_solar/config.py` | Loads `game_data.toml` and a run TOML; refuses game numbers that carry no source annotation. |
| `src/factorio_solar/geometry.py` | Grid size, building footprints, periodic (toroidal) index arithmetic. |
| `src/factorio_solar/network.py` | Supply/connection areas, reachability, and the periodic-linking conditions. |
| `src/factorio_solar/chart.py` | The design chart derivation (panels, substations -> accumulators, spare tiles, poles) and the two counting bounds `reach_floor` / `axis_span_floor`, documented in [18-stage-a-conditions.md](18-stage-a-conditions.md) §18.0. |
| `src/factorio_solar/backends/cpsat.py` | Builds and solves the packing model with OR-Tools CP-SAT across all cores; also exposes `presolve_refutes`, the cover-propagation filter of [19-packability-hypotheses.md](19-packability-hypotheses.md). |
| `src/factorio_solar/penalty.py` | The fractional unsupported-cover LP: 0 exactly when a network packs, positive when it is close, infinite when no fractional cover exists at all. Reproduces the original author's `ExactCoverPenaltyLPHighs` to four decimals while reading every constant from the config. Solved with `highs-ipm`; this LP is degenerate and simplex is 11x slower. |
| `src/factorio_solar/standalone.py` | Power and electric-network connectivity at a blueprint's literal coordinates, config-driven. Replaces three scripts that carried private copies of the game constants behind disagreeing environment variables. |
| `src/factorio_solar/blueprint.py` | Encodes a solution as a Factorio 2.0 blueprint string, quality tags included. |
| `src/factorio_solar/plot.py` | Renders a solution, optionally with periodic neighbours and supply areas. |
| `src/factorio_solar/sweep.py` | Runs every planet x quality preset in turn and collects the results. |
| `src/factorio_solar/runlog.py` | Verbosity levels, phase progress, optional full debug log file. |
| `tools/substation_tradeoff.py`, `tools/tradeoff_chart.py` | Trade-off chart scripts behind [14-tradeoff-charts.md](14-tradeoff-charts.md). |
| `tools/stage_a.py`, `tools/stage_loop.py` | Run Stage A alone, or the full chart-cell -> Stage A -> Stage B cycle, and audit the network against the conditions in [18-stage-a-conditions.md](18-stage-a-conditions.md). |
| `tools/gpu_stage_a.py`, `tools/backward_search.py` | GPU/local-search network generation, forwards and backwards, behind the measurements in doc 18 and doc 19. |
| `tools/oracle_dataset.py`, `tools/gpu_packability.py` | Build a labelled pack/no-pack dataset with the exact Stage B oracle, and the learned capacity surrogate trained on it. |
| `tools/soft_coverage.py` | Coverage-as-objective search; produced the 25 000 kW witness, see [15-status.md](15-status.md) §15.6. |
| `tools/rank_penalty.py` | Score a whole pool with the penalty LP and write it back best-first. On the 2026-08-26 pool it dropped 1556 of 4315 networks (36%) as LP-infeasible in 1450 s at 30 workers. |
| `tools/destroy_repair.py` | Large-neighbourhood search over networks, steered by the penalty LP's duals — the port of the original author's `_destroy_repair_candidate`. Asynchronous rolling-window scheduler; `--refill-dir` consumes fresh GPU pools as extra starts. |
| `tools/penalty_descent.py` | Single-distributor descent. **Kept as evidence, not as a tool**: it measures that the feasible neighbourhood is 1-10% and contains no improvement, which is why destroy-and-repair exists. |
| `tools/generate_loop.sh` | Runs the GPU annealer in rounds, writing pools for `--refill-dir`. Pairs with the CPU search so the card and the cores are busy at once. |
| `tools/run_pipeline.py` | **The supported way to run the hunt.** search -> screen -> solve -> verify from one TOML; every game constant comes from the configuration and nothing is read from the environment. Defaults to an UNSEEDED search, which is the open problem; `--seeds` reproduces the solved seeded case. |
| `tools/standalone_check.py` | Checks and draws whether a decoded solution powers itself with no neighbour tile present. |
| `tools/wrap_fix.py`, `tools/verify/` | Superseded by `src/factorio_solar/standalone.py`. They carry private copies of the supply areas and wire reaches behind `SUB_SUPPLY`/`POLE_SUPPLY`/`SUB_WIRE`/`POLE_WIRE`, and the defaults disagree between scripts - `wrap_fix` defaults to legendary, the verifiers to normal. Prefer the module; see [15-status.md](15-status.md) §15.6 lesson 8. |
| `tools/legacy_target_bench.py`, `tools/video_bench.py`, `tools/verify_legacy_tile.py` | Benchmark and verify the rewrite against the original 8316 kW result and the video's own optimality argument. |
| `tools/overnight_arms.sh` | Shell wrapper splitting a long standalone search across several worker arms. |
| `config/game_data.toml` | Every game constant with its source; the single place numbers live. |
| `config/runs/*.toml` | One file per run: grid, planet, qualities, building budgets, solver limits. |

### The legacy tree

| File | Purpose |
| --- | --- |
| `legacy/parameters.py` | Grid size, footprints, power constants. `ROBOPORT_NUMBER` / `SUBSTATION_MAX` are marked NOT CURRENTLY USED. |
| `legacy/objectives.py` | Two surviving constructors: `construct_restrictive_solver` (the main Stage-A+B model) and `construct_matrix_coverage_fixed_network` (Stage-B on a given network). Six unreachable constructors were removed. |
| `legacy/coverage_objectives.py` | The `MEDIUM_COLOR_PATTERNS_*` tables plus the one surviving Stage-A constructor, `construct_network_floor_coverage_system_tileable_fixed_corners_color_obstacle`. Eight unreachable variants were removed. |
| `legacy/solve_system_highs_fixed_network.py` | Loads a network `.sol`, builds Stage B, runs HiGHS 100 s, saves + plots. |
| `legacy/solve_system_highs_stage_A.py` | Builds the fixed-corner Stage-A model, runs 300 s, writes a network `.sol` in the exact format Stage B expects. |
| `legacy/solve_system_highs.py` | The full A+B model with connectivity. Days-to-weeks runtime on one core. |
| `legacy/staged_solver_highs.py` | Population search over 5+10 networks scored by (Stage-B LP bound, exact-cover penalty); verifies zero-penalty candidates with a binary exact-cover MIP. |
| `legacy/staged_core/network_highs.py` | `FreeCoordinateLayout` (the 30-integer state), `FreePeriodicOracle` (exact feasibility + periodicity certificate), `CoordinateDestroyRepair` (the move engine). |
| `legacy/staged_core/target_highs.py` | Structured move generators (segment translate, path shear, substation-branch move, donor splice), the placement matrices, the process-pool entry point, and `write_target_packing`. |
| `legacy/staged_core/highs_evaluators.py` | Thread-local, warm-startable HiGHS models: Stage-B power LP, fractional cover-penalty LP, binary exact-cover MIP. |
| `legacy/staged_core/history_highs.py` | Header parsing and candidate/basin selection over a directory of past `.sol` files. |
| `legacy/staged_core/coloring.py` | `color_witness`: solve the 4x4 color system for a 10-pole network, return `(a,b,c,d,X,q)` or raise. |
| `legacy/support/utilities.py` | Index/window helpers, `.sol` loaders, state-vector→coordinates, warm-start validator, diagnostics. |
| `legacy/support/blueprints.py` | Blueprint string ↔ coordinate arrays, including auto-generated wire lists. |
| `legacy/support/panel_plot.py` | Periodic matplotlib rendering with 3x3 tiling of ghost copies; optional supply-area overlay. |
