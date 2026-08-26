# 18. What a Stage A network must satisfy

Stage A picks the electric network; Stage B packs panels and accumulators
around it. Between them sits the question this document answers: **which
networks are worth handing to Stage B at all?**

Every condition below is **necessary**. None of them, alone or together, is
sufficient — networks satisfying all of them have been proven unpackable. Only
Stage B decides, and only its `INFEASIBLE` is a proof of unpackability.

The conditions are ordered by cost. Each is cheap enough to run on every
candidate a generator produces, and together they refuse roughly 97% of the
networks a local search proposes.

---

## 18.0 Two bounds that need no network at all

Before asking where the distributors go, ask whether the tile count could ever
suffice. Both bounds below are counting arguments over the chart cell alone, so
they cost nothing and refute cells outright.

**The area bound.** Every tile must lie in some distributor's placement window,
and a union is never larger than a sum:

```text
network_tiles * (coverage per tile spent)  >=  area
```

The window here is **not** the supply area, and the difference matters. A normal
substation supplies 18x18 and a medium pole 7x7. But a tile does not need to be
POWERED, it needs to be usable by some building, and a building is legal when
one of its tiles is powered. For a building of side `s` the anchors covering a
tile run over `[t-s+1, t]`, so a powered tile shares a placement with `t`
whenever `|t-p| <= s-1` on both axes: the usable set is the supply area grown by
`s-1`, which for the largest building (3x3) is 2 per side.

```text
substation   18x18 supply  ->  22x22 placement window
medium pole   7x7  supply  ->  11x11 placement window
```

Now the convenient part. Per tile SPENT the raw supply areas are unequal - a
substation is 18^2/4 = 81, a pole 7^2/1 = 49 - but the placement windows come
out exactly equal:

```text
substation   22^2 / 4 = 121
medium pole  11^2 / 1 = 121
```

so the bound does not depend on the composition at all:

```text
50x50:  ceil(2500 / 121) = 21 network tiles
```

**The span bound.** Sharper, and it comes from looking at one row at a time.
Fix a row: the distributors whose placement window spans it must cover all 50 of
its columns, and a window of side `w` covers exactly `w` of them. The widest window
is 22, so at least `ceil(50/22) = 3` distributors must span every row. Counting
(row, distributor) incidences both ways - a window of side `w` spans `w` rows -

```text
sum of window widths  >=  rows * ceil(cols / w_max)  =  50 * 3  =  150
```

| composition | span | verdict |
| --- | ---: | --- |
| 8316 tile: 5 substations + 10 poles | 220 | clears |
| 8358 tile: 7 substations + 5 poles | 209 | clears |
| 200 panels at 6 substations, 0 poles | **132** | **refuted** |

`chart.reach_floor` and `chart.axis_span_floor`.

### The consequence: 8358 kW is the ceiling for normal quality

Every chart cell worth more than 8358 kW on a 50x50 normal-quality tile fails
one of these two bounds, at every substation count:

```text
8442.0 kW  201p 1s   net  7   impossible (reach bound)
8432.5 kW  201p 2s   net 11   impossible (reach bound)
8400.0 kW  200p 1..5s net 20  impossible (reach bound)
8382.9 kW  200p 6s   net 24   impossible (reach bound)   <- cleared the area
8382.9 kW  201p 3s   net 15   impossible (reach bound)      bound, not the span
8358.0 kW  199p 1..7s net 33  doable / tight
```

The previous session proved Stage B optimal *given* the 8358 network. These
bounds close the other half: no cell above it is reachable by any network, so
**8358.0 kW is the maximum a 50x50 normal-quality tile with a replaced roboport
can produce.** The author's answer is optimal over the whole design space, not
only for the network they found.

The 8382.9 kW cell is the one that makes the span bound worth having. It clears
the area bound with 24 tiles and the author's chart calls it only a "red
herring" - a heuristic about five spare tiles, not a proof. It was found while
looking for a cell above the published answer, and the GPU search stalled on it
at exactly 112 unreachable tiles before the bound explained why.

---

## 18.1 The four original rules

These come from the placement-reach formulation in
[`network.iter_placement_covers`](../src/factorio_solar/network.py) and are
described in [13-architecture.md](13-architecture.md) §13.5.

| rule | statement |
| --- | --- |
| reach | every tile lies in the *placement window* of some distributor, so every tile can host a powered building |
| roboport power | the fixed roboport is a building too and cannot move to meet the supply, so at least one of its tiles must be powered |
| no overlap | no two distributors share a tile, and none sits on a fixed building |
| connectivity | every distributor belongs to one electric network **on the torus** |

