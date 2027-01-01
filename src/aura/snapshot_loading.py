"""Strict JSON shape validation and bounded snapshot loading."""

import hashlib
import json
import re
import types
from dataclasses import asdict, fields, is_dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import get_args, get_origin, get_type_hints

from aura.investigation import InvestigationReport, PathMapping, investigate
from aura.repository import PythonFile, ScanReport
from aura.snapshots import canonical_json, verify_snapshot
from aura.symbols import Symbol
from aura.tracebacks import ExceptionRecord, Frame, TracebackReport


def _shape(value: object, expected: object) -> None:
    origin = get_origin(expected)
    args = get_args(expected)
    if origin is types.UnionType:
        for option in args:
            try:
                _shape(value, option)
                return
            except ValueError:
                pass
        raise ValueError("Invalid union field")
    if is_dataclass(expected):
        if type(value) is not dict or set(value) != {f.name for f in fields(expected)}:
            raise ValueError("Invalid snapshot record fields")
        for name, annotation in get_type_hints(expected).items():
            _shape(value[name], annotation)
    elif origin is list:
        if type(value) is not list:
            raise ValueError("Expected list")
        for item in value:
            _shape(item, args[0])
    elif origin is dict:
        if type(value) is not dict:
            raise ValueError("Expected object")
        for key, item in value.items():
            _shape(key, args[0])
            _shape(item, args[1])
    elif type(value) is not expected:
        raise ValueError("Invalid field type")


def _digest(value: object) -> None:
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError("Invalid SHA-256 field")


def validate_snapshot(snapshot: object) -> dict:
    if type(snapshot) is not dict or not verify_snapshot(snapshot):
        raise ValueError("Invalid snapshot envelope or digest")
    payload = snapshot["payload"]
    if type(payload) is not dict or set(payload) != {
        "snapshot_schema",
        "analysis_revision",
        "python_version",
        "traceback_sha256",
        "report",
    }:
        raise ValueError("Invalid snapshot payload fields")
    if type(payload["snapshot_schema"]) is not int or payload["snapshot_schema"] != 1:
        raise ValueError("Unsupported snapshot schema")
    for name in ("analysis_revision", "python_version"):
        if type(payload[name]) is not str or not payload[name]:
            raise ValueError("Invalid provenance field")
    _digest(payload["traceback_sha256"])
    report = payload["report"]
    _shape(report, InvestigationReport)
    if report["schema_version"] != 2:
        raise ValueError("Unsupported investigation schema")
    repository = report["repository"]
    config = repository["scan_config"]
    legacy_config = {"max_file_bytes", "max_entries", "excluded_dirs"}
    if set(config) not in (legacy_config, legacy_config | {"max_directory_entries", "traversal"}):
        raise ValueError("Invalid scan configuration")
    if "traversal" in config:
        if (
            config["traversal"] != "sorted-directory-stack-v1"
            or type(config["max_directory_entries"]) is not int
            or config["max_directory_entries"] <= 0
        ):
            raise ValueError("Invalid traversal configuration")
    for name in ("max_file_bytes", "max_entries"):
        if type(config[name]) is not int or config[name] <= 0:
            raise ValueError("Invalid scan limit")
    _shape(config["excluded_dirs"], list[str])
    if repository["entries_seen"] < 0:
        raise ValueError("Invalid entry count")
    manifest = []
    seen = set()
    for file in repository["files"]:
        path = file["path"]
        pure = PurePosixPath(path)
        if (
            not path
            or pure.is_absolute()
            or ".." in pure.parts
            or "\\" in path
            or PureWindowsPath(path).drive
            or pure.as_posix() != path
            or pure.suffix != ".py"
            or "\x00" in path
            or path in seen
        ):
            raise ValueError("Invalid or duplicate manifest path")
        seen.add(path)
        _digest(file["sha256"])
        manifest.append([path, file["sha256"]])
        if file["functions"] < 0 or file["classes"] < 0:
            raise ValueError("Invalid definition count")
        for symbol in file["symbols"]:
            if (
                symbol["kind"] not in {"class", "function", "async_function"}
                or symbol["line"] < 1
                or symbol["end_line"] < symbol["line"]
                or symbol["column"] < 0
            ):
                raise ValueError("Invalid symbol location or kind")
    _digest(repository["content_sha256"])
    if (
        repository["content_sha256"]
        != hashlib.sha256(canonical_json(sorted(manifest)).encode()).hexdigest()
    ):
        raise ValueError("Manifest digest mismatch")
    for exception in report["traceback"]["exceptions"]:
        if exception["relation_to_previous"] not in {None, "cause", "context"}:
            raise ValueError("Invalid exception relationship")
        if any(frame["line"] < 1 for frame in exception["frames"]):
            raise ValueError("Invalid frame line")
    repo_object = ScanReport(
        **{
            **repository,
            "files": [
                PythonFile(**{**file, "symbols": [Symbol(**s) for s in file["symbols"]]})
                for file in repository["files"]
            ],
        }
    )
    trace_object = TracebackReport(
        **{
            **report["traceback"],
            "exceptions": [
                ExceptionRecord(
                    **{**exception, "frames": [Frame(**f) for f in exception["frames"]]}
                )
                for exception in report["traceback"]["exceptions"]
            ],
        }
    )
    derived = asdict(
        investigate(repo_object, trace_object, [PathMapping(**m) for m in report["path_mappings"]])
    )
    for name in ("evidence", "findings", "partial"):
        if report[name] != derived[name]:
            raise ValueError("Inconsistent derived investigation field: " + name)
    return snapshot


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def load_snapshot(path: Path, *, max_bytes: int = 10_000_000) -> dict:
    if max_bytes <= 0:
        raise ValueError("Snapshot byte limit must be positive")
    with path.open("rb") as source:
        data = source.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("Snapshot exceeds byte limit")
    try:
        snapshot = json.loads(
            data.decode("utf-8-sig"),
            object_pairs_hook=_unique_object,
            parse_constant=lambda value: _reject_constant(value),
        )
        return validate_snapshot(snapshot)
    except RecursionError as exc:
        raise ValueError("Snapshot nesting exceeds supported depth") from exc


