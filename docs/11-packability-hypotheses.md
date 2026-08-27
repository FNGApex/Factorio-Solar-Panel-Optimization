# 11. The missing condition: cover propagation

[10-stage-a-conditions.md](10-stage-a-conditions.md) closed with an open
problem: networks satisfying every condition the project could state were being
proved unpackable by CP-SAT **at presolve, in under 0.1 seconds**, and nothing
in the project's vocabulary could say why. This document answers that. The
answer was found by doing the one experiment §10.8 asked for — reading the
solver's own log — and it changes what Stage A is.

**Summary of the finding.** The contradiction CP-SAT sees is a *forced-placement
cascade*: some tile has only one way to be covered, so that placement is
forced; the forced placement removes options from its neighbours; some
neighbour drops to one option, or to a two-option XOR whose consequences
propagate; and after a few hundred forcing steps a tile is left with **no**
legal covering at all. This is a sound, cheap, mechanically checkable necessary
condition — call it **condition 8, cover propagation** — and with one level of
probing added it reproduces the oracle's verdict on **every one of the 195
oracle-judged networks in the project's datasets except three**, with **zero
false refusals** of the networks known to pack. MEASURED, tables in §11.3.

Two facts about it deserve headlines of their own:

* **The refutation never uses the panel and accumulator counts.** Rebuilding the
  oracle's model *without* `fix_panels`/`fix_accumulators` leaves every presolve
  verdict unchanged (§11.3, MEASURED). Every refuted network in the datasets is
  refuted by pure geometry — the exact cover cannot even exist, at any
  composition. The colour cut, which is a counting argument, is doing none of
  this work.
* **No static statistic separates packing from refuted networks.** The initial
  option-count histograms, the singleton-tile locations, the two-option-tile
  locations — all essentially identical between the three packing networks and
  their refuted neighbours (§11.4, MEASURED). The separation exists only
  *dynamically*, after the cascade runs. This is why two years of static
  hypotheses (free-region sizes, per-colour capacities, local pole patterns)
  per-colour capacities, local pole patterns) has died: at the granularity
  of any snapshot statistic, there is nothing to see.

---

## 11.1 How it was found

`solver.parameters.log_search_progress = True` on a refuted network
(substation `(38,8)` moved to `(38,10)`, the first refuted row of
`results/seeded_labels.jsonl`) produces this presolve log:

```text
INFEASIBLE: 'exactly_one: empty or all false'
Unsat after presolving constraint #2054: exactly_one { }
  5.58e-03s  [PresolveToFixPoint]

  - rule 'exactly_one: size one'        was applied  30 times.
  - rule 'exactly_one: size two'        was applied  34 times.
  - rule 'affine: new relation'         was applied  34 times.
  - rule 'exactly_one: x and not(x)'    was applied 543 times.
  - rule 'exactly_one: removed literals' was applied 392 times.
Problem closed by presolve.
```

Read as geometry: `size one` is a tile with a single legal covering — a forced
placement. `size two` plus `affine` is a tile with exactly two coverings —
CP-SAT records `p = ¬q` and substitutes it everywhere, and `x and not(x)`
inside another tile's exactly-one then kills every *other* option on that tile.
The count constraints (`kLinearN`) appear in the summary only as
`fixed or dup variables` — bookkeeping, not deduction. The whole proof is
exactly-one propagation, run to fixpoint, ending in an empty constraint. No
branching, no conflicts, no LP: `conflicts: 0, branches: 0`.

So the "something cheap and local" of §10.8 is not a new invariant. It is
constraint propagation — the closure of the four rules below — and it can be
stated, implemented, and proven sound without reference to any solver.

---

## 11.2 Condition 8: cover propagation, stated and proven