Full tile coverage is **not** required. Requiring it costs at least 31 network
tiles on a 50x50 grid, and the original 8316 kW tile spends 30 — the rule that
matters is that every tile can *host* a powered building, not that every tile
*is* powered.

---

## 18.2 The colour cut

**Statement.** Colour each tile `c(r, k) = 2*(r mod 2) + (k mod 2)`. Let `m0..m3`
count medium poles per colour. Then

```text
(m0 - m3) ≡ 0 (mod 3)    and    (m1 - m2) ≡ 0 (mod 3)
```

**Why.** An exact cover consumes each of the four colours exactly `area/4` times.
A 2x2 accumulator or substation covers one tile of each colour and a 4x4
roboport four of each, so all of them are colour-neutral; only the 1x1 poles and
the 3x3 panels can shift the balance. With `a,b,c,d` panels per anchor colour and
`X` the per-colour share left to panels and poles:

```text
4a + 2b + 2c +  d + m0 = X          X = (9*N_solar + M) / 4
2a + 4b +  c + 2d + m1 = X
2a +  b + 4c + 2d + m2 = X
 a + 2b + 2c + 4d + m3 = X
```

Subtracting the first row from the last gives `3(a-d) + m0 - m3 = 0`; the middle
pair gives `3(b-c) + m1 - m2 = 0`. Both differences are multiples of 3 — and the
derivation never mentions `N_solar`, so the condition holds for **any** panel
count. It constrains the pole positions alone, which is what makes it usable in
Stage A, where the panels are not yet placed.

**How sharp.** Of the 286 ways to distribute 10 poles over 4 colours, **30
survive** (10.5%). Solving the full 4x4 system in exact rational arithmetic over
all 286 and demanding nonnegative integers accepts the same 30, so the two
modulo constraints lose nothing against the complete test.

**Evidence.**

| network | `m` | verdict |
| --- | --- | --- |
| legacy 8316, proven optimal | `(4,1,4,1)` | admits |
| legacy 8358, proven optimal | `(0,4,1,0)` | admits |
| Stage A output for cell (198p, 5s) | `(2,1,2,5)` | **refuted** |

The refuted network is the one Stage B separately capped at 8255.9 kW against a
target of 8316. This condition would have thrown it out in microseconds.

**Where.** `network.colour_pattern` and `network.admits_colour_completion`;
enforced in the model by `iter_placement_covers(colour_cuts=True)`, which the
chart-cell path turns on by default. It is only sound where the packing must
cover every tile, which a chart cell guarantees by construction.

Original source: the author's colour-completion equations, recorded in the
archived `02-model.md` §2.7 and `legacy/staged_core/coloring.py`. The same
derivation is restated in full above in this section, so the reader needs
nothing from the archive.

---

## 18.3 The periodic certificate

**Statement.** Lift the torus graph to the plane. Each wire link carries a
winding vector naming the image of the tile it reaches; each independent cycle
carries the sum around it. The lattice generated by those cycle windings must
have **rank 2 and index 1**.

**Why.** Torus connectivity asks whether the distributors form one network
*inside* the tile. The design has to answer a different question: whether a
**field** of these tiles is one network. The two come apart:

| certificate | what a field of copies looks like |
| --- | --- |
| rank 0 | no cycle leaves the tile — every copy is its own network |
| rank 1 | copies join in one direction only — infinite stripes |
| rank 2, index k | both directions, but only every kth copy — k interleaved networks |
| rank 2, index 1 | **one network across the whole field** |

**Evidence.**

| network | components | rank | index | tiled |
| --- | --- | --- | --- | --- |
| legacy 8316 | 1 | 2 | 1 | one network |
| legacy 8358 | 1 | 2 | 1 | one network |
| Stage A output for cell (198p, 5s) | 1 | **0** | — | **splits** |

Stage A's own output was torus-connected, passed every rule Stage A could state,
and would have paved a field of isolated tiles.

**Relationship to the corner substations.** The original author forced
substations into three corners — (8,8), (8,40), (40,8) — and called it "solving
the headache that is tileability". With wire reach 18 those three bridge both
seams by construction, so the trick is a *sufficient* proxy for rank 2, index 1.
It is not necessary, and it excludes the answer we are chasing: the decoded 8316
network carries none of the three. The certificate is the necessary condition
underneath the shortcut.

