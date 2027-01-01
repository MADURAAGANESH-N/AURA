"""Benign opt-in lifecycle and artifact tests on the configured local engine."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from aura.cli import main
from aura.docker_backend import DockerFixtureBackend
from aura.investigation import investigate
from aura.repository import inspect_repository
from aura.snapshots import create_snapshot
from aura.tracebacks import TracebackReport

pytestmark = pytest.mark.skipif(
    not os.environ.get("AURA_TEST_DOCKER_IMAGE"),
    reason="Requires explicitly provisioned local Docker image",
)


def backend(logs: Path) -> DockerFixtureBackend:
    return DockerFixtureBackend(
        os.environ["AURA_TEST_DOCKER_ENDPOINT"], os.environ["AURA_TEST_DOCKER_IMAGE"], logs
    )


def recover_after_exit(runner: DockerFixtureBackend, journal: Path) -> dict:
    # Windows may briefly retain the byte-range lock after process.wait() returns.
    deadline = time.monotonic() + 5
    while True:
        try:
            return runner.recover(journal)
        except ValueError as exc:
            if str(exc) != "Run is active or recovery is already in progress":
                raise
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


@pytest.mark.parametrize("mode", ["valid", "missing", "oversize", "symlink", "nonzero"])
def test_collection(tmp_path: Path, mode: str) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    scripts = {
        "valid": 'from pathlib import Path; Path("result.txt").write_text("collected")',
        "missing": "pass",
        "oversize": 'from pathlib import Path; Path("result.txt").write_bytes(b"x" * 65537)',
        "symlink": 'import os; os.symlink("/etc/passwd", "result.txt")',
        "nonzero": 'from pathlib import Path; Path("result.txt").write_text("failed"); '
        "raise SystemExit(7)",
    }
    (root / "main.py").write_text(scripts[mode])
    snapshot = create_snapshot(investigate(inspect_repository(root), TracebackReport()), b"")
    runner = backend(tmp_path / "logs")
    result = runner.execute_repository(
        root, snapshot, ["main.py"], "main.py", artifacts=["result.txt"]
    )
    assert result.cleanup_complete
    assert result.status == "completed"
    if mode in {"valid", "nonzero"}:
        assert result.artifact_error is None
        assert len(result.artifacts) == 1
        assert Path(result.artifacts[0]["path"]).read_text() == (
            "collected" if mode == "valid" else "failed"
        )
    else:
        assert result.artifact_error
        assert result.artifacts == []
        assert not list(runner.logs.glob("*.artifacts"))
    assert not list(runner.logs.glob("*.stage"))
    assert not (root / "result.txt").exists()


def test_artifact_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "main.py").write_text('open("out.json", "w").write("{}")')
    snapshot = create_snapshot(investigate(inspect_repository(root), TracebackReport()), b"")
    saved = tmp_path / "snapshot.json"
    saved.write_text(json.dumps(snapshot))
    assert (
        main(
            [
                "execute-repository",
                str(root),
                str(saved),
                "--endpoint",
                os.environ["AURA_TEST_DOCKER_ENDPOINT"],
                "--image",
                os.environ["AURA_TEST_DOCKER_IMAGE"],
                "--file",
                "main.py",
                "--entrypoint",
                "main.py",
                "--logs",
                str(tmp_path / "logs"),
                "--artifact",
                "out.json",
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert len(result["artifacts"]) == 1


def test_recover_killed_owner(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "main.py").write_text("import time; time.sleep(30)")
    logs = tmp_path / "logs"
    # Trusted host harness: only the synthetic source is executed, inside Docker.
    harness = """import os, sys
from pathlib import Path
from aura.docker_backend import DockerFixtureBackend
from aura.investigation import investigate
from aura.repository import inspect_repository
from aura.snapshots import create_snapshot
from aura.tracebacks import TracebackReport
root, logs = map(Path, sys.argv[1:])
snapshot = create_snapshot(investigate(inspect_repository(root), TracebackReport()), b'')
backend = DockerFixtureBackend(os.environ['AURA_TEST_DOCKER_ENDPOINT'],
    os.environ['AURA_TEST_DOCKER_IMAGE'], logs)
backend.execute_repository(root, snapshot, ['main.py'], 'main.py')
"""
    process = subprocess.Popen(
        [sys.executable, "-c", harness, str(root), str(logs)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    runner = backend(logs)
    journal = None
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            candidates = list(logs.glob("*.json"))
            if candidates:
                journal = candidates[0]
                try:
                    status = json.loads(journal.read_text())["status"]
                except (PermissionError, FileNotFoundError):
                    # Windows can briefly deny readers during atomic replacement.
                    status = None
                if status == "running":
                    break
            if process.poll() is not None:
                pytest.fail("Execution owner exited before crash injection")
            time.sleep(0.05)
        else:
            pytest.fail("Run did not reach running state")
        with pytest.raises(ValueError, match="active"):
            runner.recover(journal)
        process.kill()
        process.wait(timeout=5)
        result = recover_after_exit(runner, journal)
        assert result["removed_container"]
        assert result["cleanup_complete"]
        assert not journal.with_suffix(".stage").exists()
        assert runner.recover(journal)["removed_container"] is False
        assert (
            main(
                [
                    "recover-run",
                    str(journal),
                    "--endpoint",
                    os.environ["AURA_TEST_DOCKER_ENDPOINT"],
                    "--image",
                    os.environ["AURA_TEST_DOCKER_IMAGE"],
                ]
            )
            == 0
        )
        assert json.loads(capsys.readouterr().out)["cleanup_complete"]
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        if journal is not None:
            recover_after_exit(runner, journal)
