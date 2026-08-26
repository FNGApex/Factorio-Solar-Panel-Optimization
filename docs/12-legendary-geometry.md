# 12. Rewriting the tile for legendary components

> **The grid is 50x50 and that is not negotiable.** A roboport's logistic area
> is exactly 50x50 tiles, and two roboports join the same logistic network when
> their areas touch. Only a 50x50 tile with one central roboport produces
> copies that link up and stack indefinitely, which is what makes the result a
> usable, self-constructing power block rather than a benchmark number. This is
> enforced by `constraints.roboport_logistics` in the run config, not left to
> convention. Section 12.3 explains what that costs and why the alternatives
> below are rejected despite scoring higher in the abstract.

The original problem is a 50x50 periodic tile holding 198 solar panels, 168
accumulators, 5 substations, 10 medium poles and a roboport: 8316 kW, an exact
cover of 2500 tiles, **3.3264 kW/tile**.

Legendary components change three things at once, and the 50x50 tile stops
being the right question.

---

## 12.1 What changes

| | normal | legendary | effect |
| --- | --- | --- | --- |
| kW per panel | 42 | **105** | x2.5 |
| kW per accumulator | 49.60 | **297.62** | x6 |
| `N_a / N_p` | 0.84672 | **0.35280** | accumulators are less than half as numerous |
| Medium pole supply | 7x7 | **17x17** | area x5.9 for the same 1 tile |
| Medium pole wire | 9 | **19** | |
| Substation supply | 18x18 | **28x28** | area x2.4 for the same 4 tiles |
| Substation wire | 18 | **28** | |

The ratio shift is the consequence of the two attributes being on different
quality curves (§11.1): panel output x2.5, accumulator capacity x6, so the
ratio scales by 5/12.

**Density ceiling.** Ignoring the network entirely, a balanced mix costs
`9 + 4 * 0.3528 = 10.4112` tiles per panel, so

```
ceiling = 105 / 10.4112 = 10.0853 kW/tile
```

against 3.39068 kW/tile for normal quality. Legendary is worth roughly 2.97x
per tile before any layout work.

---

## 12.2 The network gets almost free — and poles beat substations

Coverage efficiency is *tiles powered per tile spent*:

| Distributor | quality | supply | footprint | tiles powered per tile spent |
| --- | --- | --- | --- | --- |
| Medium pole | normal | 7x7 = 49 | 1 | 49 |
| Substation | normal | 18x18 = 324 | 4 | 81 |
| Substation | legendary | 28x28 = 784 | 4 | 196 |
| **Medium pole** | **legendary** | **17x17 = 289** | **1** | **289** |

At normal quality the substation is the better deal, which is why the original
50x50 tile is substation-led (5 substations, 10 poles). At legendary the order
**inverts**: a 1x1 medium pole powers 289 tiles for one tile of floor. The
cheapest possible network is medium poles alone.

## 12.3 The pitch argument

A building needs only *one* of its tiles powered:

