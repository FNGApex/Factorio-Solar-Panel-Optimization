# 8. Status and resume point

Where the work stands, what is proven, what is open, and what to run next.

## 8.1 Headline results

| run | grid | quality | power | kW/tile | status |
| --- | --- | --- | --- | --- | --- |
| original project | 50x50 | normal | 8 316 kW | 3.3264 | published reference |
| `nauvis_normal_permanent_8316kw` | 50x50 | normal | 8 316 kW | 3.3264 | reproduces the original model exactly (tested), and **proven optimal** over the original tile's own network — 337.6 s, 24 workers, 2026-08-25 |
| `nauvis_normal_permanent_8316kw_invented` | 50x50 | normal | 8 316 kW | 3.3264 | TILED ONLY (3 grids standalone) — this project's own network — 198p 7s 2 poles, PERMANENT roboport, 2500/2500 exact cover, zero shared distributor positions with the published tile |
| `nauvis_normal_replaceable_8358kw_invented` | 50x50 | normal | 8 358 kW | 3.3432 | TILED ONLY (4 grids standalone) — this project's own network — 199p 7s 5 poles, **PROVEN the ceiling for normal quality with a replaced roboport** (§8.2), 2500/2500 exact cover |
| `nauvis_legendary_permanent_24885kw` | 50x50 | legendary | 24 885 kW | 9.9540 | verified in game |
| **`nauvis_legendary_replaceable_25000kw`** | **50x50** | **legendary** | **25 000 kW** | **10.0000** | **best verified, in game** — the arithmetic ceiling, standalone after the two-entity hand fix of 8.9.1 |
| `nauvis_legendary_replaceable_target25000kw_mixed` | 50x50 | legendary | — | — | INFEASIBLE at 239 panels for its hand-placed network only, see §8.5 |
| `nauvis_100x100_legendary_replaceable_96600kw` | 100x100 | legendary | 96 600 kW | 9.6600 | abandoned, see §8.3 |

**The tile to build is `nauvis_legendary_replaceable_25000kw`**: 239 legendary
solar panels, 80 legendary accumulators, 10 legendary medium poles, one central
legendary roboport credited as four accumulators. 25 000 kW, 10.0000 kW/tile —
the arithmetic ceiling of 15.2 — **verified in game and standalone**, after the
two-entity correction of 8.9.1.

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
surgery on every copy, and this one needs no surgery. See §10.6–§10.7 for how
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

## 8.2 What is proven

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
  `chart.axis_span_floor` (documented in [10-stage-a-conditions.md](10-stage-a-conditions.md)
  §10.0), refute every chart cell worth more than 8358 kW at every
  substation count. Combined with the earlier proof that Stage B is optimal
  given the 8358 network (§8.1), normal quality is closed: no network and
  no packing can do better.
* **25 000 kW is the hard ceiling** for a 50x50 with the roboport credited.
  Exceeding it needs `p>=239, a>=81`, which leaves at most 9 network tiles;
  a 9-tile network must be 9 pure poles (substations are worse per tile), and
  9 poles avoiding the roboport do not exist. **This last step rests on a
  full-coverage argument** — every tile powered, not merely reachable. This
  project has since established (doc 10) that a Stage A network only needs
  the weaker placement-reach rule: every tile must lie in *some* distributor's
  window, not be powered by one. That rule does not force a 9-tile network to
  be 9 pure poles, so this bullet's last step does not hold as stated; see
  §8.3 item 1 and the 25 095 kW question in §8.3 item 7, which is closed as
  a curiosity: 25 095 kW is refuted standalone, unresolved tiled, and not
  worth the compute either way.
* **The ceiling is attained by a buildable tile.** A 239-panel, 80-accumulator,
  10-pole layout reaches 25 000 kW. Two of its buildings were dark when the tile
  stood alone; moving them to their other wrapped positions fixed that at no
  cost (8.9.1), and the corrected tile is verified in game.
