import json
from pathlib import Path

import pytest

from aura.cli import main
from aura.config import ScanConfig
from aura.repository import inspect_repository


def test_static_inspection_never_executes(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "import os\nfrom . import helper\nraise RuntimeError('do not run')\n"
        "class C:\n async def method(self): pass\ndef f(): pass\n"
    )
    report = inspect_repository(tmp_path)
    assert not report.issues
    assert report.files[0].functions == 2
    assert report.files[0].classes == 1
    assert report.files[0].imports == [".", "os"]


def test_invalid_and_large_files_reported(tmp_path: Path) -> None:
    (tmp_path / "bad.py").write_text("def :")
    (tmp_path / "large.py").write_text("x" * 100)
    report = inspect_repository(tmp_path, ScanConfig(max_file_bytes=50))
    assert len(report.issues) == 2
    assert not report.files


def test_exclusions_and_encoding(tmp_path: Path) -> None:
    excluded = tmp_path / ".venv"
    excluded.mkdir()
    (excluded / "bad.py").write_text("invalid !")
    (tmp_path / "encoded.py").write_bytes(b"# coding: latin-1\nname = '\xe9'\n")
    report = inspect_repository(tmp_path)
    assert [f.path for f in report.files] == ["encoded.py"]
    assert not report.issues


def test_budget(tmp_path: Path) -> None:
    for name in ("a.py", "b.py", "c.py"):
        (tmp_path / name).touch()
    report = inspect_repository(tmp_path, ScanConfig(max_entries=1))
    assert report.truncated
    assert report.entries_seen == 1


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["inspect", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["files"] == []
    assert main(["inspect", str(tmp_path / "missing")]) == 1
    assert main(["inspect", str(tmp_path), "--max-entries", "0"]) == 1
    (tmp_path / "bad.py").write_text("def :")
    assert main(["inspect", str(tmp_path)]) == 2


def test_invalid_config() -> None:
    with pytest.raises(ValueError):
        ScanConfig(max_file_bytes=0)


def test_file_root_rejected(tmp_path: Path) -> None:
    path = tmp_path / "file"
    path.touch()
    with pytest.raises(ValueError):
        inspect_repository(path)
