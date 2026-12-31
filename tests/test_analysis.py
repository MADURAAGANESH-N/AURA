import ast
import json
from pathlib import Path

import pytest

from aura.cli import main
from aura.repository import inspect_repository
from aura.symbols import extract_symbols
from aura.tracebacks import parse_traceback

TRACE = (
    "Traceback (most recent call last):\n"
    '  File "C:\\project\\app.py", line 12, in run\n'
    "    fail()\nValueError: invalid: input\n"
)


def test_nested_symbols_and_parameters() -> None:
    symbols = extract_symbols(
        ast.parse(
            "class C:\n async def f(self, x, /, *args, flag=True, **kw):\n"
            "  def nested(): pass\n  return nested()\n"
        )
    )
    assert [s.qualified_name for s in symbols] == ["C", "C.f", "C.f.nested"]
    assert symbols[1].kind == "async_function"
    assert symbols[1].parameters == ["self", "x", "*args", "flag", "**kw"]
    assert (symbols[1].line, symbols[1].end_line, symbols[1].column) == (2, 4, 1)


def test_repository_symbols(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("def f(): pass\n")
    assert inspect_repository(tmp_path).files[0].symbols[0].qualified_name == "f"


def test_trace_frames_and_message() -> None:
    report = parse_traceback(TRACE)
    assert not report.issues
    record = report.exceptions[0]
    assert record.exception_type == "ValueError"
    assert record.message == "invalid: input"
    assert record.frames[0].path == "C:\\project\\app.py"
    assert record.frames[0].line == 12
    assert record.frames[0].function == "run"


@pytest.mark.parametrize(
    "separator,relation",
    [
        ("The above exception was the direct cause of the following exception:", "cause"),
        ("During handling of the above exception, another exception occurred:", "context"),
    ],
)
def test_chains(separator: str, relation: str) -> None:
    report = parse_traceback(TRACE + "\n" + separator + "\n\n" + TRACE)
    assert not report.issues
    assert report.exceptions[1].relation_to_previous == relation


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Traceback (most recent call last):\n",
        "  + Exception Group Traceback (most recent call last):\n  | ExceptionGroup: x",
    ],
)
def test_incomplete_or_unsupported(text: str) -> None:
    assert parse_traceback(text).issues


def test_limits() -> None:
    with pytest.raises(ValueError):
        parse_traceback(TRACE, max_chars=10)


def test_trace_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "error.log"
    path.write_text(TRACE, encoding="utf-8")
    assert main(["traceback", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["exceptions"][0]["frames"][0]["line"] == 12
    assert main(["traceback", str(path), "--max-file-bytes", "1"]) == 1
    path.write_text("incomplete", encoding="utf-8")
    assert main(["traceback", str(path)]) == 2
