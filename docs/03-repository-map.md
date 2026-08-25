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
│   ├── test_config.py                   config loading and verification rules
│   ├── test_joint.py                    joint network+packing model
│   ├── test_planets.py                  per-planet power arithmetic
│   ├── test_roboport_substitution.py    roboport crediting
│   └── test_sweep.py                    sweep job planning and reporting
│
├── tools/                               standalone analysis scripts
│   ├── substation_tradeoff.py
│   └── tradeoff_chart.py
│
├── blueprints/                          committed blueprint strings
│
├── docs/                                this documentation set (01–18, plus sessions/)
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
as shipped (see [09-known-issues.md](09-known-issues.md) §9.3).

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
| `src/factorio_solar/backends/cpsat.py` | Builds and solves the packing model with OR-Tools CP-SAT across all cores. |
| `src/factorio_solar/blueprint.py` | Encodes a solution as a Factorio 2.0 blueprint string, quality tags included. |
| `src/factorio_solar/plot.py` | Renders a solution, optionally with periodic neighbours and supply areas. |
| `src/factorio_solar/sweep.py` | Runs every planet x quality preset in turn and collects the results. |
| `src/factorio_solar/runlog.py` | Verbosity levels, phase progress, optional full debug log file. |
| `tools/substation_tradeoff.py`, `tools/tradeoff_chart.py` | Standalone analysis scripts behind [14-tradeoff-charts.md](14-tradeoff-charts.md). |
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
