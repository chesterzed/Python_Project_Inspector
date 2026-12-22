from collections.abc import Callable
from pathlib import Path

import pytest


@pytest.fixture
def make_project(tmp_path: Path) -> Callable[[dict[str, str]], Path]:
    """Factory: {file name: source code} -> project directory."""

    def make(files: dict[str, str]) -> Path:
        root = tmp_path / "project"
        for name, code in files.items():
            file = root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(code, encoding="utf-8")
        return root

    return make


@pytest.fixture
def demo_project(make_project: Callable[[dict[str, str]], Path]) -> Path:
    """Cycle a <-> b, one broken file and one isolated module."""
    return make_project(
        {
            "a.py": "import b\n\ndef run():\n    pass\n",
            "b.py": "import os\nfrom a import run\n",
            "broken.py": "def broken(:\n",
            "lonely.py": "def alone():\n    pass\n",
        }
    )
