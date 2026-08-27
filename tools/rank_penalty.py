"""Rank a network pool by the fractional unsupported-cover penalty.

Uses `factorio_solar.penalty`, which reproduces the author's own LP exactly
(his packable network 0.0000, his seed_00 16.0861 against his recorded 16.086)
while reading every constant from the run config, so it works at any quality,
planet and grid.

    uv run python rank2.py <config.toml> <pool.json> <out.json> <workers> \
        standalone|torus
"""
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor

from factorio_solar import config as cfgmod
from factorio_solar import penalty as pen

CONFIG = None
STANDALONE = False


def _init(path, standalone):
    global CONFIG, STANDALONE
    CONFIG = cfgmod.load(path)
    STANDALONE = standalone


def _score(job):
    index, subs, poles = job
    cols = CONFIG.cols
    try:
        value = pen.penalty(CONFIG,
                            [r * cols + c for r, c in subs],
                            [r * cols + c for r, c in poles],
                            standalone=STANDALONE)
    except Exception as exc:
        return index, None, f"{type(exc).__name__}: {exc}"
    return index, value, None


def main():
    config_path, pool_path, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
    workers = int(sys.argv[4])
    standalone = sys.argv[5] == "standalone"
    nets = json.load(open(pool_path))["networks"]
    jobs = [(i, [tuple(x) for x in n["substations"]],
             [tuple(x) for x in n["medium_poles"]]) for i, n in enumerate(nets)]
    print(f"networks   {len(jobs)}\nworkers    {workers}\npower rule "
          f"{'standalone' if standalone else 'torus'}\n", flush=True)

    started, done, rows = time.perf_counter(), 0, []
    with ProcessPoolExecutor(max_workers=workers, initializer=_init,
                             initargs=(config_path, standalone)) as pool:
        for index, value, error in pool.map(_score, jobs, chunksize=2):
            done += 1
            rows.append({"index": index, "penalty": value, "error": error})
            if done % 250 == 0:
                fin = [r["penalty"] for r in rows
                       if r["penalty"] is not None
                       and r["penalty"] < float("inf")]
                best = min(fin) if fin else float("nan")
                print(f"  [{done}/{len(jobs)}] best {best:.3f}  "
                      f"{time.perf_counter() - started:.0f}s", flush=True)

    finite = sorted((r for r in rows if r["penalty"] is not None
                     and r["penalty"] < float("inf")),
                    key=lambda r: r["penalty"])
    inf = [r for r in rows if r["penalty"] == float("inf")]
    bad = [r for r in rows if r["penalty"] is None]
    print(f"\nmeasured   {len(rows)} in {time.perf_counter() - started:.0f}s")
    print(f"finite     {len(finite)}")
    print(f"infeasible {len(inf)}")
    print(f"errored    {len(bad)}")
    if finite:
        v = [r["penalty"] for r in finite]
        print(f"\npenalty    min {v[0]:.3f}   median {v[len(v) // 2]:.3f}   "
              f"max {v[-1]:.3f}")
        print("\nbest 20:")
        for r in finite[:20]:
            print(f"   #{r['index']:<5} {r['penalty']:9.4f}")
        print("\nreference: author packable 0.0000; his 24 seeds 5.27-25.52")
    json.dump({"pool": pool_path,
               "ranked": [{"index": r["index"], "penalty": r["penalty"],
                           "network": nets[r["index"]]} for r in finite],
               "infeasible": [r["index"] for r in inf]},
              open(out_path, "w"), indent=2)
    print(f"\nwritten {out_path}")


if __name__ == "__main__":
    main()
