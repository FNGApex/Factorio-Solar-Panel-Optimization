# Session — 2026-08-26, afternoon: the gradient, and how to move along it

The morning session ended with an invented standalone tile and an open question:
the project could *produce* a standalone tile but not *invent* one, because
4315 unseeded networks were all refuted and nothing told the search which of
them was close. This session found the missing signal, ported it, discovered
that having it is not enough, found out why, and ported the operator that does
move.

Nothing here reached a packable network from a cold start. The best penalty
went from 10.939 to 6.730 against a target of 0.

---

## 1. The author never hand-designed his network

The decisive fact, and it was in the upstream README the whole time:

> "This is the staged solver I used to find the 8316 permanent-roboport setup in
> the video." … it "uses seeds I generated with the other two solvers."

That solver is in this repository, under `legacy/staged_solver_highs.py` and
`legacy/staged_core/`, marked retired and imported by nothing.

His 24 shipped seeds (`legacy/staged_seeds/*.sol`) are **not** the answer. His
own penalty scores them 7.30 to 49.01 — never zero — and `presolve_refutes`
refutes all 24 in 0.9 s. Two independent measures agree they are unpackable
near-misses. Whatever the staged solver did, it did real work.

## 2. The gradient, ported and exact

`src/factorio_solar/penalty.py` is the fractional unsupported-cover LP: admit
ineligible placements at unit cost, require every free tile covered exactly once
and the counts exact, minimise the mass forced onto unpowered ground.

Validated against his implementation on the same networks:

```text
                       ours      his
author's network     0.0000     0.00
seed_00             16.0861   16.086
```

Four decimals. The difference is that his hard-codes `TARGET_SOLAR = 198`,
`TARGET_ACCUMULATORS = 168` and `GRID = 50` and has no model of quality or
planet, so **his chain can never serve another planet**; ours reads all of it
from the run config. That answers a question asked directly this session: an
end-to-end pipeline for any scenario cannot be built on his code, and does not
need to be.

One calibration bug worth recording. The lenient branch first scored his
packable network at 3.0 rather than 0, because it judged supply at the physical
extent. The torus rule needs the *wrapped* supply mask — his tile is powered
across the seam.

## 3. What the ranking showed

`tools/rank_penalty.py` over all 4315 unseeded networks, 1450 s at 30 workers:

| | value |
| --- | ---: |
| LP-infeasible — no fractional cover exists at all | **1556 of 4315, 36%** |
| best finite penalty | 10.939 |
| median | 37.326 |
| ours beating his *median* seed (10.68) | **0** |

A third of everything the annealer emits is hopeless before any oracle call, and
the best of 4315 only matches his median entry point. The penalty is now a
generation-time stage in `tools/run_pipeline.py`, so the hopeless are dropped and
the rest come out best-first.

## 4. Descent does not work, and that is a measurement

Having a gradient turned out not to be enough. Single-distributor neighbourhoods
of the best network:

| move span | valid neighbours | any improvement |
| ---: | ---: | --- |
| 1 | 20 / 200 | none |
| 2 | 5 / 200 | none |
| 3 | 7 / 200 | none |
| 6 | 1 / 200 | none |

At span 3, 68% fail placement reach and 27% break the one-network condition.
**The author's own packable network has 8 of 200 valid single-move neighbours.**
The feasible set is not a landscape to walk down; it is a needle-thin
combinatorial set in which almost every single move lands outside.

`tools/penalty_descent.py` is kept as the evidence for this, not as a tool.

## 5. What he used instead

`legacy/staged_core/network_highs.py::generate` never perturbs and hopes. It
composes destroy-and-repair, coordinated chain moves ("snake", "skew walk"),
whole-network translation — free by torus symmetry — and scores candidates with
`guidance_dual`, the LP dual.

`tools/destroy_repair.py` is the destroy-and-repair half, ported and generic.
Making it emit a *feasible* network took three corrections, each found by
measuring:

| repair version | valid repairs |
| --- | ---: |
| greedy on reach-gain, dual as a bonus | **0 / 40** |
| + last slot must close the reach hole | 0 / 60 |
| + wire connectivity as a HARD filter | **37 / 60** |

Connectivity as a *preference* is useless: disconnected candidates still win on
reach gain. And with it enforced, tearing out 2-4 distributors repairs 0 of 60
while 1-2 repairs 37, so the default is 1-2.

Then, for the first time from a cold start, the penalty moved:

```text
start 5: 11.9651 -> 9.4304 -> 8.7605 -> 8.5917 -> 8.4321 -> 6.7304
```

Stall points over the first five starts: 6.73, 7.92, 8.96, 9.29, 10.62. Every
start improves a few times and stops. **None reached zero.**

The run that reached 6.73 started at 11.97, the *worst* of its five. Starting
penalty does not predict final penalty, so ranking starts by penalty is the
wrong selection rule — which is exactly what his distance-separated basin
archive existed to avoid.

## 6. Throughput: three quarters of the machine was idle

The search is 99% LP (`repair()` 45 ms, `exact_conditions` 0.4 ms, LP 5560 ms).

* **Interior point, not simplex.** The LP is an exact cover and massively
  degenerate. On three real networks: `highs` 3.92 s, `highs-ds` 3.92 s,
  **`highs-ipm` 0.36 s**, identical values to four decimals.
* **Do not re-solve for the duals.** The accepted candidate's LP already made
  them; the main loop re-solved while 32 workers idled.
* **Do not run proposals in lockstep.** A fixed batch makes every core wait on
  the slowest repair, and repair cost varies because it retries until feasible.
  A rolling window of futures, refilled as each lands, keeps everyone busy.
* **Saturate both halves.** Annealing is GPU work, the LP is CPU work, and they
  share nothing. `tools/generate_loop.sh` keeps the card producing pools while
  the CPU searches; `--refill-dir` queues the best of each as extra starts,
  which also cures stalling.

Load average 12.9 of 32 -> **32.15**. GPU 0% -> **90-94%**. Time to first
improvement 950 s -> **37 s**.

---

## Where to pick this up

The overnight run is the next step, and the useful decision point is **2-3
hours in, not the full 18** — by then the stall-point distribution across 40-60
starts is the answer:

* a tail reaching below ~3 means more starts will eventually hit zero, so let it
  run;
* clustering at 5-7 means destroy-1-2 is exhausted and no amount of grinding
  helps.

If it clusters, the next port is the **snake / skew-walk** operator: move a
whole spacing-7 pole chain at once. That matters because the binding condition
is now the periodic certificate — one network *with the correct winding* — which
is topological. Random repair breaks it; a chain move preserves it by
construction. The spacing-7 chains are not decoration, they are the structure
his network is built from:

```text
pole chain, cols   2, 9, 16, 23, 30    gaps 7, 7, 7, 7
pole chain, rows  10, 17, 24           gaps 7, 7
substations       (21,12)-(21,30) and (21,30)-(39,30), exactly 18 apart
```

7 is the pole supply width and 18 the substation supply width, so these are
supply areas abutting edge to edge — a perturbed tessellation, not a random
point.

Second change worth making at the same time: select starts by **diversity**, not
by penalty, per §5 above.

## Repository state

`uv run pytest -q` -> 165 passed. `docs/20-network-generation-research.md` holds
the literature survey and the ranked proposals behind all of this.

One thing left alone deliberately: `.claude/settings.json` is deleted in the
working tree and that deletion was not made by this session. It carried the
`archive/` read barrier, so `archive/docs/16-original-methodology.md` — the
in-repo summary of the video transcript — may now be readable. It was not read
here.