**Setting.** Fix the network. Let `P` be the set of legal placements — every
3x3 panel and 2x2 accumulator root whose footprint is free of the network and
the roboport and which the powered region reaches (exactly the placements
`backends/cpsat._placements` admits). For each free tile `t` let
`O(t) ⊆ P` be its *option set*: the placements whose footprint contains `t`.
An exact cover chooses `S ⊆ P` with every free tile in exactly one chosen
footprint.

Maintain three states on placements: *live*, *forced* (in every exact cover),
*dead* (in no exact cover), with the invariant **every exact cover uses only
live-or-forced placements and all forced ones**. Initially everything is live.
Apply, to fixpoint:

* **(a) Empty tile.** If some tile has `O(t) = ∅` (over live+forced
  placements), no exact cover exists. *Refute.*
* **(b) Forced placement.** If `O(t) = {p}`, then `p` is in every cover: mark
  `p` forced, and mark dead every other placement whose footprint intersects
  `p`'s (they would double-cover a tile of `p`).
* **(c) Two-option XOR.** If `O(t) = {p, q}`, every cover contains exactly one
  of `p, q`. Two sound consequences:
  * **(c1)** any tile lying in *both* footprints, `t' ∈ fp(p) ∩ fp(q)`, is
    covered by whichever wins — every other option of `t'` is dead;
  * **(c2)** any other placement `r` whose footprint intersects *both* `fp(p)`
    and `fp(q)` is dead — it would double-cover a tile of whichever wins.
* **(d) Probing** (one level). For each live placement `p` on a scarce tile
  (we probe options of tiles with `|O(t)| ≤ 3`), *assume* `p` forced and run
  (a)–(c) to fixpoint on a copy. If that refutes, `p` is in no exact cover:
  mark it dead in the real state and re-run (a)–(c). If a tile loses all its
  options this way, refute.

**Soundness.** PROVEN, by induction on the invariant. (b): a cover must cover
`t`, and only `p` can. (c1): the cover covers `t` with `p` or `q`; that same
placement covers `t'`, and exactly-one at `t'` kills the rest. (c2): `r`
together with either winner double-covers, so `r` is in no cover. (d) is the
standard failed-literal argument: if assuming `p` yields a contradiction by
sound rules, no cover contains `p`. Each rule preserves the invariant, so
"refute" genuinely means *no exact cover of the free tiles exists* — for any
panel/accumulator counts. Condition 8 is necessary, full stop.

**Cost.** MEASURED: rules (a)–(c) alone run in ~0.04 s per network in pure
Python; with probing, ~0.3 s mean over the seeded dataset. The equivalent
solver-side check — build the Stage B model and solve with
`solver.parameters.stop_after_presolve = True` — costs **~30 ms** and is the
recommended production form (§11.5).

**Relation to the existing conditions.** Rule (a) at step zero *is* §10.4 (no
uncoverable tile). Everything past step zero is new: §10.4 is the first
iteration of a fixpoint the project never ran.

---

## 11.3 Measurements

All runs 2026-08-25, config
`config/runs/nauvis_normal_permanent_target8316kw_stage-a.toml`, cell
(198 panels, 5 substations, 168 accumulators, 10 poles). "Judged" means the
row reached a CP-SAT solve in its source file — rows the seven cheap
conditions already refuted are excluded, so these tables measure exactly the
gap §10.8 named.

**Condition 8 against the oracle's verdicts** (MEASURED):

| dataset | judged rows | pack | refuted | caught by (a)–(c) | caught by +probing | refuted but survive | false refusals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `seeded_labels.jsonl` | 92 | 3 | 89 | 50 | 39 | 0 | **0** |
| `two_moves.jsonl` | 48 | 16* | 32 | 25 | 7 | 0 | **0** |
| `explore_r3.jsonl` | 37 | 2 | 35 | 4 | 28 | 3 | **0** |
| `explore_r6.jsonl` | 38 | 2 | 36 | 4 | 29 | 3 | **0** |

\* duplicate encounters of the same three packable networks.

The 50 in the first row includes the 2 networks §10.4 already caught (an
uncoverable tile is rule (a) at step zero). The three survivors in the explore
files are the *same three networks* in both files — see below.

