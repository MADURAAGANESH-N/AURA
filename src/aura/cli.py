"""Command-line interface for static repository inspection."""

import argparse
import json
import logging
import subprocess
from dataclasses import asdict
from pathlib import Path

from aura.config import ScanConfig
from aura.docker_backend import DockerFixtureBackend
from aura.investigation import PathMapping, investigate
from aura.logging import configure_logging
from aura.repository import inspect_repository
from aura.sandbox import ExecutionPolicy, check_capabilities
from aura.snapshot_loading import compare_snapshots, load_snapshot
from aura.snapshots import create_snapshot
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
    args = parser.parse_args(argv)
    configure_logging()
    logger = logging.getLogger("aura.cli")
    try:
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
    except subprocess.SubprocessError:
        logger.error("Docker administration failed; inspect retained execution journal if created")
        return 1
    except (OSError, ValueError) as exc:
        logger.error("Operation failed: %s", exc)
        return 1
    print(json.dumps(asdict(report), indent=2))
    logger.info("Inspected %d Python files", len(report.files))
    return 2 if report.issues or report.truncated else 0
