# Session record — 2026-08-25 (evening)

Third session of the day. The first two closed items 2–4 of the Stage A handoff
and renamed every run and artefact; this one went after **item 1, the
necessary-versus-sufficient gap**, and then stood up the GPU search the earlier
handoff proposed.

Durable conclusions are in [`../18-stage-a-conditions.md`](../18-stage-a-conditions.md).
This file is the working record: what was measured, what was refuted, and what
the next session should do.

---

## The short version

Two new **necessary conditions** were found, both provable, both cheap, and both
refuting the network Stage B had refuted:

* the **colour cut** — a congruence on where the poles sit;
* the **periodic certificate** — whether the network is still one network once
  the tile is repeated.

CP-SAT was **refuted as a Stage A generator** and replaced with a GPU stochastic
local search that produces fully verified networks in minutes. Every network it
produced was then proven unpackable by the oracle, which is a real answer, and
the walk measurement below says why that is not discouraging.

---

## What was measured

### CP-SAT cannot generate Stage A networks

Two scans on the compute server, short cut-rounds, the configuration the
previous session recommended:

```text
NetworkError: no network satisfies the placement-reach rule
              (UNKNOWN after 5 connectivity round(s))
```

No network in the time the rest of this session's work took. Combined with the
previous session's hour at 32 workers and 41 GB for zero networks, the CP-SAT
generator is finished. Stage B, where CP-SAT proves things, is untouched and
remains the only thing that decides.

### The GPU generator works

`tools/gpu_stage_a.py`. Every Stage A rule is a convolution with circular
padding, and circular padding is the torus — the wrap that makes the MILP
encoding awkward is conv2d's native boundary mode.

| version | generated | verified by the exact CPU checks |
| --- | ---: | ---: |
| wrap-link proxy | 17 019 | 3 |
| cycle-winding term | 60 | **60** |

The first version could see wrap *links* but not whether any *cycle* wound
around an axis, and a wrapping link that is a bridge carries no cycle. Flooding
the graph with a winding potential and testing whether some pair of cycle
windings has a nonzero determinant fixed it outright.

Throughput: 0.17–0.23M candidate evaluations/s at batch 16384 on one RTX 5080;
roughly 7 minutes per 22–60 verified networks.

### The oracle's verdict on them

All 60 proven unpackable, ~0.03 s each. **Control**: the decoded legacy 8316
network through the identical path packs in 0.46 s, so the pipeline is sound.

Of the first 20 refusals: 8 had a tile no building could cover (now a GPU term),
12 were presolve `INFEASIBLE` for a reason nothing in this project can state.

### The measurement that matters

A walk outwards from the network known to pack — move ONE distributor by at most
2 tiles. 400 draws produced 245 distinct networks:

| outcome | count |
| --- | ---: |
| refuted by a cheap condition before any solve | 233 |
| reached the oracle | 12 (11 of them new) |
| **packed** | **2 of the 11 new** |

About **one in six** of the novel neighbours that satisfy every condition we can
state also packs — against **none** of 60 networks drawn from the whole board.

> An earlier version of this file said "roughly half". That counted duplicate
> rows: a nudge that draws offset (0,0) returns the seed unchanged, and the seed
> packs every time it is drawn. On distinct networks the figure is 2 of 11.

Two genuinely new packable networks fell out of it, both moving the pole at
(6,30) to (8,30) or (4,30). Growing outwards from those reached a frontier of
three and stopped, so the packable set around the legacy tile is small but not a
single point.

**Read this as: the conditions are nearly sufficient only very locally, and the
space is globally sparse.** The missing structure is global.

Seeding the GPU search from the three packable networks confirmed the "very"
in that sentence. It raised the generator's yield about tenfold - 92 verified
networks in 61 s against 22-60 in 370 s from noise - and produced **no new
packable network at all**: the three it reported were the seeds themselves. Once
every stated condition is satisfied the score is flat, so the annealer wanders
freely across the valid set and leaves the packable neighbourhood within a few
hundred steps. Proximity is the whole asset, and an unguided search spends it
immediately.

