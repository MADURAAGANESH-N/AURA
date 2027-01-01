"""Canonical, versioned investigation snapshot serialization."""

import hashlib
import json
import platform
from dataclasses import asdict

from aura.investigation import InvestigationReport


def canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"))


def create_snapshot(report: InvestigationReport, traceback_bytes: bytes) -> dict:
    payload = {
        "snapshot_schema": 1,
        "analysis_revision": "milestone-6",
        "python_version": platform.python_version(),
        "traceback_sha256": hashlib.sha256(traceback_bytes).hexdigest(),
        "report": asdict(report),
    }
    return {
        "snapshot_sha256": hashlib.sha256(canonical_json(payload).encode()).hexdigest(),
        "payload": payload,
    }


def verify_snapshot(snapshot: dict) -> bool:
    """Check the envelope digest, not authenticity or correspondence to disk."""
    if set(snapshot) != {"snapshot_sha256", "payload"}:
        return False
    return (
        snapshot["snapshot_sha256"]
        == hashlib.sha256(canonical_json(snapshot["payload"]).encode()).hexdigest()
    )
