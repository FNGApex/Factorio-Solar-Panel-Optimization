# 3. Going multi-core (and GPU) without Gurobi

The original work used Gurobi's parallel branch-and-bound under a licence.
With open-source solvers only, the parallelism has to come from somewhere
else.

No open-source drop-in replacement for Gurobi's parallel B&B scales like it.
Parallelism comes instead from three other places, in this order of
payoff-per-effort:

| # | Route | Cores used | Effort | Expected payoff |
| --- | --- | --- | --- | --- |
| 1 | Application-level parallelism: racing seeds + static case-split decomposition | all, near-linear | low | large |
| 2 | Swap the packing/cover models to **CP-SAT** (OR-Tools) | all, genuinely | medium | large on Stage B |
| 3 | GPU-batch the two inner LPs and the feasibility oracle | GPU + all cores | medium–high | very large on the staged search |
| 4 | Parallel B&B engine (FiberSCIP/UG, CBC `-threads`) on the monolithic MILP | all, sublinear | low–medium | modest |

Model-level changes (§3.6) multiply whatever route is taken.

**Route 2 is done.** `src/factorio_solar/backends/cpsat.py` is the maintained
solver, and everything below about Stage B in CP-SAT describes what it now
implements. Routes 1, 3 and 4 remain designs, and every code sketch in them
targets the unmaintained `legacy/` tree.

---

## 3.0 First, the free win: stop asking HiGHS for threads

`legacy/solve_system_highs.py` and `legacy/solve_system_highs_stage_A.py` both set
`thread_count = 20` and pass it to HiGHS. HiGHS's MIP search is essentially
sequential; the `threads` option mainly affects the parallel dual simplex, and
in practice the speedup on models like these is well under 2x. Nineteen of
those twenty cores are close to idle.

Note that `legacy/staged_core/highs_evaluators.py:79` already knows this — it pins
every evaluator to `threads = 1` and gets its parallelism from having many
independent models in flight. That is the correct pattern for the whole repo.

**Action:** set `threads = 1` per solver process and spend the cores on
independent processes instead. Measure before and after on one fixed model to
establish a baseline.

---

## 3.1 Route 1 — application-level parallelism

### 1a. Racing (poor-man's concurrent MIP)

MIP solve times have enormous variance under seed/parameter perturbation.
Gurobi's "concurrent MIP" exploits this internally; the same effect is
available externally in about 20 lines. Run N processes on the *same* model
with different `random_seed` and a few perturbed options, take the first to
finish, kill the rest.

```python
# race_highs.py
import multiprocessing as mp, highspy, numpy as np

def _run(seed, q, model_arrays, options):
    h = highspy.Highs()
    h.setOptionValue("threads", 1)
    h.setOptionValue("random_seed", seed)
    for k, v in options.items():
        h.setOptionValue(k, v)
    # ... passModel(model_arrays); h.run()
    q.put((seed, h.getObjectiveValue(), np.asarray(h.getSolution().col_value)))

def race(model_arrays, seeds=range(16), variants=None):
    q = mp.Queue()
    procs = [mp.Process(target=_run, args=(s, q, model_arrays, (variants or {}).get(s, {})))
             for s in seeds]
    for p in procs: p.start()
    result = q.get()                      # first finisher wins
    for p in procs: p.terminate()
    return result
```

Vary alongside the seed: `mip_heuristic_effort` (0.05 vs 0.5), `presolve`
on/off, `mip_rel_gap`, and above all the *formulation* (dense-coverage vs
prefix-coverage, §3.6). A portfolio of formulations beats a portfolio of seeds
on one formulation.

Expected: 2–5x wall-clock on hard instances. It never loses to a single run.

### 1b. Static case-split decomposition — the one this problem is built for

This model has an exhaustive, *disjoint* case split that no solver finds on its
own, and each case is tighter than the parent:

| Split dimension | Cases | Source |
| --- | --- | --- |
| Medium-pole total | 6 (`2, 5, 6, 9, 10, 14`) | `allowed_medium_totals` |
| Color pattern given a total | 30 for M=10 | `MEDIUM_COLOR_PATTERNS_10` |
| Substation count | small range (5 for the target) | |
| Seam bridge position | `grid` per axis | `use_substation_bridge_tileability` |
| Root substation position | reduced by symmetry | |

