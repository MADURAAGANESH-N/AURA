import hashlib
import json
from pathlib import Path

import pytest

from aura.cli import main
from aura.test_results import assess_test_results, ingest_test_results, parse_test_results


def payload(outcome: str = "passed") -> dict:
    return {
        "schema_version": 1,
        "producer": "unit-fixture",
        "cases": [
            {"id": "test_example", "outcome": outcome, "duration_seconds": 0.25, "message": ""}
        ],
    }


def evidence(raw: bytes, **overrides) -> dict:
    return {
        "journal_schema": 1,
        "status": "completed",
        "exit_code": 0,
        "cleanup_complete": True,
        "artifact_error": None,
        "artifacts": [
            {
                "path": "unread-path.json",
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
        ],
        **overrides,
    }


@pytest.mark.parametrize("outcome", ["passed", "failed", "error", "skipped"])
def test_outcomes(outcome: str) -> None:
    raw = json.dumps(payload(outcome)).encode()
    report = parse_test_results(raw)
    assert report.counts[outcome] == 1
    assert report.duration_seconds == 0.25
    result = assess_test_results(
        report, evidence(raw, exit_code=1 if outcome in {"failed", "error"} else 0)
    )
    assert result["assessment"] == (
        "failed"
        if outcome in {"failed", "error"}
        else "inconclusive"
        if outcome == "skipped"
        else "passed"
    )


@pytest.mark.parametrize(
    "change",
    [
        "duplicate",
        "unknown",
        "duration_bool",
        "negative",
        "huge",
        "schema_bool",
        "summary",
        "message",
        "bad_id",
    ],
)
def test_reject_invalid(change: str) -> None:
    value = payload()
    if change == "duplicate":
        value["cases"] *= 2
    elif change == "unknown":
        value["cases"][0]["outcome"] = "success"
    elif change in {"duration_bool", "negative", "huge"}:
        value["cases"][0]["duration_seconds"] = {
            "duration_bool": True,
            "negative": -1,
            "huge": 10**500,
        }[change]
    elif change == "schema_bool":
        value["schema_version"] = True
    elif change == "summary":
        value["counts"] = {"passed": 999}
    elif change == "message":
        value["cases"][0]["message"] = "x" * 4097
    else:
        value["cases"][0]["id"] = "invalid\n"
    with pytest.raises(ValueError):
        parse_test_results(json.dumps(value).encode())


@pytest.mark.parametrize("raw", [b"[]", b"{", b'{"cases":[],"cases":[]}', b"NaN", b"x" * 65537])
def test_bad_json(raw: bytes) -> None:
    with pytest.raises(ValueError):
        parse_test_results(raw)


@pytest.mark.parametrize(
    "override",
    [
        {"status": "timeout"},
        {"cleanup_complete": False},
        {"artifact_error": "failed"},
        {"exit_code": 7},
        {"artifacts": []},
    ],
)
def test_cannot_promote_reported_pass(override: dict) -> None:
    raw = json.dumps(payload()).encode()
    assert (
        assess_test_results(parse_test_results(raw), evidence(raw, **override))["assessment"]
        == "inconclusive"
    )


def test_empty_and_unbound() -> None:
    value = payload()
    value["cases"] = []
    raw = json.dumps(value).encode()
    assert (
        assess_test_results(parse_test_results(raw), evidence(raw))["assessment"] == "inconclusive"
    )
    assert (
        assess_test_results(parse_test_results(json.dumps(payload()).encode()))["assessment"]
        == "inconclusive"
    )


def test_ingestion_cli_and_tamper(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    raw = json.dumps(payload()).encode()
    result = tmp_path / "results.json"
    result.write_bytes(raw)
    journal = tmp_path / "run.json"
    journal.write_text(json.dumps(evidence(raw)))
    assert main(["ingest-results", str(result), "--journal", str(journal)]) == 0
    assert json.loads(capsys.readouterr().out)["assessment"]["artifact_bound"]
    assert main(["ingest-results", str(result)]) == 2
    result.write_bytes(raw + b" ")
    assert ingest_test_results(result, journal)["assessment"]["assessment"] == "inconclusive"
