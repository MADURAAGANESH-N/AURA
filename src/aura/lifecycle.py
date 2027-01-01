"""Atomic run journals and process-lifetime leases for explicit recovery."""

import json
import os
import re
import stat
import tempfile
import time
import uuid
from pathlib import Path


def atomic_json(path: Path, value: dict) -> None:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix=path.stem, suffix=".tmp", delete=False
    ) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temporary.unlink()
            raise
    try:
        deadline = time.monotonic() + 1
        while True:
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.01)
    finally:
        temporary.unlink(missing_ok=True)


class RunLease:
    """OS lock is released even if the owning Python process crashes."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.stream = None

    def __enter__(self):
        if self.path.is_symlink() or (
            self.path.exists() and getattr(self.path.lstat(), "st_file_attributes", 0) & 0x400
        ):
            raise ValueError("Lease links are unsupported")
        self.stream = self.path.open("a+b")
        self.stream.seek(0, 2)
        if self.stream.tell() == 0:
            self.stream.write(b"0")
            self.stream.flush()
        self.stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self.stream.close()
            raise ValueError("Run is active or recovery is already in progress") from exc
        return self

    def __exit__(self, *args) -> None:
        self.stream.close()


def remove_stage(path: Path) -> None:
    """Delete only the single known archive in a validated owned stage directory."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("Stage is not an ordinary owned directory")
    entries = list(path.iterdir())
    if any(entry.name != "sources.zip" for entry in entries):
        raise ValueError("Unexpected stage contents; refusing automatic deletion")
    for entry in entries:
        info = entry.lstat()
        if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("Stage archive is not a regular file")
        entry.unlink()
    path.rmdir()


class RunRecord:
    def __init__(self, logs: Path, endpoint: str, image: str, snapshot_id: str) -> None:
        logs.mkdir(parents=True, exist_ok=True)
        self.name = "aura-fixture-" + uuid.uuid4().hex
        self.path = logs / (self.name + ".json")
        self.stage = logs / (self.name + ".stage")
        self.data = {
            "journal_schema": 1,
            "container": self.name,
            "owner": uuid.uuid4().hex,
            "endpoint": endpoint,
            "image": image,
            "snapshot_id": snapshot_id,
            "status": "preparing",
            "cleanup_complete": False,
        }
        self.lease = RunLease(self.path.with_suffix(".lock"))

    def __enter__(self):
        self.lease.__enter__()
        try:
            self.update()
        except BaseException:
            self.lease.__exit__()
            raise
        return self

    def update(self, **values) -> None:
        self.data.update(values)
        atomic_json(self.path, self.data)

    def __exit__(self, *args) -> None:
        try:
            remove_stage(self.stage)
        except (OSError, ValueError):
            self.update(cleanup_complete=False, stage_cleanup_failed=True)
            raise
        finally:
            self.lease.__exit__()


def read_journal(path: Path, endpoint: str, image: str) -> dict:
    if not re.fullmatch(r"aura-fixture-[0-9a-f]{32}\.json", path.name):
        raise ValueError("Not a supported AURA journal filename")
    if path.is_symlink() or getattr(path.lstat(), "st_file_attributes", 0) & 0x400:
        raise ValueError("Journal links are unsupported")
    with path.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("Journal exceeds byte limit")

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate journal key")
            result[key] = value
        return result

    try:
        data = json.loads(raw, object_pairs_hook=unique_object)
    except RecursionError as exc:
        raise ValueError("Journal nesting exceeds supported depth") from exc
    if (
        type(data) is not dict
        or type(data.get("journal_schema")) is not int
        or data.get("journal_schema") != 1
        or data.get("container") != path.stem
        or not isinstance(data.get("owner"), str)
        or re.fullmatch("[0-9a-f]{32}", data["owner"]) is None
        or data.get("endpoint") != endpoint
        or data.get("image") != image
    ):
        raise ValueError("Unsupported journal or endpoint/image/ownership mismatch")
    return data