> Note: the two constructors named in this section, and
> `construct_prefix_coverage_system` in §3.6, were unreachable dead code and
> were removed in the fork's cleanup — recorded in the archived
> `09-known-issues.md`. The recipes below are still valid
> as *designs*; recover the constructors from git history, or apply the same
> idea to the CP-SAT model in `src/factorio_solar/backends/cpsat.py`.

Fixing the color pattern alone turns
`construct_matrix_coverage_connectivity_ensured_variable_root_color_target`
from "one MILP with a 30-way disjunction encoded by selector binaries" into
**30 independent MILPs with four extra equality rows each** — no selectors, a
tighter relaxation, and perfect parallelism. Combined with substation count
that is hundreds of independent subproblems for a work queue.

```python
from concurrent.futures import ProcessPoolExecutor
from coverage_objectives import MEDIUM_COLOR_PATTERNS_10
import objectives

def solve_case(pattern):
    arrays = objectives.construct_matrix_coverage_connectivity_ensured_fixed_root_color_target(
        50, roboport_substitution_factor=0, min_power=8316.0)
    arrays = pin_color_pattern(arrays, pattern)   # 4 equality rows, no selectors
    return solve_with_highs(arrays, threads=1)

with ProcessPoolExecutor(max_workers=32) as pool:
    for result in pool.map(solve_case, MEDIUM_COLOR_PATTERNS_10):
        ...
```

This is what Gurobi's parallel B&B does implicitly and worse: it has to
*discover* that the color pattern is the right thing to branch on, which is
known a priori here.

Two properties make this safe: the cases are **exhaustive** (every feasible
layout has some color pattern, and the archived `02-model.md` §2.7 proves only these are completable) and
**disjoint** (patterns are mutually exclusive), so the best case-optimum is the
global optimum, and infeasibility of all cases is a genuine infeasibility
proof.

### 1c. The staged search is already this

`legacy/staged_solver_highs.py` is a population search with a
`ProcessPoolExecutor` for proposal generation and two thread pools for
evaluation. It needs no licence, and its `--workers` flag (1–32) is the
multi-core answer for the 8316 hunt in that tree. Routes 2 and 3 make its inner
loop faster rather than replacing it.

---

## 3.2 Route 2 — CP-SAT for the packing and cover models (implemented)

