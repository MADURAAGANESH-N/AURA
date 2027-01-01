import json
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

from aura.cli import main
from aura.docker_backend import DockerFixtureBackend
from aura.evaluation import evaluate_fixtures, fixture_spec
from aura.evaluation_fixtures import FIXTURES
from aura.evaluation_store import EvaluationStore


def test_reproducible_fixture_specs() -> None:
    for identity in FIXTURES:
        original = fixture_spec(identity)
        changed = fixture_spec(identity)
        changed["expected"].clear()
        changed["sources"]["subject.py"] = "tampered"
        assert fixture_spec(identity) == original
    assert (
        fixture_spec("addition-correct")["fixture_sha256"]
        != fixture_spec("addition-bug")["fixture_sha256"]
    )
    with pytest.raises(ValueError):
        fixture_spec("missing")


def test_backend_failures_are_not_dropped() -> None:
    backend = Mock(spec=DockerFixtureBackend)
    backend.image = "python@sha256:" + "a" * 64
    backend.execute_repository.side_effect = OSError("engine unavailable")
    report = evaluate_fixtures(backend, ["addition-correct", "addition-bug"])
    assert report["summary"]["fixtures"] == 2
    assert report["summary"]["matched_expectations"] == 0
    assert all(record["error"] == "engine unavailable" for record in report["records"])
    assert backend.execute_repository.call_count == 2


@pytest.mark.skipif(
    not os.environ.get("AURA_TEST_DOCKER_IMAGE"), reason="Requires local Docker image"
)
def test_live_evaluation_suite(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    backend = DockerFixtureBackend(
        os.environ["AURA_TEST_DOCKER_ENDPOINT"],
        os.environ["AURA_TEST_DOCKER_IMAGE"],
        tmp_path / "logs",
    )
    report = evaluate_fixtures(backend)
    assert report["summary"] == {
        "fixtures": 5,
        "matched_expectations": 5,
        "expectation_match_rate": 1.0,
    }
    outcomes = {
        record["fixture_id"]: record["ingestion"]["assessment"]["assessment"]
        for record in report["records"]
    }
    assert outcomes == {
        "addition-correct": "passed",
        "addition-bug": "failed",
        "unexpected-error": "failed",
        "all-skipped": "inconclusive",
        "empty-suite": "inconclusive",
    }
    assert all(record["execution"]["cleanup_complete"] for record in report["records"])
    assert (
        main(
            [
                "evaluate-fixtures",
                "--fixture",
                "addition-correct",
                "--endpoint",
                os.environ["AURA_TEST_DOCKER_ENDPOINT"],
                "--image",
                os.environ["AURA_TEST_DOCKER_IMAGE"],
                "--logs",
                str(tmp_path / "repeat"),
                "--db",
                str(tmp_path / "evaluations.db"),
            ]
        )
        == 0
    )
    stored = json.loads(capsys.readouterr().out)
    store = EvaluationStore(tmp_path / "evaluations.db")
    assert store.load(stored["run_id"]) == stored["report"]
    suite_id = store.save(report)
    store.set_baseline("full-suite", suite_id)
    comparison = store.compare(store.baseline("full-suite"), stored["run_id"])
    assert comparison["partial"] and len(comparison["missing"]) == 4
    assert comparison["summary"]["regressed"] == 0
    repeated = stored["report"]["records"][0]
    original = report["records"][0]
    assert repeated["configuration_sha256"] == original["configuration_sha256"]
    assert repeated["source_manifest_sha256"] == original["source_manifest_sha256"]
