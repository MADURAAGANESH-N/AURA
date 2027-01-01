import base64
import json
from pathlib import Path

import pytest

from aura.artifacts import ArtifactStream, publish_artifacts, validate_artifact_names


def envelope(name: str, content: bytes) -> bytes:
    return json.dumps(
        {"files": [{"path": name, "data": base64.b64encode(content).decode()}], "error": None}
    ).encode()


@pytest.mark.parametrize(
    "name",
    [
        "../x.txt",
        "/x.txt",
        ".env",
        "out.py",
        "C:/x.txt",
        "a\\x.txt",
        "NUL.txt",
        "x/./y.txt",
        "x//y.txt",
        "a/../x.txt",
    ],
)
def test_bad_artifact_names(name: str) -> None:
    with pytest.raises(ValueError):
        validate_artifact_names([name])


def test_publish_new_directory_only(tmp_path: Path) -> None:
    target = tmp_path / "artifacts"
    result = publish_artifacts(
        envelope("nested/result.txt", b"hello"), ["nested/result.txt"], target
    )
    assert Path(result[0]["path"]).read_bytes() == b"hello"
    assert result[0]["bytes"] == 5
    with pytest.raises(FileExistsError):
        publish_artifacts(envelope("nested/result.txt", b"changed"), ["nested/result.txt"], target)
    assert Path(result[0]["path"]).read_bytes() == b"hello"


@pytest.mark.parametrize(
    "raw",
    [
        b"bad",
        b"[]",
        b'{"files":[],"error":"missing"}',
        envelope("other.txt", b"bad"),
        envelope("result.txt", b"x" * 65537),
    ],
)
def test_reject_before_writing(tmp_path: Path, raw: bytes) -> None:
    with pytest.raises(ValueError):
        publish_artifacts(raw, ["result.txt"], tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_split_marker_and_independent_budgets() -> None:
    stream = ArtifactStream(3, b"\nMARK\n")
    for chunk in [b"abc\nMA", b"R", b"K\n", b"payload"]:
        assert stream.feed(chunk)
    assert stream.finish()
    assert stream.logs == b"abc"
    assert stream.envelope == b"payload"
    overflow = ArtifactStream(2, b"\nMARK\n")
    assert not overflow.feed(b"01234567890")
    assert overflow.logs == b"01"


def test_transport_cap() -> None:
    stream = ArtifactStream(10, b"MARK")
    assert stream.feed(b"MARK")
    assert not stream.feed(b"x" * 600000)
    assert len(stream.envelope) == 524289


def test_file_directory_conflict() -> None:
    with pytest.raises(ValueError, match="conflict"):
        validate_artifact_names(["a.txt", "A.txt/result.json"])