* **239 panels + 80 accumulators physically fit.** With the network and the
  power rule dropped (`--relax-network`), 25 000 kW is FEASIBLE and **proven
  optimal in 350 s**, using 2 487 of 2 500 tiles. This is a relaxation: it does
  not exhibit a buildable tile, because the 13 leftover tiles are not required
  to form a working network. What it does prove is that the *packing* is not
  the obstacle. See §8.3.
* **The colour rule survives into legendary.** With
  `c(i,j) = 2*(i%2)+(j%2)`, an exact cover needs leftover colour counts
  satisfying `m0-m3 = 0 (mod 3)` and `m1-m2 = 0 (mod 3)`. It is necessary, not
  sufficient, and it counts every leftover 1x1 tile — a pole tile and bare
  ground are the same thing to the colouring.
* **The missing packability condition was found: cover propagation**, see
  [11-packability-hypotheses.md](11-packability-hypotheses.md). A network
  satisfying every condition in doc 10 can still fail to pack, and the
  missing step is §10.4 (no uncoverable tile) run to a fixpoint rather than
  once. `backends/cpsat.presolve_refutes` exposes it: on 87 networks Stage B
  proved unpackable it refuses all 87, mean 27 ms, and it has never refused a
  network that packs.

## 8.3 What is open

1. **25 000 kW on the 50x50, standalone — DONE (8.9.1), by hand.** The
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
   40. So non-legendary results are a lower bound. The joint model (§8.4)
   sidesteps this where the distributor count is small enough to search.
6. **Compute host.** Work can be offloaded to a separate machine over SSH. The
   32-core workstation remains the preferred host; nothing is blocked on this.
7. **25 095 kW is no longer a question this project needs answered — closed
   as a curiosity on 2026-08-26.** The question was whether a 9-pole legendary
   network can host 239 panels + 81 accumulators, 95 kW (0.38%) above the
   verified 25 000. Neither counting bound of doc 10 §10.0 refutes it, so it
   was worth asking. It is retired unanswered because of what the two forms
   turned out to be worth, not because the search failed:

   * **Standalone — refuted.** The joint model proved the standalone form
     **INFEASIBLE in 0.79 s**. Standalone is the form that ships: a tile that
     needs a neighbour to light its own buildings is not a blueprint someone
     can paste. That refutation is what closes the question in practice.
   * **Tiled — unresolved, and worth little if it resolved.** A joint search
     with wrap allowed returned UNKNOWN after 5400 s. A per-network hunt over
     the 11 557 candidate 9-pole networks then ran on the compute server for
     **46 487 s (12 h 55 m, 10 workers)** and judged **800** of them,
     hardest-first: **0 packed, 93 refuted, 707 undecided** (undecided means
     the 60 s per-network budget expired, not that anything was proven). It
     was killed at that point rather than run to completion. Even a win here
     would only have produced another *tiled-only* tile — the open defect
     recorded in the blockquote at the end of §8.1 — for 0.38% more power.

   Reviving it needs no new theory, only patience: resume the hardest-first
   queue past network 800, or raise the per-network budget above 60 s so the
   707 undecided become verdicts. Extrapolating the observed 58 s/network flat
   rate, the remaining 10 757 are roughly **7 days** of the compute server.
   Anyone who wants the answer for its own sake is welcome to it; this project
   will not spend the time. Log preserved at
   `~/factorio-solar/logs/hunt_overnight_killed.log` on the compute server.

   The one live consequence: the "25 000 kW is the hard ceiling" bullet in
   §8.2 rests on a full-coverage argument, and the packing needs only the
   weaker placement-reach rule, so that bullet's last step still does not hold
   *as stated*. Read it as proven for the standalone form (25 095 kW is
   refuted there) and unproven for the tiled form.

