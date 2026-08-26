# Documentation index

Reference for the Factorio solar-panel optimization repository. The repository
is a fork. The maintained solver is the config-driven package in
`src/factorio_solar/`; the original HiGHS/scipy pipeline it grew out of is
preserved under [`legacy/`](../legacy/README.md).

Docs 01 and 03 cover the shared problem and the repository layout. Docs
10–15 and 17–19 cover the maintained package: the parallelism analysis that
motivated the rewrite, the verified Space Age data, the legendary geometry,
the architecture, the tradeoff charts, the design chart, the Stage A
packability conditions, and the current results. The retired HiGHS/scipy
pipeline's own documentation (02, 04–09, 16) has been archived; see below.

| Doc | Contents |
| --- | --- |
| [01-problem.md](01-problem.md) | What is being optimized, the Factorio physics, the constants |
| [03-repository-map.md](03-repository-map.md) | File-by-file map of the repo, both trees |
| [10-parallel-and-gpu.md](10-parallel-and-gpu.md) | Multi-core and GPU strategies with open-source solvers |
| [11-legendary-data.md](11-legendary-data.md) | Confirmed Space Age quality data, with sources |
| [12-legendary-geometry.md](12-legendary-geometry.md) | Rewriting the tile for legendary components |
| [13-architecture.md](13-architecture.md) | The config-driven rewrite: packages, CLI, backends |
| [14-tradeoff-charts.md](14-tradeoff-charts.md) | Panels-vs-network heatmaps, and how to read them |
| [15-status.md](15-status.md) | Results, what is proven, what is open |
| [17-design-chart.md](17-design-chart.md) | The design chart encoded: chart cells, the parity theorem, the full cycle |
| [18-stage-a-conditions.md](18-stage-a-conditions.md) | What a Stage A network must satisfy: the colour cut, the periodic certificate, uncoverable tiles, and how much of the gap they close |
| [19-packability-hypotheses.md](19-packability-hypotheses.md) | The missing condition found: cover propagation, why static hypotheses kept dying, and what is still open |

## Archived — the retired HiGHS/scipy pipeline

- `02-model.md` — variable layout, constraint blocks, the MILP algebra
- `04-entry-points.md` — every runnable script, its knobs, its outputs
- `05-stage-b-objectives.md` — `legacy/objectives.py` constructors (packing / A+B)
- `06-stage-a-coverage.md` — `legacy/coverage_objectives.py` constructors (network planning)
- `07-staged-search.md` — `legacy/staged_solver_highs.py` + `legacy/staged_core/` metaheuristic
- `08-data-formats.md` — `.sol` formats, blueprint encoding, CSV artifacts
- `09-known-issues.md` — dead code paths found while reading, and which of them the fork removed
- `16-original-methodology.md` — the author's own method, summarised from the video transcript

These eight files live in `archive/docs/` and are excluded from what an
assistant reads in this repository.

## Summary

The repository searches for the densest periodic 50x50 tile of a Factorio solar
farm: solar panels, accumulators, and the electric network that powers them,
laid out so that copies of the tile stitch together seamlessly on a torus. The
grid is 50x50 because a roboport's logistic area is exactly 50x50, so copies of
the tile link into one continuous logistic network.

The original search was split in two stages:

- **Stage A** picks the electric network only (substations and medium electric
  poles) such that the leftover floor is still fully coverable and the network
  is connected and tileable. Minimizing network tiles is the objective.
- **Stage B** takes a network as given and packs the remaining tiles with 3x3
  solar panels and 2x2 accumulators to maximize sustained power.

Both stages were expressed as MILPs over binary placement variables on a 50x50
grid and solved with HiGHS through `scipy.optimize.milp` or `highspy`. The
headline result of the original project is an 8316 kW tile at normal quality:
198 solar panels, 168 accumulators, 5 substations, 10 medium poles, 1 roboport
— an exact cover of all 2500 tiles.

The fork replaces that pipeline with a single configuration-driven CP-SAT
model. Its headline result is a 50x50 all-legendary tile at 24,885 kW (9.9540
kW/tile): 237 solar panels, 84 accumulators, 10 medium poles, 1 central
roboport and no substations. Crediting the roboport as the four accumulators
that replace it once the farm is built gives 25,000 kW (10.0000 kW/tile) at 239
panels and 80 accumulators — the arithmetic ceiling, standalone after the
two-entity correction of 15.9.1. See [12-legendary-geometry.md](12-legendary-geometry.md)
and [15-status.md](15-status.md).
