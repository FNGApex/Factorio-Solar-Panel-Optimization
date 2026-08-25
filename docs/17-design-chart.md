# The design chart, and the full cycle

This document describes the pipeline as the original author actually derived
it, and how that derivation is now encoded in code. Read
[`16-original-methodology.md`](16-original-methodology.md) first for the
transcript summary it is built on.

## The one thing to get right

**The electric network's tile count is an output, not an input.**

```
network_tiles = area - 9*panels - 4*accumulators - roboport
```

Pick 198 panels, accept the perfect ratio's 168 accumulators, keep the
roboport, and 30 tiles are left. Thirty is not a budget anyone chose; it is
what the arithmetic returns. Asking a solver to "find me a 30-tile network"
runs the derivation backwards and throws away the structure that makes the
problem tractable.

The two real axes are **solar panels** and **substations**:

| quantity | where it comes from |
| --- | --- |
| solar panels | chosen — an axis |
| substations | chosen — an axis |
| accumulators | derived, `ceil(panels x ratio)` minus any roboport credit |
| spare tiles | derived, whatever the above leave |
| medium poles | placed **into** the spare tiles |
| network tiles | derived, `4 x substations + poles` |

In the author's words:

> the number of panels and the number of substations we can use our formulas to
> compute the optimal number of accumulators for each case and **the available
> spare tiles if any which could be potentially used to place medium poles** to
> help substations or just left as empty

## Feasibility is judged on spare tiles

Not on network size. Three rules, one of which is a theorem:

| spare tiles | verdict | status |
| --- | --- | --- |
| >= 10 | "basically guaranteed to be doable in some way or another" | heuristic |
| 5..9 | buildable but not promised | heuristic |
| 2..4 | "red herrings which cannot exist in practice" | heuristic |
| **exactly 1** | **impossible** | **proven** |
| < 0 | does not fit | arithmetic |

The parity theorem is worth stating properly, because it removes whole rows of
the chart for free. Colour the grid in a repeating four-colour pattern.
Accumulators (2x2), substations (2x2) and roboports (4x4) all have even
footprints, so each removes exactly one tile of every colour — they are
**four-way parity neutral** wherever you put them. A single leftover 1x1 tile,
pole or bare ground, shifts one colour by one. Only the 3x3 solar panels can
cancel that, and writing the four colour-count equations and differencing them
gives

```
D - A = 1/3
```

with `A` and `D` integer panel counts. No two integers differ by one third, so
**any cell with exactly one spare tile is infeasible** on an even-sided square
grid. On a 50x50 that kills the entire 199-panel row:

```
    199     5   168   168      1   21     8333.3  accum  impossible (parity)
    199     6   167   167      1   25     8283.7  accum  impossible (parity)
    199     7   166   166      1   29     8234.1  accum  impossible (parity)
```

## Why 5 substations and 10 medium poles

Fix 198 panels and a permanent roboport. That leaves 30 tiles, and the
substation axis spends them at 4 tiles each:

| substations | tiles | spare -> poles | verdict |
| --- | --- | --- | --- |
| 4 | 16 | 14 | doable, but fewer substations carrying coverage |
| **5** | **20** | **10** | **the shipped tile** |
| 6 | 24 | 6 | tight — under the >= 10 rule |
| 7 | 28 | 2 | red herring |

**5 is the largest substation count that still leaves >= 10 spare tiles.** More
substations means better coverage but drops below the threshold; fewer means
the poles must carry more of the coverage, connectivity and tileability load.
The author's own verdict on this cell:

> that last one requires a **five substation, 10 medium pole grid**, which is
> really pushing the limits

Contrast the roboport-replaced chart, where the roboport is credited as four
accumulators. The same 8316 kW appears at a completely different cell — 198
panels, 164 placed accumulators, **9** substations, still 10 spare — and the
author calls that one easy:

> nine substations are more than enough to ensure all good requirements by
> themselves. And even still, we have 10 tiles to spare, which is a lot

Same power, different cell, opposite difficulty. This is why a chart cell, not
a tile count, is the right thing to hand a solver.

## The substation floor is load-bearing

`chart.substation_window` returns `range(5, 11)` for a 50x50 grid, taken from
`legacy/solar_vs_substation.py` which hardcodes `substation_min,
substation_max = 5, 10`. That floor is not decoration. Without it the chart
cheerfully reports **8358 kW for a permanent-roboport tile at zero
substations** — 199 panels, 169 accumulators, 17 spare — because nothing in the
arithmetic knows an electric network has to exist at all. The chart scores
power and area; it has no idea what can carry a network.

The floor's justification is the author's, and is explicitly unproven:

