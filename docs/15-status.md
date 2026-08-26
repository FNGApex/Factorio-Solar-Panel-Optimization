# 15. Status and resume point

Where the work stands, what is proven, what is open, and what to run next.

## 15.1 Headline results

| run | grid | quality | power | kW/tile | status |
| --- | --- | --- | --- | --- | --- |
| original project | 50x50 | normal | 8 316 kW | 3.3264 | published reference |
| `nauvis_normal_permanent_8316kw` | 50x50 | normal | 8 316 kW | 3.3264 | reproduces the original model exactly (tested), and **proven optimal** over the original tile's own network — 337.6 s, 24 workers, 2026-08-25 |
| `nauvis_normal_permanent_8316kw_invented` | 50x50 | normal | 8 316 kW | 3.3264 | TILED ONLY (3 grids standalone) — this project's own network — 198p 7s 2 poles, PERMANENT roboport, 2500/2500 exact cover, zero shared distributor positions with the published tile |
| `nauvis_normal_replaceable_8358kw_invented` | 50x50 | normal | 8 358 kW | 3.3432 | TILED ONLY (4 grids standalone) — this project's own network — 199p 7s 5 poles, **PROVEN the ceiling for normal quality with a replaced roboport** (§15.2), 2500/2500 exact cover |
| `nauvis_legendary_permanent_24885kw` | 50x50 | legendary | 24 885 kW | 9.9540 | verified in game |
| **`nauvis_legendary_replaceable_25000kw`** | **50x50** | **legendary** | **25 000 kW** | **10.0000** | **best verified, in game** — the arithmetic ceiling, standalone after the two-entity hand fix of 15.9.1 |
| `nauvis_legendary_replaceable_target25000kw_mixed` | 50x50 | legendary | — | — | INFEASIBLE at 239 panels for its hand-placed network only, see 15.5 |
| `nauvis_100x100_legendary_replaceable_96600kw` | 100x100 | legendary | 96 600 kW | 9.6600 | abandoned, see 15.3 |

**The tile to build is `nauvis_legendary_replaceable_25000kw`**: 239 legendary
solar panels, 80 legendary accumulators, 10 legendary medium poles, one central
legendary roboport credited as four accumulators. 25 000 kW, 10.0000 kW/tile —
the arithmetic ceiling of 15.2 — **verified in game and standalone**, after the
two-entity correction of 15.9.1.

A 24 990 kW tile from the same cell was the best for a while and is no longer
shipped: same quality, same roboport policy, one panel fewer. Its config was
renamed rather than deleted, since it is the problem definition that produced
the 25 000 kW tile.

Artefacts:
the `nauvis_legendary_replaceable_25000kw` blueprint (see
`blueprints/README.md`), shown in game in
`docs/images/nauvis_legendary_replaceable_25000kw_ingame_standalone.png`.

Both shipped tiles have been **verified in game** — they tile, and every
building is powered without a neighbour present.

**Two normal-quality tiles this project invented**, both proven optimal for
their networks, both a 2500/2500 exact cover, and both sharing zero
distributor positions with the tiles the original author published:
`nauvis_normal_permanent_8316kw_invented` (8316.0 kW,
PERMANENT roboport — no swap, no substitution credit — 198 panels, 168
accumulators, 7 substations, 2 poles) and
`nauvis_normal_replaceable_8358kw_invented` (8358.0 kW,
replaceable roboport, 199 panels, 165 accumulators, 7 substations, 5 poles).
The permanent-roboport one is the practically important find: a design that
is only optimal after the roboport is swapped out asks the player to do
surgery on every copy, and this one needs no surgery. See §18.6–§18.7 for how
they were found — trading poles for substations at the same power and tile
budget turns a nearly-rigid packing into a tractable one.

> **These two are TILED designs, not standalone tiles.** Measured at their
> literal blueprint coordinates: every building is powered, but the
> distributors form **three** separate electric grids for the 8316 tile and
> **four** for the 8358 one when a single copy is pasted with no neighbour. In
> a field they are one grid, which is what the solver was asked for — Stage A
> enforced connectivity on the torus, and the wires joining those groups cross
> the seam. The author's published tiles are one grid either way, so on this
> axis his are stronger. Moving entities cannot fix it: it is wire topology,
> not drawing. See `docs/sessions/2026-08-26-standalone.md`.

## 15.2 What is proven

* **The grid is 50x50 and is not negotiable.** A roboport's logistic area is
  exactly 50x50 at every quality, so only this size tiles into one continuous
  logistic network. Enforced by `constraints.roboport_logistics`.
