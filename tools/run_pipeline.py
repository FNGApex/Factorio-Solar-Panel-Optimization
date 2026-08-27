"""The whole standalone-tile hunt, from one TOML, with no environment variables.

    uv run python tools/run_pipeline.py config/runs/<stage-a>.toml

Five stages, any subset selectable with ``--stages``:

    search   anneal networks on the GPU              (tools/gpu_stage_a.py)
    penalty  drop the hopeless, rank the rest        (factorio_solar.penalty)
    screen   label each network packs / refuted      (tools/oracle_dataset.py)
    solve    pack a tile for each network that packs (CP-SAT, in process)
    verify   emit the blueprint, redraw dark edge entities, judge it

Everything geometric - grid size, entity sizes, supply areas, wire reach,
quality - is read from the configuration. Nothing is passed through the
environment, and nothing is hard-coded to 50x50 or to one quality tier.

WHY THIS EXISTS
---------------
The stages used to be run by hand, and two of the scripts involved carried
their own copies of the game constants behind environment variables whose
defaults disagreed with each other:

    tools/wrap_fix.py                SUB_SUPPLY=28  POLE_SUPPLY=17   legendary
    tools/verify/standalone_power.py SUB_SUPPLY=18  POLE_SUPPLY=7    normal

Run on a normal-quality tile with nothing exported, `wrap_fix` used legendary
supply areas, concluded every building was already lit, printed ``moved 0
entities`` and exited 0 - on a tile that was 17 buildings short of standalone.
A supply area that is too large fails silently and in the passing direction,
which is the worst way for a checker to be wrong. `tools/wrap_fix.py` also
hard-coded ``GRID = 50``, which is wrong for the 100x100 run.

`factorio_solar.standalone` now holds that logic, config-driven, and this
script is the one supported way to run the sequence.

SEEDED VERSUS UNSEEDED
----------------------
``--seeds FILE`` starts every annealing chain from a known network instead of
from a random board. Seeded search is a solved problem and has been since
2026-08-24: seeded from the author's 8316 kW network it returns packable
neighbours within minutes. It is kept for reproducing a result, not for
discovery. The open problem is the UNSEEDED run - inventing a packable
standalone network from a random start - so that is the default.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from factorio_solar import blueprint as bpmod          # noqa: E402
from factorio_solar import chart as chartmod           # noqa: E402
from factorio_solar import config as cfgmod            # noqa: E402
from factorio_solar import network as netmod           # noqa: E402
from factorio_solar import penalty as penmod           # noqa: E402
from factorio_solar import standalone as samod         # noqa: E402
from factorio_solar.backends import cpsat              # noqa: E402

REPO = Path(__file__).resolve().parent.parent
_PEN: dict = {}
STAGES = ("search", "penalty", "screen", "solve", "verify")


# --- helpers --------------------------------------------------------------

def _log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def _rule(title: str) -> None:
    print(f"\n=== {title} " + "=" * max(0, 66 - len(title)), flush=True)


def _run(command: list[str], label: str) -> None:
    _log(f"{label}: {' '.join(str(c) for c in command)}")
    result = subprocess.run(command, cwd=REPO)
    if result.returncode != 0:
        raise SystemExit(f"{label} failed with exit code {result.returncode}")


def _gpu_python(explicit: str | None) -> Path:
    """The torch interpreter, which is NOT the project interpreter.

    torch has no wheels for this project's Python 3.14, so the GPU tools live
    in a separate 3.12 venv. Running them under `uv run` fails confusingly, so
    the path is checked up front.
    """
    path = Path(explicit) if explicit else REPO / ".venv-gpu" / "bin" / "python"
    if not path.exists():
        raise SystemExit(
            f"GPU interpreter not found at {path}.\n"
            "The GPU stage needs the separate torch venv (see "
            "docs/10-parallel-and-gpu.md); pass --gpu-python to point at it, "
            "or run with --stages screen,solve,verify to skip the search.")
    return path


def _merge_pools(paths: list[Path], out: Path) -> int:
    """Concatenate annealer outputs, de-duplicated the way the annealer does."""
    merged, seen, head = [], set(), None
    for path in paths:
        if not path.exists():
            _log(f"  (no output from {path.name} - it found nothing)")
            continue
        data = json.loads(path.read_text())
        head = head or {"run": data["run"], "cell": data["cell"]}
        for network in data["networks"]:
            key = (tuple(map(tuple, network["substations"])),
                   tuple(map(tuple, network["medium_poles"])))
            if key not in seen:
                seen.add(key)
                merged.append(network)
        _log(f"  {path.name}: {len(data['networks'])} network(s)")
    if head is None:
        return 0
    out.write_text(json.dumps({**head, "networks": merged}, indent=2) + "\n")
    return len(merged)


# --- stages ---------------------------------------------------------------

def _card_is_busy() -> str:
    """What is already holding GPU memory, as reported by the driver.

    Asks nvidia-smi rather than grepping process command lines: `pgrep -f
    gpu_stage_a.py` matches any shell whose command line merely MENTIONS the
    path - including the command testing for it - and refused a run against a
    completely empty card.
    """
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip()


def stage_search(args, run_dir: Path) -> Path:
    _rule("SEARCH")
    gpu = _gpu_python(args.gpu_python)

    # One GPU process at a time. Measured peak is 11 280 MiB of a 16 303 MiB
    # card, so two concurrent searches do not fit - and past ~16 GB the WSL2
    # driver spills to system RAM instead of failing, so the symptom is a run
    # that crawls while nvidia-smi still reads 100%.
    busy = _card_is_busy()
    if busy and not args.allow_busy_gpu:
        raise SystemExit(
            "something is already holding GPU memory:\n" + busy +
            "\nWait for it, or pass --allow-busy-gpu if you know it fits.")

    produced = []
    for index in range(args.repeats):
        seed = args.seed + index
        out = run_dir / f"pool_seed{seed}.json"
        command = [str(gpu), "tools/gpu_stage_a.py", str(args.config),
                   "--batch", str(args.chains), "--steps", str(args.steps),
                   "--seed", str(seed), "--report", str(args.report),
                   "--out", str(out)]
        if args.power == "standalone":
            command.append("--standalone")
        if args.seeds:
            command += ["--seeds", str(args.seeds)]
        # A seed that emits nothing exits 1; that is a result, not a failure.
        _log(f"search: seed {seed}")
        subprocess.run(command, cwd=REPO)
        produced.append(out)

    pool = run_dir / "pool.json"
    total = _merge_pools(produced, pool)
    _log(f"search: {total} distinct network(s) -> {pool}")
    if not total:
        raise SystemExit("search produced no networks; nothing to screen")
    return pool


def _penalty_one(job):
    index, subs, poles = job
    config = _PEN["config"]
    cols = config.cols
    try:
        value = penmod.penalty(config,
                               [r * cols + c for r, c in subs],
                               [r * cols + c for r, c in poles],
                               standalone=_PEN["standalone"])
    except Exception:
        return index, None
    return index, value


def _penalty_init(config_path, standalone):
    _PEN["config"] = cfgmod.load(config_path)
    _PEN["standalone"] = standalone


def stage_penalty(args, run_dir: Path, pool: Path) -> Path:
    """Drop networks no exact cover can use, and order what survives.

    The fractional unsupported-cover penalty is zero exactly on a packable
    network, positive on one that is merely close, and infinite when the LP
    itself has no solution - which means the network leaves ground no exact
    cover can consume, and no amount of solver time will help. Measured on the
    2026-08-26 pool, **1556 of 4315 networks (36%) were LP-infeasible**: a third
    of everything the annealer emitted was hopeless before any oracle call.

    Unlike `presolve_refutes`, which is binary and false almost everywhere, this
    is ORDERED, so what survives comes out best-first and `--head` becomes
    meaningful instead of arbitrary.
    """
    _rule("PENALTY")
    networks = json.loads(pool.read_text())
    jobs = [(i, [tuple(x) for x in n["substations"]],
             [tuple(x) for x in n["medium_poles"]])
            for i, n in enumerate(networks["networks"])]
    _log(f"scoring {len(jobs)} network(s) on {args.workers} worker(s)")

    started, scored = time.perf_counter(), []
    with ProcessPoolExecutor(max_workers=args.workers,
                             initializer=_penalty_init,
                             initargs=(str(args.config),
                                       args.power == "standalone")) as pool_exec:
        for index, value in pool_exec.map(_penalty_one, jobs, chunksize=2):
            scored.append((index, value))

    finite = sorted(((i, v) for i, v in scored
                     if v is not None and v < float("inf")),
                    key=lambda t: t[1])
    dropped = len(scored) - len(finite)
    elapsed = time.perf_counter() - started
    _log(f"{dropped} of {len(scored)} dropped as LP-infeasible "
         f"({100 * dropped / max(1, len(scored)):.0f}%), {elapsed:.0f}s")
    if finite:
        values = [v for _, v in finite]
        _log(f"penalty  best {values[0]:.3f}   median "
             f"{values[len(values) // 2]:.3f}   worst {values[-1]:.3f}")
        _log("reference: the author's packable network 0.000, "
             "his 24 shipped seeds 5.27-25.52")
    if not finite:
        raise SystemExit("every network was LP-infeasible; nothing to screen")

    ranked = run_dir / "pool_ranked.json"
    ranked.write_text(json.dumps(
        {**{k: v for k, v in networks.items() if k != "networks"},
         "networks": [networks["networks"][i] for i, _ in finite],
         "penalties": [v for _, v in finite]}, indent=2) + "\n")
    (run_dir / "penalties.json").write_text(json.dumps(
        {"finite": [{"index": i, "penalty": v} for i, v in finite],
         "infeasible": [i for i, v in scored
                        if v is None or v == float("inf")]}, indent=2) + "\n")
    _log(f"ranked pool -> {ranked}")
    return ranked


def stage_screen(args, run_dir: Path, pool: Path) -> Path:
    _rule("SCREEN")
    labels = run_dir / "labels.jsonl"
    command = [sys.executable, "tools/oracle_dataset.py", str(args.config),
               "--networks", str(pool), "--seconds", str(args.screen_seconds),
               "--workers", str(args.workers), "--out", str(labels)]
    if args.head:
        command += ["--head", str(args.head)]
    _run(command, "screen")
    return labels


def stage_solve(args, run_dir: Path, labels: Path) -> list[dict]:
    _rule("SOLVE")
    rows = [json.loads(line) for line in labels.read_text().splitlines()
            if line.strip()]
    packing = [r for r in rows if r.get("packs")]
    _log(f"{len(packing)} of {len(rows)} network(s) pack")
    if not packing:
        _log("nothing to solve - no network in this pool admits a packing")
        return []

    solved = []
    for index, row in enumerate(packing[:args.max_solve], 1):
        overrides = {
            "network.mode": "explicit",
            "network.substations": [list(p) for p in row["substations"]],
            "network.medium_poles": [list(p) for p in row["medium_poles"]],
            "run.name": f"{args.config.stem}_net{index}",
        }
        if args.power == "standalone":
            overrides["constraints.standalone_power"] = True
        config = cfgmod.load(args.config, overrides=overrides)
        # network.build turns the config's network section into distributor
        # roots. build_stage_b takes them as arguments and does NOT read the
        # config itself - omit this and every model comes back empty and
        # "OPTIMAL" at 0 kW, which looks like a result and is not one.
        substations, poles = netmod.build(config)
        model, handles = cpsat.build_stage_b(
            config, substations=substations, medium_poles=poles)
        solution = cpsat.solve(config, model, handles,
                               workers=args.workers,
                               seconds=args.solve_seconds)
        _log(f"network {index}: {solution.status} "
             f"{float(solution.power_kw):.1f} kW, "
             f"{len(solution.panels)}p {len(solution.accumulators)}a, "
             f"{'EXACT COVER' if solution.is_exact_cover else 'partial'}, "
             f"{solution.wall_time_s:.1f}s")
        solved.append({"index": index, "config": config,
                       "solution": solution, "network": row})
    return solved


def stage_verify(args, run_dir: Path, solved: list[dict]) -> list[dict]:
    _rule("VERIFY")
    results = []
    for item in solved:
        config, solution, index = item["config"], item["solution"], item["index"]
        raw = bpmod.from_solution(solution, config,
                                  label=f"{args.config.stem} net{index}")

        before = samod.judge(raw, config)
        decoded = bpmod.decode(raw)
        moves = samod.wrap_fix(decoded["blueprint"], config)
        fixed = _reencode(decoded)
        after = samod.judge(fixed, config)

        path = run_dir / f"tile_net{index}.txt"
        path.write_text(fixed + "\n")

        verdict = "STANDALONE" if after["standalone"] else "not standalone"
        _log(f"network {index}: {before['unpowered']} unpowered / "
             f"{before['grids']} grid(s) -> redrew {len(moves)} entity(ies) -> "
             f"{after['unpowered']} unpowered / {after['grids']} grid(s)  "
             f"{verdict}")
        results.append({"index": index, "power_kw": float(solution.power_kw),
                        "moves": len(moves), "before": before, "after": after,
                        "blueprint": str(path),
                        "network": item["network"]})
    return results


def _reencode(decoded: dict) -> str:
    """Re-encode a decoded blueprint after wrap_fix edited it in place."""
    import base64
    import zlib
    payload = json.dumps(decoded, separators=(",", ":")).encode("utf-8")
    return "0" + base64.b64encode(zlib.compress(payload, 9)).decode("ascii")


# --- entry point ----------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("config", type=Path,
                        help="a run TOML; everything else is derived from it")
    parser.add_argument("--stages", default=",".join(STAGES),
                        help=f"comma-separated subset of {','.join(STAGES)}")
    parser.add_argument("--out-dir", type=Path, default=None,
                        help="default: results/pipeline/<config stem>")
    parser.add_argument("--power", choices=("standalone", "torus"),
                        default="standalone",
                        help="standalone judges power where an entity is "
                             "drawn; torus lets it lean on a neighbour "
                             "(default: standalone)")

    search = parser.add_argument_group("search")
    search.add_argument("--chains", type=int, default=12288,
                        help="annealing chains per run. Measured peak is "
                             "11 280 MiB at 12288 on a 16 GB card; past ~16 GB "
                             "the WSL2 driver silently spills to system RAM "
                             "and throughput collapses while nvidia-smi still "
                             "reads 100%%")
    search.add_argument("--steps", type=int, default=15000)
    search.add_argument("--repeats", type=int, default=4,
                        help="separate runs at consecutive seeds. The annealer "
                             "writes its output only at the very end, so "
                             "staging bounds what an interruption costs and "
                             "different seeds explore different regions")
    search.add_argument("--seed", type=int, default=0)
    search.add_argument("--report", type=int, default=1000)
    search.add_argument("--seeds", type=Path, default=None,
                        help="start every chain from these networks. Seeded "
                             "search has been solved since 2026-08-24 and is "
                             "for reproduction, not discovery; the open "
                             "problem is the unseeded run, which is the "
                             "default")
    search.add_argument("--gpu-python", default=None,
                        help="torch interpreter (default .venv-gpu/bin/python)")
    search.add_argument("--allow-busy-gpu", action="store_true",
                        help="start even though something already holds GPU "
                             "memory. Two searches do not fit on a 16 GB card")

    screen = parser.add_argument_group("screen")
    screen.add_argument("--screen-seconds", type=float, default=120.0)
    screen.add_argument("--head", type=int, default=0,
                        help="label only the first N networks (0 = all)")

    solve = parser.add_argument_group("solve")
    solve.add_argument("--solve-seconds", type=float, default=None,
                       help="default: the config's [solver] time_limit_s")
    solve.add_argument("--max-solve", type=int, default=5,
                       help="how many packing networks to pack tiles for")

    parser.add_argument("--workers", type=int, default=None,
                        help="default: this machine's CPU count. Size this "
                             "against the machine actually running the job - "
                             "runs sized for a bigger host were 4-13x "
                             "oversubscribed and timed out in a way that "
                             "looked like solver failure")
    args = parser.parse_args(argv)

    stages = [s.strip() for s in args.stages.split(",") if s.strip()]
    for stage in stages:
        if stage not in STAGES:
            parser.error(f"unknown stage {stage!r}; choose from {STAGES}")
    if args.workers is None:
        args.workers = os.cpu_count() or 8

    config = cfgmod.load(args.config)
    run_dir = args.out_dir or (REPO / "results" / "pipeline" / args.config.stem)
    run_dir.mkdir(parents=True, exist_ok=True)

    _rule("CONFIGURATION")
    print(f"run          {config.name}")
    print(f"grid         {config.rows} x {config.cols} "
          f"(periodic={config.periodic})")
    print(f"quality      " + ", ".join(f"{k}={v}"
                                       for k, v in config.qualities.items()))
    print(f"substation   supply {config.substation.supply_area}  "
          f"wire {config.substation.wire_reach}")
    print(f"medium pole  supply {config.medium_pole.supply_area}  "
          f"wire {config.medium_pole.wire_reach}")
    print(f"power rule   {args.power}")
    print(f"workers      {args.workers}")
    print(f"seeded       {args.seeds if args.seeds else 'NO - unseeded, the open problem'}")
    print(f"output       {run_dir}")
    if config.network.get("mode") == "reach":
        cell = chartmod.cell(config, int(config.network["panels"]),
                             int(config.network["substations"]))
        print(f"cell         {cell.describe()}")

    pool = run_dir / "pool.json"
    labels = run_dir / "labels.jsonl"
    solved: list[dict] = []

    if "search" in stages:
        pool = stage_search(args, run_dir)
    if "penalty" in stages:
        if not pool.exists():
            raise SystemExit(f"no pool at {pool}; run the search stage first")
        pool = stage_penalty(args, run_dir, pool)
    elif (run_dir / "pool_ranked.json").exists():
        # A previous penalty stage already ordered this pool; prefer it, so a
        # re-run of screen alone does not silently fall back to random order.
        pool = run_dir / "pool_ranked.json"
    if "screen" in stages:
        if not pool.exists():
            raise SystemExit(f"no pool at {pool}; run the search stage first")
        labels = stage_screen(args, run_dir, pool)
    if "solve" in stages:
        if not labels.exists():
            raise SystemExit(f"no labels at {labels}; run the screen stage first")
        solved = stage_solve(args, run_dir, labels)
    results = stage_verify(args, run_dir, solved) if "verify" in stages else []

    _rule("SUMMARY")
    if not results:
        print("no standalone tile produced")
        if "screen" in stages and labels.exists():
            rows = [json.loads(l) for l in labels.read_text().splitlines()
                    if l.strip()]
            packs = sum(1 for r in rows if r.get("packs"))
            print(f"{len(rows)} network(s) screened, {packs} packed")
        summary = {"config": str(args.config), "standalone": [], "results": []}
    else:
        good = [r for r in results if r["after"]["standalone"]]
        for r in results:
            mark = "STANDALONE" if r["after"]["standalone"] else "no"
            print(f"  net{r['index']:<3} {r['power_kw']:>9.1f} kW  "
                  f"{r['after']['unpowered']:>3} unpowered  "
                  f"{r['after']['grids']} grid(s)  {mark}  {r['blueprint']}")
        print(f"\n{len(good)} of {len(results)} tile(s) are standalone")
        summary = {"config": str(args.config),
                   "standalone": [r["index"] for r in good],
                   "results": [{k: v for k, v in r.items()} for r in results]}

    (run_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, default=str) + "\n")
    print(f"summary written to {run_dir / 'summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
