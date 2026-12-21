import json
from dataclasses import asdict
from typing import Any

from inspector.models import AnalysisResult, Severity


def summary(result: AnalysisResult) -> str:
    """Short summary."""
    local = sum(1 for relation in result.imports if relation.is_local)
    errors = sum(1 for d in result.diagnostics if d.severity == Severity.ERROR)
    warnings = sum(1 for d in result.diagnostics if d.severity == Severity.WARNING)
    return "\n".join(
        [
            f"Project:     {result.root}",
            f"Modules:     {len(result.modules)}"
            f" ({sum(1 for m in result.modules if m.is_package)} packages)",
            f"Functions:   {sum(len(m.functions) for m in result.modules)}",
            f"Imports:     {local} local, {len(result.imports) - local} external",
            f"Cycles:      {len(result.cycles)}",
            f"Diagnostics: {errors} errors, {warnings} warnings",
            f"Time:        {result.duration_seconds:.3f} s",
        ]
    )


def modules_text(result: AnalysisResult) -> str:
    """Modules and their functions."""
    lines: list[str] = []
    for module in result.modules:
        kind = " [package]" if module.is_package else ""
        lines.append(f"{module.full_name}{kind}  ({module.path})")
        lines.extend(f"    {name}" for name in module.functions)
    return "\n".join(lines) or "No modules found."


def imports_text(result: AnalysisResult) -> str:
    """Local imports, external dependencies and cycles."""
    lines = ["Local imports:"]
    lines.extend(
        f"    {r.target_module} → {r.imported_module}  (line {r.line})"
        for r in result.imports
        if r.is_local
    )
    external = sorted({r.imported_module.split(".")[0] for r in result.imports if not r.is_local})
    lines.append(f"External: {', '.join(external) or '-'}")
    lines.append("")
    lines.append(cycles_text(result))
    return "\n".join(lines)


def cycles_text(result: AnalysisResult) -> str:
    """Cycles as a → b → a with import locations."""
    if not result.cycles:
        return "No import cycles."
    paths = {module.full_name: module.path for module in result.modules}
    lines_of: dict[tuple[str, str], int] = {}
    for r in result.imports:
        lines_of.setdefault((r.target_module, r.imported_module), r.line)

    lines = [f"Import cycles ({len(result.cycles)}):"]
    for cycle in result.cycles:
        lines.append("    " + " → ".join([*cycle, cycle[0]]))
        for current, following in zip(cycle, cycle[1:] + cycle[:1], strict=True):
            location = f"{paths[current]}:{lines_of[(current, following)]}"
            lines.append(f"        {current} imports {following}  ({location})")
    return "\n".join(lines)


def diagnostics_text(result: AnalysisResult) -> str:
    if not result.diagnostics:
        return "No diagnostics."
    lines = ["Diagnostics:"]
    for d in result.diagnostics:
        where = f"{d.path}:{d.line}" if d.line else str(d.path)
        lines.append(f"    [{d.severity}] {where}: {d.message}")
    return "\n".join(lines)


def full_text(result: AnalysisResult) -> str:
    """Full text report (for `inspect report`)."""
    sections = (summary, modules_text, imports_text, diagnostics_text)
    return "\n\n".join(section(result) for section in sections)


def to_dict(result: AnalysisResult) -> dict[str, Any]:
    """Result as a dict of simple types."""
    data: dict[str, Any] = json.loads(json.dumps(asdict(result), default=str))
    return data


def to_json(result: AnalysisResult) -> str:
    return json.dumps(to_dict(result), indent=2, ensure_ascii=False)
