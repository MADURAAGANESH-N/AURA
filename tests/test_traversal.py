import hashlib
from pathlib import Path

import pytest

from aura.config import ScanConfig
from aura.investigation import investigate
from aura.repository import inspect_repository
from aura.snapshot_loading import compare_snapshots, validate_snapshot
from aura.snapshots import canonical_json, create_snapshot
from aura.tracebacks import TracebackReport


def test_order_independent_of_creation(tmp_path: Path) -> None:
    for dirname, names in [("one", ["z.py", "a.py", "m.py"]), ("two", ["m.py", "a.py", "z.py"])]:
        directory = tmp_path / dirname
        directory.mkdir()
        for name in names:
            (directory / name).write_text("pass")
    first = inspect_repository(tmp_path / "one", ScanConfig(max_entries=2))
    second = inspect_repository(tmp_path / "two", ScanConfig(max_entries=2))
    assert [f.path for f in first.files] == ["a.py", "m.py"]
    assert first.content_sha256 == second.content_sha256
    assert first.issues == second.issues
    assert first.issues[0]["code"] == "entry_limit"


def test_directory_budget_skips_entire_directory(tmp_path: Path) -> None:
    for name in ["z.py", "a.py", "b.py"]:
        (tmp_path / name).touch()
    report = inspect_repository(tmp_path, ScanConfig(max_directory_entries=2))
    assert report.truncated and not report.files
    assert report.entries_seen == 0
    assert report.issues[0]["code"] == "directory_limit"


def test_exact_budget_and_sorted_children(tmp_path: Path) -> None:
    for name in ["z", "a"]:
        (tmp_path / name).mkdir()
        (tmp_path / name / "app.py").touch()
    report = inspect_repository(tmp_path, ScanConfig(max_entries=3))
    assert [f.path for f in report.files] == ["a/app.py"]
    assert report.truncated
    complete = inspect_repository(tmp_path, ScanConfig(max_entries=4))
    assert not complete.truncated


def test_issue_codes(tmp_path: Path) -> None:
    (tmp_path / "syntax.py").write_text("def :")
    (tmp_path / "large.py").write_text("x" * 50)
    report = inspect_repository(tmp_path, ScanConfig(max_file_bytes=20))
    assert {i["code"] for i in report.issues} == {"syntax_error", "file_limit"}


def test_legacy_snapshot_and_completeness(tmp_path: Path) -> None:
    current = create_snapshot(investigate(inspect_repository(tmp_path), TracebackReport()), b"")
    assert validate_snapshot(current)
    legacy = create_snapshot(investigate(inspect_repository(tmp_path), TracebackReport()), b"")
    config = legacy["payload"]["report"]["repository"]["scan_config"]
    del config["traversal"]
    del config["max_directory_entries"]
    legacy["payload"]["analysis_revision"] = "milestone-4"
    legacy["snapshot_sha256"] = hashlib.sha256(
        canonical_json(legacy["payload"]).encode()
    ).hexdigest()
    assert validate_snapshot(legacy)
    comparison = compare_snapshots(legacy, current)
    assert comparison["partial"]
    assert comparison["completeness_reasons"] == ["scan_config_differs"]


def test_invalid_directory_budget() -> None:
    with pytest.raises(ValueError):
        ScanConfig(max_directory_entries=0)