8. **THE open problem is the UNSEEDED run. Seeded search was solved on
   2026-08-24 and does not need re-proving.** Given a known-good network to
   start every annealing chain from, the pipeline reliably returns packable
   neighbours within minutes, and those neighbours pack, solve and verify as
   standalone tiles end to end. That result stands; it is reproducible with
   `tools/run_pipeline.py --seeds`; it is not news, and a run that
   re-establishes it has not advanced anything.

   The question that has been open since is narrower and harder: **can the
   search invent a packable network from a random start, with no seed?** So far
   it cannot. The evidence, all from the 5-substation + 10-pole cell at
   8316 kW:

   | run | networks found | pack |
   | --- | ---: | ---: |
   | unseeded, 4 x 15 000 steps (2026-08-26) | 4 315 distinct, zero overlap between seeds | **0** |
   | seeded from the author's network, 6 000 steps | 4 906 distinct | 3 (one is the seed) |

   Every one of the 4 315 unseeded networks was refuted by cover propagation in
   9.4 s total. The filter is not at fault: the author's own network run
   through the identical path comes back PACKS in 4.6 s. Nor is the standalone
   criterion at fault: the author's network scores **0.0** against it, so it
   lies inside the region the search is allowed to return. It was simply never
   found. That makes this a **coverage problem in the annealer**, not a
   modelling problem — the search is sampling a standalone-valid but
   packing-hostile part of the space, and 4 315 samples did not touch the part
   that packs.

   The two networks the seeded run did find differ from the author's by a
   single pole, `(6,30)` moved to `(4,30)` or `(8,30)`. They are genuine,
   independently solved, verified standalone tiles at 8316 kW — and they are
   neighbours of his network, not inventions. **The project can produce a
   standalone tile and cannot yet invent one.**

   Worth being explicit, because it changes what counts as a good day: a failed
   unseeded run is progress and is worth recording. Another successful seeded
   run is not.

   ### Measured 2026-08-26: the gradient exists, and descent still does not work

   Three things were established by measurement rather than argument.

   **The author never hand-designed his network — he ran a solver, and it is in
   `legacy/`.** Upstream README, verbatim: *"This is the staged solver I used to
   find the 8316 permanent-roboport setup in the video"*, and it *"uses seeds I
   generated with the other two solvers"*. His 24 shipped seeds
   (`legacy/staged_seeds/*.sol`) are **not** the answer: his own penalty scores
   them 7.30 to 49.01, never zero, and our `presolve_refutes` refutes all 24 in
   0.9 s. Two independent measures agree they are unpackable near-misses.

   **The penalty is now ours, exactly, and generically.**
   `src/factorio_solar/penalty.py` reproduces his
   `ExactCoverPenaltyLPHighs` to four decimals — his packable network 0.0000
   against his 0.00, his `seed_00` 16.0861 against his recorded 16.086 — while
   reading grid, sizes, supply windows, quality and targets from the config.
   His hard-codes `TARGET_SOLAR = 198`, `TARGET_ACCUMULATORS = 168` and
   `GRID = 50` and has no model of quality or planet, so **his chain can never
   serve another planet**; the mechanism had to be ported regardless, and now is.

   **Ranking all 4315 unseeded networks** (`tools/rank_penalty.py`, 1450 s at 30
   workers):

   | | value |
   | --- | ---: |
   | LP-infeasible (no fractional cover exists at all) | **1556 of 4315 — 36%** |
   | best finite penalty | 10.939 |
   | median | 37.326 |
   | worst | 104.057 |
   | ours beating the author's *median* seed (10.68) | **0** |

   So a third of what the annealer emits is structurally hopeless and should
   never have been scored, and the best of 4315 only matches his *median* entry
   point. The penalty is a cheap, ordered filter that subsumes the binary one —
   use it at generation time.

   **Penalty descent by single-distributor moves does not work, and the reason
   is measurable.** Sampling neighbourhoods of the best network:

   | move span | valid neighbours | any improvement |
   | ---: | ---: | --- |
   | 1 | 20 / 200 | none |
   | 2 | 5 / 200 | none |
   | 3 | 7 / 200 (and 3 / 120 in a second sample) | none |
   | 6 | 1 / 200 | none |

   Rejections at span 3: 68% out of placement reach, 27% not one network on the
   torus, 3% colour pattern. **The author's own packable network has 8 of 200
   valid single-move neighbours.** The feasible set is not a landscape to
   descend; it is a needle-thin combinatorial set in which almost every single
   move lands outside.

   **What he used instead, from `legacy/staged_core/network_highs.py::generate`:**
   `_destroy_repair_candidate` (large-neighbourhood search: tear out
   `destroy_count` distributors and reconstruct, with `construction_attempts`
   retries and a minimum distance from the parent), `_shallow_snake_candidate`
   and `_exact_skew_walk_candidate` (coordinated moves along a chain — which is
   what the spacing-7 pole chains in his network are), `translation_candidates`
   (whole-network translation, free by torus symmetry), all scored by
   `guidance_dual` — the **LP dual**, which prices exactly which distributor
   positions would relieve the most unsupported-cover pressure.

   That is how one moves through a set this rigid: never by perturbing a valid
   point and hoping, but by destroying and repairing back into feasibility, with
   the dual saying where. Porting that operator set is the next step, and it is
   generic — nothing in it depends on Nauvis.

   ### Measured 2026-08-26, later: destroy-and-repair moves where descent cannot

   `tools/destroy_repair.py` is that port. Getting it to emit a *feasible*
   network at all took three corrections, each found by measuring the failure
   rather than guessing:

   | repair version | valid repairs |
   | --- | ---: |
   | greedy on reach-gain, dual as a bonus | **0 / 40** |
   | + the last slot must close the reach hole | 0 / 60 (reach fixed; 21/60 now died on connectivity) |
   | + wire connectivity as a HARD filter | **37 / 60** |

   Two lessons. Connectivity scored as a *preference* is useless — disconnected
   candidates still win on reach gain, so it has to be a constraint. And with
   connectivity enforced, tearing out 2-4 distributors repairs **0 of 60** while
   1-2 repairs 37: big tears are not greedily repairable, so the default is 1-2.

   With that, the search descends for the first time from a cold start:

   | | penalty |
   | --- | ---: |
   | author's packable network | 0.000 |
   | author's best shipped seed | 5.27 |
   | **best reached from an unseeded start** | **6.730** |
   | author's median seed | 10.68 |
   | best of all 4315 unseeded networks, unimproved | 10.939 |

   Stall points across the first five starts were 6.73, 7.92, 8.96, 9.29 and
   10.62 — every start improves a few times and then stops. **No start has
   reached zero.**

   One observation that should change how starts are chosen: the run that
   reached 6.73 began at **11.97**, the *worst* of its five. Starting penalty
   does not predict final penalty, so ranking starts by penalty is the wrong
   selection rule and diversity matters more — which is what the author's
   distance-separated basin archive was for.

   ### Throughput, because the first attempt wasted three quarters of the machine

   The search is 99% linear programming (`repair()` 45 ms, `exact_conditions`
   0.4 ms, LP 5560 ms), so everything is an LP-throughput question.

   * **Use interior point, not simplex.** This LP is an exact cover and so
     massively degenerate. Measured on three real networks: `highs` 3.92 s,
     `highs-ds` 3.92 s, **`highs-ipm` 0.36 s**, identical objective values to
     four decimals. An 11x speedup of the whole search for a one-word change.
   * **Do not re-solve for the duals.** The accepted candidate's own LP already
     produced them; the main loop used to solve again while all 32 workers idled.
   * **Do not run the proposals in lockstep.** `pool.map` over a fixed batch
     makes every core wait on the slowest repair, and repair cost varies wildly
     because it retries until feasible. A rolling window of futures, refilled as
     each lands, keeps every worker busy. This was visible directly: all 32
     cores sawtoothing 100%-to-0 in step, load average 12.9 of 32.
   * **Saturate both halves.** The annealer is GPU work and the LP is CPU work
     and they share nothing, so `tools/generate_loop.sh` produces fresh pools on
     the card while the CPU searches, and `--refill-dir` queues the best of each
     new pool as extra starts. That also cures stalling: a start that dies is
     replaced rather than ending the run.

   Together: load average 12.9 -> **32.15 of 32**, GPU 0% -> **90-94%**, and
   time-to-first-improvement 950 s -> 37 s.

   ### The snake operator, ported and measured: it does not pay off yet

   `_snake_destroy_set` in `tools/destroy_repair.py` is the author's
   `_snake_destroy_set`: instead of tearing out a random handful, tear out a
   CONNECTED run of poles, preferring *axial* edges — two poles that are
   wire-connected and share a row or column exactly, which is his
   `medium_edge_shape` classification and what picks out the spacing-7 runs.

   The hypothesis was that a chain-shaped hole is rebuilt as a chain, so the
   periodic certificate survives. **Half of that is true and it still loses**,
   at destroy 2-3 over 80 proposals each:

   | destroy set | valid | unrepairable | "not one network" |
   | --- | ---: | ---: | ---: |
   | random | 1 / 80 | 29 | **48** |
   | snake | 0 / 80 | **41** | **29** |

   Snake does what it was meant to — winding failures fall from 48 to 29 — but
   it moves the cost rather than removing it: tearing out a whole chain strips a
   region's placement reach in one go, so the greedy repair cannot close the
   hole at all 41 times instead of 29. Net validity is no better.

   The missing half is his repair, not his destroy set: he pairs the snake with
   a **beam search** (`beam_width = max(12, snake_attempts)`), which can back
   out of a bad partial rebuild where a greedy pass cannot. Until that is
   ported, `--snake-probability` defaults to 0.

   Recorded because it is exactly the kind of plausible idea that would
   otherwise be re-tried: the operator is right, the repair behind it is too
   weak to use it.

   ### The skew walk, and the measurement that reframes the whole search

   The author's `_exact_skew_walk_candidate` is not destroy-and-repair at all.
   It walks the network through **exact-feasible states**: each step is a
   1-for-1 pole relocation, re-checked against every exact condition, required
   to connect to the *active region* the walk has already touched, with a beam
   of 12 keeping the best partial walks over depth 3-6. It never passes through
   infeasibility. Destroy-and-repair does, which is why tearing out 2-4 poles
   repairs 0 of 60.

   Ported as `skew_walk` in `tools/destroy_repair.py`. It needed one addition
   his code gets from a different constraint set: a candidate must cover
   whatever the removed pole was the ONLY distributor reaching, or the layout
   loses placement reach. Without that filter all 160 sampled candidates were
   rejected for exactly that. With it the walk returns 12 feasible end states in
   about a second — on the networks where it can start at all.

   **And that is the finding.** Counting every reach-safe single-pole
   relocation and testing each against the exact conditions:

   | network | reach-safe candidates | feasible |
   | --- | ---: | ---: |
   | the author's packable network | 473 | **14** |
   | our best unseeded start | 79 | a few |
   | our second start | 304 | **0** |
   | our third start | 3 | **0** |

   For our second start, **all 304** fail — 296 on "not one network on the
   torus", 8 on colour. Most of what the annealer emits is not merely hard to
   improve: it is an **isolated point**, with no feasible neighbour in any
   direction. No local operator can move such a network, and that single fact
   explains the whole session — why descent stalls, why destroy-and-repair only
   sometimes bites, and why the skew walk cannot take its first step.

   The author's network sits in a mobile region instead, and it is also far more
   *axial*: 6 axial edges with all 10 poles axially connected, against 1-6 edges
   and 2-8 poles for ours. Mobility and structure travel together.

   Two consequences, both acted on:

   * `mobility()` counts feasible single-pole moves, and `--order-by mobility`
     (now the default) works the movable networks first. Penalty is the obvious
     ordering and the wrong one — the run that reached 6.730 began at 11.97, the
     worst of its five, and in a later run the best mover started at 13.077.
   * **The next real change is not another operator.** It is generating networks
     with the author's structure in the first place — the chain-and-lattice
     grammar of §12.3, proposal P2. A better local search cannot rescue a
     starting set whose members have no neighbours.

