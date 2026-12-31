"""Execution design contracts and read-only Docker capability discovery."""

import json
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class ExecutionPolicy:
    timeout_seconds: int = 60
    memory_mb: int = 512
    cpu_count: int = 1
    process_limit: int = 64
    output_bytes: int = 1_000_000
    attempts: int = 1

    def __post_init__(self) -> None:
        limits = {
            "timeout_seconds": 300,
            "memory_mb": 2048,
            "cpu_count": 2,
            "process_limit": 256,
            "output_bytes": 10_000_000,
            "attempts": 3,
        }
        for name, maximum in limits.items():
            value = getattr(self, name)
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError(f"{name} must be an integer between 1 and {maximum}")


@dataclass(frozen=True)
class ExecutionRequest:
    snapshot_id: str
    command: tuple[str, ...]
    policy: ExecutionPolicy = field(default_factory=ExecutionPolicy)


@dataclass(frozen=True)
class ExecutionResult:
    status: str
    exit_code: int | None
    log_reference: str | None
    cleanup_complete: bool
    artifacts: list[dict] = field(default_factory=list)
    artifact_error: str | None = None


class IsolatedBackend(Protocol):
    """Future adapters must stage a disposable copy and enforce the full policy."""

    def execute(self, request: ExecutionRequest) -> ExecutionResult: ...


@dataclass
class CapabilityReport:
    schema_version: int
    host_os: str
    python_version: str
    docker_executable: str | None
    daemon_status: str = "not_checked"
    server_os: str | None = None
    execution_ready: bool = False
    blockers: list[str] = field(default_factory=list)


def check_capabilities(*, probe_daemon: bool = False) -> CapabilityReport:
    executable = shutil.which("docker")
    report = CapabilityReport(1, sys.platform, platform.python_version(), executable)
    report.blockers.append("explicit_endpoint_image_and_repository_selection_required")
    if executable is None:
        report.daemon_status = "cli_missing"
        report.blockers.append("docker_cli_missing")
        return report
    if not probe_daemon:
        report.blockers.append("daemon_not_checked")
        return report
    # Only the discovered administration CLI runs here, never a repository command.
    try:
        result = subprocess.run(
            [executable, "version", "--format", "{{json .Server}}"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=10,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        report.daemon_status = "timeout"
    except OSError:
        report.daemon_status = "probe_failed"
    else:
        if result.returncode != 0:
            report.daemon_status = "unavailable"
        elif len(result.stdout) > 65536:
            report.daemon_status = "invalid_response"
        else:
            try:
                server = json.loads(result.stdout)
                if not isinstance(server, dict) or not isinstance(server.get("Os"), str):
                    raise ValueError("Missing server OS")
                report.server_os = server["Os"]
                report.daemon_status = "reachable"
            except (ValueError, UnicodeError):
                report.daemon_status = "invalid_response"
    if report.daemon_status != "reachable":
        report.blockers.append("docker_daemon_" + report.daemon_status)
    elif report.server_os != "linux":
        report.blockers.append("linux_container_engine_required")
    report.blockers.append("isolation_controls_not_verified")
    return report