**How it is computed.** `network.periodic_certificate` floods the graph from one
node carrying a winding potential; every non-tree link then closes a cycle whose
winding is its residual. `network.winding_lattice` reads the index off the gcd of
the pairwise determinants of those vectors — for a rank-2 sublattice of `Z^2`
the index is exactly that gcd, so no basis reduction is needed.

On 15 distributors this costs microseconds, so it is applied as an acceptance
test outside the CP-SAT model, with the same no-good cut connectivity uses.

Original source: `PeriodicCertificate` in
`legacy/staged_core/network_highs.py`, which the config-driven rewrite had never
carried over.

---

## 18.4 No uncoverable tile

**Statement.** Every free tile must lie inside at least one legal 3x3 panel
placement or 2x2 accumulator placement.

**Why.** The packing uses every tile — `2500 = 9*198 + 4*168 + 30 + 16` — so a
single tile that admits no building at all refutes the network outright. A lone
1x1 pole with occupied tiles around it can create exactly that.

`backends/cpsat.build_stage_b` raises before it writes a model when this happens.
It accounted for **8 of the first 20** GPU-generated networks the oracle refused.

Two box filters per building size compute it: a panel may be anchored where its
whole footprint is free, and a tile is coverable when some legal anchor reaches
it.

---

## 18.5 How much of the gap these close

Measured on 2026-08-25.

**Networks drawn from anywhere on the board** — 60 generated by
`tools/gpu_stage_a.py`, every one satisfying all of §18.1–18.4, all judged by
the exact oracle:

```text
0 pack, 60 proved unpackable
```

**Networks one small move from a network known to pack** — a walk from the
decoded 8316 network, moving one distributor by at most 2 tiles, 400 draws
yielding 245 distinct networks:

```text
233  refuted by a cheap condition before any solve
       reach, then periodic, then colour, in that order of frequency
 12  reached the oracle (11 of them new)
  2  of the 11 new ones PACK
```

So roughly **one in six** of the novel neighbours that satisfy every condition
stated here also packs — against **none** of 60 networks drawn from the whole
board, and none of 89 networks reached by letting a search wander 2500 steps
from a packable start.

The conditions are therefore nearly sufficient only very locally, and the space
is globally sparse: the missing structure is global rather than local, and
proximity to a known answer is worth more than any amount of sampling.

That is the case for a learned filter: see
[`tools/gpu_packability.py`](../tools/gpu_packability.py), which predicts a
network's *capacity* rather than its packability, because the binary label is
false almost everywhere and carries no gradient.

---

## 18.6 The cell is rigid

Breadth-first search of the packable set, starting from the decoded 8316
network. Every single-distributor move within a radius is enumerated - not
sampled - the cheap conditions filter it, and the oracle settles every survivor.

| radius | moves enumerated | survive the conditions | pack |
| ---: | ---: | ---: | ---: |
| 3 | 720 | 15 | 2 |
| 6 | 2 520 | 15 | 2 |

Both close at depth 2: no neighbour of any packable network packs. Two
simultaneous teleports do no better - 1 475 distinct two-move networks, 22
reached the oracle, and the only ones that pack are the same two.

So the packable set around the legacy tile is **exactly three networks**: the
original, and the pole at (6,30) moved to (4,30) or (8,30). One pole sliding
along one column is the entire freedom the cell allows.

The conditions are what make this measurable. Of 2 520 possible single moves at
radius 6, **15** survive them - moving any distributor almost always breaks
reach or the periodic certificate. The configuration is nearly rigid, and the
conditions expose that rigidity cheaply.

Consequences worth stating plainly:

* **Local search cannot find new packable networks for this cell.** There is
  nothing within two moves to find. Every method that walks - annealing from
  noise, annealing seeded from the answer, random perturbation - has now been
  measured doing exactly nothing.
* **A learned packability classifier has almost no positives to learn from.**
  This is why the surrogate predicts capacity instead.
* **Whatever else packs, if anything does, is far away.** Finding it is a
  global search or a proof, not a walk.

---

## 18.7 The other cell is not rigid — and screening changes everything

The 8358 cell (199 panels, 7 substations, 5 poles, replaceable roboport) was run
through the same breadth-first search, from its own decoded network:

| cell | packable networks found near the decoded tile |
| --- | ---: |
| 8316 (198p, 5s, 10 poles) | 2 new |
| 8358 (199p, 7s, 5 poles) | **238** |

