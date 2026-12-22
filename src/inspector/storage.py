import json
import logging
import sqlite3
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from inspector.models import AnalysisResult, DiagnosticMessage, ImportRelation, Module, Severity
from inspector.report import to_dict

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at   TEXT    NOT NULL,
    root         TEXT    NOT NULL,
    module_count INTEGER NOT NULL,
    cycle_count  INTEGER NOT NULL,
    error_count  INTEGER NOT NULL,
    result_json  TEXT    NOT NULL
)
"""


class StorageError(Exception):
    """Storage cannot be opened, read or written."""


@dataclass(frozen=True, slots=True)
class RunInfo:
    """Saved analysis without its full result.

    id - run number
    created_at - ISO time in UTC
    root - analysed directory
    module_count, cycle_count, error_count - short statistics
    """

    id: int
    created_at: str
    root: str
    module_count: int
    cycle_count: int
    error_count: int


class Storage(ABC):
    """Anything that can save and load analysis results."""

    @abstractmethod
    def save(self, result: AnalysisResult) -> int: ...

    @abstractmethod
    def get(self, run_id: int) -> AnalysisResult | None: ...

    @abstractmethod
    def list_runs(self, limit: int = 20) -> list[RunInfo]: ...


def _utc_now() -> datetime:
    return datetime.now(UTC)


class SqliteStorage(Storage):
    """Storage in a SQLite file, one row per analysis run."""

    def __init__(self, path: Path, clock: Callable[[], datetime] = _utc_now) -> None:
        self._path = path
        self._clock = clock
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(SCHEMA)

    def save(self, result: AnalysisResult) -> int:
        """Save result, return its run id."""
        errors = sum(1 for d in result.diagnostics if d.severity == Severity.ERROR)
        row = (
            self._clock().isoformat(timespec="seconds"),
            str(result.root),
            len(result.modules),
            len(result.cycles),
            errors,
            json.dumps(to_dict(result), ensure_ascii=False),
        )
        with self._connect() as connection:
            cursor = connection.execute(
                "INSERT INTO runs (created_at, root, module_count, cycle_count, error_count,"
                " result_json) VALUES (?, ?, ?, ?, ?, ?)",
                row,
            )
        run_id = cursor.lastrowid
        assert run_id is not None
        logger.info("saved run %d to %s", run_id, self._path)
        return run_id

    def get(self, run_id: int) -> AnalysisResult | None:
        """Get saved result by id, None if there is no such run."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT result_json FROM runs WHERE id = ?", (run_id,)
            ).fetchone()
        if row is None:
            return None
        try:
            return _from_dict(json.loads(row[0]))
        except (ValueError, KeyError, TypeError) as error:
            raise StorageError(f"run {run_id} is corrupted: {error}") from error

    def list_runs(self, limit: int = 20) -> list[RunInfo]:
        """Latest runs first."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id, created_at, root, module_count, cycle_count, error_count"
                " FROM runs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [RunInfo(*row) for row in rows]

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Connection that commits on success, rolls back on error and is always closed."""
        try:
            connection = sqlite3.connect(self._path, timeout=5)
        except sqlite3.Error as error:
            raise StorageError(f"cannot open database {self._path}: {error}") from error
        try:
            with connection:  # commit / rollback only, does not close
                yield connection
        except sqlite3.Error as error:
            raise StorageError(f"database {self._path}: {error}") from error
        finally:
            connection.close()


def _from_dict(data: dict[str, Any]) -> AnalysisResult:
    """Inverse of report.to_dict."""
    return AnalysisResult(
        root=Path(data["root"]),
        modules=tuple(
            Module(m["full_name"], Path(m["path"]), m["is_package"], tuple(m["functions"]))
            for m in data["modules"]
        ),
        imports=tuple(ImportRelation(**r) for r in data["imports"]),
        diagnostics=tuple(
            DiagnosticMessage(
                severity=Severity(d["severity"]),
                timestamp=d["timestamp"],
                path=Path(d["path"]),
                message=d["message"],
                line=d["line"],
            )
            for d in data["diagnostics"]
        ),
        cycles=tuple(tuple(cycle) for cycle in data["cycles"]),
        duration_seconds=data["duration_seconds"],
    )
