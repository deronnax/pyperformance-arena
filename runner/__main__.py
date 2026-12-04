"""Command line entry point: python -m runner <command>."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import BASELINE_ID
from .collect import collect, export_loops
from .compare import compare_pair
from .config import load_config
from .execute import run
from .publish import aggregate, merge
from .util import read_json


def summarize(result_path: Path, thresholds: dict) -> str:
    result_set = read_json(result_path)
    lines = [f"{result_set['run_id']} [{result_set['reliability']}]"]
    for runtime in result_set["runtimes"]:
        if runtime["id"] == BASELINE_ID or runtime["status"] == "skipped":
            continue
        pair = compare_pair(result_set, BASELINE_ID, runtime["id"], thresholds)
        value = pair["aggregate_speedup"]
        verdict = (
            f"speedup {value:.3f}" if value else f"insufficient data: {pair['insufficient_reason']}"
        )
        lines.append(
            f"  {runtime['id']:28} {runtime['status']:15} "
            f"{pair['common']}/{pair['selected']} common  {verdict}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    config = load_config()
    parser = argparse.ArgumentParser(prog="runner", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("run", help="install runtimes and time the benchmarks")
    p.add_argument("--selection", default="smoke", choices=sorted(config.selections))
    p.add_argument("--work", type=Path, required=True, help="empty scratch directory")
    p.add_argument("--runtimes", default="cpython,pypy,graalpy", help="interpreters or runtime ids")
    p.add_argument("--expensive-builds", action="store_true", help="also build PGO/LTO variants")
    p.add_argument("--benchmarks", help="comma-separated override (labelled 'custom')")

    p = commands.add_parser("collect", help="normalise a run into a data directory")
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--data", type=Path, required=True)

    p = commands.add_parser("merge", help="add validated results to the durable data directory")
    p.add_argument("--incoming", type=Path, required=True)
    p.add_argument("--data", type=Path, required=True)

    p = commands.add_parser("aggregate", help="rebuild comparisons and manifest.json")
    p.add_argument("--data", type=Path, required=True)

    p = commands.add_parser("loops", help="export --same-loops references from a stored run")
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--run", required=True, help="run_id of a non-exploratory run")
    p.add_argument("--out", type=Path, required=True)

    p = commands.add_parser("compare", help="print ratios against the baseline")
    p.add_argument("result", type=Path)

    args = parser.parse_args(argv)
    if args.command == "run":
        run(
            config,
            args.selection,
            args.work,
            set(args.runtimes.split(",")),
            expensive=args.expensive_builds,
            benchmarks=args.benchmarks.split(",") if args.benchmarks else None,
        )
    elif args.command == "collect":
        path = collect(config, args.work, args.data)
        aggregate(config, args.data)
        print(summarize(path, config.comparison))
    elif args.command == "merge":
        added, errors = merge(args.incoming, args.data)
        aggregate(config, args.data)
        print(f"added: {', '.join(added) or 'nothing'}")
        for error in errors:
            print(f"::error::rejected {error}", file=sys.stderr)
        return 1 if errors else 0
    elif args.command == "aggregate":
        print(f"{len(aggregate(config, args.data)['runs'])} runs indexed")
    elif args.command == "loops":
        for path in export_loops(args.data, args.run, args.out):
            print(path)
    elif args.command == "compare":
        print(summarize(args.result, config.comparison))
    return 0


if __name__ == "__main__":
    sys.exit(main())