* **Legendary changes the ratio.** Panel output scales x2.5
  (`default_multiplier`), accumulator capacity x6
  (`accumulator_capacity_multiplier`, and legendary is level **5**, not 4). So
  `N_a/N_p` drops from 0.84672 to **0.3528**.
* **Poles beat substations at legendary**, 289 vs 196 tiles powered per tile
  spent — the reverse of normal quality. The order inverts because quality adds
  supply radius *additively*, and the pole's smaller base gains proportionally
  more.
* **The minimum pure-pole network is 10 poles**, proven by exhaustive set
  cover. Nine would suffice on area alone, but no 9-pole cover avoids the
  roboport.
* **8358.0 kW is PROVEN the ceiling for a 50x50 normal-quality tile with a
  replaced roboport.** Two counting bounds, `chart.reach_floor` and
  `chart.axis_span_floor` (documented in [18-stage-a-conditions.md](18-stage-a-conditions.md)
  §18.0), refute every chart cell worth more than 8358 kW at every
  substation count. Combined with the earlier proof that Stage B is optimal
  given the 8358 network (§15.1), normal quality is closed: no network and
  no packing can do better.
* **25 000 kW is the hard ceiling** for a 50x50 with the roboport credited.
  Exceeding it needs `p>=239, a>=81`, which leaves at most 9 network tiles;
  a 9-tile network must be 9 pure poles (substations are worse per tile), and
  9 poles avoiding the roboport do not exist. **This last step rests on a
  full-coverage argument** — every tile powered, not merely reachable. This
  project has since established (doc 18) that a Stage A network only needs
  the weaker placement-reach rule: every tile must lie in *some* distributor's
  window, not be powered by one. That rule does not force a 9-tile network to
  be 9 pure poles, so this bullet's last step does not hold as stated; see
  §15.3 item 1 and the 25 095 kW question in §15.3 item 7.
* **The ceiling is attained by a buildable tile.** A 239-panel, 80-accumulator,
  10-pole layout reaches 25 000 kW. Two of its buildings were dark when the tile
  stood alone; moving them to their other wrapped positions fixed that at no
  cost (15.9.1), and the corrected tile is verified in game.
* **239 panels + 80 accumulators physically fit.** With the network and the
  power rule dropped (`--relax-network`), 25 000 kW is FEASIBLE and **proven
  optimal in 350 s**, using 2 487 of 2 500 tiles. This is a relaxation: it does
  not exhibit a buildable tile, because the 13 leftover tiles are not required
  to form a working network. What it does prove is that the *packing* is not
  the obstacle. See 15.3.
* **The colour rule survives into legendary.** With
  `c(i,j) = 2*(i%2)+(j%2)`, an exact cover needs leftover colour counts
  satisfying `m0-m3 = 0 (mod 3)` and `m1-m2 = 0 (mod 3)`. It is necessary, not
  sufficient, and it counts every leftover 1x1 tile — a pole tile and bare
  ground are the same thing to the colouring.
* **The missing packability condition was found: cover propagation**, see
  [19-packability-hypotheses.md](19-packability-hypotheses.md). A network
  satisfying every condition in doc 18 can still fail to pack, and the
  missing step is §18.4 (no uncoverable tile) run to a fixpoint rather than
  once. `backends/cpsat.presolve_refutes` exposes it: on 87 networks Stage B
  proved unpackable it refuses all 87, mean 27 ms, and it has never refused a
  network that packs.

## 15.3 What is open

1. **25 000 kW on the 50x50, standalone — DONE (15.9.1), by hand.** The
   239-panel layout's two dark entities were moved to their other wrapped
   positions, which cost nothing and made the tile standalone: 239 of 239
   panels and 80 of 80 accumulators connected, verified in game. It is a hand
   correction of a solver result rather than a solver result, and the solver
   has still never been asked for a standalone tile at this cell.
2. **The colour rule cannot settle it.** For 13 leftover tiles there are **60**
   colour vectors satisfying `m0-m3 = m1-m2 = 0 (mod 3)`, so the rule prunes
   anchor parities but refutes nothing at this target. A mod-3 row or column
   argument is **not** valid on a 50-wide periodic grid: a 3x3 panel that wraps
   the seam breaks it. The mod-2 colour rule survives precisely because 50 is
   even. `solve --colour-cuts` adds the balance equations as redundant
   constraints.
