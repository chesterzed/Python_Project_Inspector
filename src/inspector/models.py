from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class Severity(StrEnum):
    """Message error level."""

    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


@dataclass(frozen=True, slots=True)
class Module:
    """Python file in the project

    full_name - \"import full name\"
    path - file path
    is_package - boolean field reflects if its a package
    functions - function and methods names .
    """

    full_name: str
    path: Path
    is_package: bool
    functions: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.full_name:
            raise ValueError("full_name must be non-empty")


@dataclass(frozen=True, slots=True)
class DiagnosticMessage:
    """Diagnostic Message: error, dynamic import etc."""

    severity: Severity
    timestamp: int
    path: Path
    message: str
    line: int | None = None

    def __post_init__(self) -> None:
        if self.line is not None and self.line < 1:
            raise ValueError(f"line must be >= 1, got {self.line}")


@dataclass(frozen=True, slots=True)
class ImportRelation:
    """
    Connections between modules.

    imported_module - imported file
    target_module - file where 'import math' has written
    line - import line number in file
    is_local - is user created package
    """

    imported_module: str
    target_module: str
    line: int
    is_local: bool

    def __post_init__(self) -> None:
        if not self.imported_module or not self.target_module:
            raise ValueError("source and target must be non-empty")
        if self.line < 1:
            raise ValueError(f"line must be >= 1, got {self.line}")


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    """Analysis Result
    root: Path
    modules: tuple[Module, ...]
    imports: tuple[ImportRelation, ...]
    diagnostics: tuple[DiagnosticMessage, ...]
    cycles - a → b → a.
    duration_seconds: float
    """

    root: Path
    modules: tuple[Module, ...]
    imports: tuple[ImportRelation, ...]
    diagnostics: tuple[DiagnosticMessage, ...]
    cycles: tuple[tuple[str, ...], ...]
    duration_seconds: float
