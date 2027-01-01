"""Sequential reproducible fixture evaluation with explicit observed provenance."""

import hashlib
import platform
import subprocess
import tempfile
import time
from dataclasses import asdict
from pathlib import Path

from aura.docker_backend import DockerFixtureBackend
from aura.evaluation_fixtures import FIXTURES
from aura.investigation import investigate
from aura.repository import inspect_repository
from aura.sandbox import ExecutionPolicy
from aura.snapshots import canonical_json, create_snapshot
from aura.test_results import ingest_test_results
from aura.tracebacks import TracebackReport


def fixture_spec(identity: str) -> dict:
    if identity not in FIXTURES:
        raise ValueError("Unknown built-in fixture: " + identity)
    fixture = FIXTURES[identity]
    specification = {
        "id": fixture.id,
        "revision": fixture.revision,
        "sources": fixture.sources(),
        "expected": dict(fixture.expected),
    }
    return {
        **specification,
        "fixture_sha256": hashlib.sha256(canonical_json(specification).encode()).hexdigest(),
    }


def evaluate_fixtures(backend: DockerFixtureBackend, identities: list[str] | None = None) -> dict:
    identities = list(FIXTURES) if identities is None else list(identities)
    if not identities or len(set(identities)) != len(identities):
        raise ValueError("Select distinct built-in fixtures")
    specs = [fixture_spec(identity) for identity in identities]
    policy = ExecutionPolicy(timeout_seconds=15)
    records = []
    for spec in specs:
        config = {
            "fixture_sha256": spec["fixture_sha256"],
            "image": backend.image,
            "policy": asdict(policy),
            "evaluation_revision": 1,
        }
        started = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="aura-evaluation-") as directory:
            root = Path(directory)
            for name, source in spec["sources"].items():
                (root / name).write_bytes(source.encode("utf-8"))
            repository = inspect_repository(root)
            snapshot = create_snapshot(investigate(repository, TracebackReport()), b"")
            record = {
                "fixture_id": spec["id"],
                "fixture_revision": spec["revision"],
                "fixture_sha256": spec["fixture_sha256"],
                "expected": spec["expected"],
                "configuration": config,
                "configuration_sha256": hashlib.sha256(canonical_json(config).encode()).hexdigest(),
                "source_manifest_sha256": repository.content_sha256,
                "execution": None,
                "ingestion": None,
                "error": None,
            }
            try:
                execution = backend.execute_repository(
                    root,
                    snapshot,
                    sorted(spec["sources"]),
                    "run_tests.py",
                    policy,
                    ["test-results.json"],
                )
                record["execution"] = asdict(execution)
                if execution.artifact_error or len(execution.artifacts) != 1:
                    raise ValueError("Expected exactly one collected test-results artifact")
                journal = Path(execution.log_reference).with_suffix(".json")
                ingestion = ingest_test_results(Path(execution.artifacts[0]["path"]), journal)
                record["ingestion"] = ingestion
                observed = {case["id"]: case["outcome"] for case in ingestion["report"]["cases"]}
                assessment = ingestion["assessment"]
                allowed_issues = (
                    {"no_executed_test_outcomes"}
                    if not any(outcome != "skipped" for outcome in spec["expected"].values())
                    else set()
                )
                record["matches_expected"] = (
                    observed == spec["expected"]
                    and assessment["artifact_bound"]
                    and set(assessment["issues"]) == allowed_issues
                    and execution.exit_code
                    == (
                        1
                        if any(
                            outcome in {"failed", "error"} for outcome in spec["expected"].values()
                        )
                        else 0
                    )
                )
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                record["error"] = (
                    type(exc).__name__ if isinstance(exc, subprocess.SubprocessError) else str(exc)
                )
                record["matches_expected"] = False
            record["elapsed_seconds"] = time.perf_counter() - started
            records.append(record)
    matched = sum(record["matches_expected"] for record in records)
    return {
        "evaluation_schema": 1,
        "host_python": platform.python_version(),
        "image": backend.image,
        "records": records,
        "summary": {
            "fixtures": len(records),
            "matched_expectations": matched,
            "expectation_match_rate": matched / len(records),
        },
        "limitations": [
            "Synthetic tool evaluation, not measured autonomous repair success.",
            "Durations and run paths vary; fixture/configuration hashes are stable.",
        ],
    }
