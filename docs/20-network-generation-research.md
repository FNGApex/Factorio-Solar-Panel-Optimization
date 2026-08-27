# 20. Inventing a packable network: research notes

[15-status.md](15-status.md) §15.3 item 8 states the open problem: from a
random start, generate a 5-substation + 10-pole network on the 50x50 torus
whose leftover floor admits an exact cover by 198 panels and 168 accumulators,
standalone as one grid. 4 315 unseeded annealer outputs, all structurally
valid, were all refuted by cover propagation. This document is the research
answer to "why, and what to do instead". Its two central findings were not on
the suggested reading list: **the author's own invention machinery is sitting
in `legacy/`, runnable, and uses three mechanisms the current pipeline has
none of** (§20.4), and **the packable set is almost certainly too small for
any unguided sampler to hit, ever — the failure is measure, not coverage**
(§20.2).

---

## 20.1 The problem, stated so the zero slack is visible

Choose positions for 5 substations (2x2, 18x18 supply, 18 wire), 10 medium
poles (1x1, 7x7 supply, 9 wire) on a 50x50 torus with a roboport fixed at
(23,23) (4x4), such that:

* every tile lies in some distributor's placement window (22x22 / 11x11 —
  reach, not power);
* the roboport is powered; nothing overlaps; the network is one grid on the
  torus with a rank-2 index-1 winding lattice; and one grid **without** the
  wrap (standalone);
* the remaining `2500 − 20 − 10 − 16 = 2454` tiles admit an **exact** cover by
  198 3x3 panels and 168 2x2 accumulators: `198·9 + 168·4 = 1782 + 672 = 2454`.

Zero slack. Every tile is spoken for, so this is exact cover, not packing with
waste, and a single tile that the forced-placement cascade strands refutes the
whole network (doc 19). The conditions above are all necessary and jointly
nowhere near sufficient: 4 315 of 4 315 networks satisfying every one of them
were refuted, in 9.4 s total, while the author's network passes the identical
path in 4.6 s (PACKS).

---

## 20.2 Diagnosis: the target has measure ~zero under the sampler's measure

The status ledger calls this "a coverage problem in the annealer". The
evidence supports something stronger: **no amount of unguided sampling of the
structurally-valid set can work**, for two reasons that compound.

**(i) The packable set is plausibly a few dozen networks out of ~10^40.**
The fixed roboport breaks torus translation symmetry — a translate of the
author's network moves the roboport, so translates are *not* free packable
networks. Doc 18.6 measured the packable set around the author's network:
exactly three networks (the original, and one pole slid to (4,30) or (8,30)),
closed under BFS at depth 2 including two-move teleports. If those three
orbits (times the ≤8 dihedral symmetries that fix the roboport centre at
(25,25)) are the whole packable set for this cell — unproven, but nothing
found in two days of search contradicts it — then the target is ~24 networks
inside a configuration space of roughly `C(2500,5)·C(2500,10) ≈ 10^40`, of
which the annealer's zero-violation set is itself an enormous subset. A
sampler that draws structurally-valid networks near-uniformly has success
probability on the order of 10^-30 per draw. 4 315 draws touching nothing is
not under-sampling; it is the expected value.

