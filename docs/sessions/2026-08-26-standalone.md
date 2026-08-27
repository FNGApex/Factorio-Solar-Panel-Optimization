# Session handoff — 2026-08-26, 01:00

**Read this first if you are picking the work up.** It ended mid-investigation
with one server job running and one clear next experiment. The server job has
since been killed and its question retired (see the section below); the next
experiment still stands.

The short version: the project can invent networks from scratch, and tonight
found out that the tiles it invents are **tiled-only** — correct in a field,
three or four separate electric grids when pasted alone. The original author's
tiles are one grid either way. Closing that gap is tomorrow's job.

---

## ~~Still running — do not kill~~ — KILLED 2026-08-26 11:59

**Superseded.** The legendary 25 095 kW hunt was stopped by the user's
decision, and the 25 095 kW question is now closed as a curiosity rather than
open work. See `docs/15-status.md` §15.3 item 7 for the full record.

What it had reached when killed, after 46 487 s (12 h 55 m) on 10 workers:

```text
  [200/11557] 0 pack, 26 refuted, 174 undecided, 12016s
  [400/11557] 0 pack, 52 refuted, 348 undecided, 23647s
  [600/11557] 0 pack, 70 refuted, 530 undecided, 35168s
  [800/11557] 0 pack, 93 refuted, 707 undecided, 46487s
```

The prediction below — that the rate would rise sharply once the hardest-first
queue crossed into fresh candidates — was never tested. The rate stayed flat at
~58 s/network across all four checkpoints, which put the remaining 10 757
networks at roughly seven days of the compute server.

Why stopping was right, and it is not that the search failed: the **standalone**
form of 25 095 kW is already proven INFEASIBLE in 0.79 s, and standalone is the
form that ships. This run was the **tiled** form, so even a win would have
produced another tiled-only tile — the very defect this session opened — for
0.38% more power. Log preserved at
`~/factorio-solar/logs/hunt_overnight_killed.log`.

**Nothing is running locally.** The GPU pool run was killed deliberately; see
below.

---

## What tonight established

### 1. The 25 000 kW tile is standalone after all (user's finding)

Two entities hung below the tile box and were dark alone. They did not need a
neighbour or a re-solve — they needed to be drawn on the **other side of the
seam**. An entity at row 49 spanning 49..51 and the same entity at row −1
spanning −1..1 are the same entity on a torus; the solver had no reason to
prefer either because its power rule allowed wrapping.

```text
solar panel   anchor (49,41) -> (-1,41)
accumulator   anchor (49,39) -> (-1,39)
result        239/239 panels, 80/80 accumulators, 0 unpowered, verified in game
```

`tools/wrap_fix.py` does this mechanically. Documented in `docs/15-status.md`
§15.9.1, including that it is a **hand modification of a solver result**.

### 2. Our normal-quality tiles are tiled-only — this is the open defect

Measured at literal blueprint coordinates, on a single pasted copy:

| tile | buildings unpowered | electric grids |
| --- | ---: | ---: |
| author's 8316 | 0 | **1** |
| author's 8358 | 0 | **1** |
| our invented 8316 | 0 *(after `wrap_fix`)* | **3** |
| our invented 8358 | 0 *(after `wrap_fix`)* | **4** |

`wrap_fix` cures the unpowered buildings and **cannot** cure the split: that is
wire topology, not drawing. Stage A only ever required one network *on the
torus*, and the wires joining those groups cross the seam.

In a field our tiles are one grid and fully powered — the periodic certificate
guarantees it — so they are correct for their intended use and wrong as single
copies.

### 3. The scorer now knows the difference

`tools/gpu_stage_a.py --standalone` adds a second label-propagation pass over
the *physical* adjacency (no wrap) and penalises more than one grid.

Two dead ends worth not repeating:

* **Do not require reach without the wrap.** The first version zero-padded the
  power convolutions so every tile had to be servable from inside the box. The
  author's own tile scores **720** against that rule — it is wrong, because an
  edge tile is legitimately covered by a building that hangs outside the box
  and draws power from within. Reach and the winding certificate stay on the
  torus; only connectivity gains a physical form. With that split the author's
  tile scores **0.0**, which is the validation to check any change against.
