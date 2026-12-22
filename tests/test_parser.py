from pathlib import Path

import pytest

from inspector.models import Severity
from inspector.parser import ParsedFile, RawImport, parse_file


def parse(tmp_path: Path, code: str) -> ParsedFile:
    path = tmp_path / "mod.py"
    path.write_text(code, encoding="utf-8")
    return parse_file(path, "mod")


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("import os", RawImport("os", (), 0, 1)),
        ("import os.path as p", RawImport("os.path", (), 0, 1)),
        ("from app import a, b", RawImport("app", ("a", "b"), 0, 1)),
        ("from app import *", RawImport("app", ("*",), 0, 1)),
        ("from . import sibling", RawImport(None, ("sibling",), 1, 1)),
        ("from ..core import X", RawImport("core", ("X",), 2, 1)),
    ],
)
def test_import_forms(tmp_path: Path, code: str, expected: RawImport) -> None:
    assert parse(tmp_path, code).imports == (expected,)


def test_nested_imports_are_found_in_line_order(tmp_path: Path) -> None:
    parsed = parse(tmp_path, "def run():\n    import json\n\nimport os\n")

    assert [(i.module, i.line) for i in parsed.imports] == [("json", 2), ("os", 4)]


def test_functions_and_methods_without_nested(tmp_path: Path) -> None:
    code = """
def main():
    def inner(): ...

async def fetch(): ...

class User:
    def save(self): ...
    class Meta:
        def table(self): ...
"""
    assert parse(tmp_path, code).module.functions == (
        "main",
        "fetch",
        "User.save",
        "User.Meta.table",
    )


def test_init_file_is_package(tmp_path: Path) -> None:
    path = tmp_path / "__init__.py"
    path.touch()

    assert parse_file(path, "app").module.is_package


def test_syntax_error_becomes_diagnostic(tmp_path: Path) -> None:
    parsed = parse(tmp_path, "import os\ndef broken(:\n")

    assert parsed.module.full_name == "mod"
    assert parsed.imports == ()
    (diagnostic,) = parsed.diagnostics
    assert diagnostic.severity == Severity.ERROR
    assert diagnostic.line == 2
    assert "syntax error" in diagnostic.message


def test_unreadable_file_becomes_diagnostic(tmp_path: Path) -> None:
    (diagnostic,) = parse_file(tmp_path / "missing.py", "missing").diagnostics

    assert diagnostic.severity == Severity.ERROR
    assert diagnostic.line is None


@pytest.mark.parametrize(
    "code",
    ["__import__('x')", "importlib.import_module('x')", "import_module('x')"],
)
def test_dynamic_import_gives_warning(tmp_path: Path, code: str) -> None:
    parsed = parse(tmp_path, code)

    assert parsed.imports == ()
    assert [(d.severity, d.line) for d in parsed.diagnostics] == [(Severity.WARNING, 1)]


def test_code_is_not_executed(tmp_path: Path) -> None:
    marker = tmp_path / "executed"

    parse(tmp_path, f"open({str(marker)!r}, 'w').close()\n")

    assert not marker.exists()


def test_declared_encoding_is_respected(tmp_path: Path) -> None:
    path = tmp_path / "legacy.py"
    path.write_bytes("# -*- coding: cp1251 -*-\nname = '\u041f'\n".encode("cp1251"))

    assert parse_file(path, "legacy").diagnostics == ()
