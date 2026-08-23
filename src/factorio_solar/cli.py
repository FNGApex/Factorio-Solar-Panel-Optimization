"""Command line entry point. Everything is driven by a TOML run configuration."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import tomllib

import time

from . import blueprint as blueprint_module
from . import config as config_module
from . import network as network_module
from . import runlog
from . import sweep as sweep_module


def _parse_overrides(parser, items):
    overrides = {}
    for item in items:
        key, _, raw = item.partition("=")
        if not raw:
            parser.error(f"--set {item!r} must be SECTION.KEY=VALUE")
        try:
            overrides[key] = tomllib.loads(f"v = {raw}")["v"]
        except tomllib.TOMLDecodeError:
            overrides[key] = raw
    return overrides


def _load_hint(parser, path: Path, config, handles, log):
    """Turn a saved solution into a CP-SAT warm start, tiling it if smaller.

    A 50x50 solution repeated over a 100x100 grid gives the solver an immediate
    incumbent of four times the smaller answer, so the search starts from a
    known-good layout instead of from nothing.
    """
    try:
        saved = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        parser.exit(2, f"could not read hint: {error}\n")

    rows, cols = int(saved["rows"]), int(saved["cols"])
    if config.rows % rows or config.cols % cols:
        parser.exit(2, (
            f"hint is {rows}x{cols}, which does not divide the "
            f"{config.rows}x{config.cols} grid; cannot tile it\n"))
    offsets = [
        (dr, dc)
        for dr in range(0, config.rows, rows)
        for dc in range(0, config.cols, cols)
    ]

    hint = {}
    for key, field in (("panels", "solar_panels"), ("accumulators", "accumulators")):
        available = handles[key]
        wanted, dropped = set(), 0
        for row, col in saved.get(field, []):
            for row_offset, column_offset in offsets:
                index = config.index(row + row_offset, col + column_offset)
                if index in available:
                    wanted.add(index)
                else:
                    dropped += 1
        hint[key] = wanted
        log.info("hint: %d %s across %d cell(s)%s", len(wanted), key,
                 len(offsets),
                 f", {dropped} dropped (blocked or unpowered here)" if dropped else "")
    return hint


def _load(parser, args):
    try:
        return config_module.load(args.config,
                                  overrides=_parse_overrides(parser, args.set))
    except config_module.ConfigError as error:
        parser.exit(2, f"configuration error:\n{error}\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="factorio-solar",
        description="Optimise a periodic Factorio solar tile from a TOML config.",
    )
    # Shared flags, accepted both before and after the subcommand.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--set", action="append", default=[],
                        metavar="SECTION.KEY=VALUE",
                        help="override a run setting, repeatable")
    common.add_argument("-v", "--verbose", action="count", default=0,
                        help="-v for phase progress, -vv for detail, "
                             "-vvv for the solver's own log")
    common.add_argument("-q", "--quiet", action="store_true",
                        help="errors only")
    common.add_argument("--log-file", type=Path, metavar="PATH",
                        help="write a full debug log here, whatever -v shows")
    for action in common._actions:
        parser._add_action(action)
    sub = parser.add_subparsers(dest="command", required=True)

    show = sub.add_parser("config", parents=[common],
                          help="validate a config and print the model")
    show.add_argument("config", type=Path)

    solve = sub.add_parser("solve", parents=[common],
                           help="solve the packing for a config")
    solve.add_argument("config", type=Path)
    solve.add_argument("--exact-cover", action="store_true",
                       help="require every tile to be used")
    solve.add_argument("--workers", type=int)
    solve.add_argument("--seconds", type=float)
    solve.add_argument("--log", action="store_true",
                       help="show the solver's own full search log")
    solve.add_argument("--output", type=Path, help="write the solution as JSON")
    solve.add_argument("--blueprint", action="store_true",
                       help="also print a Factorio blueprint string")
    solve.add_argument("--fix-panels", type=int, metavar="N",
                       help="pin the solar panel count, turning the search "
                            "into a feasibility question")
    solve.add_argument("--fix-accumulators", type=int, metavar="N",
                       help="pin the accumulator count")
    solve.add_argument("--search-substations", type=int, metavar="N",
                       help="search substation positions instead of taking "
                            "them from the config; implies a joint model")
    solve.add_argument("--colour-cuts", action="store_true",
                       help="add the colour-balance equations as redundant "
                            "constraints; they cannot refute a target on "
                            "their own but prune anchor parities")
    solve.add_argument("--relax-network", action="store_true",
                       help="drop the network and the power rule entirely: "
                            "asks only whether the counts physically fit "
                            "around the roboport. A relaxation - INFEASIBLE "
                            "here rules the target out for every network")
    solve.add_argument("--search-allow-wrap", action="store_true",
                       help="with a searched network, let supply areas wrap "
                            "across the seam (the tile then needs a neighbour "
                            "to be fully powered)")
    solve.add_argument("--search-poles", type=int, metavar="N",
                       help="search medium pole positions instead of taking "
                            "them from the config; implies a joint model")
    solve.add_argument("--hint", type=Path, metavar="SOLUTION.JSON",
                       help="warm start from a saved solution; a smaller "
                            "solution whose grid divides this one is tiled "
                            "across the cells")

    sweep_cmd = sub.add_parser("sweep", parents=[common],
                               help="solve every planet x quality preset, one at a time")
    sweep_cmd.add_argument("--out", type=Path, default=Path("results/sweep"),
                           help="output directory (default: results/sweep)")
    sweep_cmd.add_argument("--game-data", type=Path,
                           default=Path("config/game_data.toml"))
    sweep_cmd.add_argument("--planets", nargs="+", default=None,
                           help=f"default: {' '.join(sweep_module.PLANETS)}")
    sweep_cmd.add_argument("--presets", nargs="+", default=None,
                           help=f"default: {' '.join(sweep_module.PRESETS)}")
    sweep_cmd.add_argument("--dry-run", action="store_true",
                           help="build and validate every job without solving")
    sweep_cmd.add_argument("--workers", type=int)
    sweep_cmd.add_argument("--seconds", type=float,
                           help="per-job solver time limit")

    draw = sub.add_parser("plot", parents=[common],
                          help="render a saved solution to an image")
    draw.add_argument("config", type=Path)
    draw.add_argument("solution", type=Path)
    draw.add_argument("--out", type=Path, default=Path("results/plot.png"))
    draw.add_argument("--supply", action="store_true",
                      help="shade the distributor supply areas")
    draw.add_argument("--no-neighbours", action="store_true",
                      help="draw only the tile, not its periodic copies")

    emit = sub.add_parser("blueprint", parents=[common],
                          help="emit a blueprint from a saved solution JSON")
    emit.add_argument("config", type=Path)
    emit.add_argument("solution", type=Path,
                      help="a JSON file written by `solve --output`")
    emit.add_argument("--output", type=Path,
                      help="write the blueprint string here instead of stdout")
    emit.add_argument("--label", help="blueprint label (default: the run name)")

    args = parser.parse_args(argv)
    log = runlog.configure(args.verbose, args.log_file, args.quiet)
    started = time.monotonic()

    if args.command == "sweep":
        try:
            outcomes = sweep_module.run(
                args.out, game_data=args.game_data,
                planets=tuple(args.planets) if args.planets
                else sweep_module.PLANETS,
                presets=tuple(args.presets) if args.presets
                else tuple(sweep_module.PRESETS),
                dry_run=args.dry_run, workers=args.workers,
                seconds=args.seconds,
            )
        except ValueError as error:
            parser.exit(2, f"sweep error:\n{error}\n")
        if not args.quiet:
            print(sweep_module.report(outcomes))
            print(f"\nwritten to {args.out}")
        log.info("sweep finished in %.1fs", time.monotonic() - started)
        blocked = [o for o in outcomes if o.status not in ("solved", "planned")]
        return 1 if blocked else 0

    config = _load(parser, args)
    log.info("run '%s' from %s", config.name, args.config)
    for line in config.summary().splitlines():
        log.debug("  %s", line)

    if args.command == "config":
        print(config.summary())
        return 0

    if args.command == "plot":
        from . import plot as plot_module
        try:
            saved = json.loads(args.solution.read_text())
        except (OSError, ValueError) as error:
            parser.exit(2, f"could not read solution: {error}\n")
        figure, _ = plot_module.from_solution(
            config, saved, show_supply=args.supply,
            neighbours=not args.no_neighbours)
        path = plot_module.save(figure, args.out)
        print(f"plot written to {path}")
        return 0

    if args.command == "blueprint":
        try:
            saved = json.loads(args.solution.read_text())
        except (OSError, ValueError) as error:
            parser.exit(2, f"could not read solution: {error}\n")
        if (saved.get("rows"), saved.get("cols")) != (config.rows, config.cols):
            parser.exit(2, (
                f"solution is {saved.get('rows')}x{saved.get('cols')} but the "
                f"config is {config.rows}x{config.cols}; pass the config that "
                f"produced this solution\n"))
        placements = {
            key: [tuple(pair) for pair in saved.get(field, [])]
            for key, field in (
                ("solar_panel", "solar_panels"),
                ("accumulator", "accumulators"),
                ("substation", "substations"),
                ("medium_pole", "medium_poles"),
                ("roboport", "roboports"),
            )
        }
        placements = {k: v for k, v in placements.items() if v}
        log.info("encoding %d entities from %s",
                 sum(len(v) for v in placements.values()), args.solution)
        text = blueprint_module.encode(
            placements, config.qualities,
            label=args.label or saved.get("run", config.name),
            wire_reach={"substation": config.substation.wire_reach,
                        "medium_pole": config.medium_pole.wire_reach},
            snap=(config.cols, config.rows),
        )
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text + "\n")
            print(f"blueprint written to {args.output}")
        else:
            print(text)
        return 0

    search_subs = getattr(args, "search_substations", None)
    search_poles = getattr(args, "search_poles", None)
    joint = search_subs is not None or search_poles is not None
    relax = getattr(args, "relax_network", False)
    if relax and joint:
        parser.exit(2, "--relax-network and --search-* are mutually exclusive\n")

    if relax:
        substations, poles = (), ()
        log.info("network and power rule relaxed: bare packing question")
    elif not joint:
        try:
            substations, poles = network_module.build(config)
        except network_module.NetworkError as error:
            parser.exit(2, f"network error:\n{error}\n")

    from .backends import cpsat

    backend = config.solver.get("backend", "cpsat")
    if backend != "cpsat":
        parser.exit(2, f"backend {backend!r} is not available yet\n")

    try:
        if joint:
            log.info("network searched jointly with the packing: "
                     "%d substations, %d medium poles",
                     search_subs or 0, search_poles or 0)
            model, handles = cpsat.build_joint(
                config,
                substations=search_subs or 0,
                medium_poles=search_poles or 0,
                exact_cover=args.exact_cover,
                fix_panels=getattr(args, "fix_panels", None),
                fix_accumulators=getattr(args, "fix_accumulators", None),
                self_contained=not args.search_allow_wrap,
            )
        else:
            model, handles = cpsat.build_stage_b(
                config, substations=substations, medium_poles=poles,
                exact_cover=args.exact_cover,
                fix_panels=getattr(args, "fix_panels", None),
                fix_accumulators=getattr(args, "fix_accumulators", None),
                require_power=not relax,
                colour_cuts=getattr(args, "colour_cuts", False),
            )
    except ValueError as error:
        parser.exit(2, f"model error:\n{error}\n")

    hint = None
    if getattr(args, "hint", None):
        hint = _load_hint(parser, args.hint, config, handles, log)

    solution = cpsat.solve(config, model, handles, hint=hint, workers=args.workers,
                           seconds=args.seconds,
                           log=True if args.verbose >= 3 else (args.log or None))
    log.info("total wall time %.2fs", time.monotonic() - started)
    if not args.quiet:
        print(solution.describe(config))

    if solution.status in ("OPTIMAL", "FEASIBLE"):
        if args.blueprint:
            print("\nblueprint:")
            print(blueprint_module.from_solution(solution, config,
                                                 label=config.name))
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps({
                "run": config.name,
                "blueprint": blueprint_module.from_solution(
                    solution, config, label=config.name),
                "rows": config.rows, "cols": config.cols,
                "qualities": config.qualities,
                "power_kw": float(solution.power_kw),
                "kw_per_tile": float(solution.power_kw) / solution.total_tiles,
                "proven_optimal": solution.proven_optimal,
                "exact_cover": solution.is_exact_cover,
                "solar_panels": [config.coordinate(i) for i in solution.panels],
                "accumulators": [config.coordinate(i) for i in solution.accumulators],
                "substations": [config.coordinate(i) for i in solution.substations],
                "medium_poles": [config.coordinate(i) for i in solution.medium_poles],
                "roboports": [config.coordinate(i) for i in solution.roboports],
            }, indent=2) + "\n")
            print(f"\nsolution written to {args.output}")
            log.info("solution written to %s", args.output.resolve())
    return 0 if solution.status in ("OPTIMAL", "FEASIBLE") else 1


if __name__ == "__main__":
    raise SystemExit(main())
