"""Mount-free Docker execution with explicit snapshot-validated staging."""

import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

from aura.artifacts import COLLECTOR, ArtifactStream, publish_artifacts, validate_artifact_names
from aura.lifecycle import RunLease, RunRecord, atomic_json, read_journal, remove_stage
from aura.sandbox import ExecutionPolicy, ExecutionRequest, ExecutionResult
from aura.staging import stage_repository

BOOTSTRAP = """import io, json, os, runpy, sys, zipfile
size = int(sys.stdin.buffer.readline())
if not 0 < size <= 9000000:
    raise ValueError("archive limit")
data = sys.stdin.buffer.read(size)
if len(data) != size:
    raise ValueError("incomplete archive")
os.mkdir('/tmp/work')
with zipfile.ZipFile(io.BytesIO(data)) as archive:
    for entry in archive.infolist():
        name = entry.filename
        if name.startswith('/') or any(p in ('', '.', '..') for p in name.split('/')):
            raise ValueError("invalid archive path")
        path = '/tmp/work/' + name
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'xb') as output:
            output.write(archive.read(entry))
os.chdir('/tmp/work')
sys.path.insert(0, '/tmp/work')
sys.argv = [ENTRYPOINT]
runpy.run_path(ENTRYPOINT, run_name='__main__')
"""


