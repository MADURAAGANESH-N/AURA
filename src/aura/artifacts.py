"""Strictly bounded, untrusted artifact transport and host publication."""

import base64
import hashlib
import json
import re
from pathlib import Path, PurePosixPath, PureWindowsPath

MAX_ARTIFACT_BYTES = 65536
MAX_ARTIFACT_TOTAL = 262144
MAX_TRANSPORT_BYTES = 524288


def validate_artifact_names(names: list[str]) -> None:
    if len(names) > 16 or len({n.casefold() for n in names}) != len(names):
        raise ValueError("Select at most 16 case-unambiguous artifacts")
    for name in names:
        path = PurePosixPath(name)
        if (
            len(name) > 200
            or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", name)
            or path.as_posix() != name
            or path.suffix not in {".txt", ".json", ".csv", ".log"}
            or any(
                p.startswith(".") or p.endswith(".") or PureWindowsPath(p).is_reserved()
                for p in path.parts
            )
        ):
            raise ValueError("Unsafe or unsupported artifact name: " + name)
    selected = {name.casefold() for name in names}
    if any(
        str(parent).casefold() in selected
        for name in names
        for parent in PurePosixPath(name).parents
    ):
        raise ValueError("Artifact file/directory path conflict")


class ArtifactStream:
    """Separate bounded logs from an optional final untrusted export envelope."""

    def __init__(self, limit: int, marker: bytes | None) -> None:
        self.limit = limit
        self.marker = marker
        self.logs = bytearray()
        self.envelope = bytearray()
        self.pending = bytearray()
        self.exporting = False

    def feed(self, data: bytes) -> bool:
        if self.exporting:
            self.envelope.extend(data[: MAX_TRANSPORT_BYTES + 1 - len(self.envelope)])
            return len(self.envelope) <= MAX_TRANSPORT_BYTES
        self.pending.extend(data)
        index = self.pending.find(self.marker) if self.marker else -1
        if index >= 0:
            logs = bytes(self.pending[:index])
            rest = bytes(self.pending[index + len(self.marker) :])
            self.pending.clear()
            self.exporting = True
        else:
            keep = len(self.marker) - 1 if self.marker else 0
            count = max(0, len(self.pending) - keep)
            logs = bytes(self.pending[:count])
            del self.pending[:count]
            rest = b""
        available = self.limit - len(self.logs)
        self.logs.extend(logs[:available])
        return len(logs) <= available and (not self.exporting or self.feed(rest))

    def finish(self) -> bool:
        available = self.limit - len(self.logs)
        self.logs.extend(self.pending[:available])
        fits = len(self.pending) <= available
        self.pending.clear()
        return fits


def publish_artifacts(raw: bytes, names: list[str], destination: Path) -> list[dict]:
    validate_artifact_names(names)
    if len(raw) > MAX_TRANSPORT_BYTES:
        raise ValueError("Artifact transport limit exceeded")
    try:
        envelope = json.loads(raw)
        if type(envelope) is not dict or set(envelope) != {"files", "error"} or envelope["error"]:
            raise ValueError("Container could not export selected regular files")
        entries = envelope["files"]
        if type(entries) is not list or len(entries) != len(names):
            raise ValueError("Artifact count mismatch")
        decoded = {}
        total = 0
        for entry in entries:
            if type(entry) is not dict or set(entry) != {"path", "data"}:
                raise ValueError("Invalid artifact record")
            name = entry["path"]
            if type(name) is not str or name not in names or name in decoded:
                raise ValueError("Unexpected or duplicate artifact")
            if type(entry["data"]) is not str:
                raise ValueError("Invalid artifact data")
            data = base64.b64decode(entry["data"], validate=True)
            total += len(data)
            if len(data) > MAX_ARTIFACT_BYTES or total > MAX_ARTIFACT_TOTAL:
                raise ValueError("Artifact byte limit exceeded")
            decoded[name] = data
    except (TypeError, KeyError, RecursionError) as exc:
        raise ValueError("Malformed artifact envelope") from exc
    destination.mkdir(exist_ok=False)
    results = []
    for name, data in sorted(decoded.items()):
        target = destination.joinpath(*PurePosixPath(name).parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
        results.append(
            {"path": str(target), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        )
    return results


# Executed only inside the container after the selected Python entrypoint returns.
COLLECTOR = """
import base64, json, pathlib, stat
export = {'files': [], 'error': None}
try:
    total = 0
    for name in ARTIFACTS:
        path = pathlib.Path('/tmp/work')
        if stat.S_ISLNK(path.lstat().st_mode):
            raise ValueError('artifact root link')
        for part in name.split('/'):
            path = path / part
            if stat.S_ISLNK(path.lstat().st_mode):
                raise ValueError('artifact link')
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError('artifact not ordinary file')
        with path.open('rb') as source:
            data = source.read(65537)
        total += len(data)
        if len(data) > 65536 or total > 262144:
            raise ValueError('artifact limit')
        export['files'].append({'path': name, 'data': base64.b64encode(data).decode('ascii')})
except Exception:
    export = {'files': [], 'error': 'collection_failed'}
sys.stdout.flush()
sys.stdout.buffer.write(MARKER + json.dumps(export).encode('ascii'))
sys.stdout.buffer.flush()
"""
