"""CLI entrypoint for logslim."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .core import slim_logs


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="logslim",
        description="Compress verbose logs and stack traces into compact, LLM-ready summaries.",
    )
    p.add_argument(
        "file",
        nargs="?",
        help="Log file to read (reads from stdin if omitted or '-')",
    )
    p.add_argument(
        "-e",
        "--errors-only",
        action="store_true",
        help="Keep only error/exception blocks with surrounding context",
    )
    p.add_argument(
        "-C",
        "--context",
        type=int,
        default=2,
        help="Lines of context around each error in --errors-only mode (default: 2)",
    )
    p.add_argument(
        "-m",
        "--max-lines",
        type=int,
        default=200,
        help="Maximum output lines (default: 200; 0 = unlimited)",
    )
    p.add_argument(
        "--keep-timestamps",
        action="store_true",
        help="Preserve leading timestamps instead of stripping them",
    )
    p.add_argument(
        "--no-collapse-vendor",
        action="store_true",
        help="Do not collapse vendor/node_modules/site-packages stack frames",
    )
    p.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit structured JSON (ideal for AI agents and scripts)",
    )
    p.add_argument(
        "--stats",
        action="store_true",
        help="Print compression and token-savings summary to stderr",
    )
    p.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.file and args.file != "-":
        path = Path(args.file)
        if not path.is_file():
            print(f"logslim: file not found: {args.file}", file=sys.stderr)
            return 2
        raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    else:
        if sys.stdin.isatty():
            parser.print_help(sys.stderr)
            return 2
        raw_lines = sys.stdin.read().splitlines()

    result = slim_logs(
        raw_lines,
        errors_only=args.errors_only,
        context=max(0, args.context),
        max_lines=max(0, args.max_lines),
        keep_timestamps=args.keep_timestamps,
        collapse_vendor=not args.no_collapse_vendor,
    )

    if args.as_json:
        print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
    else:
        if result.lines:
            print("\n".join(result.lines))

    if args.stats and not args.as_json:
        print(
            f"[logslim] lines: {result.input_lines} -> {result.output_lines} | "
            f"est tokens: ~{result.est_input_tokens} -> ~{result.est_output_tokens} "
            f"(-{result.reduction_pct}%) | errors: {result.error_count} | "
            f"warnings: {result.warning_count}",
            file=sys.stderr,
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