So rigidity is a property of the *cell*, not of the problem. The 8358 cell has a
large packable neighbourhood.

At the time this was measured, it did not help. Networks generated from
scratch never packed:

| set | judged | pack |
| --- | ---: | ---: |
| 8316 cell, GPU from a random board | 60 | 0 |
| 8316 cell, GPU seeded then drifted 2500 steps | 89 | 0 |
| 8316 cell, 1 475 two-move teleports | 22 | 0 |
| **8358 cell, GPU from a random board** | 200 | **0** |
| **8358 cell, CNN's top 200 of 20 256** | 200 | **0** |

At the time, both cells gave the same answer: packable networks cluster
tightly around the networks the original author found, and nothing this
project generated from scratch had ever landed in such a cluster.

**That conclusion was sampling, not mathematics, and it did not survive
better screening.** Cover propagation (doc 19) turned out to be cheap enough —
a ~30 ms proof per candidate — to run over an entire generated pool rather
than a spot sample, and once every candidate is actually screened before the
solver sees it, from-scratch generation does produce packable networks:

| cell | generated | survive screening | PACK |
| --- | ---: | ---: | ---: |
| 8358 (5 poles) | 20 256 | 2 215 (10.9%) | **34** |
| 8316 (10 poles) | 82 | 0 (0.0%) | 0 |
| 8316 (2 poles) | 608 | 62 (10.2%) | **4** |

The middle row is the finding, not the failure: a 1x1 medium pole is the
hardest object for a packing of 3x3 panels and 2x2 accumulators to close
around, and the author's 8316 cell spends ten of them. Trading poles for
substations keeps power, tile budget and roboport policy identical — 198
panels, 168 accumulators, 30 network tiles, 8316.0 kW, in both cases — while
making the packing tractable: `198p 5s` (5 substations + 10 poles, the
author's network) versus `198p 7s` (7 substations + 2 poles). The design
chart calls the 7-substation cell a "red herring" on the author's
fewer-than-five-spare-tiles heuristic (§18.0); it packs anyway.

So the 0/60, 0/89, 0/22, 0/200, 0/200 rows above are not wrong as
measurements — they are exactly what an unscreened or thinly-sampled pool
looks like for a cell whose only known packable networks form a tight
cluster around ten poles. The fix was not a smarter generator; it was
proving each candidate cheaply enough to afford proving all of them, and
choosing a cell (fewer poles, more substations) that the packer finds less
hostile in the first place.

**The learned filter does not close the gap, and more data does not fix it.**
The experiment was run twice, the second time with an order of magnitude more
positives and a wider spread:

| training set | in-distribution | GPU pool, top 200 by the model |
| --- | --- | ---: |
| 238 positives, one BFS depth | AUC 0.82, precision@10% 0.85 | 0 pack |
| **2561 positives, four BFS depths** | **AUC 1.000, precision@10% 1.00** | **0 pack** |

A held-out AUC of 1.000 sounds like success and is the opposite: every positive
in both sets lies within a few moves of the same seed, so the model can score
perfectly by learning where that seed is. Asked about networks from anywhere
else it has nothing to say. The failure is in the data, not the architecture -
and the data cannot be fixed while the only known packable networks form one
cluster.

 A CNN trained on the 8358
cell's 238 positives and 623 negatives reaches AUC 0.82 with precision@10% of
0.85 on held-out rows from the same distribution — real skill. Ranking the
20 256 GPU-generated networks with it and testing its top 200 found exactly as
many packable networks as testing 200 at random: none. Its positives all came
from one neighbourhood, so what it learned was that neighbourhood, and there is
no reason to expect otherwise from a set that contains one cluster.

---

## 18.8 What was still missing — answered in doc 19

Nothing here explained why a network satisfying all of §18.1–18.4 fails. Of the
first 20 refusals, 12 were presolve `INFEASIBLE` with no uncoverable tile.

[19-packability-hypotheses.md](19-packability-hypotheses.md) answers it: the
missing condition is **§18.4 run to a fixpoint**. A tile with one legal covering
forces it; the forced placement removes options from its neighbours; and after a
cascade of such steps some tile is left with none. CP-SAT's presolve does this
already, which is why it refuses networks without searching.

Measured independently of that investigation: on 87 networks Stage B proved
unpackable, presolve alone refuses **87**, mean 27 ms — and all three networks
known to pack survive it. `backends/cpsat.presolve_refutes` exposes it as a
filter.
