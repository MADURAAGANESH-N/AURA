import zipfile
from pathlib import Path

import pytest

from aura.investigation import investigate
from aura.repository import inspect_repository
from aura.snapshots import create_snapshot
from aura.staging import safe_source_path, stage_repository
from aura.tracebacks import TracebackReport


def make_snapshot(root: Path) -> dict:
    return create_snapshot(investigate(inspect_repository(root), TracebackReport()), b"")


def test_allowlist_hashes_cleanup(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("print(1)")
    (tmp_path / "not_selected.py").write_text("print(2)")
    (tmp_path / ".env").write_text("TEST_TOKEN=do-not-copy")
    snapshot = make_snapshot(tmp_path)
    with stage_repository(tmp_path, snapshot, ["main.py"]) as staged:
        location = staged.archive
        with zipfile.ZipFile(location) as archive:
            assert archive.namelist() == ["main.py"]
            assert archive.read("main.py") == b"print(1)"
    assert not location.parent.exists()


def test_stale_and_missing_files(tmp_path: Path) -> None:
    source = tmp_path / "main.py"
    source.write_text("pass")
    snapshot = make_snapshot(tmp_path)
    source.write_text("raise Exception")
    with pytest.raises(ValueError, match="differs"):
        with stage_repository(tmp_path, snapshot, ["main.py"]):
            pytest.fail("stale source staged")
    with pytest.raises(ValueError, match="absent"):
        with stage_repository(tmp_path, snapshot, ["missing.py"]):
            pytest.fail("missing source staged")


@pytest.mark.parametrize(
    "name",
    [
        "../x.py",
        "/x.py",
        ".hidden/x.py",
        "secrets.py",
        "a\\b.py",
        "x:stream.py",
        "C:/x.py",
        "a/./b.py",
        "CON.py",
        "x.txt",
    ],
)
def test_reject_unsafe_names(name: str) -> None:
    with pytest.raises(ValueError):
        safe_source_path(name)


def test_hardlink_rejected(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("pass")
    (tmp_path / "alias.py").hardlink_to(tmp_path / "main.py")
    with pytest.raises(ValueError, match="hardlinked"):
        with stage_repository(tmp_path, make_snapshot(tmp_path), ["main.py"]):
            pytest.fail("hardlink staged")


def test_partial_manifest_rejected(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("pass")
    (tmp_path / "bad.py").write_text("def :")
    with pytest.raises(ValueError, match="complete"):
        with stage_repository(tmp_path, make_snapshot(tmp_path), ["main.py"]):
            pytest.fail("partial manifest staged")


def test_cleanup_after_execution_error(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("pass")
    with pytest.raises(RuntimeError):
        with stage_repository(tmp_path, make_snapshot(tmp_path), ["main.py"]) as staged:
            directory = staged.archive.parent
            raise RuntimeError("simulated execution failure")
    assert not directory.exists()


@pytest.mark.parametrize("limit", ["MAX_FILE_BYTES", "MAX_TOTAL_BYTES"])
def test_staging_byte_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limit: str) -> None:
    (tmp_path / "main.py").write_text("print(1234567890)")
    snapshot = make_snapshot(tmp_path)
    monkeypatch.setattr("aura.staging." + limit, 8)
    with pytest.raises(ValueError, match="byte limit"):
        with stage_repository(tmp_path, snapshot, ["main.py"]):
            pytest.fail("oversized stage created")