3. **The 100x100.** Arithmetic ceiling 100 380 kW versus 99 960 for four
   `nauvis_legendary_replaceable_25000kw` tiles, so the upside is **+0.42%**. The run reached
   96 600 kW in 536 s and was stopped — still 3.5% short, bound stuck at
   102 052. An earlier attempt at the uncredited target (p=950) was proven
   **INFEASIBLE** in 23 s. Config is ready at
   `config/runs/nauvis_100x100_legendary_replaceable_96600kw.toml`.
4. **The planet sweep has never been run.** All data is confirmed and the
   pipeline dry-runs clean for all six jobs (Nauvis / Vulcanus / Gleba x
   rare / all-legendary). Fulgora and Aquilo are excluded by request.
5. **Stage-A search is not migrated.** For a fixed network the choice is a
   minimum set cover, which is optimal at legendary but **not** below it — the
   original hand-tuned normal-quality network is 30 tiles against the cover's
   40. So non-legendary results are a lower bound. The joint model (15.4)
   sidesteps this where the distributor count is small enough to search.
6. **Compute host.** Work can be offloaded to a separate machine over SSH. The
   32-core workstation remains the preferred host; nothing is blocked on this.
7. **Open, with a run in flight: whether a 9-pole legendary network can host
   239 panels + 81 accumulators for 25 095 kW** — 95 kW above the verified
   25 000. It is NOT refuted by either counting bound of doc 18 §18.0. Its
   standalone form (no neighbour) was proven **INFEASIBLE** in 0.79 s by the
   joint model; the tiled form is unresolved — a joint search with wrap
   allowed returned UNKNOWN after 5400 s. The "25 000 kW is the hard ceiling"
   bullet in §15.2 rests on a full-coverage argument, and this project has
   since established that the packing needs only the weaker placement-reach
   rule, so that bullet's last step does not hold as stated: 25 095 kW is not
   known to be unreachable.

## 15.4 The network is now searched jointly with the packing

`cpsat.build_stage_b` takes the electric network as *given*. Every network mode
— `explicit`, `lattice`, `auto`, `cover` — fixes the distributor positions
before the packer runs, so a negative result is conditional on that one
network. A minimum cover is not unique, and the packing may exist under a cover
that the lexicographic tie-break never returns.

`cpsat.build_joint` removes that conditioning. Distributor positions become
booleans in the same model as the buildings:

* one boolean per legal root per distributor type, with
  `sum(...) == count` pinning the budget rather than minimising it;
* each distributor's footprint enters the per-tile at-most-one/exactly-one
  constraint, so the network competes for floor with the panels;
* a building placement is legal only if some distributor reaches it, encoded as
  the clause `placement -> (d1 v d2 v ...)` over the distributors whose supply
  window touches its footprint.

Counts are fixed, not minimised: network tiles are only worth spending when
they buy a building elsewhere, so the question is always "does *this* budget
pack?".

| flag | effect |
| --- | --- |
| `--search-substations N` | place N substations as variables |
| `--search-poles N` | place N medium poles as variables |
| `--search-allow-wrap` | let supply areas wrap the seam; the tile then needs a neighbour to be fully powered. Off by default, so a single tile powers itself |

Either `--search-*` flag switches the solve to the joint model. They are
mutually exclusive with `--relax-network`.

## 15.5 Things that were tried and did not work

Recorded so they are not retried blindly.

* **Warm-starting the 100x100** from four copies of the 50x50. The hint was
  valid (0 overlaps, 0 clashes, 9 980/10 000 tiles) but CP-SAT spent 18 minutes
  on hint repair and produced **zero** incumbents. Dropping the hint produced
  172 incumbents in 9 minutes. Do not hint a complete assignment over ~19k
  booleans.
* **Swapping one pole for a substation** to spend the 3 spare tiles. It cannot
  raise the ceiling (15.2). The aligned-obstacle hypothesis — that a 2x2 hole
  packs better than scattered 1x1 holes — is untested at the 239-panel target:
  the first candidate network violated the colour rule, and a second,
  colour-legal one with the substation hand-placed at (35,35) was proven
  **INFEASIBLE in 2.95 s**. That result applies to that one placement, not to
  the shape. With the positions searched instead of fixed
  (`--search-substations 1 --search-poles 9 --exact-cover`) the same 1-substation
  shape yields an **exact cover of all 2 500 tiles**: 183 panels, 206
  accumulators, 1 substation, 9 poles, 19 215 kW. Exact covers with a
  substation do exist; the earlier INFEASIBLE was a property of the hand-picked
  network. Config kept as `nauvis_legendary_replaceable_target25000kw_mixed.toml`.
