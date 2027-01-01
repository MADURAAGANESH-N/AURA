"""Parse conventional Python tracebacks as data; never open frame paths."""

import re
from dataclasses import dataclass, field

HEADER = "Traceback (most recent call last):"
FRAME = re.compile(r'^  File "(.+)", line ([1-9][0-9]*)(?:, in (.+))?$')
EXCEPTION = re.compile(r"^([\w.]+)(?:: ?(.*))?$", re.UNICODE)
CHAIN = {
    "The above exception was the direct cause of the following exception:": "cause",
    "During handling of the above exception, another exception occurred:": "context",
}


@dataclass
class Frame:
    path: str
    line: int
    function: str | None


@dataclass
class ExceptionRecord:
    exception_type: str | None = None
    message: str = ""
    frames: list[Frame] = field(default_factory=list)
    relation_to_previous: str | None = None


@dataclass
class TracebackReport:
    exceptions: list[ExceptionRecord] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)


def parse_traceback(text: str, *, max_chars: int = 1_000_000) -> TracebackReport:
    if max_chars <= 0 or len(text) > max_chars:
        raise ValueError("Traceback input exceeds limit or limit is invalid")
    report = TracebackReport()
    current = None
    relation = None
    for line in text.splitlines():
        if "ExceptionGroup" in line and line.lstrip().startswith(("+", "|")):
            report.issues.append("ExceptionGroup tree format is unsupported")
            continue
        if line in CHAIN:
            relation = CHAIN[line]
            current = None
        elif line == HEADER:
            current = ExceptionRecord(relation_to_previous=relation)
            relation = None
            report.exceptions.append(current)
        elif current is not None and current.exception_type is None:
            match = FRAME.fullmatch(line)
            if match:
                current.frames.append(Frame(match[1], int(match[2]), match[3]))
            elif line.startswith("  File "):
                report.issues.append("Malformed frame: " + line)
            elif line and not line[0].isspace():
                match = EXCEPTION.fullmatch(line)
                if match:
                    current.exception_type = match[1]
                    current.message = match[2] or ""
                else:
                    report.issues.append("Unrecognized traceback line: " + line)
    if not report.exceptions:
        report.issues.append("No conventional Python traceback found")
    for record in report.exceptions:
        if record.exception_type is None:
            report.issues.append("Traceback is missing its exception summary")
    if relation is not None:
        report.issues.append("Exception chain is incomplete")
    return report
