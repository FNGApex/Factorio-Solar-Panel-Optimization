"""How long does this machine take to invent a working tile from nothing?

Cold means cold. No seed network, no hint, no packable example to perturb - the
generator starts from a random board and the run ends when a blueprint exists.
That is the honest number to quote, because every intermediate figure in this
project (networks per minute, screening rates, pack fractions) is only
interesting insofar as it produces a tile someone can paste.

Four stages, each timed separately:

    generate   tools/gpu_stage_a.py, unseeded, on the GPU
    screen     cover propagation over every candidate (docs/19)
    solve      the exact oracle over survivors, stopping at the FIRST that packs
    blueprint  re-solve that network for placements and emit the string

The third stage stops at the first success on purpose. Asking "how long until a
tile exists" is a different question from "how many of these pack", and it is
the one a user actually has.

    uv run python tools/bench_cold_start.py \
        config/runs/nauvis_normal_permanent_8316kw_7s_stage-a.toml \
        --workers 28 --out results/bench_8316.json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from factorio_solar import blueprint as blueprint_module     # noqa: E402
from factorio_solar import chart as chartmod                 # noqa: E402
from factorio_solar import config as cfgmod                  # noqa: E402
from factorio_solar.backends import cpsat                    # noqa: E402

GPU_PYTHON = ROOT / ".venv-gpu" / "bin" / "python"
_STATE: dict = {}


def _setup(config_path):
    config = cfgmod.load(config_path)
    settings = config.network
    _STATE["config"] = config
    _STATE["cell"] = chartmod.cell(config, int(settings["panels"]),
                                   int(settings["substations"]))


def _screen(network):
    """True when cover propagation CANNOT refute this network."""
    config, cell = _STATE["config"], _STATE["cell"]
    return not cpsat.presolve_refutes(
        config,
        substations=[r * config.cols + c for r, c in network["substations"]],
        medium_poles=[r * config.cols + c for r, c in network["medium_poles"]],
        panels=cell.panels, accumulators=cell.accumulators, seconds=20)


def _try_pack(network):
    """Does this network host the cell exactly? Returns the network or None."""
    from ortools.sat.python import cp_model

    config, cell = _STATE["config"], _STATE["cell"]
    try:
        model, _ = cpsat.build_stage_b(
            config,
            substations=tuple(r * config.cols + c
                              for r, c in network["substations"]),
            medium_poles=tuple(r * config.cols + c
                               for r, c in network["medium_poles"]),
            exact_cover=True, standalone=_STATE.get("standalone", False),
            fix_panels=cell.panels, fix_accumulators=cell.accumulators)
    except ValueError:
        return None
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.max_time_in_seconds = _STATE["seconds"]
    status = solver.solve(model)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return network
    return None


def _setup_with_budget(config_path, seconds, standalone=False):
    _setup(config_path)
    _STATE["seconds"] = seconds
    _STATE["standalone"] = standalone


def generate(config_path, batch, steps, seed):
    """Stage 1 - the GPU, unseeded."""
    handle = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
    handle.close()
    command = [str(GPU_PYTHON), str(ROOT / "tools" / "gpu_stage_a.py"),
               str(config_path), "--batch", str(batch), "--steps", str(steps),
               "--seed", str(seed), "--report", str(max(1, steps)),
               "--out", handle.name]
    result = subprocess.run(command, capture_output=True, text=True,
                            cwd=str(ROOT))
    if result.returncode != 0:
        raise SystemExit(f"generator failed:\n{result.stdout}\n{result.stderr}")
    return json.loads(Path(handle.name).read_text())["networks"]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path)
    parser.add_argument("--batch", type=int, default=16384)
    parser.add_argument("--steps", type=int, default=3000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--seconds", type=float, default=60.0,
                        help="per-network oracle budget")
    parser.add_argument("--workers", type=int, default=28)
    parser.add_argument("--standalone", action="store_true",
                        help="require every building to be powered with NO "
                             "neighbour present - supply areas judged at their "
                             "physical extent rather than wrapping the seam. "
                             "This is what makes a single pasted copy work.")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    config = cfgmod.load(args.config)
    settings = config.network
    cell = chartmod.cell(config, int(settings["panels"]),
                         int(settings["substations"]))

    print(f"run          {config.name}")
    print(f"cell         {cell.describe()}")
    print(f"machine      {args.workers} solver workers, GPU for generation")
    print(f"power rule   {'standalone (no neighbour)' if args.standalone else 'tiled (supply may wrap)'}")
    print(f"cold         no seed network, no hint\n", flush=True)

    started = time.perf_counter()
    networks = generate(args.config, args.batch, args.steps, args.seed)
    generated_at = time.perf_counter()
    print(f"generate     {len(networks)} networks in "
          f"{generated_at - started:.1f}s", flush=True)

    with ProcessPoolExecutor(max_workers=args.workers, initializer=_setup,
                             initargs=(args.config,)) as pool:
        keep = list(pool.map(_screen, networks, chunksize=8))
    survivors = [n for n, ok in zip(networks, keep) if ok]
    screened_at = time.perf_counter()
    print(f"screen       {len(survivors)} of {len(networks)} survive cover "
          f"propagation ({100 * len(survivors) / max(1, len(networks)):.1f}%) "
          f"in {screened_at - generated_at:.1f}s", flush=True)
    if not survivors:
        print("\nno candidate survived screening; raise --steps")
        return 1

    winner = None
    tested = 0
    with ProcessPoolExecutor(max_workers=args.workers,
                             initializer=_setup_with_budget,
                             initargs=(args.config, args.seconds,
                                       args.standalone)) as pool:
        futures = {pool.submit(_try_pack, n): n for n in survivors}
        for future in as_completed(futures):
            tested += 1
            result = future.result()
            if result is not None:
                winner = result
                break
        for future in futures:
            future.cancel()
    solved_at = time.perf_counter()
    if winner is None:
        print(f"solve        {tested} candidates, none packed in "
              f"{solved_at - screened_at:.1f}s")
        return 1
    print(f"solve        first packing network after {tested} candidate(s) in "
          f"{solved_at - screened_at:.1f}s", flush=True)

    substations = tuple(r * config.cols + c for r, c in winner["substations"])
    poles = tuple(r * config.cols + c for r, c in winner["medium_poles"])
    model, handles = cpsat.build_stage_b(
        config, substations=substations, medium_poles=poles,
        exact_cover=True, standalone=args.standalone,
        fix_panels=cell.panels, fix_accumulators=cell.accumulators)
    solution = cpsat.solve(config, model, handles, workers=args.workers,
                           seconds=300)
    finished = time.perf_counter()
    print(f"blueprint    {float(solution.power_kw):.1f} kW, "
          f"{solution.covered_tiles}/{solution.total_tiles} tiles, in "
          f"{finished - solved_at:.1f}s")
    print(f"\nTOTAL        {finished - started:.1f}s from nothing to a tile")

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({
            "run": config.name,
            "power_kw": float(solution.power_kw),
            "seconds": {
                "generate": generated_at - started,
                "screen": screened_at - generated_at,
                "solve": solved_at - screened_at,
                "blueprint": finished - solved_at,
                "total": finished - started,
            },
            "generated": len(networks),
            "survivors": len(survivors),
            "tested_before_first_pack": tested,
            "substations": winner["substations"],
            "medium_poles": winner["medium_poles"],
            "blueprint": blueprint_module.from_solution(solution, config,
                                                        label=config.name),
        }, indent=2) + "\n")
        print(f"written      {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
