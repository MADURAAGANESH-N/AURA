import hashlib
import json
from pathlib import Path

import pytest

from aura.cli import main
from aura.investigation import investigate
from aura.repository import inspect_repository
from aura.snapshot_loading import compare_snapshots, load_snapshot, validate_snapshot
from aura.snapshots import canonical_json, create_snapshot
from aura.tracebacks import parse_traceback


def snapshot(root: Path) -> dict:
    return create_snapshot(
        investigate(
            inspect_repository(root),
            parse_traceback("Traceback (most recent call last):\nValueError: bad\n"),
        ),
        b"trace",
    )


def resign(value: dict) -> None:
    value["snapshot_sha256"] = hashlib.sha256(canonical_json(value["payload"]).encode()).hexdigest()


def test_comparison(tmp_path: Path) -> None:
    old = tmp_path / "old"
    new = tmp_path / "new"
    old.mkdir()
    new.mkdir()
    for directory, files in [
        (old, {"gone.py": "pass", "same.py": "pass", "edit.py": "x=1"}),
        (new, {"added.py": "pass", "same.py": "pass", "edit.py": "x=2"}),
    ]:
        for name, text in files.items():
            (directory / name).write_text(text)
    result = compare_snapshots(snapshot(old), snapshot(new))
    assert result["added"] == ["added.py"]
    assert result["missing"] == ["gone.py"]
    assert result["changed"] == ["edit.py"]
    assert result["unchanged"] == ["same.py"]
    assert not result["partial"]
    (new / "bad.py").write_text("def :")
    assert compare_snapshots(snapshot(old), snapshot(new))["partial"]


@pytest.mark.parametrize("mutation", ["schema", "type", "path", "duplicate", "digest", "derived"])
def test_resigned_invalid_snapshots(tmp_path: Path, mutation: str) -> None:
    (tmp_path / "a.py").write_text("pass")
    value = snapshot(tmp_path)
    report = value["payload"]["report"]
    if mutation == "schema":
        value["payload"]["snapshot_schema"] = 99
    elif mutation == "type":
        report["repository"]["entries_seen"] = True
    elif mutation == "path":
        report["repository"]["files"][0]["path"] = "../a.py"
    elif mutation == "duplicate":
        report["repository"]["files"] *= 2
    elif mutation == "digest":
        report["repository"]["content_sha256"] = "0" * 64
    else:
        report["partial"] = not report["partial"]
    resign(value)
    with pytest.raises(ValueError):
        validate_snapshot(value)


@pytest.mark.parametrize("text", ["[]", "{", '{"a":1,"a":2}', '{"a":NaN}'])
def test_bad_json(tmp_path: Path, text: str) -> None:
    path = tmp_path / "snapshot.json"
    path.write_text(text)
    with pytest.raises(ValueError):
        load_snapshot(path)


def test_loading_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    value = snapshot(tmp_path)
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(value), encoding="utf-8-sig")
    assert load_snapshot(path) == value
    assert main(["validate-snapshot", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["valid"]
    assert main(["compare-snapshots", str(path), str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["changed"] == []
    assert main(["validate-snapshot", str(path), "--max-bytes", "1"]) == 1
    value["payload"]["python_version"] = "changed"
    path.write_text(json.dumps(value))
    assert main(["validate-snapshot", str(path)]) == 1