class DockerFixtureBackend:
    """Single-attempt Python execution; no host mount or host execution fallback."""

    def __init__(self, endpoint: str, image: str, logs: Path) -> None:
        if not (
            re.fullmatch(r"unix:///[\w/.-]+", endpoint)
            or re.fullmatch(r"npipe:////\./pipe/[\w.-]+", endpoint)
        ):
            raise ValueError("An explicit local Docker socket is required")
        if not re.fullmatch(r"[\w./:-]+@sha256:[0-9a-f]{64}", image):
            raise ValueError("A digest-pinned local image is required")
        executable = shutil.which("docker")
        if not executable:
            raise ValueError("Docker CLI unavailable")
        self.prefix = [executable, "--host", endpoint]
        self.image = image
        self.logs = logs
        self.environment = {
            key: value
            for key, value in os.environ.items()
            if key.upper()
            not in {"DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"}
        }

    def _admin(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            self.prefix + list(args),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=15,
            check=True,
            shell=False,
            env=self.environment,
        )

    def execute(self, request: ExecutionRequest) -> ExecutionResult:
        return self._execute(request)

    def execute_repository(
        self,
        root: Path,
        snapshot: dict,
        selected: list[str],
        entrypoint: str,
        policy: ExecutionPolicy | None = None,
        artifacts: list[str] | None = None,
    ) -> ExecutionResult:
        if entrypoint not in selected:
            raise ValueError("Entrypoint must be explicitly selected for staging")
        artifacts = list(artifacts or [])
        validate_artifact_names(artifacts)
        with RunRecord(self.logs, self.prefix[2], self.image, snapshot["snapshot_sha256"]) as run:
            with stage_repository(root, snapshot, selected, owned_directory=run.stage) as staged:
                marker = (
                    ("\nAURA-ARTIFACTS-" + uuid.uuid4().hex + "\n").encode() if artifacts else None
                )
                code = "ENTRYPOINT = " + repr(entrypoint) + "\n" + BOOTSTRAP
                if artifacts:
                    # Separate user execution from the collector's interpreter state.
                    invocation = (
                        'import runpy,sys; sys.path.insert(0,"/tmp/work"); '
                        "runpy.run_path(" + repr(entrypoint) + ',run_name="__main__")'
                    )
                    code = code.replace(
                        "runpy.run_path(ENTRYPOINT, run_name='__main__')",
                        'import subprocess\nchild = subprocess.run([sys.executable,"-I","-B","-c",'
                        + repr(invocation)
                        + "], check=False)\n"
                        + "ARTIFACTS = "
                        + repr(artifacts)
                        + "\nMARKER = "
                        + repr(marker)
                        + "\n"
                        + COLLECTOR
                        + "\nraise SystemExit(child.returncode)\n",
                    )
                return self._run(
                    ExecutionRequest(
                        staged.snapshot_id, ("python", "-c", code), policy or ExecutionPolicy()
                    ),
                    run,
                    staged.archive,
                    artifacts,
                    marker,
                )

    def _execute(self, request: ExecutionRequest, archive: Path | None = None) -> ExecutionResult:
        with RunRecord(self.logs, self.prefix[2], self.image, request.snapshot_id) as run:
            return self._run(request, run, archive)

    def _run(
        self,
        request: ExecutionRequest,
        run: RunRecord,
        archive: Path | None = None,
        artifacts: list[str] | None = None,
        marker: bytes | None = None,
    ) -> ExecutionResult:
        if (
            len(request.command) != 3
            or request.command[:2] != ("python", "-c")
            or len(request.command[2]) > 65536
            or request.policy.attempts != 1
        ):
            raise ValueError("Only single-attempt inline benign Python fixtures are supported")
        server = json.loads(self._admin("version", "--format", "{{json .Server}}").stdout)
        if server.get("Os") != "linux":
            raise ValueError("Linux container engine required")
        image = json.loads(self._admin("image", "inspect", self.image).stdout)[0]
        if image.get("Config", {}).get("Volumes"):
            raise ValueError("Images declaring volumes are unsupported")
        name = run.name
        self.logs.mkdir(parents=True, exist_ok=True)
        log = self.logs / (name + ".log")
        log.touch(exist_ok=False)
        policy = request.policy
        status, exit_code, cleaned = "backend_error", None, False
        process = None
        reader = None
        writer = None
        overflow = threading.Event()
        reader_failed = threading.Event()
        capture = ArtifactStream(policy.output_bytes, marker)
        output = capture.logs
        collected = []
        artifact_error = None
        # The image is explicitly trusted; clear its environment before running Python.
        # No host environment values are forwarded into the container.
        python_command = ["/usr/local/bin/python", "-I", "-B", "-c", request.command[2]]
        run.update(status="creating")
        try:
            self._admin(
                "create",
                "--name",
                name,
                "--pull=never",
                "--interactive",
                "--no-healthcheck",
                "--label=aura.managed=true",
                "--label=aura.owner=" + run.data["owner"],
                "--network=none",
                "--read-only",
                "--user=65534:65534",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--cpus",
                str(policy.cpu_count),
                "--memory",
                f"{policy.memory_mb}m",
                "--memory-swap",
                f"{policy.memory_mb}m",
                "--pids-limit",
                str(policy.process_limit),
                "--tmpfs",
                "/tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777",
                "--shm-size=8m",
                "--workdir=/tmp",
                "--log-driver=none",
                "--entrypoint=/usr/bin/env",
                self.image,
                "-i",
                "PATH=/usr/local/bin:/usr/bin:/bin",
                "HOME=/tmp",
                *python_command,
            )
            container = json.loads(self._admin("inspect", name).stdout)[0]
            host = container["HostConfig"]
            expected = {
                "NetworkMode": "none",
                "ReadonlyRootfs": True,
                "Privileged": False,
                "Memory": policy.memory_mb * 1024 * 1024,
                "MemorySwap": policy.memory_mb * 1024 * 1024,
                "NanoCpus": policy.cpu_count * 1_000_000_000,
                "PidsLimit": policy.process_limit,
            }
            if (
                any(host.get(key) != value for key, value in expected.items())
                or host.get("Binds")
                or host.get("CapAdd")
                or host.get("Devices")
                or container["Config"].get("User") != "65534:65534"
                or host.get("CapDrop") != ["ALL"]
                or "no-new-privileges" not in host.get("SecurityOpt", [])
            ):
                raise ValueError("Container isolation configuration verification failed")
            run.update(status="starting")
            process = subprocess.Popen(
                self.prefix + ["start", "--attach", "--interactive", name],
                stdin=subprocess.PIPE if archive is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                shell=False,
                env=self.environment,
            )

            def read_output() -> None:
                try:
                    with log.open("ab") as durable_log:
                        while chunk := process.stdout.read1(4096):
                            previous = len(output)
                            fits = capture.feed(chunk)
                            durable_log.write(output[previous:])
                            durable_log.flush()
                            if not fits:
                                overflow.set()
                                return
                        previous = len(output)
                        if not capture.finish():
                            overflow.set()
                        durable_log.write(output[previous:])
                        durable_log.flush()
                except (OSError, ValueError):
                    reader_failed.set()

            reader = threading.Thread(target=read_output, daemon=True)
            reader.start()
            run.update(status="running")
            if archive is not None:

                def write_input() -> None:
                    try:
                        process.stdin.write(str(archive.stat().st_size).encode() + b"\n")
                        with archive.open("rb") as source:
                            while chunk := source.read(65536):
                                process.stdin.write(chunk)
                        process.stdin.close()
                    except (OSError, ValueError):
                        reader_failed.set()

                writer = threading.Thread(target=write_input, daemon=True)
                writer.start()

            deadline = time.monotonic() + policy.timeout_seconds
            while process.poll() is None:
                if overflow.wait(0.02):
                    status = "output_limit"
                    break
                if reader_failed.is_set():
                    break
                if time.monotonic() >= deadline:
                    status = "timeout"
                    break
            else:
                state = json.loads(
                    self._admin("inspect", "--format", "{{json .State}}", name).stdout
                )
                if state.get("Running") or state.get("Error") or state.get("Status") != "exited":
                    status = "backend_error"
                else:
                    exit_code = state["ExitCode"]
                    status = "resource_failure" if state.get("OOMKilled") else "completed"
        finally:
            try:
                self._admin("rm", "--force", name)
                cleaned = True
            except (OSError, subprocess.SubprocessError):
                cleaned = False
            if process is not None:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=5)
            if reader is not None:
                reader.join(timeout=5)
            if writer is not None:
                writer.join(timeout=5)
            if process is not None and process.stdout is not None:
                process.stdout.close()
            if overflow.is_set():
                status = "output_limit"
            if reader_failed.is_set():
                status = "backend_error"
            log.write_bytes(bytes(output))
            if artifacts:
                if status == "completed" and capture.exporting:
                    try:
                        collected = publish_artifacts(
                            bytes(capture.envelope), artifacts, self.logs / (name + ".artifacts")
                        )
                    except (OSError, ValueError) as exc:
                        artifact_error = str(exc)
                else:
                    artifact_error = "Execution did not produce a complete artifact envelope"
            run.update(
                cleanup_complete=cleaned,
                status=status,
                exit_code=exit_code,
                artifacts=collected,
                artifact_error=artifact_error,
            )
        if overflow.is_set():
            status = "output_limit"
        if reader_failed.is_set():
            status = "backend_error"
        return ExecutionResult(status, exit_code, str(log), cleaned, collected, artifact_error)

    def recover(self, journal: Path) -> dict:
        """Reconcile one explicitly selected inactive run; never enumerate for deletion."""
        if not re.fullmatch(r"aura-fixture-[0-9a-f]{32}\.json", journal.name):
            raise ValueError("Not a supported AURA journal filename")
        with RunLease(journal.with_suffix(".lock")):
            data = read_journal(journal, self.prefix[2], self.image)
            name = data["container"]
            ids = (
                self._admin(
                    "ps",
                    "-a",
                    "--filter",
                    "name=^/" + name + "$",
                    "--format",
                    "{{.ID}}",
                    "--no-trunc",
                )
                .stdout.decode()
                .split()
            )
            if len(ids) > 1 or any(not re.fullmatch("[0-9a-f]{64}", item) for item in ids):
                raise ValueError("Unexpected container identity during recovery")
            if ids:
                container = json.loads(self._admin("inspect", ids[0]).stdout)[0]
                labels = container["Config"].get("Labels") or {}
                if (
                    container.get("Name") != "/" + name
                    or labels.get("aura.managed") != "true"
                    or labels.get("aura.owner") != data["owner"]
                    or container["Config"].get("Image") != self.image
                ):
                    raise ValueError("Container ownership mismatch; recovery refused")
                self._admin("rm", "--force", ids[0])
            remove_stage(journal.with_suffix(".stage"))
            data.update(status="recovered", cleanup_complete=True)
            atomic_json(journal, data)
            return {
                "container": name,
                "status": "recovered",
                "cleanup_complete": True,
                "removed_container": bool(ids),
            }
