import argparse
import logging
import sys
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from inspector import report
from inspector.analyzer import analyze
from inspector.config import Settings, configure_logging, load_settings
from inspector.models import AnalysisResult
from inspector.scanner import DEFAULT_EXCLUDES

logger = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_ERROR = 1

SECTIONS: dict[str, Callable[[AnalysisResult], str]] = {
    "scan": report.modules_text,
    "imports": report.imports_text,
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="inspect",
        description="Static analysis of a Python project: modules, imports, cycles. "
        "The analysed code is never imported or executed.",
    )
    parser.add_argument(
        "-v", "--verbose", action="count", default=0, help="show logs (-v info, -vv debug)"
    )

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("path", type=Path, help="project directory to analyse")
    common.add_argument(
        "-e",
        "--exclude",
        action="append",
        default=[],
        metavar="PATTERN",
        help="extra file/directory name pattern to skip, can be repeated "
        f"(always skipped: {' '.join(DEFAULT_EXCLUDES)} and INSPECTOR_EXCLUDE)",
    )

    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    commands.add_parser("scan", parents=[common], help="list modules and their functions")
    commands.add_parser("imports", parents=[common], help="show import graph and cycles")
    report_parser = commands.add_parser("report", parents=[common], help="full report")
    report_parser.add_argument(
        "-f", "--format", choices=["text", "json"], default="text", help="output format"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point, returns exit code. argv=None reads sys.argv."""
    args = build_parser().parse_args(argv)

    try:
        settings = load_settings()
    except ValueError as error:
        return _fail(error)

    try:
        configure_logging(_with_verbosity(settings, args.verbose))
        result = analyze(args.path, exclude=(*settings.exclude, *args.exclude))
    except OSError as error:
        return _fail(error)

    if args.command == "report":
        print(report.to_json(result) if args.format == "json" else report.full_text(result))
    else:
        print(f"{report.summary(result)}\n\n{SECTIONS[args.command](result)}")
    return EXIT_OK


def _with_verbosity(settings: Settings, verbose: int) -> Settings:
    """-v raises log level to INFO, -vv to DEBUG; never lowers it."""
    if not verbose:
        return settings
    wanted = logging.INFO if verbose == 1 else logging.DEBUG
    current = logging.getLevelNamesMapping()[settings.log_level]
    return replace(settings, log_level=logging.getLevelName(min(wanted, current)))


def _fail(error: Exception) -> int:
    print(f"inspect: error: {error}", file=sys.stderr)
    return EXIT_ERROR


if __name__ == "__main__":
    err = main()
    sys.exit(err)
