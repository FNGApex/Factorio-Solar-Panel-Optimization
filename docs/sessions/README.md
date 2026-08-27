# Session handoffs

**These are not reference documentation.** Files here are point-in-time records
of a working session: what was measured, what was tried, what failed and why,
and what the next session should pick up. They go stale by design.

The maintained reference lives in [`../`](../README.md), numbered `01`–`17`.
When something in a handoff turns out to be durable, it should be promoted into
a numbered doc and the handoff left alone as history.

Read a handoff for **context and dead ends**. Read the numbered docs for **what
is true now**.

| Session | Subject |
| --- | --- |
| [2026-08-25-stage-a.md](2026-08-25-stage-a.md) | Decoding the legacy blueprints, encoding the design chart, and four failed Stage A formulations |
| [2026-08-26-penalty-and-lns.md](2026-08-26-penalty-and-lns.md) | **Resume here.** The author's own solver found in `legacy/`, his packability gradient ported exactly and made generic, why descent cannot work, and the dual-guided destroy-and-repair that can |
| [2026-08-26-standalone.md](2026-08-26-standalone.md) | The 25 000 kW tile made standalone by hand, the discovery that our own tiles are tiled-only, and the first invented standalone tile |
| [2026-08-25-gpu-stage-a.md](2026-08-25-gpu-stage-a.md) | Two new necessary conditions, CP-SAT refuted as a Stage A generator, the GPU search that replaced it, and the walk that measured how sparse packability is |
| [2026-08-25-config-wiring.md](2026-08-25-config-wiring.md) | Closing items 2-4 of the Stage A handoff: suite re-run and logged, `max_depth` wired through the config, the baseline's unbuildable network replaced |
