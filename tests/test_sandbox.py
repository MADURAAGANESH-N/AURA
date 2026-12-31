import json
import subprocess
from unittest.mock import patch

import pytest

from aura.cli import main
from aura.sandbox import ExecutionPolicy, check_capabilities


@pytest.mark.parametrize("value", [0, -1, True, 301, 1.5])
def test_policy_rejects_invalid_timeout(value: object) -> None:
    with pytest.raises(ValueError):
        ExecutionPolicy(timeout_seconds=value)


def test_missing_cli_never_probes() -> None:
    with (
        patch("aura.sandbox.shutil.which", return_value=None),
        patch("aura.sandbox.subprocess.run") as run,
    ):
        report = check_capabilities(probe_daemon=True)
    run.assert_not_called()
    assert report.daemon_status == "cli_missing"
    assert not report.execution_ready


def test_passive_discovery() -> None:
    with (
        patch("aura.sandbox.shutil.which", return_value="/trusted/docker"),
        patch("aura.sandbox.subprocess.run") as run,
    ):
        assert check_capabilities().daemon_status == "not_checked"
    run.assert_not_called()


@pytest.mark.parametrize(
    "output,code,status",
    [
        (b'{"Os":"linux"}', 0, "reachable"),
        (b'{"Os":"windows"}', 0, "reachable"),
        (b"null", 0, "invalid_response"),
        (b"bad", 0, "invalid_response"),
        (b"", 1, "unavailable"),
    ],
)
def test_probe(output: bytes, code: int, status: str) -> None:
    with (
        patch("aura.sandbox.shutil.which", return_value="/trusted/docker"),
        patch(
            "aura.sandbox.subprocess.run",
            return_value=subprocess.CompletedProcess([], code, output),
        ) as run,
    ):
        report = check_capabilities(probe_daemon=True)
    assert report.daemon_status == status
    assert not report.execution_ready
    assert run.call_args.kwargs["shell"] is False
    assert run.call_args.kwargs["timeout"] == 10
    assert run.call_args.args[0] == ["/trusted/docker", "version", "--format", "{{json .Server}}"]


@pytest.mark.parametrize(
    "error,status",
    [(subprocess.TimeoutExpired("docker", 10), "timeout"), (OSError(), "probe_failed")],
)
def test_probe_errors(error: Exception, status: str) -> None:
    with (
        patch("aura.sandbox.shutil.which", return_value="/trusted/docker"),
        patch("aura.sandbox.subprocess.run", side_effect=error),
    ):
        assert check_capabilities(probe_daemon=True).daemon_status == status


def test_cli(capsys: pytest.CaptureFixture[str]) -> None:
    with patch("aura.sandbox.shutil.which", return_value=None):
        assert main(["capabilities"]) == 2
    assert json.loads(capsys.readouterr().out)["execution_ready"] is False
