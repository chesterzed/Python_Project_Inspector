# Python Project Inspector

A tool that reads the source files of a Python project, builds its import graph and reports
import cycles and broken files. The analysed code is **never imported or executed**: files are
only parsed with the standard `ast` module.

It has two interfaces, a command line and a web page, which share the same analyzer and the same
SQLite database. A report created in one is visible in the other.

## Setup

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/chesterzed/Python_Project_Inspector.git
cd Python_Project_Inspector
uv sync
```

The database is created on first use. To load demonstration data, save a report on the project
in `demo/`, which contains a cycle and several intentional errors:

```bash
uv run inspect report demo
```

## Command line

| Command | What it does |
|---|---|
| `inspect scan PATH` | list modules and their functions |
| `inspect imports PATH` | show local imports, external libraries and cycles |
| `inspect report PATH` | print the full report and save it |
| `inspect history [-n N]` | list saved reports, newest first |
| `inspect show ID` | print a saved report |

Useful options: `-e PATTERN` skips files and directories by name, `-f json` prints JSON
(`report` and `show`), `inspect -v COMMAND` shows logs. Run `uv run inspect --help` for the rest.

Part of the output of `uv run inspect report demo`:

```text
Import cycles (1):
    a → b → a
        a imports b  (demo/a.py:1)
        b imports a  (demo/b.py:1)

Diagnostics:
    [error] demo/broken.py:1: syntax error: invalid syntax
    [warning] demo/shop/plugins.py:8: dynamic import is not analysed
    [warning] demo/shop/plugins.py:3: unresolved import 'shop.missing'
    [warning] demo/shop/plugins.py:4: relative import beyond top-level package (line 4)
```

`broken.py` cannot be parsed, but the other files are still analysed.

Reports go to stdout, errors and logs to stderr. Exit codes: `0` success (problems found in the
analysed project are not a failure), `1` expected error such as a wrong path, `2` invalid arguments.

```console
$ uv run inspect scan missing
inspect: error: path does not exist: missing
```

## Web page

```bash
uv run python -m zipfile -c demo.zip demo/
uv run python -m inspector.web
```

Open <http://127.0.0.1:8000>, upload `demo.zip` and read the report. Then run
`uv run inspect history` in another terminal: the same report is there.

| Route | What it does |
|---|---|
| `GET /` | upload form and saved reports |
| `POST /reports` | analyse an uploaded zip, then redirect to the report |
| `GET /reports/{id}` | report page |
| `GET /reports/{id}/json` | report as JSON |

Uploads are checked before unpacking: archive size, number of files, unpacked size, and paths that
are absolute or contain `..`. Only `.py` files are extracted, into a temporary directory that is
deleted after the analysis.

## Settings

All variables are optional. Priority: environment, then `.env`, then defaults.
To start, run `cp .env.example .env`.

| Variable | Default | Meaning |
|---|---|---|
| `INSPECTOR_DB_PATH` | `inspector.db` | SQLite file |
| `INSPECTOR_LOG_LEVEL` | `WARNING` | log level |
| `INSPECTOR_LOG_FILE` | stderr | log file |
| `INSPECTOR_EXCLUDE` | none | extra name patterns to skip, comma separated |
| `INSPECTOR_MAX_UPLOAD_MB` | `5` | largest zip; unpacked sources may be 10 times larger |
| `INSPECTOR_MAX_UPLOAD_FILES` | `500` | most files in a zip |
| `INSPECTOR_WEB_HOST` | `127.0.0.1` | web server address |
| `INSPECTOR_WEB_PORT` | `8000` | web server port |

Hidden files, `__pycache__`, `venv`, `build` and `dist` are always skipped.

## Structure

```text
src/inspector/
    models.py     data models: Module, ImportRelation, DiagnosticMessage, AnalysisResult
    scanner.py    finds .py files, turns paths into module names
    parser.py     reads one file with ast
    graph.py      resolves imports, finds cycles
    analyzer.py   runs scanner, parser and graph, returns AnalysisResult
    report.py     summary, text and JSON
    storage.py    abstract Storage and its SQLite version
    config.py     settings and logging
    cli.py        interface 1: command line
    web.py        interface 2: web page
tests/            unit, integration and end-to-end tests
demo/             small project with intentional errors
```

The analysis does not depend on the interfaces or the database, so it is tested without them.

## Checks

```bash
uv run pytest
uv run mypy
uv run ruff check .
uv run ruff format --check .
```

`demo/` is excluded from ruff because its errors are intentional.

The key invariant is `storage.get(storage.save(result)) == result`: what is saved is what is read
back. `test_saved_result_is_equal_after_reopening` checks it with a reopened database.

## Limitations

- Dynamic imports (`import_module()`, `__import__()`) are reported but not followed.
- At least one cycle is shown for each group of modules that import each other, not every
  possible cycle: their number can grow exponentially.
- All imports count, including those inside functions or `if TYPE_CHECKING`, so a reported cycle
  does not always fail at runtime.
- `sys.path` changes are not seen. In a project with a `src/` folder, analyse `src/`, otherwise
  module names start with `src.`.
- External libraries are listed but not checked.
- The web page has no login. It is meant for local use.

## Profiling

Not measured yet.

## Investigated bug

Found, not fixed yet. `inspect show 99999999999999999999` prints a traceback instead of
"report not found". The number does not fit into a SQLite integer, so `sqlite3` raises
`OverflowError`, which is not a `sqlite3.Error` and is not caught by the storage.

## Course topics

| Topic | Where it is used |
|---|---|
| Object model and OOP | Frozen dataclasses in `models.py` check their values on creation and are compared by value. Collections in them are tuples, so results share no mutable state. Example with references: `_relocate` in `web.py` uses `replace()` to build a new result with new paths; the old one is unchanged, and both refer to the same `imports` tuple. |
| Composition and polymorphism | `Storage` is an abstract class. The program uses `SqliteStorage`, CLI tests also use an in-memory version. |
| Collections and protocols | The graph is a dictionary of sets, and cycle search takes about O(V + E) steps for V modules and E imports. It uses a loop with its own stack, so long chains do not hit the recursion limit. `_collect_functions` is a generator, `_connect` is a context manager. |
| Modules and packages | One responsibility per module. Entry points are `inspect` and `python -m inspector.web`; importing a module does not start the application. |
| Environments and dependencies | `pyproject.toml`, `uv.lock`, a separate `dev` group. |
| Typing and analysis | Type annotations, `mypy --strict` on `src`, ruff as linter and formatter. |
| Errors and resources | `StorageError` and `UploadError` become clear messages. Files, connections and temporary directories are closed by `with`. SQLite waits for a locked database for 5 seconds at most. |
| Testing and debugging | pytest fixtures, temporary databases, a replaceable clock, end-to-end tests for both interfaces. |
| Logging | Standard `logging` with a configurable level and file, separate from reports. |
| Profiling | See [Profiling](#profiling). |
| Git | History of small steps in this repository. |

Not used, because the task does not need it:

- **Deep inheritance**: storage has one interface with interchangeable versions, and models have
  no common behaviour.
- **Own decorators**: the ready ones (`dataclass`, `contextmanager`, FastAPI routes) are enough.
- **Async code and threads**: analysis is file reading and parsing on one machine.
- **ORM**: there is one table and three queries.

## Credits

Built with FastAPI, Uvicorn, python-multipart and python-dotenv. Developed with help from Claude
(AI assistant).