[OR-Tools CP-SAT](https://developers.google.com/optimization/cp) is Apache-2.0
and is the one open-source solver that is *genuinely* multi-core: it runs a
portfolio of differently-configured workers (CDCL search, LP-assisted,
feasibility pump, several LNS workers) that share learned clauses and bounds.
`num_workers = 16` is a real 16-core solve, not a 1.3x simplex speedup.

It is also, structurally, the right tool for this problem:

- Every variable except `z` is binary.
- The core constraint is exact cover / packing — `AddExactlyOne` /
  `AddAtMostOne` per tile, which CP-SAT handles natively and propagates hard.
- The lower-rank connectivity rows (archived `02-model.md` §2.5) are **pure clauses**:
  `node_j → (parent_1 ∨ parent_2 ∨ …)`. In a MILP that is a weak
  big-M-free inequality the LP barely sees; in CP-SAT it is a clause that
  unit-propagates.
- The objective is integral after one rescaling (below).

### The objective is exactly integral

```
z = min(60 · 0.70 · S,  (5000/420/0.24) · (A + f·R))
  = min(42 · S,  (3125/63) · (A + f·R))
```

Multiply by 63:

```
63·z = min(2646·S, 3125·(A + f·R))
```

Both coefficients are integers, so CP-SAT can maximize `Z = 63·z` exactly and
report `Z/63` kW. No continuous variables anywhere in the model.

### Stage B on a fixed network, in CP-SAT

The sketch below is the design that `backends/cpsat.py` implements. The
shipped version generalises it: quality-aware coefficients from the config, a
joint model that searches the distributor positions as variables
(`build_joint`), optional colour-balance cuts, and a `--relax-network` mode
that drops the network and the power rule to isolate the packing question.

```python
from ortools.sat.python import cp_model
import numpy as np

GRID = 50

def stage_b_cpsat(substations, medium_poles, robo_root=(23, 23),
                  roboport_substitution=0, exact_cover=False,
                  workers=16, seconds=600.0, hint=None):
    def footprint(root, size):
        r, c = root
        return [((r + dr) % GRID) * GRID + ((c + dc) % GRID)
                for dr in range(size) for dc in range(size)]

    blocked = set()
    for s in substations:   blocked |= set(footprint(s, 2))
    for p in medium_poles:  blocked |= set(footprint(p, 1))
    blocked |= set(footprint(robo_root, 4))

    powered = set()
    for s in substations:                      # 18x18 supply, wrapped
        r, c = s
        powered |= {((r - 8 + i) % GRID) * GRID + ((c - 8 + j) % GRID)
                    for i in range(18) for j in range(18)}
    for p in medium_poles:                     # 7x7 supply, wrapped
        r, c = p
        powered |= {((r - 3 + i) % GRID) * GRID + ((c - 3 + j) % GRID)
                    for i in range(7) for j in range(7)}

    model = cp_model.CpModel()
    covers = [[] for _ in range(GRID * GRID)]
    solar, accum = {}, {}

    # Presolve in Python: a root exists only if it fits AND is powered.
    for kind, size, bag in (("s", 3, solar), ("a", 2, accum)):
        for root in range(GRID * GRID):
            tiles = footprint(divmod(root, GRID), size)
            if any(t in blocked for t in tiles):        continue
            if not any(t in powered for t in tiles):    continue
            var = model.NewBoolVar(f"{kind}{root}")
            bag[root] = var
            for t in tiles:
                covers[t].append(var)

    for tile in range(GRID * GRID):
        if tile in blocked:
            continue
        if exact_cover:
            model.AddExactlyOne(covers[tile])
        elif covers[tile]:
            model.AddAtMostOne(covers[tile])

    S = sum(solar.values())
    A = sum(accum.values()) + roboport_substitution      # R = 1
    Z = model.NewIntVar(0, 63 * 20_000, "Z")             # Z = 63 * power
    model.Add(Z <= 2646 * S)
    model.Add(Z <= 3125 * A)
    model.Maximize(Z)

    if hint:                                             # warm start
        for root, var in solar.items():
            model.AddHint(var, int(root in hint["solar"]))
        for root, var in accum.items():
            model.AddHint(var, int(root in hint["accumulators"]))

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = workers
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.log_search_progress = True
    status = solver.Solve(model)
    return status, solver.Value(Z) / 63.0, solver
```

Two consequences. First, the Python-side eligibility filter deletes most roots
before the solver sees them — the MILP version carries all 2500 columns per
type plus a full coverage block to express the same thing. Second, with
`exact_cover=True` and the counts pinned, this becomes a pure feasibility
question, which is CP-SAT's strongest case and a direct replacement for
`ExactTargetPackingHighs`. `solve --exact-cover --fix-panels N
--fix-accumulators N` is that question in the maintained CLI.

### Stage A in CP-SAT

Same treatment: substation/pole booleans, the 5x5 floor-coverage rows as
`AddBoolOr`, the connectivity rows as clauses, the color equations as linear
constraints over the four color sums. `build_joint` already does the first part
for a fixed distributor budget — positions are variables, footprints compete
for floor, and a placement implies a distributor that reaches it. The awkward
part is **periodic tileability**, which the staged search verifies with a
winding certificate rather than a constraint (archived
`07-staged-search.md` §7.2). Two options: keep the
fixed-corner bridges (a handful of fixed booleans), or solve without the
periodicity constraint and reject in a lazy loop — solve, check the
certificate, add a no-good clause forbidding that object set, repeat.

### Honest limitations

CP-SAT's weakness is models whose strength comes from a strong LP relaxation
with fractional structure. The *power bound* LP inside the staged search is
exactly that and should stay in HiGHS. CP-SAT suits the combinatorial parts
(exact cover, packing, feasibility); HiGHS suits the polyhedral parts (LP
bounds, ranking). CP-SAT is CPU-only; there is no GPU version.

CP-SAT also reasons poorly about mod-3 structure, which is why the colour
balances are stated explicitly as redundant constraints rather than left to be
derived (`--colour-cuts`, see
[05-legendary-geometry.md](05-legendary-geometry.md) §5.4).

---

## 3.3 Route 3 — GPU

Hand-optimisation pays off here, in one specific place. Expectations first:

> There is no open-source (and effectively no commercial) GPU branch-and-bound
> that will prove optimality of these MILPs. GPUs buy **throughput** —
> filtering, scoring, relaxations, heuristics — not proofs.

Throughput is precisely what the staged search is limited by.

### 3a. The key observation: the inner loops are batchable

Both inner scores in `legacy/staged_core/highs_evaluators.py` reuse **one fixed
sparse matrix** across every candidate; only bounds/costs change:

| Model | Columns | Rows | Nonzeros | What varies per candidate |
| --- | --- | --- | --- | --- |
| Stage-B power LP | 12 501 | ~7 504 | ~10^6 | 5 000 column bounds (the network) |
| Cover-penalty LP | 5 000 | 2 502 | ~37 500 | RHS (free tiles) + costs (eligibility) |

That structure — same `A`, many right-hand sides — is the textbook case for a
first-order method on GPU, because the per-iteration work becomes a **sparse
matrix × dense matrix** product (`SpMM`) instead of a matrix-vector product.
One PDHG/PDLP iteration for 4096 candidates at once costs barely more than for
one.

The penalty LP in particular is tiny (37.5k nonzeros). Batching 10^5 of them on
a GPU is unremarkable work.

```python
# Sketch: batched PDHG for the cover-penalty LP. cupy or torch both work.
import cupy as cp
from cupyx.scipy.sparse import csr_matrix

A = csr_matrix(PACKING_MATRIX)            # (2502, 5000), shared by all candidates
tau, sigma = step_sizes(A)                # 1/||A||, standard PDHG choice

def batched_penalty(costs, rhs, iters=1500):
    """costs: (n_cand, 5000)   rhs: (n_cand, 2502)   -> (n_cand,) objectives"""
    x  = cp.zeros_like(costs)             # primal, box [0,1]
    y  = cp.zeros_like(rhs)               # dual
    xb = x.copy()
    for _ in range(iters):
        y  = y + sigma * (A @ xb.T).T - sigma * rhs
        xn = cp.clip(x - tau * (costs + (A.T @ y.T).T), 0.0, 1.0)
        xb = 2.0 * xn - x
        x  = xn
    return cp.einsum("ij,ij->i", costs, x)
```

Accuracy caveat: PDHG converges to moderate accuracy quickly and to high
accuracy slowly. That is acceptable here, because both scores *rank and steer*
rather than certify — the gate is `ExactTargetPackingHighs`. Hence the
architecture:

```
GPU screen (approximate, 10^5–10^6 candidates/s)
   → CPU exact re-score of the top K with HiGHS (unchanged code)
      → CP-SAT / HiGHS binary exact-cover verification of the survivors
```

Only the first stage is new; stages 2 and 3 already exist in `legacy/`.

As an alternative to a hand-written PDHG loop, **NVIDIA cuOpt** (Apache-2.0)
ships a GPU PDLP LP solver and GPU MIP heuristics with a Python API. It targets
one large problem at a time rather than a batch of small ones, so it fits the
*monolithic* A+B LP relaxation better than the inner loop.

### 3b. The feasibility oracle — the best GPU target in the repo

`FreePeriodicOracle.diagnose` is called on **every proposal** and is the
throughput ceiling of the search. Today it is Python big-integer bitmask work,
one candidate at a time.

The whole check is bit-parallel by construction:

| Check | Operation |
| --- | --- |
| floor coverage | OR 15 precomputed masks, popcount == 2500 |
| physical overlap | popcount(OR of footprints) == 30 (5·4 + 10·1) |
| roboport clearance | AND with central mask == 0 |
| roboport powered | AND of electric union with central mask != 0 |
| color defect | 10 table lookups + two mod-3 tests |

Represent a 2500-bit mask as `uint64[40]` and a batch as `(B, 40)`:

```python
import cupy as cp

SUB_FLOOR = cp.asarray(sub_floor_masks)   # (2500, 40) uint64, 800 KB
MED_FLOOR = cp.asarray(med_floor_masks)
FULL      = cp.asarray(full_board_mask)   # (40,) uint64

def batch_floor_holes(sub_idx, med_idx):      # (B,5), (B,10) int32
    u  = cp.bitwise_or.reduce(SUB_FLOOR[sub_idx], axis=1)   # (B, 40)
    u |= cp.bitwise_or.reduce(MED_FLOOR[med_idx], axis=1)
    return popcount64(FULL & ~u).sum(axis=1)                # (B,)  0 == feasible
```

The only branchy part is the graph certificate — connectivity, winding rank,
lattice index. That is 15 nodes and 105 pairs; the pairwise wire-range test
vectorizes trivially, and the union-find/winding part can either run as
fixed-iteration label propagation on GPU or simply run on the CPU for the
handful of candidates that survive the mask filter. Filter on GPU, certify on
CPU.

Realistic expectation: the mask stage goes from ~10^4/s/core to ~10^7–10^8/s,
three to four orders of magnitude more candidates per second. The LP scores
then become the bottleneck, which §3.3a addresses.

### 3c. Everything here is a torus convolution

`legacy/support/utilities.block_indices(k, n, m)` is a box window, so *every*
coverage quantity in this problem is a **2-D circular convolution with a box
kernel**:

| Quantity | Kernel |
| --- | --- |
| substation supply | 18x18 box |
| medium supply | 7x7 box |
| solar footprint | 3x3 box |
| accumulator footprint | 2x2 box |
| 5x5 floor test | 5x5 box |

On GPU that means coverage maps for a whole batch of networks are one
`conv2d` with `padding_mode='circular'` (torch) or one FFT multiply — and box
kernels are separable, so it is two 1-D passes or a pair of wrapped prefix
sums. Building `M1`/`M2`/`M3`/`M4` becomes a few milliseconds instead of the
current dense `Cs @ E_sub.T` products, and any "how many roots does this
network kill" score is a convolution plus a threshold.

This also gives a cheap **GPU surrogate for the LP bound**: convolve to get
the powered mask, count eligible panel and accumulator roots, and take
`min(42·S_max, 49.6·A_max)` as an optimistic bound. It is weaker than the LP
but costs microseconds, so it can pre-filter before the batched PDHG stage.

### 3d. GPU local search over the 30-integer state

The staged search's state is 30 small integers and its acceptance test is a
bitmask check. That is an ideal shape for a GPU population method — thousands
of parallel destroy/repair chains or a parallel-tempering sweep, all resident
on the device, with the CPU only handling the exact evaluations of survivors.
This is the most speculative item here and the one with the highest ceiling; it
is also a genuine rewrite of `CoordinateDestroyRepair`, whose geometry
heuristics (archived `07-staged-search.md` §7.4) encode a lot of hard-won knowledge that would need porting
carefully rather than reimplementing from scratch.

---

## 3.4 Route 4 — a single parallel B&B

For the case of "solve this one MILP on 32 cores and prove it".

| Engine | Licence | Parallelism | Notes |
| --- | --- | --- | --- |
| **FiberSCIP** (UG + SCIP) | Apache-2.0 | shared-memory parallel B&B, automatic racing ramp-up | closest open-source analogue to a parallel commercial solver; needs building UG against SCIP |
| **ParaSCIP** (UG + MPI) | Apache-2.0 | distributed across nodes | for clusters |
| **SCIP** alone | Apache-2.0 (since 8.0.3) | sequential | much stronger than CBC; excellent presolve/cuts; `PySCIPOpt` bindings; supports custom branching rules and lazy constraints |
| **CBC** | EPL | `-threads N` parallel B&B | scales poorly past ~4–8 threads |
| **HiGHS** | MIT | largely sequential MIP | best single-thread open-source MIP; keep it as the LP engine |

SCIP is the only one of these with a comfortable API for **lazy constraints**,
which matters for adding tileability or connectivity cuts on demand instead of
materializing `2·dd` connectivity rows up front.

Expect FiberSCIP to give useful but sublinear scaling — perhaps 3–8x on 32
cores on models like these, dominated by the racing ramp-up phase. Compare that
honestly against Route 1b, which gives near-linear scaling on the same hardware
because the split is exhaustive and disjoint by construction.

---

## 3.5 Recommended sequence

1. **Baseline.** Pick one fixed Stage-B instance and one Stage-A instance.
   Record time-to-first-incumbent and time-to-gap-5% for HiGHS at `threads=1`
   and `threads=20`. Everything below is measured against this. (30 minutes.)
2. **Set `threads = 1`, add the racing harness** (§3.1a). Free 2–5x.
3. **Add the color-pattern case split** (§3.1b) for the A+B target model.
   Near-linear scaling, and each subproblem is tighter than the parent.
4. **Port Stage B to CP-SAT** (§3.2). **Done** — `backends/cpsat.py`. Racing
   it against HiGHS per instance class remains possible; the two are
   complementary and the racing harness can run both.
5. **GPU-batch the oracle** (§3.3b). This is the highest-value single change
   to the staged search and it does not touch any solver.
6. **GPU-batch the penalty LP** (§3.3a), keeping HiGHS for exact re-scoring of
   the shortlist.
7. Only then consider FiberSCIP (§3.4) or a GPU local search (§3.3d).

Steps 2–3 are days. Steps 5–6 are weeks. Step 7 is a project.

---

## 3.6 Model changes that multiply any of the above

These help every route and some are already half-built in the repo.

**Sparsify the coverage block.** `M1 = clip(Cs @ E_sub.T, 0, 1)` produces
roughly 400 nonzeros per solar root — order 10^6 nonzeros for the block. The
prefix-sum formulation in `construct_prefix_coverage_system` expresses the same
constraint with **4 nonzeros per rectangle** (16 with torus wrapping), a 20–50x
reduction, at the cost of `dd` extra columns. The integer feasible set and the
LP relaxation are identical; only the encoding changes. That constructor was marked as possibly broken and has
been removed (archived `09-known-issues.md` §9.5); restoring it is the highest-leverage model change
available for the `legacy/` routes, because every LP in every route gets
faster.

**Break the translation symmetry.** On a torus every solution has 2500
translates, plus reflections. B&B explores them all unless told not to. The
fixed corner substations break some of it; an explicit canonical-form
constraint (lexicographic minimality of the network index set, or pinning one
object to a fundamental domain) breaks much more. CP-SAT also has
`symmetry_level`, but a hand-supplied canonicalization beats automatic
detection here because the symmetry group is known exactly.

**Warm-start with care.** `legacy/staged_seeds/` and any previous run's
`best_*.sol` are valid incumbents. HiGHS via `highspy` accepts a MIP start;
CP-SAT accepts hints, exposed as `solve --hint SOLUTION.JSON`. A good incumbent
turns an optimality run into a bounding run. `legacy/support/utilities.validate_warm_start`
checks one first. Note the counter-example in
[08-status.md](08-status.md) §8.5: a *complete* hint over ~19k booleans made
CP-SAT grind on hint repair and produce zero incumbents.

**Tighten with the counting arguments already proved.** The color residue
`M ≡ -9·N_solar (mod 4)`, the mod-3 pattern characterization, and the area
identity `9S + 4A + 16R + 4N_sub + N_med = 2500` are all valid cuts. Archived `05-stage-b-objectives.md` §5.7
already adds three of them as "redundant strengthening rows" and explains why:
they expose consequences the LP would otherwise have to derive from thousands
of rows. Add more of them, everywhere.

**Solve the right question.** `min_power` as a lower bound on `z` turns
optimization into feasibility, and feasibility problems parallelize better: any
worker that finds a solution ends the search, with no bound synchronization.
Binary-search on `min_power` across processes, each worker testing a different
target, and the racing structure yields the optimum with near-linear scaling.
The maintained CLI does the fixed-count version of this with `--fix-panels` /
`--fix-accumulators`.
