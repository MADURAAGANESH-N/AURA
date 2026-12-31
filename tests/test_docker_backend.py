import io
import json
import os
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from aura.docker_backend import DockerFixtureBackend
from aura.sandbox import ExecutionRequest

IMAGE = "python@sha256:" + "a" * 64


@pytest.mark.parametrize(
    "endpoint,image", [("tcp://remote:2375", IMAGE), ("unix:///socket", "python:latest")]
)
def test_reject_unsafe_configuration(tmp_path: Path, endpoint: str, image: str) -> None:
    with pytest.raises(ValueError):
        DockerFixtureBackend(endpoint, image, tmp_path)


def test_no_host_command_fallback(tmp_path: Path) -> None:
    with patch("aura.docker_backend.shutil.which", return_value="/trusted/docker"):
        backend = DockerFixtureBackend("unix:///socket", IMAGE, tmp_path)
    with patch.object(backend, "_admin") as admin:
        with pytest.raises(ValueError):
            backend.execute(ExecutionRequest("fixture", ("cmd", "/c", "echo unsafe")))
    admin.assert_not_called()


def test_create_failure_attempts_cleanup(tmp_path: Path) -> None:
    with patch("aura.docker_backend.shutil.which", return_value="/trusted/docker"):
        backend = DockerFixtureBackend("unix:///socket", IMAGE, tmp_path)
    ok = subprocess.CompletedProcess([], 0, b'{"Os":"linux"}')
    image = subprocess.CompletedProcess([], 0, b'[{"Config":{}}]')
    with patch.object(
        backend, "_admin", side_effect=[ok, image, subprocess.CalledProcessError(1, "create"), ok]
    ) as admin:
        with pytest.raises(subprocess.CalledProcessError):
            backend.execute(ExecutionRequest("fixture", ("python", "-c", "print(1)")))
    assert admin.call_args.args[:2] == ("rm", "--force")
    assert list(tmp_path.glob("*.log"))


@pytest.mark.parametrize("failure", ["cleanup", "interrupt", "isolation"])
def test_lifecycle_failures(tmp_path: Path, failure: str) -> None:
    with patch("aura.docker_backend.shutil.which", return_value="/trusted/docker"):
        backend = DockerFixtureBackend("unix:///socket", IMAGE, tmp_path)
    host = {
        "NetworkMode": "none",
        "ReadonlyRootfs": True,
        "Privileged": False,
        "Memory": 512 * 1024 * 1024,
        "MemorySwap": 512 * 1024 * 1024,
        "NanoCpus": 1_000_000_000,
        "PidsLimit": 64,
        "CapDrop": ["ALL"],
        "SecurityOpt": ["no-new-privileges"],
    }
    if failure == "isolation":
        host["Privileged"] = True
    calls = []

    def admin(*args: str) -> subprocess.CompletedProcess:
        calls.append(args)
        if args[0] == "version":
            output = {"Os": "linux"}
        elif args[0] == "image":
            output = [{"Config": {}}]
        elif args[0] == "inspect" and len(args) == 2:
            output = [{"HostConfig": host, "Config": {"User": "65534:65534"}}]
        elif args[0] == "inspect":
            output = {"Status": "exited", "ExitCode": 0}
        elif args[0] == "rm" and failure == "cleanup":
            raise subprocess.CalledProcessError(1, "rm")
        else:
            output = {}
        return subprocess.CompletedProcess([], 0, json.dumps(output).encode())

    from unittest.mock import MagicMock

    process = MagicMock()
    process.stdout = io.BytesIO(b"benign\n")
    process.poll.return_value = 0
    process.returncode = 0
    with (
        patch.object(backend, "_admin", side_effect=admin),
        patch(
            "aura.docker_backend.subprocess.Popen",
            side_effect=KeyboardInterrupt() if failure == "interrupt" else None,
            return_value=process,
        ) as popen,
    ):
        request = ExecutionRequest("fixture", ("python", "-c", "print(1)"))
        if failure == "interrupt":
            with pytest.raises(KeyboardInterrupt):
                backend.execute(request)
        elif failure == "isolation":
            with pytest.raises(ValueError, match="isolation"):
                backend.execute(request)
            popen.assert_not_called()
        else:
            assert not backend.execute(request).cleanup_complete
    assert calls[-1][:2] == ("rm", "--force")
    assert list(tmp_path.glob("*.json"))


@pytest.mark.skipif(
    not os.environ.get("AURA_TEST_DOCKER_IMAGE"),
    reason="Requires approved local digest-pinned image and local engine",
)
def test_live_benign_fixture(tmp_path: Path) -> None:
    backend = DockerFixtureBackend(
        os.environ["AURA_TEST_DOCKER_ENDPOINT"], os.environ["AURA_TEST_DOCKER_IMAGE"], tmp_path
    )
    result = backend.execute(
        ExecutionRequest(
            "benign-fixture",
            ("python", "-c", 'import os; assert os.getuid() != 0; print("fixture-ok")'),
        )
    )
    assert result.status == "completed" and result.exit_code == 0
    assert result.cleanup_complete
    assert Path(result.log_reference).read_text().strip() == "fixture-ok"
