import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from aura.docker_backend import DockerFixtureBackend
from aura.lifecycle import RunLease, RunRecord, atomic_json, read_journal, remove_stage

IMAGE = "python@sha256:" + "a" * 64
ENDPOINT = "unix:///socket"


def test_atomic_updates_and_active_lease(tmp_path: Path) -> None:
    with RunRecord(tmp_path, ENDPOINT, IMAGE, "fixture") as run:
        run.update(status="running")
        assert json.loads(run.path.read_text())["status"] == "running"
        with pytest.raises(ValueError, match="active"):
            with RunLease(run.path.with_suffix(".lock")):
                pytest.fail("active lease acquired")
    with RunLease(run.path.with_suffix(".lock")):
        pass
    assert not list(tmp_path.glob("*.tmp"))


def test_stage_unknown_contents_refused(tmp_path: Path) -> None:
    stage = tmp_path / "owned.stage"
    stage.mkdir()
    (stage / "user.txt").write_text("retain")
    with pytest.raises(ValueError):
        remove_stage(stage)
    assert (stage / "user.txt").read_text() == "retain"


def test_wrong_endpoint_and_legacy_refused(tmp_path: Path) -> None:
    with RunRecord(tmp_path, ENDPOINT, IMAGE, "fixture") as run:
        with pytest.raises(ValueError):
            read_journal(run.path, "unix:///different", IMAGE)
    run.path.write_text("{}")
    with pytest.raises(ValueError):
        read_journal(run.path, ENDPOINT, IMAGE)


@pytest.mark.parametrize("owned", [True, False])
def test_recovery_checks_ownership(tmp_path: Path, owned: bool) -> None:
    with RunRecord(tmp_path, ENDPOINT, IMAGE, "fixture") as run:
        pass
    with patch("aura.docker_backend.shutil.which", return_value="docker"):
        backend = DockerFixtureBackend(ENDPOINT, IMAGE, tmp_path)
    container_id = "b" * 64
    description = [
        {
            "Name": "/" + run.name,
            "Config": {
                "Image": IMAGE,
                "Labels": {
                    "aura.managed": "true",
                    "aura.owner": run.data["owner"] if owned else "wrong",
                },
            },
        }
    ]
    responses = [
        subprocess.CompletedProcess([], 0, container_id.encode()),
        subprocess.CompletedProcess([], 0, json.dumps(description).encode()),
        subprocess.CompletedProcess([], 0, b""),
    ]
    with patch.object(backend, "_admin", side_effect=responses) as admin:
        if owned:
            assert backend.recover(run.path)["cleanup_complete"]
            assert admin.call_args.args == ("rm", "--force", container_id)
        else:
            with pytest.raises(ValueError, match="ownership"):
                backend.recover(run.path)
            assert admin.call_count == 2


def test_recovery_idempotent_missing_container(tmp_path: Path) -> None:
    with RunRecord(tmp_path, ENDPOINT, IMAGE, "fixture") as run:
        pass
    run.stage.mkdir()
    (run.stage / "sources.zip").write_bytes(b"partial archive")
    with patch("aura.docker_backend.shutil.which", return_value="docker"):
        backend = DockerFixtureBackend(ENDPOINT, IMAGE, tmp_path)
    with patch.object(backend, "_admin", return_value=subprocess.CompletedProcess([], 0, b"")):
        assert backend.recover(run.path)["status"] == "recovered"
        assert backend.recover(run.path)["status"] == "recovered"
    assert not run.stage.exists()


def test_daemon_failure_keeps_recovery_evidence(tmp_path: Path) -> None:
    with RunRecord(tmp_path, ENDPOINT, IMAGE, "fixture") as run:
        pass
    run.stage.mkdir()
    (run.stage / "sources.zip").write_bytes(b"pending")
    original = run.path.read_bytes()
    with patch("aura.docker_backend.shutil.which", return_value="docker"):
        backend = DockerFixtureBackend(ENDPOINT, IMAGE, tmp_path)
    with patch.object(backend, "_admin", side_effect=subprocess.CalledProcessError(1, "ps")):
        with pytest.raises(subprocess.CalledProcessError):
            backend.recover(run.path)
    assert run.path.read_bytes() == original
    assert (run.stage / "sources.zip").read_bytes() == b"pending"


def test_atomic_replace_retries_transient_sharing_violation(tmp_path: Path) -> None:
    import os

    original = os.replace
    calls = 0

    def replace(source, destination):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise PermissionError("sharing violation")
        original(source, destination)

    target = tmp_path / "record.json"
    with patch("aura.lifecycle.os.replace", side_effect=replace):
        atomic_json(target, {"status": "running"})
    assert calls == 2
    assert json.loads(target.read_text()) == {"status": "running"}
    assert not list(tmp_path.glob("*.tmp"))
