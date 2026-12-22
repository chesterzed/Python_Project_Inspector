from pathlib import Path

import pytest

from inspector.graph import find_cycles, resolve_imports
from inspector.models import ImportRelation, Module, Severity
from inspector.parser import RawImport

MODULES = (
    Module("main", Path("main.py"), is_package=False),
    Module("app", Path("app/__init__.py"), is_package=True),
    Module("app.utils", Path("app/utils.py"), is_package=False),
    Module("app.sub", Path("app/sub/__init__.py"), is_package=True),
    Module("app.sub.deep", Path("app/sub/deep.py"), is_package=False),
)


def edge(source: str, target: str, is_local: bool = True) -> ImportRelation:
    return ImportRelation(imported_module=target, target_module=source, line=1, is_local=is_local)


@pytest.mark.parametrize(
    ("source", "raw", "target", "is_local"),
    [
        # absolute
        ("main", RawImport("os", (), 0, 1), "os", False),
        ("main", RawImport("app.utils", (), 0, 1), "app.utils", True),
        ("main", RawImport("app", ("utils",), 0, 1), "app.utils", True),
        ("main", RawImport("app", ("CONFIG",), 0, 1), "app", True),
        ("main", RawImport("app", ("*",), 0, 1), "app", True),
        # relative from a module
        ("app.sub.deep", RawImport(None, ("NAME",), 1, 1), "app.sub", True),
        ("app.sub.deep", RawImport("utils", ("x",), 2, 1), "app.utils", True),
        # relative from __init__.py
        ("app.sub", RawImport(None, ("deep",), 1, 1), "app.sub.deep", True),
        ("app.sub", RawImport("utils", ("x",), 2, 1), "app.utils", True),
    ],
)
def test_resolve_import(source: str, raw: RawImport, target: str, is_local: bool) -> None:
    relations, diagnostics = resolve_imports(MODULES, {source: [raw]})

    assert relations == (edge(source, target, is_local),)
    assert diagnostics == ()


def test_names_from_one_module_give_one_relation() -> None:
    relations, _ = resolve_imports(MODULES, {"main": [RawImport("app", ("A", "B"), 0, 1)]})

    assert relations == (edge("main", "app"),)


def test_package_does_not_import_itself() -> None:
    relations, _ = resolve_imports(MODULES, {"app": [RawImport(None, ("NAME",), 1, 1)]})

    assert relations == ()


@pytest.mark.parametrize(("source", "level"), [("main", 1), ("app.utils", 2)])
def test_relative_import_beyond_top_level(source: str, level: int) -> None:
    relations, diagnostics = resolve_imports(
        MODULES, {source: [RawImport(None, ("x",), level, 1)]}
    )

    assert relations == ()
    assert [d.severity for d in diagnostics] == [Severity.WARNING]


def test_missing_local_module_gives_warning() -> None:
    relations, diagnostics = resolve_imports(
        MODULES, {"main": [RawImport("app.missing", (), 0, 1)]}
    )

    assert relations == (edge("main", "app.missing", is_local=False),)
    assert "app.missing" in diagnostics[0].message


@pytest.mark.parametrize(
    ("edges", "expected"),
    [
        ([], ()),
        ([("a", "b"), ("b", "c")], ()),
        ([("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")], ()),
        ([("a", "b"), ("b", "a")], (("a", "b"),)),
        ([("c", "a"), ("a", "b"), ("b", "c")], (("a", "b", "c"),)),
        ([("a", "b"), ("b", "c"), ("c", "b")], (("b", "c"),)),
        ([("a", "b"), ("b", "a"), ("x", "y"), ("y", "x")], (("a", "b"), ("x", "y"))),
    ],
    ids=["empty", "chain", "diamond", "pair", "triple", "tail", "two-cycles"],
)
def test_find_cycles(edges: list[tuple[str, str]], expected: tuple[tuple[str, ...], ...]) -> None:
    relations = [edge(source, target) for source, target in edges]

    assert find_cycles(relations) == expected
    assert find_cycles(reversed(relations)) == expected


def test_external_imports_do_not_make_cycles() -> None:
    assert find_cycles([edge("a", "b"), edge("b", "a", is_local=False)]) == ()


def test_long_cycle_does_not_hit_recursion_limit() -> None:
    names = [f"m{i:04}" for i in range(5000)]
    relations = [edge(a, b) for a, b in zip(names, names[1:] + names[:1], strict=True)]

    assert find_cycles(relations) == (tuple(names),)
