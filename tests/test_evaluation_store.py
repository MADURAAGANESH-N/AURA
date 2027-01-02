import copy
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from aura.cli import main
from aura.docker_backend import DockerFixtureBackend
from aura.evaluation import evaluate_fixtures
from aura.evaluation_records import compare_evaluations, validate_evaluation
from aura.evaluation_store import EvaluationStore
from aura.sandbox import ExecutionResult
from aura.snapshots import canonical_json


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="Publisher requires PowerShell")
@pytest.mark.parametrize(
    ("case", "verdict", "code", "missing", "outcome"),
    [
        ("confirmed_regression", "confirmed_regression", 3, [], "failed"),
        ("incomplete", "incomplete", 4, ["addition-bug"], "passed"),
        ("partial_regression", "confirmed_regression", 3, ["addition-bug"], "failed"),
    ],
)
def test_publish_comparison(tmp_path, case, verdict, code, missing, outcome):
    store = EvaluationStore(tmp_path / "evaluations.db")
    baseline = store.save(
        make_report(tmp_path / "before", identities=["addition-correct", *missing])
    )
    candidate = store.save(make_report(tmp_path / "after", outcome))
    report_path = tmp_path / f"{case}.json"
    summary_path = tmp_path / "summary.md"
    output_path = tmp_path / "outputs"
    publisher = Path(__file__).resolve().parents[1] / "ci" / "publish-comparison.ps1"
    completed = subprocess.run(
        [
            "pwsh",
            "-NoProfile",
            "-File",
            str(publisher),
            "-DatabasePath",
            str(store.path),
            "-Pin",
            baseline,
            "-Candidate",
            candidate,
            "-ReportPath",
            str(report_path),
            "-Heading",
            f"Synthetic comparison ({case})",
        ],
        env={
            **os.environ,
            "GITHUB_STEP_SUMMARY": str(summary_path),
            "GITHUB_OUTPUT": str(output_path),
            "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == code, (completed.stdout, completed.stderr)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report == json.loads(completed.stdout)
    assert report == {**store.compare(baseline, candidate), "ci_verdict": verdict}
    assert report["missing"] == missing and report["partial"] == bool(missing)
    assert report["summary"]["regressed"] == int(code == 3)
    assert output_path.read_text().strip() == "report_ready=true"
    summary = summary_path.read_text(encoding="utf-8")
    coverage = "Partial" if missing else "Complete"
    assert f"**Verdict:** {verdict} · **Coverage:** {coverage} · **Exit code:** {code}" in summary
    for key, value in {**report["summary"], "added": 0, "missing": len(missing)}.items():
        assert f"| {key} | {value} |" in summary
    regressed = [row["fixture_id"] for row in report["fixtures"] if row["status"] == "regressed"]
    for heading, names in [("Regressed fixtures", regressed), ("Missing fixtures", missing)]:
        section = f"### {heading}\n\n"
        if names:
            assert section + "".join(f"- `{name}`\n" for name in names) + "\n" in summary
        else:
            assert section not in summary
    assert baseline in summary and candidate in summary
    if directory := os.getenv("AURA_CI_COMPARISON_REPORTS"):
        destination = Path(directory)
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(report_path, destination / report_path.name)
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as page:
            page.write(summary + "\n")


def make_report(root: Path, outcome: str = "passed", identities: list[str] | None = None) -> dict:
    root.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(
        {
            "schema_version": 1,
            "producer": "test-producer",
            "cases": [
                {"id": "test_addition", "outcome": outcome, "duration_seconds": 0.1, "message": ""}
            ],
        }
    ).encode()
    artifact = root / "result.json"
    artifact.write_bytes(raw)
    log = root / "run.log"
    meta = {"path": str(artifact), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    execution = ExecutionResult(
        "completed", 0 if outcome == "passed" else 1, str(log), True, [meta]
    )
    journal = {
        "journal_schema": 1,
        "status": execution.status,
        "exit_code": execution.exit_code,
        "cleanup_complete": True,
        "artifacts": [meta],
        "artifact_error": None,
    }
    log.with_suffix(".json").write_text(json.dumps(journal))
    backend = Mock(spec=DockerFixtureBackend)
    backend.image = "python@sha256:" + "a" * 64
    backend.execute_repository.return_value = execution
    return evaluate_fixtures(backend, identities or ["addition-correct"])


def test_persistence_reopen_and_idempotence(tmp_path: Path) -> None:
    report = make_report(tmp_path / "inputs")
    path = tmp_path / "runs.db"
    store = EvaluationStore(path)
    identity = store.save(report)
    assert store.save(report) == identity
    reopened = EvaluationStore(path)
    assert reopened.load(identity) == report
    assert len(reopened.list_runs()) == 1
    assert reopened.list_runs()[0]["run_id"] == identity


def test_explicit_baseline_replacement(tmp_path: Path) -> None:
    store = EvaluationStore(tmp_path / "runs.db")
    before = store.save(make_report(tmp_path / "before"))
    after = store.save(make_report(tmp_path / "after", "failed"))
    store.set_baseline("main", before)
    with pytest.raises(ValueError, match="replacement"):
        store.set_baseline("main", after)
    assert store.baseline("main") == before
    assert store.compare(before, after)["summary"]["regressed"] == 1
    assert store.compare(after, before)["summary"]["improved"] == 1
    store.set_baseline("main", after, replace=True)
    assert store.baseline("main") == after


@pytest.mark.parametrize(
    "mutation",
    [
        "summary",
        "configuration",
        "matches",
        "counts",
        "assessment",
        "duplicate",
        "elapsed",
        "schema",
        "policy",
    ],
)
def test_invalid_report_rejected_without_database(tmp_path: Path, mutation: str) -> None:
    report = make_report(tmp_path / "inputs")
    record = report["records"][0]
    if mutation == "summary":
        report["summary"]["matched_expectations"] = 100
    elif mutation == "configuration":
        record["configuration_sha256"] = "0" * 64
    elif mutation == "matches":
        record["matches_expected"] = False
    elif mutation == "counts":
        record["ingestion"]["report"]["counts"]["passed"] = True
    elif mutation == "assessment":
        record["ingestion"]["assessment"]["artifact_bound"] = 1
    elif mutation == "duplicate":
        report["records"] *= 2
    elif mutation == "elapsed":
        record["elapsed_seconds"] = float("nan")
    elif mutation == "schema":
        report["evaluation_schema"] = 2
    else:
        record["configuration"]["policy"]["memory_mb"] = -1
    path = tmp_path / "invalid.db"
    with pytest.raises(ValueError):
        EvaluationStore(path).save(report)
    assert not path.exists()


def test_changed_configuration_and_missing_fixtures(tmp_path: Path) -> None:
    before = make_report(tmp_path / "before", identities=["addition-correct", "addition-bug"])
    after = make_report(tmp_path / "after")
    result = compare_evaluations(before, after)
    assert result["missing"] == ["addition-bug"] and result["partial"]
    changed = copy.deepcopy(after)
    record = changed["records"][0]
    record["configuration"]["policy"]["timeout_seconds"] = 10
    record["configuration_sha256"] = hashlib.sha256(
        canonical_json(record["configuration"]).encode()
    ).hexdigest()
    comparison = compare_evaluations(after, changed)
    assert comparison["fixtures"][0]["status"] == "incomparable"
    assert comparison["summary"]["regressed"] == 0


def test_backend_failure_is_unavailable_not_regression(tmp_path: Path) -> None:
    before = make_report(tmp_path / "before")
    backend = Mock(spec=DockerFixtureBackend)
    backend.image = before["image"]
    backend.execute_repository.side_effect = OSError("unavailable")
    after = evaluate_fixtures(backend, ["addition-correct"])
    validate_evaluation(after)
    result = compare_evaluations(before, after)
    assert result["fixtures"][0]["status"] == "unavailable"
    assert result["partial"] and result["summary"]["regressed"] == 0


def test_unexpected_all_skipped_is_inconclusive(tmp_path: Path) -> None:
    before = make_report(tmp_path / "before")
    after = make_report(tmp_path / "after", "skipped")
    result = compare_evaluations(before, after)
    assert result["fixtures"][0]["status"] == "unavailable"
    assert result["summary"]["regressed"] == 0


def test_tampered_database_detected(tmp_path: Path) -> None:
    path = tmp_path / "runs.db"
    store = EvaluationStore(path)
    identity = store.save(make_report(tmp_path / "inputs"))
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE runs SET report_json=? WHERE run_id=?", ("{}", identity))
    with pytest.raises(ValueError, match="digest"):
        store.load(identity)


def test_read_only_missing_and_unrelated_database(tmp_path: Path) -> None:
    missing = tmp_path / "missing.db"
    with pytest.raises(sqlite3.Error):
        EvaluationStore(missing).list_runs()
    assert not missing.exists()
    other = tmp_path / "other.db"
    with sqlite3.connect(other) as connection:
        connection.execute("CREATE VIEW user_data AS SELECT 1")
    with pytest.raises(ValueError, match="unrelated"):
        EvaluationStore(other).save(make_report(tmp_path / "inputs"))
    with sqlite3.connect(other) as connection:
        assert connection.execute("SELECT * FROM user_data").fetchone() == (1,)
        assert (
            connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == []
        )


def test_store_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    report = make_report(tmp_path / "inputs")
    source = tmp_path / "report.json"
    source.write_text(json.dumps(report))
    db = str(tmp_path / "runs.db")
    assert main(["save-evaluation", str(source), "--db", db]) == 0
    identity = json.loads(capsys.readouterr().out)["run_id"]
    assert main(["set-baseline", "main", identity, "--db", db]) == 0
    capsys.readouterr()
    assert main(["show-evaluation", identity, "--db", db]) == 0
    assert json.loads(capsys.readouterr().out) == report
    assert main(["compare-evaluations", identity, "--baseline", "main", "--db", db]) == 0
    assert not json.loads(capsys.readouterr().out)["partial"]
    assert main(["list-evaluations", "--db", db]) == 0
    assert len(json.loads(capsys.readouterr().out)["runs"]) == 1


@pytest.mark.parametrize(
    ("outcome", "partial", "verdict", "code"),
    [
        ("passed", False, "passed", 0),
        ("failed", False, "confirmed_regression", 3),
        ("passed", True, "incomplete", 4),
        ("failed", True, "confirmed_regression", 3),
    ],
)
def test_ci_comparison(tmp_path, capsys, outcome, partial, verdict, code):
    store = EvaluationStore(tmp_path / "evaluations.db")
    fixtures = ["addition-correct", "addition-bug"] if partial else ["addition-correct"]
    baseline = store.save(make_report(tmp_path / "before", identities=fixtures))
    candidate = store.save(make_report(tmp_path / "after", outcome))
    args = ["compare-evaluations", candidate, "--baseline-run", baseline, "--db", str(store.path)]
    assert main([*args, "--ci"]) == code
    report = json.loads(capsys.readouterr().out)
    assert report.pop("ci_verdict") == verdict
    assert report["partial"] is partial
    assert main(args) == (2 if code else 0)
    assert json.loads(capsys.readouterr().out) == report


def test_portable_baseline_clean_runner(tmp_path, capsys):
    original = EvaluationStore(tmp_path / "source.db")
    baseline = original.save(make_report(tmp_path / "inputs"))
    original.set_baseline("release", baseline)
    bundle = tmp_path / "baseline.json"
    export = ["export-baseline", "release", str(bundle), "--db", str(original.path)]
    assert main(export) == 0
    assert json.loads(capsys.readouterr().out)["run_id"] == baseline
    assert main(export) == 1
    assert hashlib.sha256(bundle.read_bytes()).hexdigest() == baseline
    original.path.unlink()

    runner = EvaluationStore(tmp_path / "runner.db")
    restore = ["import-baseline", str(bundle), "--db", str(runner.path), "--expected-run"]
    assert main([*restore, "0" * 64]) == 1
    assert not runner.path.exists()
    assert main([*restore, baseline]) == 0
    assert main([*restore, baseline]) == 0
    assert len(runner.list_runs()) == 1
    capsys.readouterr()
    candidate = runner.save(make_report(tmp_path / "candidate", "failed"))
    assert (
        main(
            [
                "compare-evaluations",
                candidate,
                "--baseline-run",
                baseline,
                "--db",
                str(runner.path),
                "--ci",
            ]
        )
        == 3
    )
    assert json.loads(capsys.readouterr().out)["ci_verdict"] == "confirmed_regression"


@pytest.mark.parametrize("raw", [b"{}", b'{"k":1,"k":2}', b"{}\n", b"not-json"])
def test_pinned_invalid_export_rejected(tmp_path, raw):
    source = tmp_path / "input.json"
    source.write_bytes(raw)
    runner = EvaluationStore(tmp_path / "new.db")
    with pytest.raises(ValueError):
        runner.import_baseline(source, hashlib.sha256(raw).hexdigest())
    assert not runner.path.exists()
