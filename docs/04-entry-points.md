# 4. Entry points

> **Legacy.** This document describes the *original* HiGHS/scipy pipeline, which
> now lives unmaintained under [`legacy/`](../legacy/README.md) and is kept for
> provenance only. Its scripts must be run from inside `legacy/` because their
> imports are relative to that directory. The maintained solver is the
> config-driven package in `src/factorio_solar/` — see
> [13-architecture.md](13-architecture.md).

## 4.0 Dependencies

| Package | Used by |
| --- | --- |
| `numpy` | everything |
| `scipy` (`optimize.milp`, `sparse`) | the three `legacy/solve_system_*.py` scripts |
| `matplotlib` | plotting scripts |
| `highspy` | `legacy/staged_core/highs_evaluators.py`, hence `legacy/staged_solver_highs.py` |

`scipy.optimize.milp` is itself a HiGHS wrapper, so `scipy >= 1.9` is enough
for the tutorial scripts; `highspy` is only needed for the staged search.
There is no `requirements.txt`, no packaging, and no test suite.

All configuration is **module-level constants edited in place**, except the
staged solver which is `argparse`-driven.

## 4.1 `legacy/solve_system_highs_fixed_network.py` — Stage B

Start here. Takes a fixed electric network and packs around it.

```bash
cd legacy
python solve_system_highs_fixed_network.py
```

Knobs at the top of the file:

| Name | Default | Meaning |
| --- | --- | --- |
| `grid` | 50 | tile side |
| `thread_count` | 1 | max HiGHS threads |
| `time_limit` | 100 | seconds |
| `minimum_power` | 0 | lower bound on `z`; use it to discard weak networks instantly |
| `network_path` | `legacy/support/sample_network.txt` | the fixed network |
| `roboport_substitution_factor` | 0 | see §1.3 |

Flow: `utilities.load_solution(network_path, size=2*grid_area)` →
`objectives.construct_matrix_coverage_fixed_network` → `sp.csr_matrix` →
`milp` → round integrality → write `results/fixed_network_highs_<ts>/best.sol`
and `best.png`, then `plt.show()`.

With the shipped `sample_network.txt` (8 substations, 2 medium poles) the
README reports about **8232 kW**.

## 4.2 `legacy/solve_system_highs_stage_A.py` — Stage A

Generates networks for the above.

```bash
cd legacy
python solve_system_highs_stage_A.py
```

| Name | Default | Meaning |
| --- | --- | --- |
| `grid` | 50 | |
| `thread_count` | 20 | |
| `time_limit` | 300 | seconds; `None` runs to optimality |
| `maximum_substations` | 10 | |
| `maximum_medium_poles` | 10 | |
| `medium_pole_weight` | 1.0 | scales the pole term in the objective |

Calls
`coverage_objectives.construct_network_floor_coverage_system_tileable_fixed_corners_color_obstacle`
with `balance_medium_colors=True`, `use_medium_pole_obstacle_spacing=False`,
`use_central_4x4_restriction=False`.

Output: `results/stage_A_highs_<ts>/best_network.sol`, written as the two
2500-length blocks that Stage B expects, with `# Substations` / `# Medium
poles` counts in the header, plus `best_network.png` drawn with
`plot_electric=True` so you see the supply areas.

README: expect a score of **8 to 8.5** in 300 s, which then feeds Stage B to
about 8232 kW.

## 4.3 `legacy/solve_system_highs.py` — full A+B

```bash
cd legacy
python solve_system_highs.py
```

| Name | Default |
| --- | --- |
| `grid` | 50 |
| `thread_count` | 20 |
| `roboport_substitution_factor` | 4 |

Calls `objectives.construct_restrictive_solver(grid, min_substations=None,
max_substations=7, min_medium_poles=None, max_medium_poles=5, …)`. No time
limit is set — it runs until HiGHS finishes. The author's warning stands:
"you might be waiting for days until you see an incumbent, or weeks for more
progress." Output layout is the same as §4.1 but under
`results/restrictive_highs_<ts>/`.

