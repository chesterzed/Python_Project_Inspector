from collections.abc import Callable
from pathlib import Path

from inspector.analyzer import analyze
from inspector.models import Severity


def test_demo_project(demo_project: Path) -> None:
    result = analyze(demo_project)

    assert [m.full_name for m in result.modules] == ["a", "b", "broken", "lonely"]
    assert result.cycles == (("a", "b"),)
    assert [(d.severity, d.path.name, d.line) for d in result.diagnostics] == [
        (Severity.ERROR, "broken.py", 1)
    ]


def test_isolated_module_is_listed_without_imports(demo_project: Path) -> None:
    result = analyze(demo_project)

    connected = {name for r in result.imports for name in (r.target_module, r.imported_module)}
    assert "lonely" in {m.full_name for m in result.modules}
    assert "lonely" not in connected


def test_package_gives_same_graph_from_parent_and_itself(
    make_project: Callable[[dict[str, str]], Path],
) -> None:
    root = make_project(
        {
            "app/__init__.py": "from .core import run\n",
            "app/core.py": "from . import helpers\n",
            "app/helpers.py": "from .core import run\n",
        }
    )

    from_parent = analyze(root)
    from_package = analyze(root / "app")

    assert from_parent.cycles == (("app.core", "app.helpers"),)
    assert from_package.cycles == from_parent.cycles
    assert from_package.imports == from_parent.imports


def test_excluded_file_is_not_analysed(demo_project: Path) -> None:
    result = analyze(demo_project, exclude=["broken.py"])

    assert result.diagnostics == ()
