# 9. Known issues and rough edges

Found by reading the source. Items were originally recorded as static-analysis
findings against commit `0192460`, before the code was moved into `legacy/`.

Several of them have since been **resolved by deletion** during the fork's
cleanup: the offending code was provably unreachable from any working entry
point, so it was removed rather than repaired. Those entries are kept, and
marked RESOLVED, because the record of what was wrong is worth more than a
tidy list. Line numbers in resolved entries refer to the pre-cleanup code and
are recoverable from git history.

Items that are still live are marked OPEN.

## 9.1 Dead Gurobi references — RESOLVED (removed)

Commit `b62bfce` removed the Gurobi staged modules, but two files still
referenced `gp` / `GRB` and three classes that no longer existed. There was **no
`import gurobipy`** anywhere, so these were `NameError`s waiting to happen:

| File | Line | Symbol | Enclosing scope |
| --- | --- | --- | --- |
| `legacy/staged_core/network_highs.py` | 2806 | `DualUpperBoundPool` | `FreeCoordinateSearch.__init__` |
| `legacy/staged_core/network_highs.py` | 2867 | `GRB.INFINITY` | `FreeCoordinateSearch.__init__` |
| `legacy/staged_core/network_highs.py` | 2871 | `ParallelStageBEvaluator` | `FreeCoordinateSearch.__init__` |
| `legacy/staged_core/network_highs.py` | 3041 | `GRB.OPTIMAL` | `FreeCoordinateSearch.evaluate` |
| `legacy/staged_core/target_highs.py` | 214, 222–263 | `gp.Model`, `GRB.*` | `TargetDefectLP` |
| `legacy/staged_core/target_highs.py` | 319–344 | `gp.Model`, `GRB.*` | `ExactTargetPacking` |
| `legacy/staged_core/target_highs.py` | 922–1109 | `ExactStageBLP`, `GRB.*` | `main` |

Every one of those enclosing scopes was unreachable from a working entry point,
so the cleanup deleted them outright rather than porting them to HiGHS:

- from `network_highs.py`: `FreeCoordinateSearch`, `ExactRecord`,
  `discover_seed_layouts`, `print_seed`, `read_solution_layout`,
  `validate_args`, `parse_args`, `main`, and the `__main__` block;
- from `target_highs.py`: `TargetDefectLP`, `ExactTargetPacking`,
  `ParallelTargetEvaluator`, `Record`, `select_population`, `parse_args`,
  `main`, and the `__main__` block.

`grep -rn "GRB\.\|gp\.Model\|DualUpperBoundPool\|ParallelStageBEvaluator\b\|ExactStageBLP\b" legacy/`
now returns nothing.

`legacy/staged_solver_highs.py` was unaffected throughout: it imports only
`expanded_parent_candidates_process` and `write_target_packing` from
`target_highs`, and `CoordinateDestroyRepair` / `FreePeriodicOracle` (not
`FreeCoordinateSearch`) from `network_highs`.

Working HiGHS replacements for the three dead classes already exist in
`legacy/staged_core/highs_evaluators.py` — `ParallelStageBEvaluatorHighs`,
`ExactStageBLPHighs`, `ExactTargetPackingHighs` — and are what the staged
solver actually uses.

One consequence of the deletion: `staged_core/network_highs.py` and
`staged_core/target_highs.py` are now **library modules only**. Their
command-line drivers, including `network_highs --validate-only` seed
validation, are gone. `validate_binary_roundtrip` remains and is still called
on every seed and before every solution write.

## 9.2 Missing refiner scripts — RESOLVED (removed)

`legacy/staged_core/history_highs.py` defined

```python
REFINER      = ROOT / "refine_free_coordinate_distance_beam.py"
PAIR_REFINER = ROOT / "refine_free_coordinate_incumbent.py"
```

Neither file was ever in the repository. `main()` shelled out to them with
`subprocess.run(..., check=False)`, so the sweep did not crash — it recorded
every basin as `failed` in `basin_distance3_manifest.csv` and exited non-zero.
Only `--list-only` was usable.

The cleanup deleted both constants along with `main`, `parse_args` and the
`__main__` block. `history_highs.py` is now a library module providing
`read_header`, `coordinates`, `candidate_layouts` and `select_basins`, which is
all `legacy/staged_solver_highs.py` ever imported from it.

