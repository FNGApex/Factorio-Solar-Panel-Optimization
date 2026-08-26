# 8. Data formats

> **Legacy.** This document describes the file formats of the original
> HiGHS/scipy pipeline, which now lives unmaintained under
> [`legacy/`](../legacy/README.md). The maintained package writes solutions as
> JSON (`factorio-solar solve --output`) and blueprints through
> `src/factorio_solar/blueprint.py`; see
> [13-architecture.md](13-architecture.md).

## 8.1 `.sol` solution files

A `.sol` file is a text file of `#` comment lines followed by indexed values:

```
# any number of comment lines
x[0] 0
x[1] 1
...
```

Parsed everywhere by the same regex (`legacy/support/utilities.py:_SOLUTION_LINE`,
`legacy/staged_core/network_highs.py:X_LINE`), which tolerates ints, floats and
scientific notation and ignores everything that does not match. Files may be
**dense or sparse**; `utilities.load_solution(path, size=..., missing_value=0.0)`
fills gaps, which is how partial warm starts work.

Three block layouts are in circulation, distinguished by the highest index
present:

| Layout | Size | Blocks |
| --- | --- | --- |
| **Stage-A network** | 5000 | `[0:2500]` substations, `[2500:5000]` medium poles |
| **Stage-A with witnesses** | 5006 | the above plus `a, b, c, d, X, q` |
| **Stage-B / full** | 12501 | solar, accumulators, substations, roboports, poles, `z` |

`utilities.read_solution_layout` auto-detects the layout: `max_index >= 5006`
means Stage-B (the network lives in blocks 2 and 4), otherwise Stage-A (blocks
0 and 1). `network_highs` carried an identical twin of this function, removed
in the fork's cleanup; see [09-known-issues.md](09-known-issues.md) §9.1.

### Shipped examples

`legacy/support/sample_network.txt` — 5003 lines, a Stage-A network:

```
# Fixed 50x50 network decoded
# Substations = (8, 8) (8, 40) (10, 24) (24, 10) (24, 38) (38, 24) (40, 8) (40, 40)
# Medium poles = (19, 24) (27, 25)
```

`legacy/support/sample_solution.sol` — 12503 lines, a Stage-B solution:

```
# Solution for model restrictive_solar_array
# Objective value = -8333.33393601186
```

`legacy/staged_seeds/seed_NN.sol` — **header-only** (5 lines, no `x[...]` lines at
all). They are read exclusively through `history_highs.read_header`, which
parses the coordinates out of the comments:

```
# Corrected-semantics Stage-A seed from the successful Pareto run
# Exact Stage-B LP bound = 8303.107796643408
# Unsupported-cover penalty = 27.56886227544917
# Substations = ((4, 20), (20, 19), (20, 37), (37, 40), (38, 19))
# Medium poles = ((4, 4), (4, 28), ... )
```

`load_solution` on a seed file therefore raises
`ValueError: … contains no indexed x values`. Seeds are a separate,
header-only dialect.

### Headers written by `write_binary_solution`

Full Stage-A solutions written by the staged search carry a rich header:

```
# Free-coordinate periodic Stage-A solution
# Binary format = established 5006-variable Stage A
# Model semantics = v2 wire_centers=physical electric_coverage=periodic standalone_connectivity=True
# Exact Stage-B LP bound = ...
# Source = ...
# Substations = (r, c) (r, c) ...
# Medium poles = ...
# Periodic certificate = cell_components=1 quotient_components=1 rank=2 index=1 windings=((..),(..))
x[0] 0
... 5006 lines ...
```

Writing is validated end to end: `layout_to_binary_solution` → color witnesses
→ `validate_binary_roundtrip` (decode, re-encode, compare, re-diagnose) →
atomic replace. A malformed layout raises rather than being written.

`write_target_packing` (Stage-B side of a confirmed target) writes the full
12501-value vector with `z` set to `TARGET_POWER = 8316.0`.

## 8.2 Factorio blueprint strings