**(ii) The annealer's fitness contains no packability term at all.**
`tools/gpu_stage_a.py:violations` scores reach, overlap, components, roboport,
holes (§18.4 step zero only), colour, winding and standalone — every term
structural, every term zero on vast plateaus. Once a chain reaches score 0 it
has nowhere to descend; the sawtooth reheats move it *within* the plateau. The
only packability-shaped term, `_holes`, is the first iteration of the doc-19
fixpoint, and doc 19 proved the separation between packing and refuted
networks is invisible at that snapshot depth ("no static statistic
separates"). So the search optimises exactly the thing that has been proven
not to correlate with the answer, and stops.

**What follows.** Two exits exist, and only two:

* **change the measure** — give the search a *graded* signal that decreases
  toward packability, so descent replaces sampling (§20.4: the author did
  exactly this); or
* **shrink the support** — derive the structured family the packable networks
  live in and enumerate it under the 30 ms filter (§20.3, §20.5 P2).

Diversity tricks alone (MAP-Elites, uniform XOR-sampling of the valid set,
more chains, longer runs) redistribute samples over the same plateau and
inherit the 10^-30. They only help *combined* with one of the two exits.

---

## 20.3 The structure the packable networks actually have

Reading the coordinates in `results/packable_seeds.json` (the author's
network and its two packable neighbours) against the geometry:

```text
poles  (5,2) (5,9) (5,16) (6,23) (6,30)      horizontal chain, spacing 7
poles  (10,46) (17,46) (24,46)               vertical chain, spacing 7
poles  (31,44) (40,44)                       chain tail, spacing 9, jogged
subs   (21,12) (21,30)                       Δcol = 18
subs   (21,30) (39,30)                       Δrow = 18
subs   (5,38) (38,8)                         floaters
```

Three facts, none coincidental:

* **Pole spacing 7 = the pole's supply width.** A chain of poles 7 apart
  abuts its 7x7 supply squares edge-to-edge — a continuous powered strip with
  zero overlap — and 7 < 9 keeps the chain wired. The ±1 row jogs preserve
  colour class (moves of 2 preserve it; the jogs land the measured (4,1,4,1)).
* **Substation spacing 18 = the substation's supply width.** Three of the five
  substations sit on an exact 18-lattice L; their 18x18 supplies abut.
* **The whole network powers only 1986/2500 tiles (79%) with almost no
  double-coverage.** The supply areas tessellate. The unpowered floor is a
  union of near-rectangular corridors between abutting supply edges, and the
  packing's 3x3/2x2 rows fill corridors whose widths are compatible with
  {2,3} arithmetic. Doc 19's cascade reading says the same thing dynamically:
  the forcing chains seed at supply-window seams and close only when the seam
  offsets are right, `7 = 11 − 4` being one arithmetic that closes.

The author's MILP seeds show the identical grammar before any packing search
ever ran — `staged_seeds/seed_00.sol` carries pole chains along row 4 and
column 4 at spacings 7–9. So the structured family is not a post-hoc reading
of the answer; it is what the author's Stage A produced by construction
(corner substations, coverage objective, colour balance, and a pole-spacing
option `use_medium_pole_obstacle_spacing` that forbids poles within Chebyshev
4 of each other — chains are the only way to satisfy coverage under that
rule). SPECULATIVE in degree, MEASURED in every instance checked: **packable
networks are perturbed supply-area tessellations — chains and lattice
alignments with small jogs — not generic valid point sets.** The annealer
samples generic point sets.

---

## 20.4 What the author actually did — it is in `legacy/`, and it is none of the things this project built

The video never claims the 8316 network was hand-designed, and upstream's
README says the opposite (fetched 2026-08-26, verbatim): *"This is the staged
solver I used to find the 8316 permanent-roboport setup in the video"*, *"not
made fully generic, but specifically intended at solving the recalcitrant
8316 problem"*, *"uses seeds I generated with the other two solvers"*. The
machinery is `legacy/staged_solver_highs.py` (1 538 lines, working, hardcoded
to this exact cell) plus `legacy/staged_core/highs_evaluators.py`. Its three
mechanisms, against the current pipeline's absences:

**1. A graded packability fitness: the fractional unsupported-cover penalty.**
`ExactCoverPenaltyLPHighs` solves, per candidate network, the LP relaxation
of the exact cover in which *ineligible* placements (blocked or unreachable)
are still allowed but cost 1 per unit (panels weighted by `solar_penalty`);
eligible placements cost 0; every free tile must be fractionally covered
exactly once and the 198/168 counts are fixed. The objective — the minimum
fractional cover mass forced onto illegal placements — is a continuous
distance-to-packability. It is 0 on the author's network, **27.57 on his own
starting seed** (recorded in the seed header of
`legacy/solve_system_highs_stage_A.py`), and his population search descended
it to zero. "Penalty is guidance, never a hard filter" (his docstring). The
current pipeline's only packability signal is binary
(`presolve_refutes`: pack/refute), applied *after* generation. A binary
signal that is false almost everywhere carries no gradient — the exact
failure §18.7 measured for the learned classifier. Note the LP penalty is
also *sound as a refuter* (positive LP minimum ⇒ no integer cover with
eligible placements) and, unlike cover propagation's verdict, it is ordered.

**2. A quality-diversity archive, a decade before this project considered
one.** The durable archive keeps the (Stage-B LP bound, penalty) Pareto
front, per-objective elites, and **distance-separated basin representatives**
(`--basin-separation 4`, `--basin-archive 256`), recycling new basin
representatives as parents. That is MAP-Elites-style niching in all but name
— it is what prevents the mode collapse that a pure annealer suffers, while
the penalty gives each niche a direction to descend.

**3. Structured, not random, initialization.** Seeds come from a Stage-A MILP
(`construct_network_floor_coverage_system_tileable_fixed_corners_color_obstacle`)
whose constraints — corner substations for tileability, full 5x5-fictitious
coverage, colour completion, pole–pole spacing exclusion — produce exactly
the chain-and-lattice grammar of §20.3. The seeds do not pack (penalty ~27);
they are merely *in the right family*, and the penalty descent does the rest.

So the honest answer to "what did the author know that the project does not"
is: **he knew the problem was recalcitrant, did not solve it by sampling or
by hand, and built a penalty-guided, diversity-archived memetic search over a
structured family.** The project reconstructed his chart and his conditions
but replaced his search with a structurally-scored annealer plus a binary
filter — keeping the necessary conditions and discarding all three mechanisms
that made invention work. The video itself: no URL survives anywhere in the
repo; upstream's README references it without linking it; web searches on the
design's signatures (8316, 198 panels, 50x50 perfect tile) surface only the
generic ratio literature and upstream's GitHub. The in-repo transcript
summary (`archive/docs/16-original-methodology.md`, from `video.txt`) is the
best remaining source and is already digested into doc 17.

---

## 20.5 What the literature says

Genuinely load-bearing:

* **Exact tiling by k×k squares of a polyomino *with holes* is O(n log n)**
  — Aamand, Abrahamsen, Ahle, Rasmussen, *Tiling with Squares and Packing
  Dominos in Polynomial Time*, ACM Trans. Algorithms 2023,
  [arXiv:2011.10983](https://arxiv.org/abs/2011.10983). Single square size
  only: the tiling, when it exists, is rigidly forced brick structure. Our
  mixed {2x2, 3x3} case is not covered, but the moral transfers and matches
  doc 19 exactly: square tilings of obstructed regions are *forced-chain*
  objects, and existence hinges on obstacle offsets, not counts. The same
  paper records that maximum **packing** of 2x2 squares in a polyomino with
  holes is NP-hard — holes are essential to the hardness, which is our
  regime. Expect no polynomial decision procedure for the mixed case; expect
  the cascade to be the right mental model.
* **Colouring/counting invariants are the weak tool here, and that is now a
  theorem of this project.** Conway–Lagarias tiling-group invariants
  (*JCTA* 53, 1990) and Thurston's height functions (*Amer. Math. Monthly*
  97, 1990) require simply-connected regions (boundary words); the torus
  minus obstacles is not one, and dominoes/lozenges — where height functions
  give full structure — are not {2x2, 3x3}. Pak's tile-invariant survey
  ([math.ucla.edu/~pak](https://www.math.ucla.edu/~pak/papers/domino6.pdf))
  shows invariants beat colourings, but for square-only tile sets the ribbon
  machinery degenerates. de Bruijn's brick theorem addresses boxes, not
  obstructed regions. Doc 19 measured the same fact empirically: refutations
  owe nothing to counting (§19.3, counts dropped, verdicts unchanged). Do not
  hunt further invariants; the colour cut is probably all there is.
* **Knuth's DLX** ([arXiv:cs/0011047](https://arxiv.org/abs/cs/0011047))
  solves exact cover of this size easily, but CP-SAT presolve already answers
  in 30 ms; solving is not the bottleneck and DLX buys nothing there. Where
  DLX *could* matter: cheap **enumeration of many distinct covers** for the
  packing-first pipeline (P3 below), where CP-SAT's solution pool is awkward.
* **Quality-diversity / MAP-Elites** (Mouret & Clune,
  [arXiv:1504.04909](https://arxiv.org/abs/1504.04909); constrained variant
  Khalifa et al., [arXiv:2003.03377](https://arxiv.org/abs/2003.03377)) — the
  right frame for the archive the author already built. Descriptor choice is
  the whole game: descriptors must correlate with packability (penalty value,
  chain statistics, powered-area overlap), not with board position.
* **Near-uniform sampling via XOR constraints** (Gomes, Sabharwal, Selman,
  NIPS 2006) — the principled way to sample the valid set uniformly. Listed
  for honesty: uniformity over the plateau does **not** fix a 10^-30 target
  (§20.2) and is not proposed alone.

Not applicable, checked so it is not re-proposed: facility-location /
p-dispersion literature optimises coverage objectives our reach rule already
captures and says nothing about exact-cover residues; Thurston height
functions (above); generic bin-packing results (we have zero waste, not
minimised waste).

---

## 20.6 Proposals, ranked

**P1 — Run the author's own machine (and then port its fitness).**
*Idea:* `legacy/staged_solver_highs.py` is the only method that has ever
invented a 10-pole packable network. It runs today, hardcoded to this cell,
seeded from `legacy/staged_seeds/` — 24 MILP networks that do **not** pack
(penalty ~27), so this is not seed-from-the-answer. *Why it should work:* it
worked once, for its author, on this exact problem. *Cost:* CPU only —
compute server, tmux, `--workers 10` (its default of 20 oversizes the 12
threads). Days, possibly. *Falsify cheaply:* before any long run, spend ~1
hour verifying the two load-bearing claims: (a) penalty(author's network)
= 0 and penalty(seeds) ≈ 27 — recomputable in milliseconds each via
`ExactCoverPenaltyLPHighs`; (b) **the gradient exists**: apply k random valid
moves to the author's network for k = 1..20, plot penalty against k. If
penalty rises smoothly from 0, descent can retrace it and P1/P4 are sound;
if it jumps to a plateau at k = 1, the penalty is nearly as flat as the
binary filter and P1 demotes below P2. This one plot is the cheapest
experiment in this document and settles the most.

**P2 — Enumerate the structured family under the 30 ms filter.**
*Idea:* parameterise §20.3's grammar — two orthogonal pole chains (start,
length, spacing 7 with ±1 colour-preserving jogs), substations on 18-lattice
alignments plus ≤2 floaters — and screen the *entire* family with the cheap
conditions plus `presolve_refutes`. *Why it should work:* every known
packable network (author's, both neighbours, and his seeds' ancestry) lies in
the family; the family has maybe 10^6–10^8 members versus 10^40, which at
30 ms is 8–800 core-hours — the compute server's week at worst, and rules
(a)–(c) in pure Python (~40 ms) parallelise trivially. *Cost:* a day to write
the enumerator, CPU-days to screen. *Falsify cheaply:* generate 10^4 family
members first; if the filter's survival rate is ~0% the grammar is wrong or
too loose — an hour tells you. *Risk:* the grammar is a reading of n = 3
packable networks plus 24 seeds; it may overfit. But a full-family exhaust
that finds nothing is itself a publishable negative: it would prove the
packable set is not where the evidence points, which no sampling run can.

**P3 — Packing-first (the inverse pipeline).**
*Idea:* sample exact covers of the board by 198 panels + 168 accumulators +
5 free 2x2 holes + 10 free 1x1 holes + the roboport (holes as first-class
2x2/1x1 "tiles"), then test each cover's hole-set for network validity —
reach, wire, certificate, standalone are all microsecond checks on 15 points.
Packability holds *by construction*; the direction of conditioning flips.
*Why it should work:* the relaxation experiments (§15.2, §15.5) show CP-SAT
finds such covers in minutes when the network rules are absent, and
randomised search branching yields diverse covers. *Cost:* per-cover solve
minutes on CPU; a pool of 10^3–10^4 covers is compute-server-days. *Falsify
cheaply:* draw 100 covers, measure how far their hole-sets are from
reach-valid (unreached-tile count). If random covers scatter holes and reach
fails by hundreds of tiles with no gradient, stop — that is the same
measure-zero wall from the other side. Mitigation worth one experiment: bias
hole positions with the reach convolution as a *soft* objective
(soft-coverage method, §15.6 item 3, which already rescued the 25 000 kW
tile). Note `build_joint` — the hard-constraint version of exactly this —
stalls; the lesson of §15.6 is that flipping the hard constraint to an
objective is what un-stalls such models.

**P4 — Penalty-guided GPU annealing with a QD archive (the port of P1's
mechanisms into the modern pipeline).**
*Idea:* add the unsupported-cover penalty (or a GPU-friendly surrogate: run
rules (a)–(c) to a *bounded depth* and count dead placements + stranded
tiles, a graded number rather than a verdict) as a fitness term once the
structural score reaches 0; keep a basin-separated archive over descriptors
(penalty, chain-alignment statistics, powered-tile overlap). *Why:* keeps
the GPU throughput while restoring the author's gradient + diversity. *Cost:*
days of engineering; needs the GPU — **not run, ask first**. *Falsify
cheaply:* P1(b)'s gradient plot is the same gate; if the penalty landscape
is flat, this dies with P1.

**P5 — The seam transfer-matrix theory (doc 19 §19.6 item 2, endorsed).**
*Idea:* if the cascade restricted to a seam strip is a finite-state system,
the accept-set of pole offsets is a regular language and Stage A becomes
closed-form generation. *Why plausible:* §20.3's spacing-7 chains are
exactly what a periodic accept-set looks like from outside. *Cost:* a
research afternoon for the synthetic-strip experiment already specified in
doc 19. *Payoff if true:* subsumes P2 with a proof instead of an enumeration.
Highest variance, highest ceiling.

Explicitly **not** proposed: more unseeded annealing at any scale (§20.2);
uniform/XOR sampling of the valid set alone (same subsection); further
colouring or counting invariants (§20.5, refuted by §19.3); a packability
classifier trained on the existing positives (§18.7, twice-measured failure).

---

## 20.7 First move

Run P1's falsification hour, on the compute server or locally (it is
milliseconds per LP):

1. Recompute the penalty on the author's network (expect 0), its two
   packable neighbours (expect 0), the 24 legacy seeds (expect ≈ 27), and a
   few hundred of the 4 315 refuted unseeded networks (expect: unknown — this
   histogram is itself new knowledge: if refuted networks span a wide penalty
   range, the signal grades the very set the binary filter flattened).
2. The k-move gradient plot from the author's network.

If the gradient exists: launch P1 (the author's solver, tmux, 10 workers) as
the long-running background bet, and build P2's enumerator in the foreground
— the two attack from opposite ends (descent vs. exhaustion) and either
finding a *new* packable network, or P2 exhausting the family without one,
settles what the packable set is. If the gradient does not exist, P1 and P4
are dead in one plot, and P2/P5 — structure, not search — are the problem's
honest shape.

---

## Change log

* 2026-08-26 — created: diagnosis (measure, not coverage), the §20.3
  tessellation grammar read off the packable coordinates, discovery that the
  author's invention machinery (penalty LP + basin archive + structured MILP
  seeds) survives in `legacy/staged_solver_highs.py`, literature review
  (square-tiling complexity, invariant inapplicability, QD, XOR sampling),
  five ranked proposals with a one-hour falsification gate.
