# Session record — 2026-08-25 (afternoon)

Follow-up to [`2026-08-25-stage-a.md`](2026-08-25-stage-a.md). That handoff
listed four next actions; this session closed items 2, 3 and 4 and left item 1 —
the necessary-vs-sufficient gap in Stage A — untouched. It remains the blocker.

This is a session record, not reference documentation. The durable parts were
promoted into [`../13-architecture.md`](../13-architecture.md) §13.4 and §13.5
and into the two configs' own comments.

---

## Item 2 — the test suite, re-run and now logged

The handoff warned that the last green run (116 tests) predated the hop-indexed
connectivity change to `network.py`, so nothing had validated it.

```text
uv run pytest -q   ->   116 passed in 23.88s
```

The change was clean. The suite was then extended to 131 tests (see item 4) and
re-run green.

**The suite's state is now recorded in the root README** rather than left
implicit in a push. It had been run at yesterday's push but never written down,
which is exactly how the handoff came to carry a stale warning about it.

## Item 3 — the connectivity encoding, decided and wired

**Decision: keep the hop-indexed encoding, default it off, and make the config
file the only place the choice is made.**

The probe result stands — depth 8 over 4959 candidates is 34.9M clause literals
and CP-SAT found no feasible point in 3600 s at 32 workers, never paging. But
what that refutes is the *candidate density*, not the encoding: hop-BFS depth
admits the real 8316 network from every possible root, where a static rank does
not. It is worth keeping for the pruned models the handoff's "Future
architecture" section describes.

Before this session `max_depth` was reachable only by calling
`iter_placement_covers` from Python. `build()`'s chart-cell branch never passed
it, so it fell back to `0` and a TOML naming the key was **silently ignored**.

Wired through all three `mode = "reach"` branches — chart cell, bare budget, and
`sweep_placement_cover`, which now forwards it to every composition it tries.
Four tests pin the wiring, and they patch the entry points rather than solving,
because the failure mode is silence: a key that never leaves `build()` reads as
configured and changes nothing.

`config/runs/nauvis_normal_permanent_target8316kw_stage-a.toml` also had `corners = true`, which the
handoff's mistake #3 calls out: the three forced corner substations come from
the legacy tileability shortcut, the decoded 8316 network carries **none** of
them, so forcing them searches a space that cannot contain the target. Flipped
to `false`, with the evidence in the comment.

## Item 4 — the baseline config, fixed

`config/runs/nauvis_normal_permanent_8316kw.toml` documented itself as the regression baseline and
could not build its network:

```text
NetworkError: pitch 25 leaves a 7-tile unpowered gap between substation supply
areas, and a 2x2 building fits entirely inside it (supply area 18);
use pitch <= 19
```

A substation lattice was never going to work here, and it is worth writing down
why so nobody tries to repair the pitch:

| constraint | limit |
| --- | --- |
| `_lattice` requires the pitch to divide the axis | 50 -> 1, 2, 5, 10, 25, 50 |
| gap must be smaller than the 2x2 accumulator | pitch <= 19 |
| pitch must not exceed substation wire reach | pitch <= 18 |

Only pitch 10 survives: 25 substations, **100 tiles**, against the original
network's 30. `mode = "cover"` was measured as the alternative — 10 substations,
40 tiles, 0.6 s — but 40 tiles cannot host 198 panels and 168 accumulators, so
the baseline's power would have landed below the 8316 kW the file claims to
reproduce.

The file now carries the original tile's **own** network explicitly, decoded
from the published blueprint and re-verified this session:

```text
torus cover   2500/2500   overlaps 0
substations   (5,38) (21,12) (21,30) (38,8) (39,30)
medium poles  (5,2) (5,9) (5,16) (6,23) (6,30) (10,46) (17,46) (24,46) (31,44) (40,44)
network tiles 30
```

That makes the baseline deterministic and end-to-end. Run this session to
confirm it, rather than inferred from the earlier Stage B measurement:

```text
uv run python -m factorio_solar.cli solve config/runs/nauvis_normal_permanent_8316kw.toml \
    --workers 24 --seconds 900 --output results/baseline/nauvis_normal_permanent_8316kw.json

status        OPTIMAL (proven optimal)
power         8316.0000 kW (3.3264 kW/tile)
solar panels  198      accumulators  168
substations   5        medium poles  10      roboports 1
tiles used    2500/2500  EXACT COVER
solve time    337.61s   (24 workers)
```

So the file now does what its first line claims: it reproduces the original
result **and proves it optimal**, which the original author never established.

**Why no test caught it.** The tests that load this config only read
`config.power`; none of them reached `network.build()`. The suite now
parametrises over every file in `config/runs/` and builds each one's network,
skipping only `mode = "reach"` (those are Stage A solves, minutes to hours).

## What is still open

Item 1 of the original handoff, unchanged and unstarted: **Stage A's reach rule
is necessary and not sufficient.** Either scan networks through the exact oracle
(`tools/stage_loop.py`, 0.87 s per call) or learn a packability filter. Nothing
in this session moved that.