`legacy/support/blueprints.py`, both directions. The maintained package has an
independent implementation in `src/factorio_solar/blueprint.py` that also emits
quality tags and a different version stamp (`DEFAULT_VERSION =
562949956501504`).

**Decode** (`factorio_blueprint_to_coordinates`): strip, require a leading
`"0"` (the version byte), base64-decode the rest, zlib-decompress, parse JSON,
then convert each entity's center position back to an anchor by subtracting
the per-type offset:

```python
{"solar-panel": (0, 1.5), "accumulator": (1, 1.0), "substation": (2, 1.0),
 "roboport": (3, 2.0), "medium-electric-pole": (4, 0.5)}
```

Unknown entity names are silently skipped. Returns the five coordinate arrays
in the canonical order.

**Encode** (`coordinates_to_factorio_blueprint(coordinates, label, substation_range=18)`):
adds the offsets back, emits entities in the order solar → accumulators →
roboports → substations → poles, and then **synthesizes the wire list**:

| Pair | Distance test |
| --- | --- |
| substation ↔ substation | `<= substation_range` (18) |
| substation ↔ medium pole | `<= 9` |
| medium pole ↔ medium pole | `<= 9` |

Wires are emitted as `[n1, 5, n2, 5]` (connector id 5 = the copper/power
connection). Roboports get an empty `request_filters` section. Icons are
solar/accumulator/roboport/substation. Version stamp is
`562949958402048`. The result is `"0" + base64(zlib(json))`.

Two caveats. The wire list is Euclidean on centers without wrapping, so
blueprint wires reflect one flat copy of the tile rather than the torus. The
encoder does not check that the wire graph is connected; it reports what is in
range.

## 8.3 Coordinate conventions

- `k → (i, j) = divmod(k, grid)`; `(i, j) → k = i*grid + j`
  (`utilities.index_grid`, `network_highs.index_coordinate`).
- `i` is the first plot axis (`x` in matplotlib calls), so plots are transposed
  relative to a "row = y" reading. The convention is consistent throughout.
- A building's index is its **lowest-index (lower-left) tile**, never its
  center.
- Medium pole color: `2*(i % 2) + (j % 2)`, i.e. `0..3`.

## 8.4 Progress CSV

`bound_penalty_progress.csv` columns:

```
evaluation_id, generation, phase, stage_b_bound, unsupported_penalty,
nearest_basin_distance, is_pareto, is_basin_representative,
geometry_signature, substations, medium_poles, source, solution_path
```

`substations` and `medium_poles` are Python tuple literals, re-read with
`ast.literal_eval` on resume, which is why the file doubles as the archive.
`phase` is `rescored_seed` for the initial pass and
`mixed_discovery_pareto` thereafter. `geometry_signature` is the
`MediumGeometry` fingerprint `(axial, shallow, moderate, deep, degree_two,
leaves, branches)`.

## 8.5 Plotting

`legacy/support/panel_plot.plot_solar_array_periodic(size, solar, acc, subs, robo,
poles=None, electric_network=None, plot_electric=False)` draws the tile plus
its eight neighboring copies (`add_structure_periodic` shifts by
`(-size, 0, +size)` in both axes) so seam behavior is visible. Colors:

| Type | RGB |
| --- | --- |
| solar | `(0.47, 0.71, 1.00)` |
| accumulator | `(0.20, 0.70, 0.30)` |
| substation | `(0.60, 0.65, 0.70)` |
| roboport | `(0.60, 0.10, 0.30)` |
| medium pole | `(1.00, 0.70, 0.30)` |

`plot_electric=True` also draws the 18x18 and 7x7 supply areas as pale squares
by shifting the anchors back by 8 and 3 tiles respectively. The non-periodic
`plot_solar_array` was the older single-cell version; it called `add_structure`
with fewer arguments than required and would have raised `TypeError` on any
call, so the fork removed it (see
[09-known-issues.md](09-known-issues.md) §9.7).
