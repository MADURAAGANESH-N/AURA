"""Deterministic correlation of observed frames with a static repository snapshot."""

from dataclasses import dataclass, field
from pathlib import PurePosixPath, PureWindowsPath

from aura.repository import ScanReport
from aura.symbols import Symbol
from aura.tracebacks import Frame, TracebackReport


@dataclass
class FrameEvidence:
    id: str
    exception_index: int
    frame_index: int
    frame: Frame
    status: str
    repository_path: str | None = None
    symbols: list[Symbol] = field(default_factory=list)


@dataclass
class Finding:
    description: str
    evidence_ids: list[str]


@dataclass
class InvestigationReport:
    schema_version: int
    repository: ScanReport
    traceback: TracebackReport
    evidence: list[FrameEvidence]
    findings: list[Finding]
    limitations: list[str]
    partial: bool
    path_mappings: list["PathMapping"] = field(default_factory=list)


@dataclass(frozen=True)
class PathMapping:
    source_root: str
    target_relative: str = "."

    def __post_init__(self) -> None:
        source = (
            PureWindowsPath(self.source_root)
            if PureWindowsPath(self.source_root).drive
            else PurePosixPath(self.source_root)
        )
        target = PurePosixPath(self.target_relative)
        if not source.is_absolute() or ".." in source.parts:
            raise ValueError("Mapping source must be an absolute checkout root")
        if (
            target.is_absolute()
            or ".." in target.parts
            or "\\" in self.target_relative
            or PureWindowsPath(self.target_relative).drive
        ):
            raise ValueError("Mapping target must be a repository-relative POSIX path")


def mapped_path(path: str, mappings: list[PathMapping]) -> tuple[str | None, bool]:
    matches = []
    for mapping in mappings:
        source_type = (
            PureWindowsPath if PureWindowsPath(mapping.source_root).drive else PurePosixPath
        )
        if not source_type(path).is_absolute():
            continue
        relative = correlate_path(path, mapping.source_root)
        if relative is not None:
            matches.append((PurePosixPath(mapping.target_relative) / relative).as_posix())
    return (matches[0] if len(matches) == 1 else None, len(matches) > 1)


def correlate_path(frame_path: str, root: str) -> str | None:
    """Only accept root-relative paths or absolute paths lexically inside root."""
    if not frame_path or frame_path.startswith("<"):
        return None
    windows = bool(PureWindowsPath(root).drive)
    path_type = PureWindowsPath if windows else PurePosixPath
    path = path_type(frame_path)
    if ".." in path.parts:
        return None
    if windows:
        if path.drive and not path.is_absolute():
            return None
        if path.root and not path.drive:
            return None
    elif "\\" in frame_path or PureWindowsPath(frame_path).drive:
        return None
    if path.is_absolute():
        try:
            path = path.relative_to(path_type(root))
        except ValueError:
            return None
    return path.as_posix()


def investigate(
    repository: ScanReport, traceback: TracebackReport, mappings: list[PathMapping] | None = None
) -> InvestigationReport:
    mappings = list(mappings or [])
    windows = bool(PureWindowsPath(repository.root).drive)
    index: dict[str, list] = {}
    for file in repository.files:
        key = file.path.casefold() if windows else file.path
        index.setdefault(key, []).append(file)
    evidence = []
    findings = []
    for exception_index, exception in enumerate(traceback.exceptions):
        matched_ids = []
        for frame_index, frame in enumerate(exception.frames):
            relative, ambiguous_mapping = mapped_path(frame.path, mappings)
            if relative is None and not ambiguous_mapping:
                relative = correlate_path(frame.path, repository.root)
            key = relative.casefold() if windows and relative is not None else relative
            candidates = index.get(key, [])
            item = FrameEvidence(
                f"e{exception_index}.f{frame_index}",
                exception_index,
                frame_index,
                frame,
                "unmatched",
            )
            if ambiguous_mapping or len(candidates) > 1:
                item.status = "ambiguous"
            elif len(candidates) == 1:
                file = candidates[0]
                item.status = "matched"
                item.repository_path = file.path
                containing = [s for s in file.symbols if s.line <= frame.line <= s.end_line]
                # Retain every equally narrow definition instead of guessing.
                if containing:
                    span = min(s.end_line - s.line for s in containing)
                    item.symbols = [s for s in containing if s.end_line - s.line == span]
                matched_ids.append(item.id)
            evidence.append(item)
        if matched_ids:
            findings.append(
                Finding(
                    f"Exception {exception_index}: innermost matched repository frame; "
                    "this is an investigation starting point, not a proven root cause.",
                    [matched_ids[-1]],
                )
            )
    partial = bool(
        repository.issues
        or repository.truncated
        or traceback.issues
        or any(e.status != "matched" for e in evidence)
    )
    return InvestigationReport(
        2,
        repository,
        traceback,
        evidence,
        findings,
        [
            "Relative frame paths are interpreted relative to the repository root.",
            "Checkout relocation uses only explicit mappings; no suffix guessing is performed.",
            "Line containment is lexical, not proof of runtime function identity.",
            "Traceback and repository revisions may differ; source identity is unverified.",
            "Matched paths do not validate line existence outside extracted symbol ranges.",
        ],
        partial,
        mappings,
    )