* **Optimising when a bound is already known.** Every time the arithmetic
  ceiling was computable, asking CP-SAT to *also* find it was slower and less
  informative than fixing the counts and asking "does this pack?".

## 15.6 Method that worked

1. **Compute the bound in exact arithmetic; let the solver answer only "does it
   pack?".** `Fraction` throughout means the integer objective is exact and the
   ceiling is trustworthy. A feasibility question resolved the 100x100 in 23 s
   where optimisation had produced nothing in 18 minutes.
2. **Relax before concluding.** A negative result on a fixed network says
   nothing about the target; a relaxation that drops the network isolates the
   packing question and answers it cleanly.
3. **Make the hard requirement an objective, not a constraint.** This is what
   finally produced the 25 000 kW tile. With both counts pinned and coverage
   required, a layout is either complete or nonexistent, so CP-SAT emits no
   incumbent at all: four runs at 1 200 s, 3 600 s, 5 400 s and 28 800 s
   produced zero between them. Giving each building a `lit` indicator that may
   only be true when a pole reaches it, and maximising the number lit, turns
   the same question into a climb - 231 lit at the warm start, then 271, 295,
   and 319 of 319 after about five hours. `tools/soft_coverage.py`.
4. **Warm start from a solution of the same model.** The relaxation's packing
   is a feasible point for the soft-coverage model, so hinting it in replaces
   the expensive hunt for a first incumbent with an immediate score to improve.
   Starting the same model cold produced nothing in eight minutes.
5. **Watch for a constraint that has become an exact cover.** 239 panels + 80
   accumulators + 13 poles + roboport is exactly 2 500 tiles, so a 13-pole
   model silently demands an exact cover and produced no incumbent in 7 200 s.
   Ten poles leave three spare tiles and the same model climbs. Count the area
   before choosing the piece budget.
6. **Use cheap necessary conditions as filters, and check their strength.** The
   colour rule killed a candidate network in microseconds. At 13 leftover tiles
   it admits 60 vectors and prunes nothing decisive, which is worth knowing
   before spending a run on it.
7. **Verify the artefact, not the intent.** Two real bugs — unpowered edge
   tiles and a pole inside the roboport — were both invisible in the model and
   obvious in the decoded blueprint. `results/*.txt` should be decoded and
   checked for overlaps, dark buildings and fixed-building collisions before
   anything is called done.
8. **Never let a game constant into code.** Everything is in
   `config/game_data.toml` with `verified`/`source`/`quote`, and the loader
   refuses unverified values. A test asserts every shipped run depends on zero
   of them.

## 15.7 Reproducing the 25 000 kW tile

```bash
uv sync
uv run pytest -q                                     # 81 tests
```

Two phases. The first finds a packing; the second makes its holes into a
network. Neither works without the other: the monolithic question produced no
incumbent in 28 800 s.

```bash
# 1. The packing, network and power rule relaxed away. OPTIMAL in ~350 s.
uv run factorio-solar solve config/runs/nauvis_legendary_replaceable_25000kw.toml \
    --relax-network --fix-panels 239 --fix-accumulators 80 \
    --seconds 900 --workers 32 -v --output results/relax_239.json

# 2. Coverage as an objective, warm started from that packing. ~5 h to 319/319.
uv run python -u tools/soft_coverage.py 10 14400 30 results/relax_239.json
```

The second command prints one line per incumbent, `lit/319 powered`. Reaching
319 is a complete tile; anything less is a measurement of how close the
geometry got, which the hard-constraint formulation could never report.

Then rebuild the artefacts:

```bash
uv run factorio-solar blueprint config/runs/nauvis_legendary_replaceable_25000kw.toml \
    results/nauvis_legendary_replaceable_25000kw.json --output blueprints/nauvis_legendary_replaceable_25000kw.txt
uv run factorio-solar plot config/runs/nauvis_legendary_replaceable_25000kw.toml \
    results/nauvis_legendary_replaceable_25000kw.json --out docs/images/nauvis_legendary_replaceable_25000kw.png --supply
```

Set `--workers` to the core count of the machine running it.

## 15.8 What is left

* **Place the 25 000 kW blueprint in game.** It is verified against the decoded
  artefact but has not been built. The `nauvis_legendary_permanent_24885kw` tile was verified in
  game; this one has not been.
* **The swappable-roboport variant** (`config/runs/nauvis_legendary_none_target25000kw.toml`)
  reached 318 of 323 buildings powered and was not finished. It needs only 9
  poles because nothing blocks the centre, and its witness packing carries nine
  4x4 accumulator blocks that could host the roboport. It cannot beat 25 000 kW
  - that is the ceiling either way - but it is a cleaner tile if it completes.