> I don't have mathematical proof here, but I'm almost certain that it is
> impossible to cover a 50x50 square with just six substations, let alone meet
> the connectivity or tileability requirements

`tests/test_chart.py::test_the_substation_floor_is_load_bearing` pins this
behaviour so the floor cannot be quietly removed.

## The full cycle

```
                    chart.cell(panels, substations)
                                |
             accumulators, spare tiles, power, verdict
                                |
                    drop NO_FIT and IMPOSSIBLE cells
                                |
                    network.placement_cover(...)          <- Stage A
              reach rule + roboport + no overlap + wiring
                                |
                    cpsat.build_stage_b(...)              <- Stage B
                    exact cover of what is left
```

### Stage A: what the network must satisfy

Four requirements, all of which the two decoded legacy tiles satisfy:

| requirement | rule |
| --- | --- |
| reach | every tile can be covered by **some** building that touches supply |
| roboport | the fixed roboport is itself powered |
| overlap | no two distributors share a tile |
| connectivity | the whole network is one electric network |

**Reach, not coverage.** This was the defect that blocked everything.
`minimum_cover` demanded every *tile* be powered, which the packing never
needs — a building is legal when **one** of its tiles is powered. For a
building of side `s`, a powered tile `p` shares a placement with tile `t`
exactly when `|t - p| <= s - 1` on both axes, so the reachable set is the
supply window **grown by `s - 1`**:

| distributor | supply | reach window | tiles served per tile spent |
| --- | --- | --- | --- |
| substation | 18x18 | 22x22 | 484 / 4 = **121** |
| medium pole | 7x7 | 11x11 | 121 / 1 = **121** |

Under the old full-coverage rule a substation served 324/4 = 81, so covering
2500 tiles needed `>= 31` tiles of network — which is why the old Stage A
*provably* could not produce the 30-tile network behind the 8316 tile. Under
the reach rule the floor drops to `>= 21`. For a bare tile the grown window is
the 5x5 box the legacy Stage A tested, which is where that 5x5 came from.

**Reach is necessary, not sufficient.** A network passing it may still admit no
exact cover; that is Stage B's question. The decoded 8316 network powers only
1986 of 2500 tiles (79%) and is perfectly valid.

**Tileability** is handled the author's way: three substations forced into
corners at `(8, 8)`, `(8, cols-10)`, `(rows-10, 8)`. Substation wire reach is
18 and the seam gap between (8,8) and (8,40) is `50 - 32 = 18`, so the pair
bridges the wrap exactly. Explicitly sufficient and not necessary — "there
might be a perfectly tileable network with substations away from the corners" —
and chosen, in the author's words, "because at this point, I was really tired".
The decoded 8358 tile carries substations at all three.

**Connectivity** is enforced by a per-candidate "needs a wired neighbour"
clause plus lazy generalised-subtour cuts. Do **not** minimise the piece count
to help it: that drives the search to 7 substations + 2 poles, where reach
forces the substations outside each other's 18-tile wire reach and no solution
connects. A medium pole is the cheap relay — 1 tile for 9 tiles of reach —
which is exactly why the shipped tile spends ten of them.

## Running it

```bash
# the chart alone, no solver
uv run python -c "
import sys; sys.path.insert(0,'src')
from factorio_solar import config as c
from factorio_solar.chart import chart, render, substation_window
cfg = c.load('config/runs/nauvis_normal_permanent_8316kw.toml')
print(render(chart(cfg, range(196,201), substation_window(cfg))))"

# Stage A for one chart cell
uv run python tools/stage_a.py config/runs/nauvis_normal_permanent_target8316kw_stage-a.toml \
    --out results/nauvis_normal_permanent_target8316kw_stage-a.json

# Stage B on whatever Stage A produced
uv run python tools/legacy_target_bench.py --stage b \
    --config <config with that network> --workers 30 --seconds 600
```

`tools/stage_a.py` audits its own output against all four Stage A
requirements and prints PASS/FAIL per rule, so a network that quietly fails
one cannot reach Stage B.

## Known-good reference

Both decoded legacy tiles live in
[`../legacy/blueprints/`](../legacy/blueprints/README.md) and exact-cover all
2500 torus tiles:

| tile | panels | accs | subs | poles | network tiles | powered |
| --- | --- | --- | --- | --- | --- | --- |
| 8316 kW, permanent roboport | 198 | 168 | 5 | 10 | 30 | 1986 (79%) |
| 8358 kW, roboport replaced | 199 | 165 | 7 | 5 | 33 | 2187 (88%) |

Run either through the Stage A auditor to confirm the rules are calibrated:

```bash
uv run python tools/verify_legacy_tile.py \
    legacy/blueprints/nauvis_normal_permanent_8316kw.txt
```