def _reject_constant(value: str) -> None:
    raise ValueError(f"Non-finite JSON value: {value}")


def compare_snapshots(before: dict, after: dict) -> dict:
    old = validate_snapshot(before)["payload"]["report"]["repository"]
    new = validate_snapshot(after)["payload"]["report"]["repository"]
    left = {f["path"]: f["sha256"] for f in old["files"]}
    right = {f["path"]: f["sha256"] for f in new["files"]}
    partial = bool(
        old["issues"]
        or new["issues"]
        or old["truncated"]
        or new["truncated"]
        or old["scan_config"] != new["scan_config"]
    )
    return {
        "comparison_schema": 1,
        "before_snapshot": before["snapshot_sha256"],
        "after_snapshot": after["snapshot_sha256"],
        "added": sorted(right.keys() - left.keys()),
        "missing": sorted(left.keys() - right.keys()),
        "changed": sorted(p for p in left.keys() & right.keys() if left[p] != right[p]),
        "unchanged": sorted(p for p in left.keys() & right.keys() if left[p] == right[p]),
        "partial": partial,
        "completeness_reasons": [
            reason
            for condition, reason in [
                (bool(old["issues"]), "before_scan_issues"),
                (bool(new["issues"]), "after_scan_issues"),
                (old["truncated"], "before_truncated"),
                (new["truncated"], "after_truncated"),
                (old["scan_config"] != new["scan_config"], "scan_config_differs"),
            ]
            if condition
        ],
        "limitations": [
            "Paths are compared exactly and case-sensitively across manifests.",
            "Added/missing means manifest membership, not confirmed disk creation/deletion.",
            "Partial scans or different configurations limit absence conclusions.",
        ],
    }
