"""Bounded test-result ingestion; reported assertions remain untrusted evidence."""

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path

MAX_RESULT_BYTES = 65536
OUTCOMES = ("passed", "failed", "error", "skipped")


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("Duplicate JSON key")
        value[key] = item
    return value


def read_json_bytes(raw: bytes, maximum: int) -> object:
    if len(raw) > maximum:
        raise ValueError("JSON input exceeds byte limit")
    try:
        return json.loads(
            raw.decode("utf-8-sig"),
            object_pairs_hook=_unique_object,
            parse_constant=lambda _: _invalid_number(),
        )
    except RecursionError as exc:
        raise ValueError("JSON nesting exceeds supported depth") from exc


def _invalid_number() -> None:
    raise ValueError("Non-finite JSON number")


def bounded_read(path: Path, maximum: int) -> bytes:
    with path.open("rb") as source:
        raw = source.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("Input exceeds byte limit")
    return raw


@dataclass(frozen=True)
class CaseResult:
    id: str
    outcome: str
    duration_seconds: float
    message: str


@dataclass(frozen=True)
class TestReport:
    schema_version: int
    producer: str
    cases: list[CaseResult]
    counts: dict[str, int]
    duration_seconds: float
    source_sha256: str
    source_bytes: int


def parse_test_results(raw: bytes) -> TestReport:
    value = read_json_bytes(raw, MAX_RESULT_BYTES)
    if type(value) is not dict or set(value) != {"schema_version", "producer", "cases"}:
        raise ValueError("Invalid test-result fields")
    if type(value["schema_version"]) is not int or value["schema_version"] != 1:
        raise ValueError("Unsupported test-result schema")
    if type(value["producer"]) is not str or not 1 <= len(value["producer"]) <= 128:
        raise ValueError("Invalid result producer")
    if type(value["cases"]) is not list or len(value["cases"]) > 1000:
        raise ValueError("Invalid test-case list")
    cases = []
    ids = set()
    counts = dict.fromkeys(OUTCOMES, 0)
    for case in value["cases"]:
        if type(case) is not dict or set(case) != {"id", "outcome", "duration_seconds", "message"}:
            raise ValueError("Invalid test-case fields")
        identity = case["id"]
        if (
            type(identity) is not str
            or not 1 <= len(identity) <= 256
            or identity in ids
            or any(ord(c) < 32 for c in identity)
        ):
            raise ValueError("Invalid or duplicate case ID")
        if type(case["outcome"]) is not str or case["outcome"] not in OUTCOMES:
            raise ValueError("Invalid case outcome")
        duration = case["duration_seconds"]
        if (
            type(duration) not in (int, float)
            or not 0 <= duration <= 86400
            or not math.isfinite(duration)
        ):
            raise ValueError("Invalid case duration")
        if type(case["message"]) is not str or len(case["message"]) > 4096:
            raise ValueError("Invalid case message")
        ids.add(identity)
        counts[case["outcome"]] += 1
        cases.append(CaseResult(identity, case["outcome"], float(duration), case["message"]))
    cases.sort(key=lambda case: case.id)
    return TestReport(
        1,
        value["producer"],
        cases,
        counts,
        sum(c.duration_seconds for c in cases),
        hashlib.sha256(raw).hexdigest(),
        len(raw),
    )


def validate_execution_evidence(value: object) -> dict:
    """Accept a current completed-run journal subset; never follow its stored paths."""
    if (
        type(value) is not dict
        or type(value.get("journal_schema")) is not int
        or value["journal_schema"] != 1
    ):
        raise ValueError("Unsupported execution journal")
    if type(value.get("status")) is not str or value.get("status") not in {
        "completed",
        "timeout",
        "resource_failure",
        "output_limit",
        "backend_error",
        "preparing",
        "creating",
        "starting",
        "running",
        "recovered",
    }:
        raise ValueError("Invalid execution status")
    if type(value.get("cleanup_complete")) is not bool:
        raise ValueError("Invalid cleanup status")
    if value.get("exit_code") is not None and type(value["exit_code"]) is not int:
        raise ValueError("Invalid exit code")
    if value.get("artifact_error") is not None and type(value["artifact_error"]) is not str:
        raise ValueError("Invalid artifact error")
    artifacts = value.get("artifacts", [])
    if type(artifacts) is not list or len(artifacts) > 16:
        raise ValueError("Invalid artifact list")
    for artifact in artifacts:
        if (
            type(artifact) is not dict
            or set(artifact) != {"path", "bytes", "sha256"}
            or type(artifact["path"]) is not str
            or type(artifact["bytes"]) is not int
            or not 0 <= artifact["bytes"] <= MAX_RESULT_BYTES
            or type(artifact["sha256"]) is not str
            or len(artifact["sha256"]) != 64
            or any(c not in "0123456789abcdef" for c in artifact["sha256"])
        ):
            raise ValueError("Invalid artifact metadata")
    return value


def assess_test_results(report: TestReport, evidence: dict | None = None) -> dict:
    counts = report.counts
    reported = (
        "failed"
        if counts["failed"] or counts["error"]
        else "passed"
        if counts["passed"]
        else "inconclusive"
    )
    issues = []
    bound = False
    if evidence is None:
        issues.append("execution_evidence_missing")
    else:
        validate_execution_evidence(evidence)
        bound = any(
            a["sha256"] == report.source_sha256 and a["bytes"] == report.source_bytes
            for a in evidence.get("artifacts", [])
        )
        if not bound:
            issues.append("artifact_digest_not_bound")
        if evidence["status"] != "completed":
            issues.append("execution_not_completed")
        if not evidence["cleanup_complete"]:
            issues.append("cleanup_incomplete")
        if evidence.get("artifact_error") is not None:
            issues.append("artifact_collection_failed")
        code = evidence.get("exit_code")
        if (
            code is None
            or (reported == "passed" and code != 0)
            or (reported == "failed" and code == 0)
        ):
            issues.append("exit_code_inconsistent")
    if reported == "inconclusive":
        issues.append("no_executed_test_outcomes")
    return {
        "assessment_schema": 1,
        "reported_outcome": reported,
        "assessment": reported if not issues else "inconclusive",
        "artifact_bound": bound,
        "issues": issues,
        "limitation": "Digest binding establishes consistency, not authenticity or test truth.",
    }


def ingest_test_results(path: Path, journal: Path | None = None) -> dict:
    from dataclasses import asdict

    raw = bounded_read(path, MAX_RESULT_BYTES)
    report = parse_test_results(raw)
    evidence = None
    journal_hash = None
    if journal is not None:
        journal_raw = bounded_read(journal, 65536)
        evidence = validate_execution_evidence(read_json_bytes(journal_raw, 65536))
        journal_hash = hashlib.sha256(journal_raw).hexdigest()
    return {
        "report": asdict(report),
        "assessment": assess_test_results(report, evidence),
        "execution_journal_sha256": journal_hash,
    }