## 8.4 The network is now searched jointly with the packing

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

## 8.5 Things that were tried and did not work

Recorded so they are not retried blindly.

* **Warm-starting the 100x100** from four copies of the 50x50. The hint was
  valid (0 overlaps, 0 clashes, 9 980/10 000 tiles) but CP-SAT spent 18 minutes
  on hint repair and produced **zero** incumbents. Dropping the hint produced
  172 incumbents in 9 minutes. Do not hint a complete assignment over ~19k
  booleans.
* **Swapping one pole for a substation** to spend the 3 spare tiles. It cannot
  raise the ceiling (§8.2). The aligned-obstacle hypothesis — that a 2x2 hole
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

## 8.6 Method that worked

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

   That held for `src/` and **not** for `tools/`. An audit on 2026-08-26 found
   three standalone-checking scripts each carrying a private copy of the game
   numbers behind an environment variable, with defaults that disagreed:

   | script | variable | default | correct for |
   | --- | --- | ---: | --- |
   | `tools/wrap_fix.py` | `SUB_SUPPLY` / `POLE_SUPPLY` | 28 / 17 | legendary |
   | `tools/verify/standalone_power.py` | `SUB_SUPPLY` / `POLE_SUPPLY` | 18 / 7 | normal |
   | `tools/verify/network_grids.py` | `SUB_WIRE` / `POLE_WIRE` | 18 / 9 | normal |

   The authoritative values, from the configuration: normal substation supply
   18 / wire 18, medium pole supply 7 / wire 9; legendary substation 28 / 28,
   medium pole 17 / **19** (supply and wire differ at legendary, so one
   variable cannot serve both).

   Run on a normal tile with nothing exported, `wrap_fix` used the legendary
   supply areas, judged every building already lit, printed `moved 0 entities`
   and exited 0 — on a tile that was 17 buildings short of standalone. **A
   supply area that is too large fails silently and in the passing
   direction**, which is the worst way for a checker to be wrong; it cost a
   debugging detour that day. `tools/wrap_fix.py` additionally hard-coded
   `GRID = 50`, which is wrong for `nauvis_100x100_legendary_replaceable_96600kw`.

   `src/factorio_solar/standalone.py` now holds this logic, config-driven, and
   `tools/run_pipeline.py` is the supported way to run the sequence. Neither
   reads the environment.

   One related default worth knowing: `constraints.standalone_power` is
   **false** unless a run sets it, so a config that does not ask for it gets
   the lenient torus rule and a tile that may be tiled-only. Every legendary
   run sets it; **no normal-quality run did**, which is exactly why the
   invented normal tiles came out as three and four separate grids.

## 8.7 Reproducing the 25 000 kW tile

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

## 8.8 What is left

* **Place the 25 000 kW blueprint in game.** It is verified against the decoded
  artefact but has not been built. The `nauvis_legendary_permanent_24885kw` tile was verified in
  game; this one has not been.
* **The swappable-roboport variant** (`config/runs/nauvis_legendary_none_target25000kw.toml`)
  reached 318 of 323 buildings powered and was not finished. It needs only 9
  poles because nothing blocks the centre, and its witness packing carries nine
  4x4 accumulator blocks that could host the roboport. It cannot beat 25 000 kW
  - that is the ceiling either way - but it is a cleaner tile if it completes.
* **The 100x100 and the planet sweep**, unchanged. See §8.3.

## 8.9 The standalone power rule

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

### 8.9.1 The 25 000 kW tile is standalone after all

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
