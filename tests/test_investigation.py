import json
from pathlib import Path

import pytest

from aura.cli import main
from aura.investigation import correlate_path, investigate
from aura.repository import PythonFile, ScanReport, inspect_repository
from aura.tracebacks import ExceptionRecord, Frame, TracebackReport


@pytest.mark.parametrize(
    "path,root,expected",
    [
        ("/repo/src/a.py", "/repo", "src/a.py"),
        ("/repository/a.py", "/repo", None),
        ("../a.py", "/repo", None),
        ("<string>", "/repo", None),
        ("C:\\Repo\\src\\a.py", "c:\\repo", "src/a.py"),
        ("C:a.py", "C:\\repo", None),
        ("\\a.py", "C:\\repo", None),
        ("D:\\a.py", "C:\\repo", None),
    ],
)
def test_paths(path: str, root: str, expected: str | None) -> None:
    assert correlate_path(path, root) == expected


def test_nested_symbol_evidence(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("def outer():\n def inner():\n  raise ValueError()\n")
    trace = TracebackReport(
        [
            ExceptionRecord(
                "ValueError", frames=[Frame("app.py", 3, "inner"), Frame("/external.py", 2, "run")]
            )
        ]
    )
    report = investigate(inspect_repository(tmp_path), trace)
    assert report.evidence[0].symbols[0].qualified_name == "outer.inner"
    assert report.evidence[1].status == "unmatched"
    assert report.findings[0].evidence_ids == [report.evidence[0].id]
    assert report.partial


def test_ambiguous_and_no_suffix_guess() -> None:
    repository = ScanReport(
        "C:\\repo", [PythonFile("A.py", 0, 0, []), PythonFile("a.py", 0, 0, [])]
    )
    trace = TracebackReport([ExceptionRecord("Error", frames=[Frame("a.py", 1, None)])])
    assert investigate(repository, trace).evidence[0].status == "ambiguous"
    repository = ScanReport("/repo", [PythonFile("src/a.py", 0, 0, [])])
    assert investigate(repository, trace).evidence[0].status == "unmatched"


def test_scan_and_parser_issues_propagate() -> None:
    repository = ScanReport("/repo", truncated=True)
    trace = TracebackReport(issues=["incomplete"])
    report = investigate(repository, trace)
    assert report.partial
    assert report.traceback.issues == ["incomplete"]
    assert not report.findings


def test_cli_investigation(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "app.py").write_text("def run():\n raise ValueError()\n")
    log = tmp_path / "error.log"
    log.write_text(
        'Traceback (most recent call last):\n  File "app.py", line 2, in run\nValueError: bad\n'
    )
    assert main(["investigate", str(tmp_path), str(log)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["evidence"][0]["repository_path"] == "app.py"
    assert result["findings"][0]["evidence_ids"] == ["e0.f0"]
    assert main(["investigate", str(tmp_path), str(log), "--max-entries", "0"]) == 1
