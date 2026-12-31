"""Explicit, hash-checked Python-only staging; no original repository mounts."""

import hashlib
import os
import stat
import tempfile
import zipfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from aura.lifecycle import remove_stage
from aura.snapshot_loading import validate_snapshot

MAX_FILES = 256
MAX_FILE_BYTES = 1_000_000
MAX_TOTAL_BYTES = 8_000_000


@dataclass(frozen=True)
class StagedRepository:
    archive: Path
    snapshot_id: str
    files: tuple[str, ...]
    total_bytes: int


def safe_source_path(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if (
        not name
        or path.is_absolute()
        or path.as_posix() != name
        or any(part in {".", ".."} or part.startswith(".") for part in path.parts)
        or any(character in name for character in "\\:\x00")
        or PureWindowsPath(name).drive
        or path.suffix != ".py"
        or any(part.rstrip(" .") != part for part in path.parts)
        or any(PureWindowsPath(part).is_reserved() for part in path.parts)
        or path.stem.casefold() in {"secrets", "credentials", "credentials_local"}
    ):
        raise ValueError("Unsafe or excluded staging path: " + name)
    return path


def _check_components(root: Path, relative: PurePosixPath) -> None:
    current = root
    for part in (None, *relative.parts):
        if part is not None:
            current = current / part
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("Links and reparse points cannot be staged")


@contextmanager
def staging_directory(owned: Path | None) -> Iterator[Path]:
    if owned is None:
        with tempfile.TemporaryDirectory(prefix="aura-stage-") as directory:
            yield Path(directory)
    else:
        owned.mkdir(exist_ok=False)
        try:
            yield owned
        finally:
            remove_stage(owned)


@contextmanager
def stage_repository(
    root: Path, snapshot: dict, selected: Sequence[str], *, owned_directory: Path | None = None
) -> Iterator[StagedRepository]:
    validate_snapshot(snapshot)
    repository = snapshot["payload"]["report"]["repository"]
    if repository["issues"] or repository["truncated"]:
        raise ValueError("Staging requires a complete repository manifest")
    names = tuple(sorted(selected))
    if not 1 <= len(names) <= MAX_FILES or len({n.casefold() for n in names}) != len(names):
        raise ValueError("Select 1–256 distinct, case-unambiguous Python files")
    root = Path(os.path.abspath(root))
    _check_components(root, PurePosixPath())
    if not root.is_dir():
        raise ValueError("Repository root must be a directory")
    manifest = {file["path"]: file["sha256"] for file in repository["files"]}
    total = 0
    # TemporaryDirectory owns exactly one newly created staging directory.
    with staging_directory(owned_directory) as directory:
        archive = Path(directory) / "sources.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as output:
            for name in names:
                relative = safe_source_path(name)
                if name not in manifest:
                    raise ValueError("Selected file is absent from snapshot: " + name)
                _check_components(root, relative)
                path = root.joinpath(*relative.parts)
                before = path.lstat()
                if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                    raise ValueError("Only ordinary non-hardlinked files can be staged")
                with path.open("rb") as source:
                    opened = os.fstat(source.fileno())
                    if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                        raise ValueError("Source changed while opening")
                    data = source.read(MAX_FILE_BYTES + 1)
                _check_components(root, relative)
                if len(data) > MAX_FILE_BYTES:
                    raise ValueError("Staged file exceeds byte limit")
                if hashlib.sha256(data).hexdigest() != manifest[name]:
                    raise ValueError("Source differs from snapshot: " + name)
                total += len(data)
                if total > MAX_TOTAL_BYTES:
                    raise ValueError("Staged repository exceeds total byte limit")
                info = zipfile.ZipInfo(name)
                info.external_attr = 0o100644 << 16
                output.writestr(info, data)
        yield StagedRepository(archive, snapshot["snapshot_sha256"], names, total)
