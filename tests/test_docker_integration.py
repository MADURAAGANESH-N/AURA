"""Explicit opt-in live tests: only benign synthetic fixtures, never host execution."""

import json
import os
from pathlib import Path

import pytest

from aura.cli import main
from aura.docker_backend import DockerFixtureBackend
from aura.investigation import investigate
from aura.repository import inspect_repository
from aura.sandbox import ExecutionPolicy, ExecutionRequest
from aura.snapshots import create_snapshot
from aura.tracebacks import TracebackReport

pytestmark = pytest.mark.skipif(
    not os.environ.get("AURA_TEST_DOCKER_IMAGE"),
    reason="Requires explicitly provisioned local Docker image",
)


@pytest.fixture
def backend(tmp_path: Path) -> DockerFixtureBackend:
    return DockerFixtureBackend(
        os.environ["AURA_TEST_DOCKER_ENDPOINT"],
        os.environ["AURA_TEST_DOCKER_IMAGE"],
        tmp_path / "logs",
    )


def test_repository_isolation(
    backend: DockerFixtureBackend, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    code = """import os, pathlib, socket
import helper
assert helper.VALUE == 42
assert os.getuid() == 65534
assert 'AURA_SENTINEL_SECRET' not in os.environ
assert not pathlib.Path('.env').exists()
assert not pathlib.Path('omit.py').exists()
assert not pathlib.Path('/var/run/docker.sock').exists()
status = pathlib.Path('/proc/self/status').read_text()
assert 'NoNewPrivs:\\t1' in status
assert 'CapEff:\\t0000000000000000' in status
assert 'Seccomp:\\t2' in status
assert sorted(p.name for p in pathlib.Path('/sys/class/net').iterdir()) == ['lo']
try:
    socket.create_connection(('192.0.2.1', 80), timeout=0.2)
except OSError:
    pass
else:
    raise AssertionError('network available')
try:
    pathlib.Path('/etc/aura-test').write_text('forbidden')
except OSError:
    pass
else:
    raise AssertionError('root filesystem writable')
pathlib.Path('generated.txt').write_text('disposable')
limits = pathlib.Path('/sys/fs/cgroup')
assert (limits / 'memory.max').read_text().strip() == str(512 * 1024 * 1024)
assert (limits / 'memory.swap.max').read_text().strip() == '0'
assert (limits / 'pids.max').read_text().strip() == '64'
quota, period = (limits / 'cpu.max').read_text().split()
assert int(quota) == int(period)
print('repository-ok')
"""
    (root / "main.py").write_text(code)
    (root / "helper.py").write_text("VALUE = 42")
    (root / "omit.py").write_text("raise RuntimeError()")
    (root / ".env").write_text("AURA_SENTINEL_SECRET=excluded")
    monkeypatch.setenv("AURA_SENTINEL_SECRET", "not-forwarded")
    snapshot = create_snapshot(investigate(inspect_repository(root), TracebackReport()), b"")
    result = backend.execute_repository(root, snapshot, ["main.py", "helper.py"], "main.py")
    assert result.status == "completed", result
    assert result.exit_code == 0, Path(result.log_reference).read_text()
    assert result.cleanup_complete
    assert not (root / "generated.txt").exists()
    assert (root / "main.py").read_text() == code
    assert Path(result.log_reference).read_text().strip() == "repository-ok"
    journal = json.loads(next(backend.logs.glob("*.json")).read_text())
    assert journal["cleanup_complete"]
    containers = backend._admin(
        "ps", "-a", "--filter", "name=" + journal["container"], "--format", "{{.Names}}"
    ).stdout
    assert not containers.strip()


@pytest.mark.parametrize(
    "code,policy,status,exit_code",
    [
        ("import time; time.sleep(20)", ExecutionPolicy(timeout_seconds=1), "timeout", None),
        ('print("x" * 100000)', ExecutionPolicy(output_bytes=1000), "output_limit", None),
        ("raise SystemExit(7)", ExecutionPolicy(), "completed", 7),
    ],
)
def test_execution_outcomes(
    backend: DockerFixtureBackend,
    code: str,
    policy: ExecutionPolicy,
    status: str,
    exit_code: int | None,
) -> None:
    result = backend.execute(ExecutionRequest("benign-fixture", ("python", "-c", code), policy))
    assert result.status == status
    if exit_code is not None:
        assert result.exit_code == exit_code
    assert result.cleanup_complete
    assert Path(result.log_reference).stat().st_size <= policy.output_bytes


def test_disk_limit(backend: DockerFixtureBackend) -> None:
    code = """import errno
try:
    with open('/tmp/bounded', 'wb') as f:
        for _ in range(40):
            f.write(b'x' * 1024 * 1024)
except OSError as e:
    assert e.errno == errno.ENOSPC
else:
    raise AssertionError('tmpfs size not enforced')
print('disk-limit-ok')
"""
    result = backend.execute(ExecutionRequest("benign-fixture", ("python", "-c", code)))
    assert result.exit_code == 0, Path(result.log_reference).read_text()
    assert result.cleanup_complete


def test_memory_limit(backend: DockerFixtureBackend) -> None:
    result = backend.execute(
        ExecutionRequest(
            "benign-memory-fixture",
            ("python", "-c", "data = bytearray(256 * 1024 * 1024); print(len(data))"),
            ExecutionPolicy(memory_mb=64, timeout_seconds=15),
        )
    )
    assert result.status == "resource_failure", result
    assert result.cleanup_complete


def test_process_limit(backend: DockerFixtureBackend) -> None:
    code = """import subprocess, sys
children = []
limited = False
try:
    for _ in range(20):
        try:
            children.append(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(5)']))
        except BlockingIOError:
            limited = True
            break
finally:
    for child in children:
        child.kill()
        child.wait()
assert limited
print('process-limit-ok')
"""
    result = backend.execute(
        ExecutionRequest(
            "benign-process-fixture", ("python", "-c", code), ExecutionPolicy(process_limit=8)
        )
    )
    assert result.exit_code == 0, Path(result.log_reference).read_text()
    assert result.cleanup_complete


def test_live_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "source"
    root.mkdir()
    (root / "run.py").write_text('print("cli-ok")')
    snapshot = create_snapshot(investigate(inspect_repository(root), TracebackReport()), b"")
    saved = tmp_path / "snapshot.json"
    saved.write_text(json.dumps(snapshot), encoding="utf-8")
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
                "run.py",
                "--entrypoint",
                "run.py",
                "--logs",
                str(tmp_path / "logs"),
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["cleanup_complete"]
    assert Path(result["log_reference"]).read_text().strip() == "cli-ok"
