import logging
import time
from collections.abc import Iterable
from pathlib import Path

from inspector.models import AnalysisResult, DiagnosticMessage, ImportRelation, Module
from inspector.parser import RawImport, parse_file
from inspector.scanner import DEFAULT_EXCLUDES, find_python_files, module_name

logger = logging.getLogger(__name__)


def analyze(root: Path, exclude: Iterable[str] = DEFAULT_EXCLUDES) -> AnalysisResult:
    """analize project in root folder"""
    started = time.perf_counter()

    files = find_python_files(root, exclude)
    logger.info("analysing %d files in %s", len(files), root)

    modules: list[Module] = []
    raw_imports: dict[str, tuple[RawImport, ...]] = {}
    diagnostics: list[DiagnosticMessage] = []
    for path in files:
        name = module_name(root, path)
        parsed = parse_file(path, name)
        modules.append(parsed.module)
        raw_imports[name] = parsed.imports
        diagnostics.extend(parsed.diagnostics)

    imports: tuple[ImportRelation, ...] = ()
    cycles: tuple[tuple[str, ...], ...] = ()

    duration = time.perf_counter() - started
    logger.info("analysis finished in %.3f s", duration)
    return AnalysisResult(
        root=root,
        modules=tuple(modules),
        imports=imports,
        diagnostics=tuple(diagnostics),
        cycles=cycles,
        duration_seconds=duration,
    )
