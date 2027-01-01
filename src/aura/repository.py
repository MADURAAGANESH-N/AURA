"""Bounded static Python inspection. Never imports or executes repository code."""

import ast
import hashlib
import io
import json
import os
import tokenize
from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path

from aura.config import ScanConfig
from aura.symbols import Symbol, extract_symbols


class DirectoryLimitError(OSError):
    """Directory cannot be ordered within the configured listing budget."""


@contextmanager
def ordered_entries(directory: Path, limit: int):
    with os.scandir(directory) as iterator:
        entries = list(islice(iterator, limit + 1))
    if len(entries) > limit:
        raise DirectoryLimitError("directory listing limit exceeded; entire directory skipped")
    yield sorted(entries, key=lambda entry: entry.name)


@dataclass
class PythonFile:
    path: str
    functions: int
    classes: int
    imports: list[str]
    symbols: list[Symbol] = field(default_factory=list)
    sha256: str | None = None


@dataclass
class ScanReport:
    root: str
    files: list[PythonFile] = field(default_factory=list)
    issues: list[dict[str, str]] = field(default_factory=list)
    entries_seen: int = 0
    truncated: bool = False
    content_sha256: str | None = None
    scan_config: dict = field(default_factory=dict)


def inspect_repository(root: Path, config: ScanConfig | None = None) -> ScanReport:
    config = config or ScanConfig()
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Repository path must be a directory")
    report = ScanReport(str(root))
    report.scan_config = {
        "max_file_bytes": config.max_file_bytes,
        "max_entries": config.max_entries,
        "excluded_dirs": sorted(config.excluded_dirs),
        "max_directory_entries": config.max_directory_entries,
        "traversal": "sorted-directory-stack-v1",
    }
    pending = [root]
    while pending and not report.truncated:
        directory = pending.pop()
        try:
            with ordered_entries(directory, config.max_directory_entries) as entries:
                children = []
                for entry in entries:
                    if report.entries_seen >= config.max_entries:
                        report.truncated = True
                        report.issues.append(
                            {
                                "path": directory.relative_to(root).as_posix(),
                                "code": "entry_limit",
                                "reason": "entry budget exhausted; traversal stopped",
                            }
                        )
                        break
                    report.entries_seen += 1
                    path = Path(entry.path)
                    relative = path.relative_to(root).as_posix()
                    try:
                        # Junctions and symlinks are excluded, including linked files.
                        if entry.is_symlink() or (
                            os.name == "nt"
                            and entry.stat(follow_symlinks=False).st_file_attributes & 0x400
                        ):
                            report.issues.append(
                                {"path": relative, "code": "link_skipped", "reason": "link skipped"}
                            )
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name not in config.excluded_dirs:
                                children.append(path)
                        elif entry.is_file(follow_symlinks=False) and path.suffix == ".py":
                            with path.open("rb") as source:
                                data = source.read(config.max_file_bytes + 1)
                            if len(data) > config.max_file_bytes:
                                raise ValueError("file exceeds byte limit")
                            encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
                            tree = ast.parse(data.decode(encoding), filename=relative)
                            nodes = list(ast.walk(tree))
                            imports = set()
                            for node in nodes:
                                if isinstance(node, ast.Import):
                                    imports.update(alias.name for alias in node.names)
                                elif isinstance(node, ast.ImportFrom):
                                    imports.add("." * node.level + (node.module or ""))
                            report.files.append(
                                PythonFile(
                                    relative,
                                    sum(
                                        isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                                        for n in nodes
                                    ),
                                    sum(isinstance(n, ast.ClassDef) for n in nodes),
                                    sorted(imports),
                                    extract_symbols(tree),
                                    hashlib.sha256(data).hexdigest(),
                                )
                            )
                    except (
                        OSError,
                        ValueError,
                        SyntaxError,
                        UnicodeError,
                        LookupError,
                        RecursionError,
                    ) as exc:
                        code = (
                            "read_error"
                            if isinstance(exc, OSError)
                            else "syntax_error"
                            if isinstance(exc, SyntaxError)
                            else "decode_error"
                            if isinstance(exc, (UnicodeError, LookupError))
                            else "parse_resource_error"
                            if isinstance(exc, RecursionError)
                            else "file_limit"
                            if str(exc) == "file exceeds byte limit"
                            else "parse_error"
                        )
                        report.issues.append({"path": relative, "code": code, "reason": str(exc)})
                pending.extend(reversed(children))
        except OSError as exc:
            if isinstance(exc, DirectoryLimitError):
                report.truncated = True
            report.issues.append(
                {
                    "path": directory.relative_to(root).as_posix(),
                    "reason": str(exc),
                    "code": "directory_limit"
                    if isinstance(exc, DirectoryLimitError)
                    else "directory_read_error",
                }
            )
    report.files.sort(key=lambda item: item.path)
    report.issues.sort(key=lambda item: (item["path"], item["reason"]))
    manifest = [[item.path, item.sha256] for item in report.files]
    report.content_sha256 = hashlib.sha256(
        json.dumps(manifest, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return report
