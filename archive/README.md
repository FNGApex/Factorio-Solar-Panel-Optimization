# Archive — frozen, not maintained, not read by agents

Nothing in this directory is part of the working project. It is kept so the
history is recoverable, and it is deliberately excluded from what an assistant
reads when exploring the repository: `.claude/settings.json` denies reads under
`archive/`, so a future session does not spend its context on material that has
been superseded.

**If you are a human looking for something, it is probably here.** If you are an
agent and something sent you here, stop and read
[`docs/README.md`](../docs/README.md) instead.

## What is in here and why

### `tools/`

| file | why it is here |
| --- | --- |
| `hole_anneal.py` | An annealing approach to relocating unpowered "holes" in a packing. Nothing referenced it; superseded by `tools/soft_coverage.py`. |
| `hole_relocation.py` | The predecessor of the above, same fate. `hole_anneal.py` imports it, which is why the two move together. |

### `docs/`

Documentation describing the retired HiGHS/scipy pipeline, or superseded by a
later numbered document. Each file kept its original name and number, so the
gaps in the live `docs/` sequence are deliberate.

| file | why it is here |
| --- | --- |
| `02-model.md` | The legacy MILP algebra. The maintained model is `docs/13-architecture.md`. |
| `04-entry-points.md` | The legacy scripts' entry points. The CLI is documented in `docs/13-architecture.md`. |
| `05-stage-b-objectives.md` | Constructors in `legacy/objectives.py`. |
| `06-stage-a-coverage.md` | Constructors in `legacy/coverage_objectives.py`. |
| `07-staged-search.md` | The legacy staged search in `legacy/staged_core/`. |
| `08-data-formats.md` | `.sol` and blueprint formats used by the legacy scripts. |
| `09-known-issues.md` | Static-analysis findings against the pre-fork tree. None touch `src/`. |
| `16-original-methodology.md` | A summary of the original author's video. Its durable content is encoded in `docs/17-design-chart.md`, which is the version to read. |

Note the colour-completion equations that `docs/18` and `docs/19` build on were
first written down in `02-model.md` §2.7. That derivation is restated in full in
`docs/18-stage-a-conditions.md` §18.2, so nothing live depends on the archived
copy.

## Restoring something

```bash
git mv archive/tools/NAME.py tools/NAME.py
```

Nothing here has been deleted, so `git log --follow` works across the move.
