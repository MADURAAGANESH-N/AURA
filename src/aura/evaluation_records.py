"""Validate persisted evaluation evidence without opening referenced artifacts."""

import hashlib
import json
import math
import re
from dataclasses import asdict, replace

from aura.sandbox import ExecutionPolicy
from aura.snapshots import canonical_json
from aura.test_results import assess_test_results, parse_test_results, validate_execution_evidence

MAX_REPORT_BYTES = 8_000_000


def digest(value: object) -> None:
    if type(value) is not str or re.fullmatch("[0-9a-f]{64}", value) is None:
        raise ValueError("Invalid evaluation digest")


def fields(value: object, names: set[str]) -> None:
    if type(value) is not dict or set(value) != names:
        raise ValueError("Invalid evaluation fields")


def positive_int(value: object) -> None:
    if type(value) is not int or value < 1:
        raise ValueError("Invalid evaluation revision")


def finite_time(value: object) -> None:
    if type(value) not in (int, float) or not 0 <= value <= 1e9 or not math.isfinite(value):
        raise ValueError("Invalid evaluation duration")


def validate_evaluation(report: object) -> dict:
    fields(
        report, {"evaluation_schema", "host_python", "image", "records", "summary", "limitations"}
    )
    if type(report["evaluation_schema"]) is not int or report["evaluation_schema"] != 1:
        raise ValueError("Unsupported evaluation schema")
    if type(report["host_python"]) is not str or not 1 <= len(report["host_python"]) <= 128:
        raise ValueError("Invalid Python provenance")
    if type(report["image"]) is not str or not re.fullmatch(
        r"[\w./:-]+@sha256:[0-9a-f]{64}", report["image"]
    ):
        raise ValueError("Evaluation image must be digest pinned")
    if type(report["limitations"]) is not list or any(
        type(s) is not str for s in report["limitations"]
    ):
        raise ValueError("Invalid limitations")
    if type(report["records"]) is not list or not 1 <= len(report["records"]) <= 100:
        raise ValueError("Invalid evaluation fixture count")
    seen = set()
    for record in report["records"]:
        fields(
            record,
            {
                "fixture_id",
                "fixture_revision",
                "fixture_sha256",
                "expected",
                "configuration",
                "configuration_sha256",
                "source_manifest_sha256",
                "execution",
                "ingestion",
                "error",
                "matches_expected",
                "elapsed_seconds",
            },
        )
        identity = record["fixture_id"]
        if (
            type(identity) is not str
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", identity)
            or identity in seen
        ):
            raise ValueError("Invalid or duplicate fixture identity")
        seen.add(identity)
        positive_int(record["fixture_revision"])
        for key in ("fixture_sha256", "configuration_sha256", "source_manifest_sha256"):
            digest(record[key])
        finite_time(record["elapsed_seconds"])
        if type(record["matches_expected"]) is not bool:
            raise ValueError("Invalid expectation match")
        if record["error"] is not None and (
            type(record["error"]) is not str or not record["error"]
        ):
            raise ValueError("Invalid evaluation error")
        config = record["configuration"]
        fields(config, {"fixture_sha256", "image", "policy", "evaluation_revision"})
        positive_int(config["evaluation_revision"])
        fields(config["policy"], set(asdict(ExecutionPolicy())))
        ExecutionPolicy(**config["policy"])
        if (
            config["fixture_sha256"] != record["fixture_sha256"]
            or config["image"] != report["image"]
            or hashlib.sha256(canonical_json(config).encode()).hexdigest()
            != record["configuration_sha256"]
        ):
            raise ValueError("Inconsistent evaluation configuration")
        expected = record["expected"]
        if type(expected) is not dict or any(type(key) is not str for key in expected):
            raise ValueError("Invalid expected outcomes")
        # Reuse result-schema validation for IDs and outcomes, not producer-supplied counts.
        parse_test_results(
            canonical_json(
                {
                    "schema_version": 1,
                    "producer": "expectations",
                    "cases": [
                        {"id": key, "outcome": value, "duration_seconds": 0, "message": ""}
                        for key, value in expected.items()
                    ],
                }
            ).encode()
        )
        execution = record["execution"]
        evidence = None
        if execution is not None:
            fields(
                execution,
                {
                    "status",
                    "exit_code",
                    "log_reference",
                    "cleanup_complete",
                    "artifacts",
                    "artifact_error",
                },
            )
            if (
                execution["log_reference"] is not None
                and type(execution["log_reference"]) is not str
            ):
                raise ValueError("Invalid log reference")
            evidence = validate_execution_evidence({"journal_schema": 1, **execution})
        ingestion = record["ingestion"]
        match = False
        if ingestion is not None:
            if evidence is None:
                raise ValueError("Ingestion requires execution evidence")
            fields(ingestion, {"report", "assessment", "execution_journal_sha256"})
            digest(ingestion["execution_journal_sha256"])
            parsed = ingestion["report"]
            fields(
                parsed,
                {
                    "schema_version",
                    "producer",
                    "cases",
                    "counts",
                    "duration_seconds",
                    "source_sha256",
                    "source_bytes",
                },
            )
            normalized = parse_test_results(
                json.dumps(
                    {key: parsed[key] for key in ("schema_version", "producer", "cases")},
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode()
            )
            if (
                type(parsed["counts"]) is not dict
                or any(type(n) is not int for n in parsed["counts"].values())
                or parsed["counts"] != normalized.counts
            ):
                raise ValueError("Inconsistent case counts")
            finite_time(parsed["duration_seconds"])
            if parsed["duration_seconds"] != normalized.duration_seconds:
                raise ValueError("Inconsistent test duration")
            digest(parsed["source_sha256"])
            if type(parsed["source_bytes"]) is not int or not 1 <= parsed["source_bytes"] <= 65536:
                raise ValueError("Invalid result byte count")
            normalized = replace(
                normalized,
                source_sha256=parsed["source_sha256"],
                source_bytes=parsed["source_bytes"],
            )
            assessment = assess_test_results(normalized, evidence)
            fields(ingestion["assessment"], set(assessment))
            if any(
                type(ingestion["assessment"][key]) is not type(value)
                for key, value in assessment.items()
            ):
                raise ValueError("Invalid assessment field types")
            if ingestion["assessment"] != assessment:
                raise ValueError("Inconsistent result assessment")
            allowed = (
                {"no_executed_test_outcomes"}
                if not any(outcome != "skipped" for outcome in expected.values())
                else set()
            )
            match = (
                record["error"] is None
                and {case.id: case.outcome for case in normalized.cases} == expected
                and assessment["artifact_bound"]
                and set(assessment["issues"]) == allowed
                and execution["exit_code"]
                == (1 if any(s in {"failed", "error"} for s in expected.values()) else 0)
            )
        elif record["error"] is None:
            raise ValueError("Missing ingestion requires an error record")
        if record["matches_expected"] != match:
            raise ValueError("Inconsistent expectation match")
    summary = report["summary"]
    fields(summary, {"fixtures", "matched_expectations", "expectation_match_rate"})
    matched = sum(record["matches_expected"] for record in report["records"])
    if (
        type(summary["fixtures"]) is not int
        or type(summary["matched_expectations"]) is not int
        or type(summary["expectation_match_rate"]) not in (int, float)
        or summary
        != {
            "fixtures": len(seen),
            "matched_expectations": matched,
            "expectation_match_rate": matched / len(seen),
        }
    ):
        raise ValueError("Inconsistent evaluation summary")
    return report


def compare_evaluations(before: dict, after: dict) -> dict:
    validate_evaluation(before)
    validate_evaluation(after)
    left = {r["fixture_id"]: r for r in before["records"]}
    right = {r["fixture_id"]: r for r in after["records"]}
    comparisons = []
    for identity in sorted(left.keys() & right.keys()):
        old, new = left[identity], right[identity]
        reasons = [
            key + "_differs"
            for key in (
                "fixture_revision",
                "fixture_sha256",
                "configuration_sha256",
                "source_manifest_sha256",
                "expected",
            )
            if old[key] != new[key]
        ]
        if before["host_python"] != after["host_python"]:
            reasons.append("host_python_differs")
        status = "incomparable" if reasons else None
        if status is None:
            for label, record in [("baseline", old), ("candidate", new)]:
                ingestion = record["ingestion"]
                allowed_issues = (
                    {"no_executed_test_outcomes"}
                    if not any(value != "skipped" for value in record["expected"].values())
                    else set()
                )
                if (
                    record["error"] is not None
                    or ingestion is None
                    or set(ingestion["assessment"]["issues"]) - allowed_issues
                    or {case["id"] for case in ingestion["report"]["cases"]}
                    != set(record["expected"])
                ):
                    reasons.append(label + "_evidence_unavailable")
            if reasons:
                status = "unavailable"
            elif old["matches_expected"] and not new["matches_expected"]:
                status = "regressed"
            elif not old["matches_expected"] and new["matches_expected"]:
                status = "improved"
            else:
                status = "unchanged_match" if new["matches_expected"] else "unchanged_mismatch"
        comparisons.append(
            {
                "fixture_id": identity,
                "status": status,
                "reasons": reasons,
                "baseline_matches": old["matches_expected"],
                "candidate_matches": new["matches_expected"],
                "elapsed_seconds_delta": None
                if reasons
                else new["elapsed_seconds"] - old["elapsed_seconds"],
            }
        )
    added = sorted(right.keys() - left.keys())
    missing = sorted(left.keys() - right.keys())
    counts = {
        status: sum(item["status"] == status for item in comparisons)
        for status in (
            "regressed",
            "improved",
            "unchanged_match",
            "unchanged_mismatch",
            "incomparable",
            "unavailable",
        )
    }
    return {
        "comparison_schema": 1,
        "fixtures": comparisons,
        "added": added,
        "missing": missing,
        "summary": counts,
        "partial": bool(added or missing or counts["incomparable"] or counts["unavailable"]),
        "limitations": [
            "Regression means changed fixture-expectation agreement, not application correctness.",
            "Single-run timing deltas are descriptive, not performance regressions.",
        ],
    }
