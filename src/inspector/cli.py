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
from inspector.storage import RunInfo, SqliteStorage, Storage, StorageError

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

    project = argparse.ArgumentParser(add_help=False)
    project.add_argument("path", type=Path, help="project directory to analyse")
    project.add_argument(
        "-e",
        "--exclude",
        action="append",
        default=[],
        metavar="PATTERN",
        help="extra file/directory name pattern to skip, can be repeated "
        f"(always skipped: {' '.join(DEFAULT_EXCLUDES)} and INSPECTOR_EXCLUDE)",
    )
    output = argparse.ArgumentParser(add_help=False)
    output.add_argument(
        "-f", "--format", choices=["text", "json"], default="text", help="output format"
    )

    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    commands.add_parser("scan", parents=[project], help="list modules and their functions")
    commands.add_parser("imports", parents=[project], help="show import graph and cycles")
    commands.add_parser("report", parents=[project, output], help="full report, saved to storage")
    history = commands.add_parser("history", help="list saved reports")
    history.add_argument("-n", "--limit", type=_positive_int, default=20, help="how many to show")
    show = commands.add_parser("show", parents=[output], help="print a saved report")
    show.add_argument("run_id", type=_positive_int, help="report id from `inspect history`")
    return parser


def main(argv: Sequence[str] | None = None, storage: Storage | None = None) -> int:
    """CLI entry point, returns exit code. argv=None reads sys.argv."""
    args = build_parser().parse_args(argv)

    try:
        settings = load_settings()
    except ValueError as error:
        return _fail(error)

    def open_storage() -> Storage:
        return storage if storage is not None else SqliteStorage(settings.db_path)

    try:
        configure_logging(_with_verbosity(settings, args.verbose))
        return _run(args, settings, open_storage)
    except (OSError, StorageError) as error:
        return _fail(error)


def _run(args: argparse.Namespace, settings: Settings, open_storage: Callable[[], Storage]) -> int:
    if args.command == "history":
        print(_history_text(open_storage().list_runs(args.limit)))
        return EXIT_OK

    if args.command == "show":
        saved = open_storage().get(args.run_id)
        if saved is None:
            return _fail(f"report {args.run_id} not found, see `inspect history`")
        print(_render(saved, args.format))
        return EXIT_OK

    result = analyze(args.path, exclude=(*settings.exclude, *args.exclude))
    if args.command == "report":
        run_id = open_storage().save(result)
        print(_render(result, args.format))
        print(f"Saved as report {run_id}", file=sys.stderr)
    else:
        print(f"{report.summary(result)}\n\n{SECTIONS[args.command](result)}")
    return EXIT_OK


def _render(result: AnalysisResult, output_format: str) -> str:
    return report.to_json(result) if output_format == "json" else report.full_text(result)


def _history_text(runs: list[RunInfo]) -> str:
    """Saved reports as a table."""
    if not runs:
        return "No saved reports."
    lines = [f"{'ID':>4}  {'CREATED (UTC)':<25} {'MODULES':>7} {'CYCLES':>6} {'ERRORS':>6}  ROOT"]
    lines.extend(
        f"{r.id:>4}  {r.created_at:<25} {r.module_count:>7} {r.cycle_count:>6}"
        f" {r.error_count:>6}  {r.root}"
        for r in runs
    )
    return "\n".join(lines)


def _with_verbosity(settings: Settings, verbose: int) -> Settings:
    """-v raises log level to INFO, -vv to DEBUG; never lowers it."""
    if not verbose:
        return settings
    wanted = logging.INFO if verbose == 1 else logging.DEBUG
    current = logging.getLevelNamesMapping()[settings.log_level]
    return replace(settings, log_level=logging.getLevelName(min(wanted, current)))


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError(f"must be >= 1, got {number}")
    return number


def _fail(error: Exception | str) -> int:
    print(f"inspect: error: {error}", file=sys.stderr)
    return EXIT_ERROR


if __name__ == "__main__":
    err = main()
    sys.exit(err)
