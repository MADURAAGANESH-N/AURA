"""Command-line interface for static repository inspection."""

import argparse
import json
import logging
import sqlite3
import subprocess
from dataclasses import asdict
from pathlib import Path

from aura.config import ScanConfig
from aura.docker_backend import DockerFixtureBackend
from aura.evaluation import evaluate_fixtures
from aura.evaluation_fixtures import FIXTURES
from aura.evaluation_records import MAX_REPORT_BYTES
from aura.evaluation_store import EvaluationStore
from aura.investigation import PathMapping, investigate
from aura.logging import configure_logging
from aura.repository import inspect_repository
from aura.sandbox import ExecutionPolicy, check_capabilities
from aura.snapshot_loading import compare_snapshots, load_snapshot
from aura.snapshots import create_snapshot
from aura.test_results import bounded_read, ingest_test_results, read_json_bytes
from aura.tracebacks import parse_traceback


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aura")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="Statically inspect Python source files")
    inspect.add_argument("path", type=Path)
    inspect.add_argument("--max-file-bytes", type=int, default=1_000_000)
    inspect.add_argument("--max-entries", type=int, default=20_000)
    inspect.add_argument("--max-directory-entries", type=int, default=20_000)
    traceback = commands.add_parser("traceback", help="Parse a UTF-8 Python traceback file")
    traceback.add_argument("path", type=Path)
    traceback.add_argument("--max-file-bytes", type=int, default=1_000_000)
    investigation = commands.add_parser("investigate", help="Correlate repository and traceback")
    investigation.add_argument("repository", type=Path)
    investigation.add_argument("path", type=Path, help="UTF-8 traceback file")
    investigation.add_argument("--max-file-bytes", type=int, default=1_000_000)
    investigation.add_argument("--max-entries", type=int, default=20_000)
    investigation.add_argument("--max-directory-entries", type=int, default=20_000)
    investigation.add_argument(
        "--map-path",
        nargs=2,
        action="append",
        default=[],
        metavar=("SOURCE_ROOT", "TARGET_RELATIVE"),
    )
    investigation.add_argument(
        "--snapshot", action="store_true", help="Emit a canonical snapshot envelope as JSON"
    )
    validate = commands.add_parser("validate-snapshot", help="Validate a saved snapshot")
    validate.add_argument("path", type=Path)
    validate.add_argument("--max-bytes", type=int, default=10_000_000)
    compare = commands.add_parser("compare-snapshots", help="Compare saved file manifests")
    compare.add_argument("before", type=Path)
    compare.add_argument("after", type=Path)
    compare.add_argument("--max-bytes", type=int, default=10_000_000)
    capabilities = commands.add_parser("capabilities", help="Report execution prerequisites")
    capabilities.add_argument(
        "--probe-daemon",
        action="store_true",
        help="Run a read-only Docker version probe (10-second timeout)",
    )
    execute = commands.add_parser(
        "execute-repository", help="Run selected snapshot Python files in Docker"
    )
    execute.add_argument("repository", type=Path)
    execute.add_argument("snapshot", type=Path)
    execute.add_argument("--endpoint", required=True)
    execute.add_argument(
        "--image", required=True, help="Approved locally available image@sha256:digest"
    )
    execute.add_argument("--file", action="append", required=True, dest="selected")
    execute.add_argument("--entrypoint", required=True)
    execute.add_argument("--logs", type=Path, required=True)
    execute.add_argument("--timeout", type=int, default=60)
    execute.add_argument("--memory-mb", type=int, default=512)
    execute.add_argument("--output-bytes", type=int, default=1_000_000)
    execute.add_argument(
        "--artifact",
        action="append",
        default=[],
        dest="artifacts",
        help="Exact relative .txt/.json/.csv/.log output path to collect",
    )
    recover = commands.add_parser(
        "recover-run", help="Clean one owned inactive run from its journal"
    )
    recover.add_argument("journal", type=Path)
    recover.add_argument("--endpoint", required=True)
    recover.add_argument("--image", required=True)
    ingest = commands.add_parser(
        "ingest-results", help="Validate JSON test results and execution evidence"
    )
    ingest.add_argument("path", type=Path)
    ingest.add_argument("--journal", type=Path)
    evaluate = commands.add_parser(
        "evaluate-fixtures", help="Run built-in synthetic fixtures in Docker"
    )
    evaluate.add_argument("--fixture", action="append", choices=sorted(FIXTURES), dest="fixtures")
    evaluate.add_argument("--endpoint", required=True)
    evaluate.add_argument("--image", required=True)
    evaluate.add_argument("--logs", type=Path, required=True)
    evaluate.add_argument("--db", type=Path, help="Persist the completed evaluation report")
    save = commands.add_parser(
        "save-evaluation", help="Validate and persist an evaluation JSON report"
    )
    save.add_argument("report", type=Path)
    save.add_argument("--db", type=Path, required=True)
    listing = commands.add_parser("list-evaluations", help="List persisted run IDs")
    listing.add_argument("--db", type=Path, required=True)
    listing.add_argument("--limit", type=int, default=20)
    show = commands.add_parser("show-evaluation", help="Load and verify one stored evaluation")
    show.add_argument("run_id")
    show.add_argument("--db", type=Path, required=True)
    baseline = commands.add_parser(
        "set-baseline", help="Explicitly name or replace an evaluation baseline"
    )
    baseline.add_argument("name")
    baseline.add_argument("run_id")
    baseline.add_argument("--db", type=Path, required=True)
    baseline.add_argument("--replace", action="store_true")
    export = commands.add_parser("export-baseline", help="Export a named baseline to a new file")
    export.add_argument("name")
    export.add_argument("destination", type=Path)
    export.add_argument("--db", type=Path, required=True)
    restore = commands.add_parser("import-baseline", help="Verify and store a pinned baseline")
    restore.add_argument("source", type=Path)
    restore.add_argument("--expected-run", required=True)
    restore.add_argument("--db", type=Path, required=True)
    comparison = commands.add_parser(
        "compare-evaluations", help="Compare a stored candidate with a baseline"
    )
    comparison.add_argument("candidate")
    comparison.add_argument(
        "--ci",
        action="store_true",
        help="Emit a CI verdict and exit 3 for confirmed regression or 4 for incomplete evidence",
    )
    comparison.add_argument("--db", type=Path, required=True)
    selection = comparison.add_mutually_exclusive_group(required=True)
    selection.add_argument("--baseline")
    selection.add_argument("--baseline-run")
    args = parser.parse_args(argv)
    configure_logging()
    logger = logging.getLogger("aura.cli")
    try:
        if args.command in {
            "save-evaluation",
            "list-evaluations",
            "show-evaluation",
            "set-baseline",
            "export-baseline",
            "import-baseline",
            "compare-evaluations",
        }:
            store = EvaluationStore(args.db)
            if args.command == "save-evaluation":
                report = read_json_bytes(
                    bounded_read(args.report, MAX_REPORT_BYTES), MAX_REPORT_BYTES
                )
                output = {"run_id": store.save(report)}
            elif args.command == "export-baseline":
                output = {"run_id": store.export_baseline(args.name, args.destination)}
            elif args.command == "import-baseline":
                output = {"run_id": store.import_baseline(args.source, args.expected_run)}
            elif args.command == "list-evaluations":
                output = {"runs": store.list_runs(args.limit)}
            elif args.command == "show-evaluation":
                output = store.load(args.run_id)
            elif args.command == "set-baseline":
                store.set_baseline(args.name, args.run_id, replace=args.replace)
                output = {"baseline": args.name, "run_id": args.run_id}
            else:
                baseline_id = store.baseline(args.baseline) if args.baseline else args.baseline_run
                output = store.compare(baseline_id, args.candidate)
                if args.ci:
                    if output["summary"]["regressed"]:
                        verdict, code = "confirmed_regression", 3
                    elif output["partial"]:
                        verdict, code = "incomplete", 4
                    else:
                        verdict, code = "passed", 0
                    print(json.dumps({**output, "ci_verdict": verdict}, indent=2))
                    return code
                print(json.dumps(output, indent=2))
                return 2 if output["partial"] or output["summary"]["regressed"] else 0
            print(json.dumps(output, indent=2))
            return 0
        if args.command == "ingest-results":
            result = ingest_test_results(args.path, args.journal)
            print(json.dumps(result, indent=2))
            return 0 if result["assessment"]["assessment"] == "passed" else 2
        if args.command == "evaluate-fixtures":
            backend = DockerFixtureBackend(args.endpoint, args.image, args.logs)
            report = evaluate_fixtures(backend, args.fixtures)
            output = (
                {"run_id": EvaluationStore(args.db).save(report), "report": report}
                if args.db
                else report
            )
            print(json.dumps(output, indent=2))
            return 0 if all(record["matches_expected"] for record in report["records"]) else 2
        if args.command == "recover-run":
            backend = DockerFixtureBackend(args.endpoint, args.image, args.journal.parent)
            print(json.dumps(backend.recover(args.journal), indent=2))
            return 0
        if args.command == "execute-repository":
            policy = ExecutionPolicy(
                timeout_seconds=args.timeout,
                memory_mb=args.memory_mb,
                output_bytes=args.output_bytes,
            )
            snapshot = load_snapshot(args.snapshot)
            backend = DockerFixtureBackend(args.endpoint, args.image, args.logs)
            result = backend.execute_repository(
                args.repository, snapshot, args.selected, args.entrypoint, policy, args.artifacts
            )
            print(json.dumps(asdict(result), indent=2))
            return (
                0
                if (
                    result.status == "completed"
                    and result.exit_code == 0
                    and result.cleanup_complete
                    and result.artifact_error is None
                )
                else 2
            )
        if args.command == "capabilities":
            capability_report = check_capabilities(probe_daemon=args.probe_daemon)
            print(json.dumps(asdict(capability_report), indent=2))
            return 0 if capability_report.execution_ready else 2
        if args.command == "validate-snapshot":
            snapshot = load_snapshot(args.path, max_bytes=args.max_bytes)
            print(json.dumps({"valid": True, "snapshot_sha256": snapshot["snapshot_sha256"]}))
            return 0
        if args.command == "compare-snapshots":
            comparison = compare_snapshots(
                load_snapshot(args.before, max_bytes=args.max_bytes),
                load_snapshot(args.after, max_bytes=args.max_bytes),
            )
            print(json.dumps(comparison, indent=2))
            return 2 if comparison["partial"] else 0
        if args.command in {"traceback", "investigate"}:
            if args.max_file_bytes <= 0:
                raise ValueError("File byte limit must be positive")
            with args.path.open("rb") as source:
                data = source.read(args.max_file_bytes + 1)
            if len(data) > args.max_file_bytes:
                raise ValueError("Traceback file exceeds byte limit")
            trace = parse_traceback(data.decode("utf-8-sig"), max_chars=args.max_file_bytes)
            if args.command == "investigate":
                repository = inspect_repository(
                    args.repository,
                    ScanConfig(
                        args.max_file_bytes,
                        args.max_entries,
                        max_directory_entries=args.max_directory_entries,
                    ),
                )
                mappings = [PathMapping(source, target) for source, target in args.map_path]
                investigation_report = investigate(repository, trace, mappings)
                output = (
                    create_snapshot(investigation_report, data)
                    if args.snapshot
                    else asdict(investigation_report)
                )
                print(json.dumps(output, indent=2, sort_keys=True))
                logger.info("Correlated %d frames", len(investigation_report.evidence))
                return 2 if investigation_report.partial else 0
            print(json.dumps(asdict(trace), indent=2))
            logger.info("Parsed %d exceptions", len(trace.exceptions))
            return 2 if trace.issues else 0
        config = ScanConfig(
            args.max_file_bytes, args.max_entries, max_directory_entries=args.max_directory_entries
        )
        report = inspect_repository(args.path, config)
    except sqlite3.Error as exc:
        logger.error("Evaluation database operation failed: %s", exc)
        return 1
    except subprocess.SubprocessError:
        logger.error("Docker administration failed; inspect retained execution journal if created")
        return 1
    except (OSError, ValueError) as exc:
        logger.error("Operation failed: %s", exc)
        return 1
    print(json.dumps(asdict(report), indent=2))
    logger.info("Inspected %d Python files", len(report.files))
    return 2 if report.issues or report.truncated else 0