## 9.3 `print_blueprint.py` default path — RESOLVED (file deleted)

Its `solution_path = "render/solution_8358.sol"` pointed at `render/`, which is
gitignored and not shipped, so the script failed on `load_solution` as
distributed. It was a demonstration of the blueprint parser and nothing
depended on it; the fork deleted the file. `legacy/plot_solution.py` covers the
same ground — it reads `legacy/support/sample_solution.sol`, prints the
blueprint string and the building counts, and plots the tile — and it does work
as shipped.

The maintained package emits blueprints with `factorio-solar blueprint`.

## 9.4 Silent `None` return — RESOLVED (removed)

`objectives.construct_packing_problem` printed `"Numbers not adding up to
square area"` and returned `None` when the requested counts did not tile the
area. Callers unpacking the 8-tuple got a `TypeError` several lines later
instead of a clear error. The constructor was unreachable and was deleted.

## 9.5 `construct_prefix_coverage_system` was self-declared broken — RESOLVED (removed)

Its own docstring said so, and nothing called it. It had been kept as
documentation of the prefix-sum coverage idea; that idea is now documented in
[05-stage-b-objectives.md](05-stage-b-objectives.md) §5.3 instead, and the code
was deleted.

## 9.6 Import-time default arguments — OPEN (legacy only)

`legacy/support/utilities.py` captures `parameters.GRID_SIZE` in default arguments
(`block_indices`, `circle_indices`, `circle_indices_outside`,
`wrapped_block_counts`, `electric_coverage`, `prune_electric_network`,
`wrapped_distance`, `index_grid`, `circle_indices_mixed_offsets`). Reassigning
`parameters.GRID_SIZE` after import does not change them. Every current call
site passes `grid` explicitly, but the trap is live for new code. See §3.2.

## 9.7 `plot_solar_array` signature drift — RESOLVED (removed)

`legacy/support/panel_plot.add_structure` gained a required `border` parameter, but
the non-periodic `plot_solar_array` still called it with four positional
arguments — a `TypeError` if invoked. Nothing invoked it.
`plot_solar_array_periodic` (via `add_structure_periodic`) passes `border`
correctly and is the function everything actually uses, so the cleanup deleted
`plot_solar_array` and kept the periodic path.

## 9.8 `min_power=np.inf` default — OPEN (legacy only)

`objectives.construct_matrix_coverage_fixed_network` defaults `min_power` to
`np.inf`, which sets `lb[z] = inf` and makes the model trivially infeasible.
Both real callers override it, but the default is a footgun.

## 9.9 Unused parameters — OPEN (legacy only)

`parameters.ROBOPORT_NUMBER` and `parameters.SUBSTATION_MAX` are marked
`# NOT CURRENTLY USED` and are indeed unreferenced; roboport counts and
substation caps are hardcoded or passed as arguments instead.

## 9.10 No tests, no packaging, no pinned dependencies — RESOLVED for the fork

This was true of the original flat repository. The fork adds `pyproject.toml`
(a `uv` project exposing the `factorio-solar` script), a committed `uv.lock`,
and a `pytest` suite under `tests/` — run it with `uv run pytest -q`.

It remains true of `legacy/` itself: nothing under `legacy/` is covered by a
test. Its closest thing to a self-check is
`legacy/support/utilities.validate_warm_start(...)`, which prints bounds /
integrality / constraint violations for a candidate vector, and
`network_highs.validate_binary_roundtrip`, which is still run on every seed and
before every solution write.

## 9.11 Grid support is narrower than it looks — OPEN (legacy only)

`grid` is threaded through every constructor, but several places only handle
50 and 100:

- roboport roots are hardcoded (`1173`; `2323`/`7373`),
- `coverage_objectives` raises `"Roboport clearance restrictions are defined
  only for grid=50 or grid=100"`,
- the entire `legacy/staged_core` package hardcodes `GRID = 50`, `EXACT_SUBSTATIONS =
  5`, `EXACT_MEDIUMS = 10`, `TARGET_SOLAR = 198`, `TARGET_ACCUMULATORS = 168`.

The author says as much in the README about the staged solver: *"this is not
made fully genetic, but specifically intended at solving the recalcitrant 8316
problem."*