### The cell is rigid, and that is the session's real finding

Enumerating the neighbourhood instead of sampling it settled the question the
walk only hinted at.

| search | distinct networks reaching the oracle | new packable |
| --- | ---: | ---: |
| every single move within radius 3 | 15 | 2 |
| every single move within radius 6 | 15 | 2 |
| 1 475 two-move teleports | 22 | 0 |
| 60 GPU networks from a random board | 60 | 0 |
| 89 GPU networks seeded then drifted | 89 | 0 |

Both enumerations close at depth 2. The packable set around the legacy tile is
**exactly three networks** - the original and the pole at (6,30) shifted to
(4,30) or (8,30).

Note the second column of the first two rows: at radius 6 there are 2 520
possible single moves and **15** of them survive the cheap conditions. The
configuration is close to rigid, and the conditions make that visible without a
single solve.

### A cell above the published legendary ceiling is open

Applying the two counting bounds across the whole chart, rather than trusting
its heuristic verdicts, turned up two cells above the published answers.

**Normal quality, 200 panels at 6 substations, 8382.9 kW** — refuted by the span
bound, and that refutation is what proves 8358 kW is the normal-quality ceiling.

**Legendary, 239 panels at 0 substations, 25095.0 kW** — *not* refuted. It is
105 kW above the best tile this project has verified in game and 95 kW above
what [`../15-status.md`](../15-status.md) §15.2 calls a hard ceiling.

The ceiling argument runs: exceeding 25000 kW needs 239 panels, which leaves 9
network tiles; nine tiles must be nine pure poles, since substations are worse
per tile at legendary; and no 9-pole cover avoids the roboport.

The last step was proven against **full coverage** — every tile powered — and
this project has since established that the packing does not need it. The
published 8316 kW tile leaves 514 tiles dark. Under the placement-reach rule the
GPU generator produced **181 784 distinct 9-pole networks in 141 s**, every one
passing every condition in `docs/18`.

So the argument's last step does not hold as stated. Whether any of those
networks actually PACKS 239 panels and 81 accumulators is open: of the first 400
judged at 25 s each, 107 were proved infeasible and 293 timed out. Legendary
packing decisions are far harder than normal-quality ones. A 4000-network run at
180 s each and a joint 9-pole search were both left running on the server.

---

## What was built

| file | what it does |
| --- | --- |
| `network.colour_pattern` / `admits_colour_completion` | the colour cut, testable without a solve |
| `network.periodic_certificate` / `winding_lattice` | rank and index of the winding lattice |
| `tools/gpu_stage_a.py` | GPU stochastic local search over networks |
| `tools/oracle_dataset.py` | exact labels in parallel, JSONL, `packs` or `capacity` |
| `tools/gpu_packability.py` | the CNN surrogate, trained on those labels |
| `docs/18-stage-a-conditions.md` | the conditions, with the evidence for each |

Test count went 131 → 137 → 142; every claim above about a network is pinned by
a test that runs without a solver.

---

## Dead ends, recorded so they are not repeated

**Binary packability is the wrong training label.** It is false almost
everywhere: growing outwards from the only network known to pack reached a
frontier of three. `tools/oracle_dataset.py --mode capacity` labels a network
with the power it can host instead, which every network has.

**Fixing the pole colours by construction did not raise the generator's yield.**
Drawing each chain's colour pattern from the 30 admissible splits and moving
poles only within their own class makes the colour cut an invariant of the
search. Yield was unchanged at 22 networks per 4000 steps, which locates the
remaining barrier in the reach and winding terms. Worth knowing; not worth
redoing.

