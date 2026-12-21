import ast
import logging
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from inspector.models import DiagnosticMessage, Module, Severity

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RawImport:
    module: str | None
    names: tuple[str, ...]
    level: int
    line: int


@dataclass(frozen=True, slots=True)
class ParsedFile:
    """Result of parsing one file."""

    module: Module
    imports: tuple[RawImport, ...]
    diagnostics: tuple[DiagnosticMessage, ...]


def parse_file(path: Path, name: str) -> ParsedFile:
    """Parse a file; read and syntax errors go to diagnostics."""
    is_package = path.name == "__init__.py"
    logger.debug("parsing %s as %s", path, name)

    try:
        source = path.read_bytes()
        tree = ast.parse(source, filename=str(path))
    except OSError as error:
        return _failed(path, name, is_package, f"cannot read file: {error.strerror}")
    except SyntaxError as error:
        line = error.lineno if error.lineno and error.lineno > 0 else None
        return _failed(path, name, is_package, f"syntax error: {error.msg}", line)

    module = Module(name, path, is_package, functions=tuple(_collect_functions(tree.body)))
    imports: list[RawImport] = []
    diagnostics: list[DiagnosticMessage] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(RawImport(alias.name, (), 0, node.lineno) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names = tuple(alias.name for alias in node.names)
            imports.append(RawImport(node.module, names, node.level, node.lineno))
        elif isinstance(node, ast.Call) and _is_dynamic_import(node):
            message = "dynamic import is not analysed"
            diagnostics.append(_diagnostic(Severity.WARNING, path, message, node.lineno))

    imports.sort(key=lambda item: item.line)
    diagnostics.sort(key=lambda item: item.line or 0)
    return ParsedFile(module, tuple(imports), tuple(diagnostics))


def _collect_functions(body: list[ast.stmt], prefix: str = "") -> Iterator[str]:
    """Names of functions and class methods, nested functions are skipped."""
    for node in body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield prefix + node.name
        elif isinstance(node, ast.ClassDef):
            yield from _collect_functions(node.body, f"{prefix}{node.name}.")


def _is_dynamic_import(call: ast.Call) -> bool:
    """Check for __import__() or import_module() call."""
    func = call.func
    if isinstance(func, ast.Name):
        return func.id in {"__import__", "import_module"}
    if isinstance(func, ast.Attribute):
        return func.attr == "import_module"
    return False


def _failed(
    path: Path, name: str, is_package: bool, message: str, line: int | None = None
) -> ParsedFile:
    """Result for a file that could not be parsed."""
    module = Module(name, path, is_package)
    return ParsedFile(module, (), (_diagnostic(Severity.ERROR, path, message, line),))


def _diagnostic(
    severity: Severity, path: Path, message: str, line: int | None = None
) -> DiagnosticMessage:
    return DiagnosticMessage(
        severity=severity,
        timestamp=int(time.time()),
        path=path,
        message=message,
        line=line,
    )