* **Do not ask the standalone Stage B model about a torus-normalised network.**
  Standalone-ness depends on where the torus is cut, and our coordinates carry
  an arbitrary origin, so the question is malformed. It refused the author's own
  network. Solve on the torus, then fix the drawing.

---

## Tomorrow, in order

1. **Generate a standalone-capable pool.** The run that was killed:

   ```bash
   .venv-gpu/bin/python tools/gpu_stage_a.py \
       config/runs/nauvis_normal_permanent_target8316kw_stage-a.toml \
       --batch 12288 --steps 60000 --standalone --report 10000 \
       --out results/pool_8316_standalone.json
   ```

   ~75 minutes at 0.16M evaluations/s. **Keep the batch at or below 12288** —
   see the note on memory below. It explores 5 substations + 10 poles, the
   author's composition, because that is the one proven to admit a standalone
   tile. If it comes up empty, try 6 substations + 6 poles before concluding
   anything; composition mattered enormously last time.

2. **Screen and solve the survivors:**

   ```bash
   uv run python tools/oracle_dataset.py \
       config/runs/nauvis_normal_permanent_target8316kw_stage-a.toml \
       --networks results/pool_8316_standalone.json --head 2000 \
       --seconds 120 --workers 28 --out results/sa_labels.jsonl
   ```

3. **Verify any winner properly — both checks, not one.** Both checkers now
   live in the repository, promoted out of the scratchpad in 549f4f9:
   `tools/verify/standalone_power.py` (powered-entity count at literal
   coordinates) and `tools/verify/network_grids.py` (grid count at literal
   coordinates). A tile passes only if it reports 0 unpowered **and** 1 grid.
   Promote both into `tests/` once a tile passes; tonight's mistake was
   verifying one and claiming the other.

4. **Then, and only then, the upstream issue.** The draft was at
   `scratchpad/issue_draft.md`, hand-edited by the user and reviewed — **it is
   gone.** It was never committed and the scratchpad did not survive the
   machine's reboot on 2026-08-26. It has to be written again. What it said,
   for whoever rewrites it: it was correct apart from one thing, that section 2
   implied parity with the author's tiles, which is false while ours are
   tiled-only. Either land a standalone tile first or add the caveat. The user
   posts it, not the agent.

---

## Notes that will save an hour

**GPU memory.** The scorer is launch-latency bound, so batch size buys almost
no throughput and costs memory linearly:

```text
batch  4096   0.14M evals/s   2.6 GB
batch  8192   0.15M evals/s   5.1 GB
batch 12288   0.16M evals/s   7.7 GB
batch 24576  ~0.17M evals/s  ~15.4 GB  <- past the cliff
```

At 16 GB the WSL2 driver silently falls back to system RAM instead of failing,
and everything crawls while `nvidia-smi` still reads 100%. That is what
happened tonight.

**Hardware.** The local machine (Ryzen 9 9950X3D, 16 cores / 32 threads) is
nearly three times the compute server (i7-8700K, 6 cores / **12 threads**).
Size CP-SAT worker counts against 12 on the server. Earlier runs sized against a
misread `nproc` were 4–13x oversubscribed and produced timeouts that looked like
solver failures.

**Verification tools are easy to get wrong.** An early standalone checker gave
medium poles a 6x6 supply area instead of 7x7 and reported both of the author's
healthy tiles as broken — which led to arguing against the user's correct
in-game observation. Any checker must reproduce the in-game electric network
counts on a tile known to be good **before** it is used to judge anything.

**Solar panels and accumulators do show the unpowered icon.** They are not
silent about it, contrary to what was claimed mid-session.

---

## Repository state

Clean, `main` pushed, 154 tests passing. Blueprint strings now live on
factoriobin, not in git (`blueprints/README.md` is the index; the 25 000 kW and
24 885 kW links are live). The 24 990 kW tile was retired as superseded and its
config renamed to `nauvis_legendary_replaceable_25000kw.toml`, which is the
problem definition four test modules and §15.7 depend on.