* **The 100x100 and the planet sweep**, unchanged. See 15.3.

## 15.9 The standalone power rule

The 25 000 kW layout was reported self-sufficient and is not. It builds and it
tiles; what it cannot do is stand alone, because two entities sit below the
tile box and wait for a neighbour:

| entity | occupies | why it looked lit |
| --- | --- | --- |
| solar panel at (49, 41) | rows 49..51 | wrapped to rows 0..1, where a pole at the top of the tile covers it |
| accumulator at (49, 39) | rows 49..50 | same |

**The cause was in the model.** Footprints were computed on the torus, so a
building anchored near the far edge wrapped back to row 0 and could be lit by a
distributor at the opposite edge. That is true of the infinite tiling and false
of a single pasted blueprint: the entity is drawn outside the box, in the ground
the neighbour will occupy, and it stays there.

The bug was always present and only bit once the packing grew tight enough to
hang entities over the seam. The two earlier blueprints have no dark entity
under the corrected rule, which is why they verified in game.

**The rule.** `constraints.standalone_power = true` judges a building at the
tiles it physically occupies rather than the tiles it wraps to. It is set on
every config whose blueprint is meant to be pasted, and deliberately not on the
18x18, 36x36 and 54x54 reference tiles: a single pole with a 17x17 supply area
cannot light an 18x18 tile alone, so those exist only as members of a tiling.
Forcing the strict rule on them drops the 18x18 from 3 150 kW to 945 kW.

### 15.9.1 The 25 000 kW tile is standalone after all

**Resolved by hand, 2026-08-25.** The two dark entities did not need a
neighbour and did not need a re-solve. They needed to be drawn on the other
side of the seam.

An entity anchored at row 49 spanning rows 49..51 and the same entity anchored
at row -1 spanning rows -1..1 are the SAME entity on a torus - the blueprint
merely chooses which copy to draw. The solver never had to care, because its
power rule allowed wrapping, so it emitted whichever came out of the model. One
of the two choices sits inside the tile's own supply areas and the other does
not:

```text
solar panel   anchor (49, 41)  ->  (-1, 41)     shift 0, -50
accumulator   anchor (49, 39)  ->  (-1, 39)     shift 0, -50
```

Re-checked at the blueprint's literal coordinates, against the legendary supply
areas (substation 28x28, medium pole 17x17):

```text
before   238 of 239 panels, 79 of 80 accumulators, 2 unpowered
after    239 of 239 panels, 80 of 80 accumulators, 0 unpowered
```

**Verified in game.** The screenshots are
`docs/images/nauvis_legendary_replaceable_25000kw_ingame_before.png` - the two
warning icons are visible at the bottom edge - and
`docs/images/nauvis_legendary_replaceable_25000kw_ingame_standalone.png` after
the move.

So **25 000 kW at legendary is attained by a buildable, standalone tile**, and
the entry in 15.1 that said it "needs a neighbour below" is superseded. What
remains true is the caveat about provenance:

> This layout is a HAND MODIFICATION of a solver result, not a solver result.
> The packing came from a run whose power rule permitted wrapping, so the tile
> it produced was not standalone; the correction was applied afterwards by
> moving two entities, and the solver was never asked for a standalone tile at
> this cell. Nothing else in this document is hand-edited.

`tools/wrap_fix.py` performs the move mechanically: it finds every entity with
no powered tile, tries the eight wrapped alternatives, and takes the first that
is both powered and free of collisions. It is a post-processing pass on a
finished blueprint, not part of the solver.

**The lesson generalises.** Any tile solved with a wrapping power rule may carry
this defect, and it is invisible in the model that produced it. Checking is
cheap and should be routine - and note that the check itself is easy to get
wrong: an earlier version of it gave medium poles a 6x6 supply area instead of
7x7 and reported healthy tiles as broken.

**Checking a layout.** `tools/standalone_check.py` reports every building that
would be dark and draws the tile with those entities in red:

```bash
uv run python tools/standalone_check.py config/runs/nauvis_legendary_replaceable_25000kw.toml \
    results/nauvis_legendary_replaceable_25000kw.json docs/images/nauvis_legendary_replaceable_25000kw_standalone.png
```

It reads the solution file only, so it cannot inherit a mistake from the model
that produced it. `tests/test_standalone_power.py` pins the behaviour: the
physical extent must not wrap, a pole across the seam must not reach a hanging
building, and the strict model must drop a placement the lenient one offers.