> "A building is connected if one tile of the building is in a covered area."
> — [wiki: Electric system](https://wiki.factorio.com/Electric_system)

So poles may sit slightly further apart than their supply area, leaving thin
unpowered stripes. A stripe is harmless as long as no building fits *entirely*
inside it. The binding footprint is the **smallest** building, the 2x2
accumulator — not the largest:

```
gap = pitch - supply_area          must satisfy   gap < 2
pitch <= supply + 1 = 18
```

and for the tile to wire to its own periodic images,

```
pitch <= wire_reach = 19
```

So **pitch 18 is the unique optimum** for legendary medium poles: the largest
spacing that still powers every placement, comfortably inside wire reach. One
pole per 324 tiles — a network overhead of 0.31%, against 46/2500 = 1.84% in
the original 50x50.

`network.build()` enforces both rules and rejects anything else:

```
pitch 19: rejected - pitch 19 leaves a 2-tile unpowered gap between medium_pole
          supply areas, and a 2x2 building fits entirely inside it
          (supply area 17); use pitch <= 18
```

A tile side that is a *multiple of 18* admits a perfectly uniform lattice. 50
is not a multiple of 18, which does **not** rule out a 50x50 tile: a uniform
pitch is sufficient, not necessary. The coverage argument requires only that
**every** gap between consecutive poles, along each axis independently, is at
most 1 tile. A non-uniform pitch satisfies that.

On a 50-tile axis, poles at rows `{0, 17, 34}` give pitches `17, 17, 16` — gaps
of `0, 0, -1`, so no unpowered gap at all, and every pitch is inside the wire
reach of 19.

So a 50x50 tile is covered by **9 poles** on the product set
`{0,17,34} x {0,17,34}`. Nine is the area-minimum: 8 poles could power at most
`8 x 17 x 17 = 2312 < 2500` tiles even with no overlap at all.

**Nine is not achievable**, because the network must also avoid the roboport.
The real minimum is **10**.

That arrangement also passes the colour rule of 12.4: its colour counts are
`m = (4, 2, 2, 1)`, so `m0-m3 = 3` and `m1-m2 = 0`, both divisible by 3.

---

## 12.4 The colour obstruction still bites

Colour each tile `c(i,j) = 2*(i%2) + (j%2)`. On an even torus each colour has
exactly a quarter of the tiles. Then:

| building | contribution |
| --- | --- |
| 2x2 accumulator, 2x2 substation | one tile of each colour — neutral |
| 4x4 roboport | four of each colour — neutral |
| 3x3 solar panel | `(4,2,2,1)` permuted by its anchor colour |
| any leftover 1x1 tile | one tile of its own colour |

A leftover tile is any tile no building covers. A medium pole and bare ground
count identically — both are 1x1 of their own colour — so the balance is over
all leftover tiles, not over poles alone. `_add_colour_cuts` in
`backends/cpsat.py` encodes it that way; counting only poles made the
proven-optimal 18x18 report INFEASIBLE.

Writing the four colour balances and subtracting them pairwise gives

```
3(a - d) + (m0 - m3) = 0        =>   m0 - m3 = 0  (mod 3)
3(b - c) + (m1 - m2) = 0        =>   m1 - m2 = 0  (mod 3)
```

exactly the rule the original codebase encodes as `MEDIUM_COLOR_PATTERNS_*`
and `legacy/staged_core/coloring.py:color_witness`. It survives the change to
legendary unchanged, because it depends only on footprints.

**Consequence: a single medium pole can never give an exact cover**, at any
tile size, on any colour — `m0-m3` or `m1-m2` is +/-1. Verified directly: the
18x18 single-pole exact-cover model is INFEASIBLE.

A colour-legal pole count (e.g. 9 poles on one colour, `m = (9,0,0,0)`) passes
the test, but that 54x54 exact-cover model is *still* infeasible — proved by
CP-SAT in 3.2 s. So the colour rule is necessary, not sufficient. What that
single result shows is that colour legality does not carry an exact cover for
that network; it does not establish a general obstruction around isolated 1x1
holes. Exact covers with scattered 1x1 pole holes do exist: with the network
searched rather than fixed, a 50x50 tile with 1 substation and 9 poles covers
all 2 500 tiles exactly (§12.8). **The legendary tile should nonetheless not
demand an exact cover by default.** A handful of wasted tiles is the price, and
it is a fixed cost, not a proportional one.

### Two limits of the argument

The rule is mod 2, and that is what makes it safe here. **A mod-3 row or column
argument is not valid on a 50-wide periodic grid**: a 3x3 panel that wraps the
seam splits across rows `48, 49, 0`, which breaks the residue bookkeeping. The
mod-2 colouring survives the wrap precisely because 50 is even, so a wrapping
footprint keeps its parities.

The rule also has limited cutting power at the interesting target. With 13
leftover tiles there are **60** vectors `(m0,m1,m2,m3)` summing to 13 that
satisfy both congruences, so the rule cannot refute 25 000 kW; it only prunes
anchor parities. `solve --colour-cuts` adds the two balance equations as
redundant constraints for that pruning.

---

## 12.5 Results

All solved with CP-SAT (`ortools`), 8-16 workers, from
`config/runs/legendary_*.toml`.

| tile | poles | panels | accum | kW | kW/tile | % of ceiling | status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **50x50 + roboport (canonical)** | **10** | **237** | **84** | **24 885** | **9.9540** | **98.70%** | matches the arithmetic maximum |
| **50x50, roboport credited as 4 accumulators** | **10** | **238** | **80 (+4)** | **24 990** | **9.9960** | **99.12%** | **best verified** |
| 50x50, credited, at the ceiling | 10 | 239 | 80 (+4) | 25 000 | 10.0000 | 100% | needs a neighbour below, see 15.9 |
| 18x18 | 1 | 30 | 11 | 3 150 | 9.7222 | 96.40% | **proven optimal, 1.1 s** |
| 36x36 | 4 | 123 | 44 | 12 915 | 9.9653 | 98.81% | proven optimal, 10.7 s |
| 54x54 | 9 | 278 | 98 | 29 190 | 10.0103 | 99.26% | proven optimal, 349 s |
| 18x18 exact cover | 1 | — | — | — | — | — | infeasible (colour) |
| 54x54 exact cover | 9 | — | — | — | — | — | infeasible (3.2 s) |

Waste is 9 tiles in both the 18x18 and the 36x36 solution — a *constant*, not a
proportion, so larger tiles amortise it and approach the ceiling.

### Against the published state of the art

Of the published quality/legendary solar blueprints found, **none uses the
correct 0.3528 ratio**:

| design | tiles | panels | accum | kW/tile | % of ceiling | note |
| --- | --- | --- | --- | --- | --- | --- |
| legendary (T5) 48x48 | 2 304 | 216 | 74 | 9.5589 | 94.78% | accumulator-bound, over-built |
| Legendary Scalable 100x96 | 9 600 | 864 | 424 | 9.4500 | 93.70% | exact cover, but targets ratio 0.495 |
| QSolar Nauvis Legendary 98x98 | 9 604 | 732 | 624 | 8.0029 | 79.35% | applies normal-quality ratios |
| **this work, 36x36** | **1 296** | **123** | **44** | **9.9653** | **98.81%** | proven optimal for its network |

**+4.25% over the best published legendary design**, and 2.996x the
normal-quality 8316 density.

The most common published error is using the folklore "legendary accumulator =
5x capacity". It is **6x** (5 -> 30 MJ), because legendary is quality level 5,
not 4.

---

## 12.6 Why 50x50, and what it costs

The table in 12.5 shows 36x36 and 54x54 scoring higher per tile than a 50x50
tile can. They are still the wrong answer, because kW/tile is not the only
objective — the tile has to be *usable*.

**The roboport logistic area is exactly 50x50 tiles.**

> "It emits an area of 50x50 tiles" ... "Two or more roboports can connect to
> form a logistic network, if the borders of the orange logistic areas touch."
> — [wiki: Roboport](https://wiki.factorio.com/Roboport)

> "Quality does *not* affect the size of the roboport's construction or
> logistics areas." — same page

That last sentence matters here: legendary makes poles and substations reach
further, but the roboport area is **fixed at 50x50 at every quality**. So the
one dimension in this problem that legendary cannot change is the one that
sets the tile size.

A 50x50 tile with one central roboport therefore has a property no other size
has: copies of it stitch into a single continuous logistic network, in every
direction, forever. Robots can traverse and build the whole farm. A 36x36 tile
with a roboport does not tile into a connected logistic network — the areas
overlap wastefully and the grid no longer aligns with anything else built on a
50 pitch, which is the community's de facto standard for exactly this reason.

**What it costs.** Against the theoretical 10.0853 kW/tile ceiling:

| constraint | tiles lost | kW/tile ceiling |
| --- | --- | --- |
| none | 0 | 10.0853 |
| 10 poles (the minimum that also avoids the roboport) | 10 | 10.0450 |
| + central roboport | 16 more | 9.9844 |

So insisting on 50x50 with logistics coverage costs about **1.0%** of the
theoretical maximum before any packing loss. That is the price of a blueprint
that builds itself, and it is the same trade the original 8316 kW design made.

## 12.6b Torus coverage is not standalone coverage

The model was not wrong here; it was answering a different question.

The first shipped layout put its nine poles at `{0,17,34} x {0,17,34}`. On the
torus that covers every tile: columns 43-49 are powered by the pole at column 0
*wrapping around the seam*. That wrap is real once the neighbouring tile
exists, so the infinite tiling is correctly powered. That matched what the game
showed: the farm worked when tiled, but a freshly placed tile had unpowered
panels along its right and bottom edges.

```
poles {0,17,34}  columns unpowered without a neighbour: 43 44 45 46 47 48 49
poles {8,25,41}  columns unpowered without a neighbour: none
```

The fix costs nothing. Anchoring the first supply window flush with tile 0
(`position = -lo = 8`) and the last flush with tile 49
(`position = 49 - hi = 41`) uses the **same nine poles**, merely shifted inward:

* standalone coverage is complete, so a single tile powers itself;
* the seam gap is `(8 + 50) - 41 = 17`, still inside the legendary wire reach of
  19, so copies still wire together;
* the colour counts become `m = (1,2,2,4)`, giving `m0-m3 = -3` and
  `m1-m2 = 0` — both still divisible by 3, so 12.4 is still satisfied.

`network.contained_positions()` computes this, `network.unpowered_tiles(...,
wrap=False)` checks it, and `network.mode = "auto"` applies it by default via
`self_contained = true`. Tests cover it, including one that reproduces the
original failure so the regression cannot return. The joint model ([15-status.md](15-status.md) §15.4)
enforces the same rule unless `--search-allow-wrap` is passed.

A periodic model must be explicit about *which* wrapped quantities are
physical. Building footprints may straddle the seam, because the neighbour
leaves those tiles empty. **Supply areas may not**, unless the tile is only
ever placed with all its neighbours present.

## 12.7 The recommended tile

**50x50, one central legendary roboport at (23,23), ten legendary medium poles
from the minimum set cover** (`network.mode = "cover"`; the solved positions
are in `results/nauvis_legendary_permanent_24885kw.json`). Nine poles cover the area but cannot avoid
the roboport (§12.3).

Reproduce with:

```bash
uv run factorio-solar solve config/runs/nauvis_legendary_permanent_24885kw.toml --blueprint -v
```

The result is **24 885 kW**: 237 legendary solar panels, 84 legendary
accumulators, **10** legendary medium poles and one central legendary
roboport, using 2 495 of 2 500 tiles. That equals the arithmetic maximum for
this tile, so it is optimal even though the last CP-SAT run hit its time limit
before closing its own gap. That is 9.9540 kW/tile against
a 9.9844 ceiling once the poles and roboport are paid for — 99.7% of what this
network can possibly deliver, and 2.99x the original 8316 kW tile.

The blueprint is `results/nauvis_legendary_permanent_24885kw.txt`, with absolute 50x50 snapping so
copies align into one continuous logistic network.

The configuration declares the constraint explicitly, and the loader rejects
any attempt to change the grid:

```
$ factorio-solar config config/runs/nauvis_legendary_permanent_24885kw.toml --set grid.rows=36
configuration error:
constraints.roboport_logistics requires a grid that is a whole number of 50x50
roboport logistic areas, but this run is 36x50. The roboport logistic area is
exactly 50x50; only that pitch lets roboport networks link up and tile
indefinitely.
```

`nauvis_36x36_legendary_none_12915kw.toml` and `nauvis_54x54_legendary_none_29190kw.toml` remain in `config/runs/` as
unconstrained reference points for measuring what the logistics requirement
costs, not as candidates.


---

## 12.8 Crediting a temporary roboport

The roboport is only needed while the farm builds itself. Once built it can be
removed and its 16 tiles refilled with **exactly four accumulators** (4 x 2x2 =
16), so it can be credited as 4 accumulators of storage. That is a modelling
choice about how the blueprint is used, not a game constant, so it lives in the
run config:

```toml
[roboports]
positions = [[23, 23]]
accumulator_substitution = 4.0
```

It is area-neutral and moves the balance point: with 4 accumulators free, fewer
need building, so more floor goes to panels.

| | panels | accumulators | power | kW/tile |
| --- | --- | --- | --- | --- |
| roboport as dead area | 237 | 84 | 24 885 | 9.9540 |
| roboport credited as 4 | 238 | 80 (+4) | 24 990 | 9.9960 |
| roboport credited as 4, at the ceiling | 239 | 80 (+4) | **25 000** | **10.0000** |

The 238-panel row is the arithmetic for one panel short of the ceiling. The tile
this project ships is the 239-panel row; see 15-status.md 15.9.1.

**25 000 kW is the ceiling**, and it is reachable only at 239 panels. Proof:
exceeding 25 000 needs `p >= 239` and `a >= 81`, costing
`9*239 + 4*81 + 16 = 2491` tiles and leaving at most 9 for the network. One
network tile powers at most 289 tiles, so a 9-tile network has just enough
reach - but only if it is 9 pure poles, since a substation yields 196 per tile
(`1 sub + 5 poles = 2 229 < 2 500`). And 9 poles avoiding the roboport were
proven not to exist. So `p=239, a=81` is unreachable and 25 000 stands as the
ceiling.

No buildable packing for 239 panels has been found. With the network and the
power rule dropped entirely (`solve --relax-network`), 239 panels + 80
accumulators is **feasible and proven optimal at 25 000 kW in 350 s**, using
2 487 of 2 500 tiles. That is a relaxation — the 13 leftover tiles are not
required to power anything — so it exhibits no buildable tile. It does show the
packing is not the obstacle. The open question is whether a 239-panel packing
exists whose 13 leftover tiles also form a working network. See
[15-status.md](15-status.md).

### The substation swap

Spending the 3 spare tiles by replacing one pole with a substation
(1 sub + 9 poles = 13 tiles) makes 239 + 80 an *exact* cover of all 2 500
tiles. The motivation: a 2x2 substation is an obstacle aligned with the
accumulator footprint, whereas ten scattered 1x1 poles fragment the grid
against 3x3 and 2x2 pieces.

The first covering network found violated the colour rule (`m = (1,2,1,5)`,
`m0-m3 = 2 mod 3`), which disqualifies an exact cover instantly. Re-solving the
cover *with the colour rule as a constraint* gave a legal network — substation
at (35,35), pole colours `(1,2,2,4)` — and the 239-panel packing on it was
proven **INFEASIBLE in 2.95 s**.

That refutes the hand-placed network, not the shape. Searching the positions
jointly with the packing instead of fixing them first,

```bash
uv run factorio-solar solve config/runs/nauvis_legendary_replaceable_target25000kw_mixed.toml \
    --search-substations 1 --search-poles 9 --exact-cover -v
```

yields an **exact cover of all 2 500 tiles** with the same 1 substation + 9
poles: 183 panels, 206 accumulators, 19 215 kW. Exact covers with a substation
exist. The 2.95 s INFEASIBLE was a property of the placement, and a minimum
cover is not unique, so any negative result on a fixed network is conditional
on that network.

Kept as `config/runs/nauvis_legendary_replaceable_target25000kw_mixed.toml`.