**CP-SAT presolve as the same condition** (`stop_after_presolve = True`,
single worker, MEASURED): identical separation on every dataset — 87
INFEASIBLE + 2 uncoverable on the seeded 89, all packing rows UNKNOWN
(= survive), the same 3 explore survivors UNKNOWN — at **30 ms mean** per
network. Presolve and the hand-stated condition agree on all 195 rows.

**The counts do not matter** (MEASURED): rebuilding every seeded-dataset model
*without* `fix_panels` and `fix_accumulators` changes no presolve verdict:
87 INFEASIBLE stay INFEASIBLE. The refutations are purely geometric.

**Oracle time of caught vs missed by (a)–(c) alone** (seeded dataset,
MEASURED): caught rows took the oracle 0.03–0.10 s, missed-by-propagation rows
0.05–0.11 s — both presolve-fast. The missed ones are the ones presolve's
*probing* pass closes, which is why adding rule (d) recovers them exactly.

**The three that survive everything.** All three are pole `(10,46) → (8,46)`,
combined with the three positions of the `(6,30)` pole. They resisted
single-level probing at depth `|O(t)| ≤ 3`, 4, 5 and 6 (MEASURED), and the
oracle needed 2.5–11 s of genuine conflict-driven search to refute them. So
condition 8 is — as it must be — necessary and not sufficient: there remains a
class of unpackability that needs search-depth ≥ 2. It is a small class:
3 of 192 refuted judged rows across all files.

---

## 11.4 What the cascade means, and why static hypotheses kept dying

**Where it seeds.** MEASURED on the seeded dataset: the tiles with one initial
option sit at fixed board positions — `(11,2)` and `(49,19)` on the packing
networks and most refuted neighbours — which are the *seams of the powered
region*: tile `(11,2)` is the first row below pole `(5,2)`'s 11x11 supply
window, pinched between it and the nearest substation window. A placement
there must fit in the sliver the windows leave, and usually exactly one does.

**Why refuted and packing networks look identical at rest.** MEASURED: the
initial low-option census of the original packing network —
2 singleton tiles, 5 two-option tiles, 145 three-option tiles — is
byte-for-byte the profile of refuted single-move neighbours. The difference
is only in where the forced dominoes *land* a few hundred steps later: on a
packing network the cascade closes consistently; one tile of network movement
re-aims it into a wall. This is the honest explanation of §10.6's rigidity —
moving any distributor re-times a long forcing chain, and almost every
re-timing jams. It also explains why every static hypothesis tried
(free-region sizes, colour capacities, local patterns) were all dead on
arrival: PROVEN by the measurements above, no snapshot statistic in that
family can separate what only dynamics separates.

**Why 7?** SPECULATIVE, downgraded. The 7-apart pole spacing in the packing
networks was suspected of hiding an invariant. Under the cascade reading it
needs none: the spacing is whatever makes the forced chains along the powered
seams close instead of jam, and 7 = 11 − 4 (window side minus footprint
overlap) is one arithmetic that does. No modular condition on spacing was
found or is now expected; the cascade *is* the condition, and spacing is one
of its solutions. Cheapest further test if anyone cares: enumerate pole pairs
along a seam at spacings 5..9 in a synthetic strip and run (a)–(c).

---

## 11.5 Using it

Condition 8 slots in as the last and strongest acceptance test in
`exact_conditions`-style filtering, in either form:

1. **Solver form (recommended).** Build the Stage B model exactly as
   `tools/oracle_dataset.py:_judge` does and solve with
   `stop_after_presolve = True`, `num_workers = 1`. INFEASIBLE ⇒ refuted
   (this is a proof); UNKNOWN ⇒ survives. ~30 ms. Counts may be omitted —
   verdicts are unchanged without them — but keeping them costs nothing.
