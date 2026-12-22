import json
import logging
import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from inspector.cli import main
from inspector.config import PREFIX
from inspector.models import AnalysisResult
from inspector.storage import RunInfo, Storage


class InMemoryStorage(Storage):
    """Test replacement for SqliteStorage."""

    def __init__(self) -> None:
        self._results: list[AnalysisResult] = []

    def save(self, result: AnalysisResult) -> int:
        self._results.append(result)
        return len(self._results)

    def get(self, run_id: int) -> AnalysisResult | None:
        return self._results[run_id - 1] if run_id <= len(self._results) else None

    def list_runs(self, limit: int = 20) -> list[RunInfo]:
        runs = [
            RunInfo(i, "2026-01-01T00:00:00+00:00", str(r.root), len(r.modules), len(r.cycles), 0)
            for i, r in enumerate(self._results, start=1)
        ]
        return runs[::-1][:limit]


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No user .env, INSPECTOR_* variables or leftover log handlers."""
    monkeypatch.chdir(tmp_path)
    for name in list(os.environ):
        if name.startswith(PREFIX):
            monkeypatch.delenv(name)
    yield
    logging.basicConfig(level=logging.WARNING, handlers=[logging.NullHandler()], force=True)


def test_scan_lists_functions_and_creates_no_database(
    demo_project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["scan", str(demo_project)]) == 0

    out = capsys.readouterr().out
    assert "lonely" in out
    assert "    alone" in out
    assert not (tmp_path / "inspector.db").exists()


def test_imports_shows_cycle_with_locations(
    demo_project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["imports", str(demo_project)]) == 0

    out = capsys.readouterr().out
    assert "a → b → a" in out
    assert f"{demo_project / 'a.py'}:1" in out
    assert f"{demo_project / 'b.py'}:2" in out


def test_show_prints_saved_report(demo_project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    storage = InMemoryStorage()

    assert main(["report", str(demo_project)], storage) == 0
    reported = capsys.readouterr()
    assert main(["show", "1"], storage) == 0
    shown = capsys.readouterr()

    assert "Saved as report 1" in reported.err
    assert shown.out == reported.out


def test_report_survives_restart(
    demo_project: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("INSPECTOR_DB_PATH", str(tmp_path / "custom.db"))

    assert main(["report", str(demo_project)]) == 0
    capsys.readouterr()
    assert main(["history"]) == 0
    assert str(demo_project) in capsys.readouterr().out
    assert main(["show", "1"]) == 0
    assert "a → b → a" in capsys.readouterr().out


def test_json_output_is_not_mixed_with_logs(
    demo_project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["-v", "report", str(demo_project), "-f", "json"], InMemoryStorage()) == 0

    captured = capsys.readouterr()
    assert json.loads(captured.out)["cycles"] == [["a", "b"]]
    assert "INFO" in captured.err


def test_excludes_from_option_and_environment(
    demo_project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("INSPECTOR_EXCLUDE", "broken.py")

    assert main(["scan", str(demo_project), "-e", "lonely.py"]) == 0

    out = capsys.readouterr().out
    assert "a.py" in out
    assert "broken.py" not in out
    assert "lonely.py" not in out


def test_empty_history(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["history"], InMemoryStorage()) == 0
    assert "No saved reports" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["scan", "missing"], "does not exist"),
        (["show", "99"], "not found"),
    ],
)
def test_expected_errors(
    argv: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(argv, InMemoryStorage()) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert message in captured.err


def test_bad_setting_is_reported(
    demo_project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("INSPECTOR_WEB_PORT", "abc")

    assert main(["scan", str(demo_project)]) == 1
    assert "INSPECTOR_WEB_PORT" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [[], ["unknown"], ["scan"], ["show", "0"], ["history", "-n", "x"], ["show", "1", "-f", "xml"]],
)
def test_invalid_arguments_exit_with_2(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as error:
        main(argv)

    assert error.value.code == 2
