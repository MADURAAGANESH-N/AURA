"""Local immutable evaluation reports and explicitly selected baselines in SQLite."""

import hashlib
import re
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from aura.evaluation_records import MAX_REPORT_BYTES, compare_evaluations, validate_evaluation
from aura.snapshots import canonical_json
from aura.test_results import bounded_read, read_json_bytes

APPLICATION_ID = 0x41555241


class EvaluationStore:
    def __init__(self, path: Path) -> None:
        self.path = path.resolve()

    @contextmanager
    def _connect(self, *, write: bool = False):
        if write:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(
            self.path.as_uri() + ("?mode=rwc" if write else "?mode=ro"), uri=True, timeout=5
        )
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA trusted_schema=OFF")
            if write:
                connection.execute("BEGIN IMMEDIATE")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            application = connection.execute("PRAGMA application_id").fetchone()[0]
            tables = connection.execute(
                "SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
            ).fetchall()
            if write and application == 0 and version == 0 and not tables:
                connection.execute(
                    "CREATE TABLE runs (run_id TEXT PRIMARY KEY, created_utc TEXT NOT NULL, "
                    "report_json TEXT NOT NULL)"
                )
                connection.execute(
                    "CREATE TABLE baselines (name TEXT PRIMARY KEY, "
                    "run_id TEXT NOT NULL REFERENCES runs(run_id))"
                )
                connection.execute(f"PRAGMA application_id={APPLICATION_ID}")
                connection.execute("PRAGMA user_version=1")
            elif application != APPLICATION_ID or version != 1:
                raise ValueError("Unsupported or unrelated evaluation database")
            yield connection
            if write:
                connection.commit()
        except BaseException:
            if write:
                connection.rollback()
            raise
        finally:
            connection.close()

    def save(self, report: dict, *, expected_run: str | None = None) -> str:
        validate_evaluation(report)
        encoded = canonical_json(report)
        if len(encoded.encode()) > MAX_REPORT_BYTES:
            raise ValueError("Evaluation exceeds storage byte limit")
        identity = hashlib.sha256(encoded.encode()).hexdigest()
        if expected_run is not None and identity != expected_run:
            raise ValueError("Baseline export must use canonical JSON")
        with self._connect(write=True) as connection:
            row = connection.execute(
                "SELECT substr(report_json,1,?) FROM runs WHERE run_id=?",
                (MAX_REPORT_BYTES + 1, identity),
            ).fetchone()
            if row is not None and row[0] != encoded:
                raise ValueError("Stored evaluation content mismatch")
            connection.execute(
                "INSERT OR IGNORE INTO runs VALUES (?, ?, ?)",
                (identity, datetime.now(UTC).isoformat(), encoded),
            )
        return identity

    def load(self, identity: str) -> dict:
        if not re.fullmatch("[0-9a-f]{64}", identity):
            raise ValueError("Invalid evaluation run ID")
        with self._connect() as connection:
            row = connection.execute(
                "SELECT substr(report_json,1,?) FROM runs WHERE run_id=?",
                (MAX_REPORT_BYTES + 1, identity),
            ).fetchone()
        if row is None:
            raise ValueError("Evaluation run not found")
        if type(row[0]) is not str:
            raise ValueError("Invalid stored evaluation encoding")
        raw = row[0].encode("utf-8")
        if hashlib.sha256(raw).hexdigest() != identity:
            raise ValueError("Stored evaluation digest mismatch")
        return validate_evaluation(read_json_bytes(raw, MAX_REPORT_BYTES))

    def list_runs(self, limit: int = 20) -> list[dict]:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("List limit must be between 1 and 100")
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT run_id, created_utc FROM runs ORDER BY created_utc DESC, run_id LIMIT ?",
                (limit,),
            ).fetchall()
        return [{"run_id": identity, "created_utc": created} for identity, created in rows]

    def set_baseline(self, name: str, identity: str, *, replace: bool = False) -> None:
        if not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name):
            raise ValueError("Invalid baseline name")
        self.load(identity)
        with self._connect(write=True) as connection:
            existing = connection.execute(
                "SELECT run_id FROM baselines WHERE name=?", (name,)
            ).fetchone()
            if existing and existing[0] != identity and not replace:
                raise ValueError("Baseline exists; explicit replacement is required")
            connection.execute(
                "INSERT INTO baselines VALUES (?, ?) ON CONFLICT(name) "
                "DO UPDATE SET run_id=excluded.run_id",
                (name, identity),
            )

    def baseline(self, name: str) -> str:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT run_id FROM baselines WHERE name=?", (name,)
            ).fetchone()
        if row is None:
            raise ValueError("Baseline not found")
        return row[0]

    def export_baseline(self, name: str, destination: Path) -> str:
        identity = self.baseline(name)
        raw = canonical_json(self.load(identity)).encode("utf-8")
        target = destination.open("xb")
        try:
            with target:
                target.write(raw)
        except OSError:
            destination.unlink(missing_ok=True)
            raise
        return identity

    def import_baseline(self, source: Path, expected_run: str) -> str:
        if not re.fullmatch("[0-9a-f]{64}", expected_run):
            raise ValueError("Expected a lowercase SHA-256 run ID")
        raw = bounded_read(source, MAX_REPORT_BYTES)
        if hashlib.sha256(raw).hexdigest() != expected_run:
            raise ValueError("Baseline export differs from pinned run ID")
        report = read_json_bytes(raw, MAX_REPORT_BYTES)
        return self.save(report, expected_run=expected_run)

    def compare(self, baseline: str, candidate: str) -> dict:
        return {
            "baseline_run_id": baseline,
            "candidate_run_id": candidate,
            **compare_evaluations(self.load(baseline), self.load(candidate)),
        }
