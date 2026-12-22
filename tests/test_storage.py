import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from inspector.analyzer import analyze
from inspector.storage import RunInfo, SqliteStorage, StorageError


def fixed_clock() -> datetime:
    return datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "data" / "test.db"


def test_saved_result_is_equal_after_reopening(db_path: Path, demo_project: Path) -> None:
    result = analyze(demo_project)

    run_id = SqliteStorage(db_path).save(result)

    assert SqliteStorage(db_path).get(run_id) == result


def test_unknown_run_is_none(db_path: Path) -> None:
    assert SqliteStorage(db_path).get(1) is None


def test_list_runs_has_statistics(db_path: Path, demo_project: Path) -> None:
    storage = SqliteStorage(db_path, clock=fixed_clock)
    storage.save(analyze(demo_project))

    assert storage.list_runs() == [
        RunInfo(
            id=1,
            created_at="2026-01-02T03:04:05+00:00",
            root=str(demo_project),
            module_count=4,
            cycle_count=1,
            error_count=1,
        )
    ]


def test_list_runs_newest_first_with_limit(db_path: Path, demo_project: Path) -> None:
    storage = SqliteStorage(db_path)
    result = analyze(demo_project)
    for _ in range(3):
        storage.save(result)

    assert [run.id for run in storage.list_runs(limit=2)] == [3, 2]


def test_not_a_database_raises(tmp_path: Path) -> None:
    path = tmp_path / "notes.db"
    path.write_text("not a database\n" * 100, encoding="utf-8")

    with pytest.raises(StorageError):
        SqliteStorage(path)


def test_corrupted_result_raises(db_path: Path, demo_project: Path) -> None:
    storage = SqliteStorage(db_path)
    run_id = storage.save(analyze(demo_project))
    with closing(sqlite3.connect(db_path)) as connection, connection:
        connection.execute("UPDATE runs SET result_json = '{}'")

    with pytest.raises(StorageError, match="corrupted"):
        storage.get(run_id)
