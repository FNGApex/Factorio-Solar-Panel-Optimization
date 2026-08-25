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

Two scans on the 171-core server, short cut-rounds, the configuration the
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
2 tiles, 400 samples:

| outcome | count |
| --- | ---: |
| refuted by a cheap condition before any solve | 366 |
| reached the oracle | 35 |
| **packed** | **17** |
| proved infeasible | 18 |

Roughly **half** of the neighbours that satisfy every condition we can state
actually pack — against **none** of 60 networks drawn from the whole board.

Two genuinely new packable networks fell out of it, both moving the pole at
(6,30) to (8,30) or (4,30). Growing outwards from those reached a frontier of
three and stopped, so the packable set around the legacy tile is small but not a
single point.

**Read this as: the conditions are nearly sufficient locally, and the space is
globally sparse.** The missing structure is global. A generator that samples the
whole board is looking for a needle; one that walks the packable manifold is
not.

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

**160 concurrent single-worker solves on 171 cores return nothing.** A
capacity-labelling run at that width produced 1443 `UNKNOWN` and zero usable
figures in 10 s per solve. At 20 concurrent and 25 s per solve, 35 of 41 rows
carry a real capacity. The maximise model needs real CPU per solve; the decision
model does not.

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

2. **Seed the search from packable networks instead of from noise.** This is the
   direct consequence of the walk measurement and is probably worth more than
   any refinement of the scorer: initialise chains from known packable networks
   and let them wander, rather than annealing from random boards.

3. **Find what presolve sees.** Twelve of twenty refused networks were
   `INFEASIBLE` in under 0.1 s with no uncoverable tile. There is a cheap
   contradiction there that nothing in `docs/18` states. Finding it would be
   worth more than any amount of search.

4. **Check whether the 8358 cell behaves the same.** Every measurement here is
   for the (198p, 5s) cell. The 8358 tile has a different composition and its
   own network; whether packability is as sparse around it is unknown.