**Maximising is the wrong way to label capacity, twice measured.** 160
concurrent single-worker maximise solves at 10 s produced 1443 UNKNOWN and no
figure; 56 concurrent at 25 s produced 6001 rows of zero. The optimiser needs
real CPU per solve to find any incumbent. `--mode ladder` binary-searches over
DECISION solves instead - "can this network host exactly N panels?" - which is
the model the oracle already uses, settles in hundredths of a second, and
carries a proof at every step. It returns graded labels where maximise returned
nothing: 173-184 panels, 7266-7728 kW, over networks whose cell wants 198.

**160 concurrent single-worker solves on 12 threads return nothing.** A
capacity-labelling run at that width produced 1443 `UNKNOWN` and zero usable
figures in 10 s per solve.

> **Correction, made later the same day.** These runs were sized against a
> reading of `nproc` on the compute server that said 171. The machine is an
> i7-8700K: 6 cores, 12 threads. Every "wide" run on it was therefore four to
> thirteen times oversubscribed, and the timeouts they produced say more about
> that than about the models. The local machine - a Ryzen 9 9950X3D, 16 cores
> and 32 threads - is the larger of the two by a factor of nearly three, and
> is where CPU-bound work belongs. Load average on the server during the
> legendary hunt was 49 against 12 threads. At 20 concurrent and 25 s per solve, 35 of 41 rows
carry a real capacity. The maximise model needs real CPU per solve; the decision
model does not.

**Two guesses at the missing condition, both refuted.** Twelve of twenty
refused networks were presolve `INFEASIBLE` in under 0.1 s with no uncoverable
tile, so something cheap is being seen that this project cannot state. Two
hypotheses were tested and neither survives:

* *Free-region sizes.* If the network cut the free area into pieces, each piece
  would have to have a size expressible as `9a + 4b`. Measured over 40 refuted
  networks: every free area is a single connected region of exactly 2454 tiles.
  Nothing there.
* *Forced per-colour panel counts.* The colour system does not merely admit some
  `(a,b,c,d)` - it determines it uniquely, so a board that cannot supply that
  many legal panel anchors of some colour is refuted. Measured: the requirement
  is about 50 anchors per colour against roughly 570 available, and networks
  that pack are indistinguishable from networks that do not. Nowhere near
  binding.

Asking CP-SAT directly does not work either: gating each tile's constraint on an
assumption literal so that
`sufficient_assumptions_for_infeasibility` can name the conflict destroys the
propagation that found it, and the model that was INFEASIBLE in 0.03 s becomes
UNKNOWN in 60 s.

**Sampling without the cheap filter wastes the whole run.** A span-4 walk spent
58 558 of 60 001 solver slots on networks a condition already refutes. Use
`--valid-only`.

---

## Where it stands, and what to do next

The pipeline is end to end and every stage is measured:

```text
GPU SLS  ->  exact CPU conditions  ->  CNN ranking  ->  CP-SAT oracle (proof)
```

The CNN is trained and the code path is validated, but on ~100 rows, which means
nothing statistically. A labelling run for it was still going when this was
written.

1. **Train the CNN properly** once the server run has a few thousand rows, then
   rank a GPU pool and oracle-check the top of the ranking against the bottom.
   That comparison is the experiment that says whether the surrogate has learned
   anything the conditions do not already state.

2. **Enumerate the neighbourhood exhaustively rather than sampling it.** Seeded
   annealing was tried and does not work, for the reason above. The
   neighbourhood of a packable network is small enough to enumerate outright -
   every single-distributor move within a few tiles is a few hundred candidates,
   the cheap conditions cut that to a handful, and the oracle settles each in
   0.03 s. That is a breadth-first search of the packable set rather than a
   random walk across the valid one.

3. **Find what presolve sees.** Twelve of twenty refused networks were
   `INFEASIBLE` in under 0.1 s with no uncoverable tile. There is a cheap
   contradiction there that nothing in `docs/18` states. Finding it would be
   worth more than any amount of search.

4. **Check whether the 8358 cell behaves the same.** Every measurement here is
   for the (198p, 5s) cell. The 8358 tile has a different composition and its
   own network; whether packability is as sparse around it is unknown.
