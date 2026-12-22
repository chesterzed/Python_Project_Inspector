from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from inspector.cli import main
from inspector.config import Settings
from inspector.storage import SqliteStorage
from inspector.web import create_app

CYCLE = {"a.py": "import b\n", "b.py": "import a\n"}


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "web.db"


@pytest.fixture
def storage(db_path: Path) -> SqliteStorage:
    return SqliteStorage(db_path)


@pytest.fixture
def client(storage: SqliteStorage) -> TestClient:
    return TestClient(create_app(Settings(max_upload_mb=1, max_upload_files=5), storage))


def make_zip(files: dict[str, str]) -> bytes:
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for name, code in files.items():
            archive.writestr(name, code)
    return buffer.getvalue()


def upload(client: TestClient, content: bytes) -> Response:
    """Upload demo.zip and follow redirect to the report."""
    return client.post("/reports", files={"file": ("demo.zip", content, "application/zip")})


def test_upload_redirects_to_report(client: TestClient) -> None:
    response = upload(client, make_zip(CYCLE))

    assert response.status_code == 200
    assert response.url.path == "/reports/1"
    assert "a → b → a" in response.text


def test_saved_paths_start_with_archive_name(client: TestClient, storage: SqliteStorage) -> None:
    upload(client, make_zip({"a.py": "", "broken.py": "def broken(:\n"}))

    result = storage.get(1)
    assert result is not None
    assert result.root == Path("demo")
    assert [m.path for m in result.modules] == [Path("demo/a.py"), Path("demo/broken.py")]
    assert [d.path for d in result.diagnostics] == [Path("demo/broken.py")]


def test_wrapper_folder_is_skipped(client: TestClient, storage: SqliteStorage) -> None:
    upload(client, make_zip({f"project/{name}": code for name, code in CYCLE.items()}))

    result = storage.get(1)
    assert result is not None
    assert result.cycles == (("a", "b"),)


def test_reports_are_shared_with_cli(
    client: TestClient,
    storage: SqliteStorage,
    demo_project: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    upload(client, make_zip(CYCLE))
    assert main(["show", "1"], storage) == 0
    assert "a → b → a" in capsys.readouterr().out

    assert main(["report", str(demo_project)], storage) == 0
    assert str(demo_project) in client.get("/").text
    assert "lonely" in client.get("/reports/2").text


def test_json_report(client: TestClient) -> None:
    upload(client, make_zip(CYCLE))

    assert client.get("/reports/1/json").json()["cycles"] == [["a", "b"]]


@pytest.mark.parametrize("url", ["/reports/99", "/reports/99/json"])
def test_unknown_report_is_404(client: TestClient, url: str) -> None:
    assert client.get(url).status_code == 404


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"not a zip", "cannot read zip archive"),
        (make_zip({"notes.txt": "hello"}), "no Python files"),
        (make_zip({"../evil.py": ""}), "unsafe path"),
        (make_zip({"/etc/evil.py": ""}), "unsafe path"),
        (make_zip({"C:\\evil.py": ""}), "unsafe path"),
        (make_zip({f"m{i}.py": "" for i in range(6)}), "more than 5 files"),
        (b"0" * (1024 * 1024 + 1), "larger than 1 MB"),
        (make_zip({"bomb.py": " " * (11 * 1024 * 1024)}), "larger than 10 MB"),
    ],
    ids=[
        "not-zip",
        "no-python",
        "parent-path",
        "absolute-path",
        "windows-path",
        "too-many-files",
        "too-large",
        "zip-bomb",
    ],
)
def test_bad_archive_is_rejected(
    client: TestClient, storage: SqliteStorage, content: bytes, message: str
) -> None:
    response = upload(client, content)

    assert response.status_code == 400
    assert message in response.text
    assert storage.list_runs() == []


def test_names_from_archive_are_escaped(client: TestClient) -> None:
    response = upload(client, make_zip({"<script>.py": ""}))

    assert "&lt;script&gt;" in response.text
    assert "<script>" not in response.text


def test_storage_failure_gives_error_page(client: TestClient, db_path: Path) -> None:
    db_path.write_bytes(b"not a database" * 100)

    response = client.get("/")

    assert response.status_code == 500
    assert "see server logs" in response.text
