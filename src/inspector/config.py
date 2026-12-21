import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from inspector.scanner import DEFAULT_EXCLUDES

PREFIX = "INSPECTOR_"


@dataclass(frozen=True, slots=True)
class Settings:
    """Application settings.

    db_path - SQLite file, relative to current directory
    log_level - logging level name
    log_file - log file, None means stderr
    exclude - name patterns skipped by scanner
    max_upload_mb, max_upload_files - web upload limits
    web_host, web_port - web server address
    """

    db_path: Path = Path("inspector.db")
    log_level: str = "WARNING"
    log_file: Path | None = None
    exclude: tuple[str, ...] = DEFAULT_EXCLUDES
    max_upload_mb: int = 5
    max_upload_files: int = 500
    web_host: str = "127.0.0.1"
    web_port: int = 8000


def load_settings(env: Mapping[str, str] | None = None, env_file: Path = Path(".env")) -> Settings:
    """Read settings: environment > .env file > defaults."""
    if env is None:
        file_values = {k: v for k, v in dotenv_values(env_file).items() if v is not None}
        env = {**file_values, **os.environ}

    defaults = Settings()
    log_file = env.get(f"{PREFIX}LOG_FILE")
    extra_exclude = env.get(f"{PREFIX}EXCLUDE", "")

    return Settings(
        db_path=Path(env.get(f"{PREFIX}DB_PATH", defaults.db_path)),
        log_level=_log_level(env.get(f"{PREFIX}LOG_LEVEL", defaults.log_level)),
        log_file=Path(log_file) if log_file else None,
        exclude=(*DEFAULT_EXCLUDES, *(p.strip() for p in extra_exclude.split(",") if p.strip())),
        max_upload_mb=_positive_int(env, "MAX_UPLOAD_MB", defaults.max_upload_mb),
        max_upload_files=_positive_int(env, "MAX_UPLOAD_FILES", defaults.max_upload_files),
        web_host=env.get(f"{PREFIX}WEB_HOST", defaults.web_host),
        web_port=_positive_int(env, "WEB_PORT", defaults.web_port),
    )


def configure_logging(settings: Settings) -> None:
    """Send logs to stderr or a file, never to stdout."""
    handler: logging.Handler
    if settings.log_file:
        handler = logging.FileHandler(settings.log_file, encoding="utf-8")
    else:
        handler = logging.StreamHandler()
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[handler],
        force=True,
    )


def _log_level(value: str) -> str:
    level = value.upper()
    if level not in logging.getLevelNamesMapping():
        raise ValueError(f"{PREFIX}LOG_LEVEL: unknown level '{value}'")
    return level


def _positive_int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = env.get(PREFIX + key)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(f"{PREFIX}{key}: expected an integer, got '{raw}'") from None
    if value < 1:
        raise ValueError(f"{PREFIX}{key}: must be >= 1, got {value}")
    return value
