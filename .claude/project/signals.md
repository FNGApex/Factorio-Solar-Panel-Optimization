# Project signals

Authored by `ax-signals-inferrer` from `apex signals scan` +
`docs/02-repository-map.md` (read, trusted). Regenerate rather than hand-edit.

## Runtime

- Python >=3.12 (dev interpreter is 3.14; `.python-version` pins it), `uv` project
  (`uv sync`, committed `uv.lock`), build backend `uv_build`.
- Package: `src/factorio_solar/`, console script `factorio-solar` →
  `factorio_solar.cli:main`. Deps: `numpy`, `scipy`, `ortools` (CP-SAT), `highspy`
  (unused by the maintained path, legacy-adjacent), `matplotlib`.
- Two GPU facts, easy to conflate. `pyproject.toml` declares an optional `gpu`
  extra (`cupy-cuda12x`) that is **not installed and not used by anything**.
  What the GPU tools actually need is `.venv-gpu/bin/python`, a separate
  Python 3.12 venv holding **torch 2.11.0+cu128** and the project installed
  editable. It is separate because torch has no wheels for this project's
  Python 3.14, and cu128 because the local RTX 5080 is Blackwell (sm_120) and
  older builds ship no kernels for it. Run GPU tools as
  `.venv-gpu/bin/python tools/gpu_stage_a.py`, never `uv run`.

## Build · test · lint

| Action | Command |
| --- | --- |
| Install | `uv sync` |
| Test | `uv run pytest -q` (155 passing as of 2026-08-25; `tests/` mirrors `pyproject.toml`'s `testpaths`) |
| Run CLI | `uv run factorio-solar {config,solve,sweep,plot,blueprint} config/runs/<run>.toml` |
| GPU tools | `.venv-gpu/bin/python tools/gpu_stage_a.py ...` (torch cu128 venv, not `uv run`) |
| Lint | none configured — no ruff/flake8 config in `pyproject.toml`; do not assume one |

No CI config found (no `.github/workflows`) — checked in at scan time; treat
test/lint gates as local-only unless that changes.

## Language breakdown

- Python only (per manifest). `src/factorio_solar/` (maintained, ~3,800 lines),
  `legacy/` (retired, flat imports, run from inside `legacy/` only), `tools/`
  (standalone scripts, no package `__init__.py`), `tests/` (pytest).
- Config is TOML: `config/game_data.toml` (sourced game constants) and
  `config/runs/*.toml` (one file per run).

## Domains

| Domain | Paths | Notes |
| --- | --- | --- |
| config layer | `src/factorio_solar/config.py` (566 lines: `Config`, `Value`, `Distributor`, `Building`, `PowerModel`, `load()`), `config/game_data.toml`, `config/runs/*.toml` | Exact `Fraction` arithmetic (`_exact`); `load()` refuses `verified = false` game numbers unless a run sets `allow_unverified`. Loader is the single point where TOML becomes typed config. |
| geometry / network | `src/factorio_solar/geometry.py` (`Torus`, `build_masks`), `src/factorio_solar/network.py` (1154 lines: reachability, `periodic_certificate`, `colour_pattern`/`admits_colour_completion`, `iter_placement_covers`), `src/factorio_solar/chart.py` (390 lines: `cell`, `chart`, `admissible`, `ceiling`, the two counting bounds `reach_floor`/`axis_span_floor`) | Torus-window math and the design chart (panels/substations → derived cell). `chart.py` is documented in `docs/10-stage-a-conditions.md` §10.0; colour-cut theorem is `docs/10` §10.2, cover-propagation is `docs/11-packability-hypotheses.md`. |
| solver | `src/factorio_solar/backends/cpsat.py` (653 lines: `build_stage_b`, `build_joint`, `presolve_refutes`, `solve`), `src/factorio_solar/cli.py` (`config\|solve\|sweep\|plot\|blueprint` subcommands), `src/factorio_solar/sweep.py` | CP-SAT (OR-Tools) backend, multi-core via `--workers`. `presolve_refutes` is the cover-propagation filter from `docs/11`. |
| Stage A tooling | `tools/gpu_stage_a.py` (needs `.venv-gpu`), `tools/oracle_dataset.py`, `tools/backward_search.py`, `tools/gpu_packability.py`, `tools/stage_a.py`, `tools/stage_loop.py`, `tools/soft_coverage.py` | Stage A = choose the electric network before packing. GPU tool requires the separate venv; the rest run under the normal `uv run` interpreter. |
| output / rendering | `src/factorio_solar/blueprint.py`, `src/factorio_solar/plot.py`, `blueprints/*.txt` | Factorio 2.0 blueprint emit (quality tags) and matplotlib rendering. |
| provenance (legacy) | `legacy/` (HiGHS/scipy pipeline: `objectives.py`, `coverage_objectives.py`, `staged_core/`, `staged_seeds/`, `support/`) | Retired, unmaintained, imported by nothing in `src/`. Must `cd legacy` before running anything in it (flat relative imports). Do not "fix" or import from it. |
| tests | `tests/*.py` | One file per behavioural claim; see `docs/02-repository-map.md` for the mapping of test file → what it certifies (e.g. `test_colour_cut.py` ↔ `docs/10` §10.2, `test_cover_propagation.py` ↔ `docs/11`). |

## Cross-cutting notes

- `archive/` is denied to agents by `.claude/settings.json` (Read/Glob/Grep
  deny rules) — never read or search it; it holds deliberately superseded
  docs/tools.
- `docs/` numbered set is 01-12, contiguous; 03, 10–15, 17–19; gaps are closed: the live set now runs 01-12 contiguously and the
  retired pipeline's own docs are archived, per `docs/README.md`. `docs/06-architecture.md` is the
  architecture reference, `docs/08-status.md` the results ledger,
  `docs/10-stage-a-conditions.md` the Stage A network conditions,
  `docs/11-packability-hypotheses.md` the cover-propagation finding.
- Hardware, because it has been got wrong: the LOCAL machine is a Ryzen 9
  9950X3D, 16 cores / 32 threads, and is the bigger of the two. The compute
  server (`bear@192.168.1.122`) is an i7-8700K, 6 cores / **12 threads**, 31 GB.
  Size CP-SAT worker counts against 12 there, not more - runs sized for a
  larger machine were 4-13x oversubscribed and produced timeouts that looked
  like solver failures. CPU-bound work belongs local; the server is for
  offloading when local is busy.
- When work does go to the server, run it under `tmux`, never `nohup` (nohup
  jobs died on ssh exit — empirical, not a preference).
- `results/` is gitignored, local-only solver output.