## 4.4 `legacy/staged_solver_highs.py` — the staged search

The tool that produced the 8316 result. Fully argparse-driven; runs until
Ctrl-C or until an exact target is found.

```bash
cd legacy
python staged_solver_highs.py                      # defaults, 20 workers
python staged_solver_highs.py --workers 8 --output ../results/my_run
python staged_solver_highs.py --output ../results/my_run   # resumes that dir
```

Key arguments (defaults in parentheses):

| Argument | Default | Effect |
| --- | --- | --- |
| `--coverage-root` | `legacy/staged_seeds/` | directory scanned recursively for `.sol` seeds |
| `--seed-sol` | — | explicit seed path; repeatable; must be feasible under the current oracle or the run aborts |
| `--workers` | 20 (`thread_count`) | proposal processes; evaluation splits this in half between bound and penalty |
| `--population` | 96 | parents kept per generation |
| `--parents` | 20 | parents expanded per generation |
| `--candidates` | 640 | proposals evaluated per generation |
| `--per-parent` | 96 | proposal cap per parent |
| `--radius` | 4 | translation radius for structured moves; grows with stagnation up to 8 |
| `--discovery-share` | 0.60 | share of parent tasks in aggressive basin-discovery mode |
| `--basin-separation` | 4 | minimum relative distance between archived basins |
| `--basin-archive` | 256 | basin archive size |
| `--donors` | 64 | donor layouts offered for splice moves |
| `--minimum-seed-bound` | 8295.0 | header bound below which a seed file is skipped |
| `--seed-count` | 64 | seeds retained after preselection |
| `--seed-scan-limit` | 4000 | historical candidates re-validated under current semantics |
| `--solar-penalty` | 4.0 | weight of unsupported solar roots in the penalty LP |
| `--generations` | 0 | 0 = run until interrupted or target found |
| `--continue-after-target` | off | keep going after an exact 8316 packing |
| `--seed` | random | RNG seed, recorded in `state.json` |
| `--output` | `results/staged_highs_<ts>` | output/resume directory |

`--workers` must be 1..32; several other validations live in `validate_args`.

**Resuming**: point `--output` at an existing run. The solver reloads
`bound_penalty_progress.csv` and `state.json`, refuses to resume if
`--solar-penalty` differs, and refuses if the stored model semantics differ
from the current oracle's (`progress_matches_model_semantics`). Ctrl-C exits
130 with a message telling you the exact command to resume.

Outputs are described in §7.5.

## 4.5 `legacy/plot_solution.py`

Renders a solution and prints its blueprint string. Edit the top:

```python
grid = 50
solution_path = Path(__file__).resolve().parent / "support" / "sample_solution.sol"
blueprint_string = None     # set this to plot a pasted blueprint instead
```

When `blueprint_string` is set, `solution_path` is ignored and the coordinates
are decoded from the blueprint. Prints per-type counts and the sustained power
in the plot title.

## 4.6 `legacy/print_blueprint.py` — deleted

This script loaded a `.sol`, converted it to coordinates and printed the
blueprint string. Its default `solution_path = "render/solution_8358.sol"`
pointed into the gitignored `render/` directory, so it failed out of the box,
and nothing depended on it. The fork deleted it; §4.5 (`plot_solution.py`)
prints a blueprint string too, and the maintained package has
`factorio-solar blueprint`. See [09-known-issues.md](09-known-issues.md) §9.3.

## 4.7 The `legacy/staged_core` modules

`legacy/staged_core/network_highs.py`, `legacy/staged_core/target_highs.py` and
`legacy/staged_core/history_highs.py` used to have `main()` and
`if __name__ == "__main__"` blocks. Every one of them referenced Gurobi symbols
or refiner scripts that no longer exist in the repo, so the fork removed them —
see [09-known-issues.md](09-known-issues.md) §9.1 and §9.2. All three are now
library modules only, imported by `legacy/staged_solver_highs.py`.

The supported way to run the staged search is `legacy/staged_solver_highs.py`.
