from pathlib import Path

import pytest

from inspector.scanner import DEFAULT_EXCLUDES, find_python_files, module_name


@pytest.fixture
def project(tmp_path: Path) -> Path:
    files = (
        "main.py",
        "app/__init__.py",
        "app/utils.py",
        "app/sub/__init__.py",
        "app/sub/deep.py",
        "notes.txt",
        ".venv/library.py",
        "app/__pycache__/cached.py",
    )
    root = tmp_path / "project"

    for name in files:
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
    return root


def relative_names(root: Path, files: list[Path]) -> list[str]:
    return [file.relative_to(root).as_posix() for file in files]


def test_finds_python_files_in_stable_order(project: Path) -> None:
    assert relative_names(project, find_python_files(project)) == [
        "main.py",
        "app/__init__.py",
        "app/utils.py",
        "app/sub/__init__.py",
        "app/sub/deep.py",
    ]


def test_custom_exclude_skips_directory_and_file(project: Path) -> None:
    files = find_python_files(project, exclude=(*DEFAULT_EXCLUDES, "sub", "main.py"))

    assert relative_names(project, files) == ["app/__init__.py", "app/utils.py"]


def test_empty_dir_empty_list(tmp_path: Path) -> None:
    assert find_python_files(tmp_path) == []


def test_missing_path_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        find_python_files(tmp_path / "missing")


def test_file_instead_of_directory_raises(project: Path) -> None:
    with pytest.raises(NotADirectoryError):
        find_python_files(project / "main.py")


@pytest.mark.parametrize(
    ("root", "path", "expected"),
    [
        (".", "main.py", "main"),
        (".", "app/__init__.py", "app"),
        (".", "app/sub/deep.py", "app.sub.deep"),
        ("app", "app/__init__.py", "app"),
        ("app", "app/utils.py", "app.utils"),
    ],
)
def test_module_name(project: Path, root: str, path: str, expected: str) -> None:
    assert module_name(project / root, project / path) == expected
