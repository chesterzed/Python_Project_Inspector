import logging
import re
import sys
import zlib
from dataclasses import replace
from html import escape
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
from typing import BinaryIO
from zipfile import BadZipFile, ZipFile

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from inspector import report
from inspector.analyzer import analyze
from inspector.config import Settings, configure_logging, load_settings
from inspector.models import AnalysisResult
from inspector.storage import RunInfo, SqliteStorage, Storage, StorageError

logger = logging.getLogger(__name__)

UNPACKED_RATIO = 10  # unpacked sources may be this many times larger than the zip limit

STYLE = """
body { font-family: sans-serif; max-width: 60rem; margin: 2rem auto; padding: 0 1rem; }
table { border-collapse: collapse; }
th, td { padding: .3rem .8rem; border-bottom: 1px solid #ccc; text-align: left; }
pre { background: #f5f5f5; padding: 1rem; overflow-x: auto; }
"""


class UploadError(Exception):
    """Uploaded archive is invalid or too large."""


def create_app(settings: Settings, storage: Storage) -> FastAPI:
    """Web interface over the same analyzer and storage as CLI."""
    app = FastAPI(title="Python Project Inspector")

    @app.get("/")
    def index() -> HTMLResponse:
        return _page("Python Project Inspector", _index_body(storage.list_runs(), settings))

    @app.post("/reports")
    def upload(file: UploadFile) -> RedirectResponse:
        if (file.size or 0) > settings.max_upload_mb * 1024 * 1024:
            raise UploadError(f"archive is larger than {settings.max_upload_mb} MB")
        run_id = storage.save(_analyze_archive(file.file, file.filename or "", settings))
        return RedirectResponse(f"/reports/{run_id}", status_code=303)

    @app.get("/reports/{run_id}")
    def show(run_id: int) -> HTMLResponse:
        saved = storage.get(run_id)
        if saved is None:
            return _page("Not found", f"<p>Report {run_id} not found.</p>", 404)
        links = f'<p><a href="/">All reports</a> | <a href="/reports/{run_id}/json">JSON</a></p>'
        return _page(f"Report {run_id}", f"{links}<pre>{escape(report.full_text(saved))}</pre>")

    @app.get("/reports/{run_id}/json")
    def show_json(run_id: int) -> Response:
        saved = storage.get(run_id)
        if saved is None:
            raise HTTPException(404, f"report {run_id} not found")
        return Response(report.to_json(saved), media_type="application/json")

    @app.exception_handler(UploadError)
    def upload_error(request: Request, error: UploadError) -> HTMLResponse:
        logger.warning("upload rejected: %s", error)
        return _page("Upload rejected", f"<p>{escape(str(error))}</p>", 400)

    @app.exception_handler(StorageError)
    def storage_error(request: Request, error: StorageError) -> HTMLResponse:
        logger.error("storage failed: %s", error)
        return _page("Storage error", "<p>Reports are not available, see server logs.</p>", 500)

    return app


def _analyze_archive(file: BinaryIO, filename: str, settings: Settings) -> AnalysisResult:
    """Analyse a zip in a temporary directory; saved paths start with the archive name."""
    name = re.sub(r"\W+", "_", Path(filename).stem).strip("_")[:50] or "upload"
    with TemporaryDirectory(prefix="inspector-") as directory:
        target = Path(directory) / name
        target.mkdir()
        _unpack(file, target, settings)
        root = _project_root(target)
        return _relocate(analyze(root, settings.exclude), root, Path(name))


def _unpack(file: BinaryIO, target: Path, settings: Settings) -> None:
    """Check archive limits and paths, then extract only .py files."""
    try:
        with ZipFile(file) as archive:
            members = [info for info in archive.infolist() if not info.is_dir()]
            if len(members) > settings.max_upload_files:
                raise UploadError(f"archive has more than {settings.max_upload_files} files")
            for info in members:
                path = PureWindowsPath(info.filename)  # understands both / and \
                if path.anchor or ".." in path.parts:
                    raise UploadError(f"unsafe path in archive: {info.filename}")

            sources = [
                info
                for info in members
                if info.filename.endswith(".py") and not info.filename.startswith("__MACOSX/")
            ]
            if not sources:
                raise UploadError("archive has no Python files")
            limit_mb = settings.max_upload_mb * UNPACKED_RATIO
            if sum(info.file_size for info in sources) > limit_mb * 1024 * 1024:
                raise UploadError(f"unpacked sources are larger than {limit_mb} MB")
            for info in sources:
                archive.extract(info, target)
    except (BadZipFile, zlib.error, EOFError, RuntimeError) as error:  # RuntimeError: encrypted
        raise UploadError(f"cannot read zip archive: {error}") from error


def _project_root(directory: Path) -> Path:
    """Skip wrapper folders: project.zip often contains a single project/ folder."""
    while True:
        entries = list(directory.iterdir())
        if len(entries) != 1 or not entries[0].is_dir() or (entries[0] / "__init__.py").exists():
            return directory
        directory = entries[0]


def _relocate(result: AnalysisResult, old: Path, new: Path) -> AnalysisResult:
    """Replace temporary directory in all paths."""
    return replace(
        result,
        root=new,
        modules=tuple(replace(m, path=new / m.path.relative_to(old)) for m in result.modules),
        diagnostics=tuple(
            replace(d, path=new / d.path.relative_to(old)) for d in result.diagnostics
        ),
    )


def _index_body(runs: list[RunInfo], settings: Settings) -> str:
    rows = "".join(
        f'<tr><td><a href="/reports/{r.id}">{r.id}</a></td><td>{escape(r.created_at)}</td>'
        f"<td>{escape(r.root)}</td><td>{r.module_count}</td><td>{r.cycle_count}</td>"
        f"<td>{r.error_count}</td></tr>"
        for r in runs
    )
    table = (
        "<table><tr><th>ID</th><th>Created (UTC)</th><th>Project</th><th>Modules</th>"
        f"<th>Cycles</th><th>Errors</th></tr>{rows}</table>"
    )
    return f"""
<form action="/reports" method="post" enctype="multipart/form-data">
  <label>Project zip, up to {settings.max_upload_mb} MB:
    <input type="file" name="file" accept=".zip" required></label>
  <button>Analyse</button>
</form>
<h2>Saved reports</h2>
{table if runs else "<p>No saved reports.</p>"}
"""


def _page(title: str, body: str, status_code: int = 200) -> HTMLResponse:
    """HTML page; body must be already escaped."""
    return HTMLResponse(
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{escape(title)}</title>'
        f"<style>{STYLE}</style></head><body><h1>{escape(title)}</h1>{body}</body></html>",
        status_code=status_code,
    )


def main() -> None:
    """Run web server with settings from environment and .env."""
    try:
        settings = load_settings()
        configure_logging(settings)
        app = create_app(settings, SqliteStorage(settings.db_path))
    except (ValueError, OSError, StorageError) as error:
        sys.exit(f"inspect: error: {error}")
    print(f"Open http://{settings.web_host}:{settings.web_port}", file=sys.stderr)
    uvicorn.run(app, host=settings.web_host, port=settings.web_port, log_config=None)


if __name__ == "__main__":
    main()
