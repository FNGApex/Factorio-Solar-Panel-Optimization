# `legacy/` — the original optimizer

This directory holds the code this repository was forked from: a MILP optimizer
for a 50x50 periodic Factorio solar tile at normal quality, written against
HiGHS via `scipy.optimize.milp` and `highspy`. It is the work that produced the
**8316 kW** tile — 198 solar panels, 168 accumulators, 5 substations, 10 medium
poles and 1 roboport, an exact cover of all 2500 tiles.

It is kept for **provenance**, not for use. It is unmaintained, it receives no
fixes, and it is not covered by the test suite. The maintained solver is the
config-driven package in [`src/factorio_solar/`](../src/factorio_solar), which
imports nothing from here — the two trees are fully independent.

Read [`../docs/04-entry-points.md`](../docs/04-entry-points.md) through
[`../docs/09-known-issues.md`](../docs/09-known-issues.md) for the detailed
reference; each of those carries a banner pointing back here.

## Running it

All imports in this tree are **flat and relative to this directory**
(`import objectives`, `from support import blueprints`). Everything must
therefore be run from inside `legacy/`:

```bash
cd legacy
uv run python solve_system_highs_fixed_network.py
```

Running these files from the repository root will fail with `ModuleNotFoundError`.

`solar_vs_substation.py` is the exception: it imports only numpy and matplotlib,
so it runs from anywhere. It writes its PNG to `solved/` relative to the working
directory, which is gitignored.

## Staying current with upstream

This tree tracks
[castleofipsen-code/Factorio-Solar-Panel-Optimization](https://github.com/castleofipsen-code/Factorio-Solar-Panel-Optimization).
Upstream keeps its scripts at the repository root; this fork collects them here
so the root belongs to the maintained package. To take new upstream work:

```bash
git fetch upstream
git merge upstream/main          # resolve README/.gitignore in favour of the fork
git mv <new_script>.py legacy/   # then record it in the table above
```

The files themselves are merged **unmodified**, so a later upstream change to
one of them still applies cleanly.

## What still works

| Script | Notes |
| --- | --- |
| `plot_solution.py` | Loads `support/sample_solution.sol` (or a pasted blueprint string), prints the blueprint and the per-type counts, and plots the periodic tile. Verified working. |
| `solve_system_highs_fixed_network.py` | Stage B on a fixed network. Reads `support/sample_network.txt`, runs HiGHS for 100 s, saves and plots. This is the one to start with. |
| `solve_system_highs_stage_A.py` | Stage A: picks a network only. Runs 300 s and writes a network `.sol` in the format Stage B expects. |
| `solve_system_highs.py` | The full Stage A+B model with connectivity. Correct but astronomically slow — days to weeks on one core. |
| `staged_solver_highs.py` | The population search over 5+10 networks that actually found the 8316 tile. Hardcoded to that target. Seeds come from `staged_seeds/`. |
| `solar_vs_substation.py` | The optimality-proof charts from the video: panels against substation count, shaded by either the electric-network efficacy a mix would need or the tiles it wastes. Standalone matplotlib, no solver. Added upstream on 2026-08-23 and merged here unmodified. |

Library modules: `parameters.py`, `objectives.py`, `coverage_objectives.py`,
`staged_core/` (`network_highs`, `target_highs`, `highs_evaluators`,
`history_highs`, `coloring`) and `support/` (`utilities`, `blueprints`,
`panel_plot`).

## What is broken or gone

The fork removed code that was provably unreachable from any working entry
point above. The reasoning for each removal is recorded in
[`../docs/09-known-issues.md`](../docs/09-known-issues.md); everything is
recoverable from git history.

- **`print_blueprint.py` — deleted.** Its default `solution_path` pointed at
  `render/solution_8358.sol`, inside a gitignored directory that is not
  shipped, so it could not run as distributed. `plot_solution.py` prints a
  blueprint string too.
- **The command-line drivers of `staged_core/` — deleted.**
  `network_highs.py`, `target_highs.py` and `history_highs.py` each had a
  `main()` / `__main__` block. Those in `network_highs` and `target_highs`
  referenced `gp.Model`, `GRB.*`, `DualUpperBoundPool`, `ParallelStageBEvaluator`
  and `ExactStageBLP` — Gurobi-era symbols with no `import gurobipy` anywhere in
  the repo, so they were `NameError`s waiting to happen. The one in
  `history_highs` shelled out to two refiner scripts that were never in the
  repository. All three modules are now libraries only, which is all
  `staged_solver_highs.py` ever needed. **The `network_highs --validate-only`
  seed-validation CLI went with them**; `validate_binary_roundtrip` is still
  called internally on every seed and before every solution write.
- **Six constructors in `objectives.py` and eight in `coverage_objectives.py` —
  deleted.** Nothing reachable called them. Two survive in `objectives.py`
  (`construct_restrictive_solver`, `construct_matrix_coverage_fixed_network`)
  and one in `coverage_objectives.py`
  (`construct_network_floor_coverage_system_tileable_fixed_corners_color_obstacle`).
  The `MEDIUM_COLOR_PATTERNS_*` tables were kept: they are data, and
  [`../docs/06-stage-a-coverage.md`](../docs/06-stage-a-coverage.md) documents
  them.
- **`support/panel_plot.plot_solar_array` — deleted.** It called `add_structure`
  with too few positional arguments and would have raised `TypeError` on any
  call. Use `plot_solar_array_periodic`.

Still-live rough edges in the code that remains are listed as OPEN in
[`../docs/09-known-issues.md`](../docs/09-known-issues.md). The main ones: the
import-time capture of `parameters.GRID_SIZE` in default arguments, the
`min_power=np.inf` default on `construct_matrix_coverage_fixed_network`, and
the fact that grid support is really only 50 and 100 despite `grid` being
threaded everywhere.

## Licence

MIT, as with the rest of the repository. See [`../LICENSE`](../LICENSE).
