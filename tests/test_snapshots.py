import hashlib
import json
from pathlib import Path

import pytest

from aura.cli import main
from aura.investigation import PathMapping, investigate
from aura.repository import inspect_repository
from aura.snapshots import create_snapshot, verify_snapshot
from aura.tracebacks import parse_traceback


def test_hashes_and_repeatability(tmp_path: Path) -> None:
    source = tmp_path / "app.py"
    source.write_bytes(b"x = 1\n")
    first = inspect_repository(tmp_path)
    assert first.files[0].sha256 == hashlib.sha256(b"x = 1\n").hexdigest()
    trace = parse_traceback("Traceback (most recent call last):\nValueError: bad\n")
    snapshot = create_snapshot(investigate(first, trace), b"input")
    assert snapshot == create_snapshot(investigate(inspect_repository(tmp_path), trace), b"input")
    assert verify_snapshot(json.loads(json.dumps(snapshot)))
    snapshot["payload"]["analysis_revision"] = "changed"
    assert not verify_snapshot(snapshot)
    source.write_bytes(b"x = 2\n")
    assert first.content_sha256 != inspect_repository(tmp_path).content_sha256


def test_relocation_content_id(tmp_path: Path) -> None:
    for name in ["a", "b"]:
        (tmp_path / name).mkdir()
        (tmp_path / name / "x.py").write_bytes(b"pass\n")
    assert (
        inspect_repository(tmp_path / "a").content_sha256
        == inspect_repository(tmp_path / "b").content_sha256
    )


@pytest.mark.parametrize(
    "source,target",
    [
        ("relative", "."),
        ("/old", "../escape"),
        ("/old", "/absolute"),
        ("C:relative", "."),
        ("/old", "C:\\escape"),
    ],
)
def test_invalid_mappings(source: str, target: str) -> None:
    with pytest.raises(ValueError):
        PathMapping(source, target)


def test_mapping_and_overlap(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("pass\n")
    repository = inspect_repository(tmp_path)
    trace = parse_traceback(
        "Traceback (most recent call last):\n"
        '  File "/old/app.py", line 1, in <module>\nValueError: bad\n'
    )
    mapping = PathMapping("/old")
    assert investigate(repository, trace, [mapping]).evidence[0].status == "matched"
    assert investigate(repository, trace, [mapping, mapping]).evidence[0].status == "ambiguous"
    assert investigate(repository, trace, [PathMapping("/ol")]).partial


def test_snapshot_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "app.py").write_text("pass\n")
    log = tmp_path / "error.log"
    log.write_text(
        "Traceback (most recent call last):\n"
        '  File "/old/app.py", line 1, in <module>\nValueError: bad\n'
    )
    assert (
        main(["investigate", str(tmp_path), str(log), "--snapshot", "--map-path", "/old", "."]) == 0
    )
    snapshot = json.loads(capsys.readouterr().out)
    assert verify_snapshot(snapshot)
    assert snapshot["payload"]["report"]["path_mappings"][0]["source_root"] == "/old"
