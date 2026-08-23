# 15. Status and resume point

Where the work stands, what is proven, what is open, and what to do next.
Written so the project can be picked up cold.

## 15.1 Headline results

| run | grid | quality | power | kW/tile | status |
| --- | --- | --- | --- | --- | --- |
| original project | 50x50 | normal | 8 316 kW | 3.3264 | published reference |
| `normal_50` | 50x50 | normal | — | — | reproduces the original model exactly (tested) |
| `legendary_50` | 50x50 | legendary | 24 885 kW | 9.9540 | equals the arithmetic maximum |
| **`legendary_50_temp_robo`** | **50x50** | **legendary** | **24 990 kW** | **9.9960** | **best confirmed** |
| `legendary_50_mixed` | 50x50 | legendary | — | — | INFEASIBLE, hypothesis refuted |
| `legendary_100_temp_robo` | 100x100 | legendary | 96 600 kW | 9.6600 | abandoned, see 15.3 |

**The tile to build is `legendary_50_temp_robo`**: 238 legendary solar panels,
80 legendary accumulators, 10 legendary medium poles, one central legendary
roboport. 24 990 kW, **3.00x** the original 8 316 kW tile.

Artefacts: `results/legendary_50_temp_robo.{json,txt,log}`, rendered in
`docs/images/legendary_50_temp_robo.png`.

The `legendary_50` blueprint (24 885 kW, roboport kept permanently) is in
`results/legendary_50.txt` and has been **verified in game** — it tiles, and
every building is powered without a neighbour present.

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
* **The minimum network is 10 poles**, proven by exhaustive set cover. Nine
  would suffice on area alone, but no 9-pole cover avoids the roboport.
* **25 000 kW is the hard ceiling** for a 50x50 with the roboport credited.
  Exceeding it needs `p>=239, a>=81`, which leaves at most 9 network tiles;
  a 9-tile network must be 9 pure poles (substations are worse per tile), and
  9 poles avoiding the roboport do not exist.
* **The colour rule survives into legendary.** With
  `c(i,j) = 2*(i%2)+(j%2)`, an exact cover needs pole colour counts satisfying
  `m0-m3 = 0 (mod 3)` and `m1-m2 = 0 (mod 3)`. It is necessary, not sufficient.

## 15.3 What is open

1. **25 000 kW on the 50x50** — 239 panels + 80 accumulators. Proven to be the
   ceiling; no packing found. A 1 200 s feasibility run returned UNKNOWN
   (neither found nor refuted). This is the most valuable open question: it is
   worth exactly one more solar panel over the current best.
2. **The 100x100.** Arithmetic ceiling 100 380 kW versus 99 960 for four
   `legendary_50_temp_robo` tiles, so the upside is **+0.42%**. The run reached
   96 600 kW in 536 s and was stopped — still 3.5% short, bound stuck at
   102 052. An earlier attempt at the uncredited target (p=950) was proven
   **INFEASIBLE** in 23 s. Config is ready at
   `config/runs/legendary_100_temp_robo.toml`.
3. **The planet sweep has never been run.** All data is confirmed and the
   pipeline dry-runs clean for all six jobs (Nauvis / Vulcanus / Gleba x
   rare / all-legendary). Fulgora and Aquilo are excluded by request.
   `uv run factorio-solar sweep --seconds 900 --workers 28 -v`
4. **Stage-A search is not migrated.** The network is chosen by minimum set
   cover, which is optimal at legendary but **not** below it — the original
   hand-tuned normal-quality network is 30 tiles against the cover's 40. So
   non-legendary results are a lower bound.
5. **Remote offload.** No skill exists on either the WSL or Windows Claude
   install; grepping both for ssh/hostname/remote finds nothing. Needs a
   hostname and auth method before it can be written.

## 15.4 Things that were tried and did not work

Recorded so they are not retried blindly.

* **Warm-starting the 100x100** from four copies of the 50x50. The hint was
  provably valid (0 overlaps, 0 clashes, 9 980/10 000 tiles) but CP-SAT spent
  18 minutes on hint repair and produced **zero** incumbents. Dropping the hint
  produced 172 incumbents in 9 minutes. Do not hint a complete assignment over
  ~19k booleans.
* **Swapping one pole for a substation** to spend the 3 spare tiles. It cannot
  raise the ceiling (15.2), and the aligned-obstacle hypothesis — that a 2x2
  hole packs better than scattered 1x1 holes — was refuted: the first candidate
  network violated the colour rule, and a colour-legal one was proven
  **INFEASIBLE in 2.95 s**. Config kept as `legendary_50_mixed.toml`.
* **Optimising when a bound is already known.** Every time the arithmetic
  ceiling was computable, asking CP-SAT to *also* find it was slower and less
  informative than fixing the counts and asking "does this pack?".

## 15.5 Method that worked

Worth keeping when the work resumes:

1. **Compute the bound in exact arithmetic; let the solver answer only "does it
   pack?".** `Fraction` throughout means the integer objective is exact and the
   ceiling is trustworthy. A feasibility question resolved the 100x100 in 23 s
   where optimisation had produced nothing in 18 minutes.
2. **Use cheap necessary conditions as filters.** The colour rule killed a
   candidate network in microseconds that would otherwise have cost a packing
   search.
3. **Verify the artefact, not the intent.** Two real bugs — unpowered edge
   tiles and a pole inside the roboport — were both invisible in the model and
   obvious in the decoded blueprint. `results/*.txt` should be decoded and
   checked for overlaps, dark buildings and fixed-building collisions before
   anything is called done.
4. **Never let a game constant into code.** Everything is in
   `config/game_data.toml` with `verified`/`source`/`quote`, and the loader
   refuses unverified values. A test asserts every shipped run depends on zero
   of them.

## 15.6 Resuming

```bash
uv sync
uv run pytest -q                                     # 78 tests
uv run factorio-solar config config/runs/legendary_50_temp_robo.toml
uv run factorio-solar solve  config/runs/legendary_50_temp_robo.toml \
    --fix-panels 239 --fix-accumulators 80 --seconds 3600 --workers 28 -v
```

That last command is open question 1. If it returns a solution, the tile
improves to 25 000 kW and that is provably optimal; if INFEASIBLE, then
24 990 kW is optimal and the 50x50 is closed.