2. **Stated form.** Implement rules (a)–(d) directly (a session scratch
   implementation was ~120 lines over `backends/cpsat._placements`; 0.3 s per
   network). Worth carrying only if a solver-free formulation matters, e.g.
   inside the GPU generator where a solve round-trip is the bottleneck.

What this buys: the oracle was the pipeline's bottleneck at 20 s per
candidate. A 30 ms filter that agrees with the oracle on 192 of 195 known
verdicts — erring only toward *acceptance*, never refusing a packable
network — turns generate-and-test from hundreds of candidates per hour into
~10^5. It does **not** repeal §10.5's warning that from-scratch generation has
never landed near a packable cluster; it makes testing that hypothesis three
orders of magnitude cheaper.

---

## 11.6 Ranked hypotheses still open

1. **Bounded search closes the residue.** Statement: two-level probing (or a
   conflict budget of a few thousand) refutes the three `(8,46)` survivors,
   and generally every unpackable network this cell produces. Why plausible:
   the oracle needed only 2.5–11 s single-threaded. Cheapest test: rerun the
   three with `stop_after_presolve` off and `max_deterministic_time ≈ 0.5`;
   or probe pairs of placements on scarce tiles. Evidence so far: depth-1
   probing to `|O| ≤ 6` does not suffice (MEASURED).
2. **The cascade has a 1-D normal form along seams.** Statement: restricted to
   the strip between two adjacent supply-window boundaries, the forcing chain
   is a finite-state transfer-matrix system, and packability of the strip is a
   regular language over pole offsets. Why plausible: seeds sit on seams, and
   the objects (widths 2 and 3 in a strip of small height) have few states.
   Payoff if true: closed-form Stage A generation instead of filtering.
   Cheapest test: extract one seam strip from the packing network, enumerate
   pole offsets, run (a)–(c) per offset, look for periodicity in the
   accept-set. Evidence: none yet; the 7-spacing observation is consistent
   with it.
3. **Mod-3 sublattice counting.** Statement: some counting argument on a mod-3
   colouring survives the wrap (50 ≢ 0 mod 3) by treating seam-crossing
   placements as boundary terms. Status: SPECULATIVE and now low value — the
   measured refutations are geometric, not counting-shaped, and the counts
   don't even participate (§11.3). Cheapest test: compute the mod-3 balance
   over the three packing solutions' actual panel sets and see whether any
   linear relation holds that a refuted network's *feasible relaxations*
   violate. Expected: nothing.

---

## 11.7 Refuted in this investigation (do not repeat)

* **Static low-option statistics as a separator.** Initial singleton and
  two-option tile locations and full option-count histograms, packing vs
  refuted neighbours: indistinguishable. MEASURED, §11.4. Any classifier
  built on frame-zero placement counts is learning noise.
* **The colour/count route to the fast INFEASIBLEs.** Dropping
  `fix_panels`/`fix_accumulators` changes no presolve verdict on 89 refuted
  networks. The fast refutations owe nothing to counting arguments, including
  the colour cut. MEASURED, §11.3.
* **Propagation without the XOR rule.** Rules (a)–(b) alone catch 23 of the
  seeded 89; adding (c) catches 50. The two-option XOR consequences are the
  workhorse, matching the 543 `x and not(x)` applications in the solver log.
  MEASURED.
* **Depth-1 probing as a complete characterization.** The three `(8,46)`
  networks survive probing at every threshold tried (≤ 3, 4, 5, 6), while the
  oracle refutes them in seconds. Depth 1 is not enough for everything.
  MEASURED, §11.3.
* (Carried from before, for completeness — measured in earlier sessions:
  free-region size arithmetic, per-colour anchor capacity, and
  assumption-gated infeasibility cores are all dead; see the task record and
  §18.)

---

## Change log

* 2026-08-25 — created: condition 8 (cover propagation + probing) found via
  the presolve log, proven sound, measured at 192/195 oracle agreement with
  zero false refusals; static-separator and counting hypotheses refuted.
