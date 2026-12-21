"""Import graph: resolving imports and finding cycles."""

import logging
import time
from collections.abc import Iterable, Iterator, Mapping

from inspector.models import DiagnosticMessage, ImportRelation, Module, Severity
from inspector.parser import RawImport

logger = logging.getLogger(__name__)


def resolve_imports(
    modules: Iterable[Module], raw_imports: Mapping[str, Iterable[RawImport]]
) -> tuple[tuple[ImportRelation, ...], tuple[DiagnosticMessage, ...]]:
    """Convert raw imports to relations with absolute names."""
    by_name = {module.full_name: module for module in modules}
    relations: list[ImportRelation] = []
    diagnostics: list[DiagnosticMessage] = []

    for source, imports in raw_imports.items():
        module = by_name[source]
        seen: set[tuple[str, int]] = set()

        for raw in imports:
            base = _absolute_base(module, raw)
            if base is None:
                message = f"relative import beyond top-level package (line {raw.line})"
                diagnostics.append(_warning(module, message, raw.line))
                continue

            for target in _targets(base, raw, by_name):
                if target == source or (target, raw.line) in seen:
                    continue
                seen.add((target, raw.line))
                is_local = target in by_name
                if not is_local and target.split(".")[0] in by_name:
                    diagnostics.append(_warning(module, f"unresolved import '{target}'", raw.line))
                relations.append(
                    ImportRelation(
                        imported_module=target,
                        target_module=source,
                        line=raw.line,
                        is_local=is_local,
                    )
                )

    return tuple(relations), tuple(diagnostics)


def _absolute_base(module: Module, raw: RawImport) -> str | None:
    """Absolute name of the imported module, None if beyond top-level package."""
    if raw.level == 0:
        return raw.module or ""
    parts = module.full_name.split(".")
    package = parts if module.is_package else parts[:-1]
    if raw.level > len(package):
        return None
    package = package[: len(package) - (raw.level - 1)]
    if raw.module:
        package = [*package, raw.module]
    return ".".join(package)


def _targets(base: str, raw: RawImport, by_name: Mapping[str, Module]) -> Iterator[str]:
    """Modules that are actually imported."""
    if not raw.names:
        yield base
        return
    for name in raw.names:
        submodule = f"{base}.{name}" if base else name
        yield submodule if name != "*" and submodule in by_name else base


def find_cycles(relations: Iterable[ImportRelation]) -> tuple[tuple[str, ...], ...]:
    """Find cycles in local imports: ("a", "b") means a → b → a.

    Finds at least one cycle per group of connected modules, not all of them.
    """
    graph: dict[str, set[str]] = {}
    for relation in relations:
        if relation.is_local:
            graph.setdefault(relation.target_module, set()).add(relation.imported_module)

    found: set[tuple[str, ...]] = set()
    visited: set[str] = set()

    for start in sorted(graph):
        if start in visited:
            continue
        path = [start]
        on_path = {start: 0}
        stack = [iter(sorted(graph[start]))]
        visited.add(start)

        while stack:
            child = next(stack[-1], None)
            if child is None:
                stack.pop()
                del on_path[path.pop()]
            elif child in on_path:
                found.add(_rotate(tuple(path[on_path[child] :])))
            elif child not in visited:
                visited.add(child)
                on_path[child] = len(path)
                path.append(child)
                stack.append(iter(sorted(graph.get(child, ()))))

    return tuple(sorted(found))


def _rotate(cycle: tuple[str, ...]) -> tuple[str, ...]:
    """Rotate cycle so the smallest name goes first."""
    first = cycle.index(min(cycle))
    return cycle[first:] + cycle[:first]


def _warning(module: Module, message: str, line: int) -> DiagnosticMessage:
    return DiagnosticMessage(
        severity=Severity.WARNING,
        timestamp=int(time.time()),
        path=module.path,
        message=message,
        line=line,
    )
