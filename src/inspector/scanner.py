import logging
from collections.abc import Iterable
from fnmatch import fnmatch
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_EXCLUDES: tuple[str, ...] = (".*", "__pycache__", "venv", "build", "dist")


def _is_excluded(name: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch(name, pattern) for pattern in patterns)


def find_python_files(root: Path, exclude: Iterable[str] = DEFAULT_EXCLUDES) -> list[Path]:
    """
    returns a list of paths of .py files
    """
    if not root.exists():
        raise FileNotFoundError(f"path does not exist: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"not a directory: {root}")

    patterns = tuple(exclude)

    def on_error(error: OSError) -> None:
        logger.warning("cannot read directory %s: %s", error.filename, error.strerror)

    files: list[Path] = []
    for dirpath, dirnames, filenames in root.walk(top_down=True, on_error=on_error):
        kept = sorted(d for d in dirnames if not _is_excluded(d, patterns))
        for skipped in set(dirnames) - set(kept):
            logger.debug("excluded directory %s", dirpath / skipped)
        dirnames[:] = kept

        for name in sorted(filenames):
            if name.endswith(".py") and not _is_excluded(name, patterns):
                files.append(dirpath / name)
    return files


def module_name(root: Path, path: Path) -> str:
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    if (root / "__init__.py").is_file():
        parts.insert(0, root.resolve().name)
    return ".".join(parts)
