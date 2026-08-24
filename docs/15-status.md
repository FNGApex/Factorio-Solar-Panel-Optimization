# 15. Status and resume point

Where the work stands, what is proven, what is open, and what to run next.

## 15.1 Headline results

| run | grid | quality | power | kW/tile | status |
| --- | --- | --- | --- | --- | --- |
| original project | 50x50 | normal | 8 316 kW | 3.3264 | published reference |
| `normal_50` | 50x50 | normal | — | — | reproduces the original model exactly (tested) |
| `legendary_50` | 50x50 | legendary | 24 885 kW | 9.9540 | proven optimal for its network |
| `legendary_50_temp_robo` | 50x50 | legendary | 24 990 kW | 9.9960 | superseded |
| **`legendary_50_25000`** | **50x50** | **legendary** | **25 000 kW** | **10.0000** | **the ceiling, attained** |
| `legendary_50_mixed` | 50x50 | legendary | — | — | INFEASIBLE at 239 panels for its hand-placed network only, see 15.5 |
| `legendary_100_temp_robo` | 100x100 | legendary | 96 600 kW | 9.6600 | abandoned, see 15.3 |

**The tile to build is `legendary_50_25000`**: 239 legendary solar panels, 80
legendary accumulators, 10 legendary medium poles, one central legendary
roboport credited as four accumulators. 25 000 kW, 10.0000 kW/tile.

This is the arithmetic ceiling of 15.2 exactly, so the tile is **provably
optimal**, not merely the best found: no 50x50 with a credited roboport can
exceed it.

Artefacts: `results/legendary_50_25000.json`,
`blueprints/legendary_50_25000_kw.txt`, rendered in
`docs/images/legendary_50_25000.png`.

Verified against the decoded artefact rather than the model: 2 497 of 2 500
tiles used, no overlapping entities, nothing inside the roboport, every panel
and accumulator touching a powered tile **without** relying on the periodic
wrap, and all ten poles on one wire network including across the seam. The
blueprint decodes to 330 entities, all legendary, at absolute 50x50 snap.

The `legendary_50` blueprint (24 885 kW, roboport kept permanently) is in
`results/legendary_50.txt` and has been **verified in game** — it tiles, and
every building is powered without a neighbour present. The 25 000 kW tile has
not yet been placed in game.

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
* **25 000 kW is the hard ceiling** for a 50x50 with the roboport credited.
  Exceeding it needs `p>=239, a>=81`, which leaves at most 9 network tiles;
  a 9-tile network must be 9 pure poles (substations are worse per tile), and
  9 poles avoiding the roboport do not exist.
* **The ceiling is attained.** A verified 239-panel, 80-accumulator, 10-pole
  layout reaches 25 000 kW (15.1). Since 25 000 kW is also the hard ceiling
  above, that tile is optimal and the 50x50 is closed.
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

## 15.3 What is open

1. **CLOSED: 25 000 kW on the 50x50 is achievable.** A 239-panel packing whose
   leftover tiles form a working network exists and is verified — see 15.1 and
   15.7. What settled it was a change of formulation, not more compute:
   coverage as an *objective* rather than a constraint. See 15.6.
2. **The colour rule cannot settle it.** For 13 leftover tiles there are **60**
   colour vectors satisfying `m0-m3 = m1-m2 = 0 (mod 3)`, so the rule prunes
   anchor parities but refutes nothing at this target. A mod-3 row or column
   argument is **not** valid on a 50-wide periodic grid: a 3x3 panel that wraps
   the seam breaks it. The mod-2 colour rule survives precisely because 50 is
   even. `solve --colour-cuts` adds the balance equations as redundant
   constraints.
3. **The 100x100.** Arithmetic ceiling 100 380 kW versus 99 960 for four
   `legendary_50_temp_robo` tiles, so the upside is **+0.42%**. The run reached
   96 600 kW in 536 s and was stopped — still 3.5% short, bound stuck at
   102 052. An earlier attempt at the uncredited target (p=950) was proven
   **INFEASIBLE** in 23 s. Config is ready at
   `config/runs/legendary_100_temp_robo.toml`.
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
  network. Config kept as `legendary_50_mixed.toml`.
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
uv run factorio-solar solve config/runs/legendary_50_temp_robo.toml \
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
uv run factorio-solar blueprint config/runs/legendary_50_temp_robo.toml \
    results/legendary_50_25000.json --output blueprints/legendary_50_25000_kw.txt
uv run factorio-solar plot config/runs/legendary_50_temp_robo.toml \
    results/legendary_50_25000.json --out docs/images/legendary_50_25000.png --supply
```

Set `--workers` to the core count of the machine running it.

## 15.8 What is left

* **Place the 25 000 kW blueprint in game.** It is verified against the decoded
  artefact but has not been built. The `legendary_50` tile was verified in
  game; this one has not been.
* **The swappable-roboport variant** (`config/runs/legendary_50_swap_robo.toml`)
  reached 318 of 323 buildings powered and was not finished. It needs only 9
  poles because nothing blocks the centre, and its witness packing carries nine
  4x4 accumulator blocks that could host the roboport. It cannot beat 25 000 kW
  - that is the ceiling either way - but it is a cleaner tile if it completes.
* **The 100x100 and the planet sweep**, unchanged. See 15.3.
