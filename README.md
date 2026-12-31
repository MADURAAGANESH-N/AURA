# AURA

Milestones 1–8 provide deterministic Python repository analysis and isolated execution
of explicitly selected Python files. Analysis uses only the standard library;
execution requires a local Linux Docker engine and a provisioned Python image.

## Quick start (PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -e '.[dev]'
.\.venv\Scripts\aura inspect .
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\ruff check .
```

`python -m aura inspect PATH` is also supported. JSON results go to stdout;
JSON logs go to stderr. Exit codes: 0 complete inspection, 1 invalid input or
root access failure, 2 partial inspection (issues or entry limit reached).
Options: `--max-file-bytes` (default 1000000), `--max-entries` (default 20000).

Reports include relative paths, function/class counts (including nested
definitions), and imported module names. Syntax errors and oversized files are
reported individually. Standard environment/build directories and links are skipped.
Imports are recorded, not resolved. This is not a dependency graph or repair engine.

See ARCHITECTURE.md, DEVELOPMENT.md and docs/security.md for scope and limitations.

## Symbols and traceback analysis

Inspection now includes `symbols`: class/function/async-function definitions with
lexical qualified names, one-based definition/end lines, zero-based UTF-8 byte
columns, and parameter names. Decorator lines are outside definition ranges.
Nested definitions are included; assignments, lambdas and runtime signatures are not.

```powershell
.\.venv\Scripts\aura traceback error.log
```

Traceback files must be UTF-8 (optional BOM); `--max-file-bytes` defaults to 1000000.
Output contains exception types, first-line messages, ordered frame paths/line
numbers/function names, and cause/context relationships to previous exceptions.
Exit codes: 0 parsed, 1 invalid input/read failure, 2 incomplete or unsupported input.
Conventional unprefixed Python traceback headers are required. Exception-group
trees are unsupported. Source excerpts, caret markers, notes and multiline message
continuations are not retained. Log prefixes and standalone exception summaries
are not supported. Frame paths are preserved as data, never opened or automatically
resolved against the repository; line ranges allow consumers to correlate locations.

## Investigation reports

```powershell
.\.venv\Scripts\aura investigate . error.log
```

This produces a schema-versioned JSON report containing the repository snapshot,
parsed traceback, frame evidence with stable per-report IDs, and findings referencing
those IDs. Each exception's innermost matched repository frame is an investigation
starting point, not a root-cause diagnosis. The narrowest containing lexical symbols
are included; ties are retained.

Relative frame paths are interpreted from the repository root. Absolute paths must
be inside that root. Windows roots use case-insensitive matching; POSIX roots use
case-sensitive matching. Traversal paths, virtual filenames and outside-root paths
remain unmatched unless an explicit checkout mapping applies. No basename/suffix guessing occurs.
Ambiguous matches remain explicit. Frame paths are never opened.

Exit 0 means correlation completed; it does not mean the application is correct.
Exit 1 means invalid input/read failure; exit 2 means partial scan/parse or unresolved
frames. `--max-file-bytes` applies to each source file and the traceback file;
`--max-entries` bounds repository traversal. Reports do not verify source revision
identity or line existence outside extracted symbol ranges.

## Reproducible metadata snapshots

```powershell
.\.venv\Scripts\aura investigate . error.log --map-path /old/checkout . --snapshot
```

`--map-path SOURCE_ROOT TARGET_RELATIVE` is repeatable. Source roots must be
absolute Windows or POSIX paths; targets are repository-relative POSIX paths such
as `.` or `src`. Matching respects path-component boundaries and source platform
case rules. Explicit mappings take precedence over local matching. Overlapping
mappings are ambiguous, even if they produce the same destination. Targets containing
parent traversal or absolute paths are rejected. No mapped file is opened.

Every successfully parsed file includes SHA-256 of its exact input bytes.
`content_sha256` hashes canonical JSON of sorted `[relative_path, file_hash]` pairs;
it excludes absolute checkout location. It covers only successfully parsed Python
files, not the whole repository. Invalid/oversized/skipped files remain diagnostics.

`--snapshot` emits an envelope with a canonical payload digest, raw traceback-byte
digest, Python version, analysis revision, scan configuration and the complete report.
Investigation schema is now 2; snapshot schema is 1. Library functions
`create_snapshot` and `verify_snapshot` support JSON round trips and envelope digest
verification. Verification checks consistency, not authenticity or correspondence to
current disk contents. Save stdout using your preferred UTF-8 file redirection.

Snapshots archive metadata, not source bytes. Identical stable inputs, environment
and configuration produce identical envelopes; absolute roots and diagnostics are
part of the envelope. The content manifest is portable across checkout locations.
Partial scans retain partial status. Current scans use deterministic directory ordering;
legacy scans used filesystem order. Concurrent changes are not prevented; no atomic snapshot or replay
engine is provided. A traceback hash does not establish its original source revision.

## Loading and comparing saved snapshots

```powershell
.\.venv\Scripts\aura validate-snapshot before.json
.\.venv\Scripts\aura compare-snapshots before.json after.json
```

Both commands accept `--max-bytes` (default 10000000 per input). Files must be
UTF-8 JSON with optional BOM. Loading rejects duplicate keys, non-finite numbers,
unsupported schemas, incorrect nested types/fields, invalid or duplicate manifest
paths, invalid digests and inconsistent derived evidence/findings/partial status.
Snapshot schema 1 and investigation schema 2 from Milestone 4 remain supported.
The library exposes `load_snapshot`, `validate_snapshot`, and `compare_snapshots`.

Comparison returns sorted `added`, `changed`, `missing`, and `unchanged` paths plus
input snapshot IDs. Paths are compared exactly and case-sensitively, independently
of checkout root; renames therefore appear as missing plus added. Added/missing
describe parsed-file manifest membership, not verified filesystem creation/deletion.
Scan issues, truncation or different scan configurations set `partial: true`.
Traceback-only issues do not affect manifest comparison completeness.

Exit codes: 0 valid/comparison complete (including detected changes), 1 invalid
input or read failure, 2 partial comparison. These commands never open paths stored
inside snapshots and do not execute code. Validation verifies internal consistency,
not authenticity, source bytes, or the historical truth of recorded metadata.

## Traversal and completeness

`inspect` and `investigate` accept `--max-directory-entries` (default 20000).
Each directory listing reads at most this limit plus one overflow-probe entry.
An oversized directory is not processed; the scan stops with `truncated: true`
and a `directory_limit` diagnostic. This avoids choosing an arbitrary filesystem-order
subset. `--max-entries` separately bounds processed entries, including directories,
excluded directories and non-Python files. Enumeration probes are not counted there.

Within each directory names are sorted by Unicode code-point order, case-sensitively.
All immediate entries are processed first, then child directories are visited in
alphabetical depth-first order. Stable files and settings yield stable bounded
selections. Excluded directories remain outside configured scope and are not errors.

Issues now include machine-readable codes: `entry_limit`, `directory_limit`,
`directory_read_error`, `read_error`, `link_skipped`, `syntax_error`, `decode_error`,
`file_limit`, `parse_resource_error`, and `parse_error`. Comparisons include
`completeness_reasons` identifying each input's issues/truncation or differing scan
settings. Legacy settings remain accepted; comparisons with the new settings are
conservatively partial. Snapshot analysis revision is now `milestone-6`.

The listing limit bounds entries buffered per directory, not wall-clock time or
total process memory. Concurrent filesystem changes can still affect results.

## Execution capability checks

```powershell
.\.venv\Scripts\aura capabilities
.\.venv\Scripts\aura capabilities --probe-daemon
```

Default discovery reads host metadata and searches PATH without launching Docker.
The optional probe runs a read-only Docker version query with a ten-second timeout
against the configured context. It reports CLI availability, daemon status, server
OS when available, and blockers. Exit 2 means global execution readiness is not
established. This generic probe does not select or certify an image/repository;
explicit execution performs its own endpoint, image and isolation checks.
No containers are created, images pulled, or services started. See
docs/sandbox_design.md for the backend contract and required isolation controls.

## Isolated Python repository execution

Milestone 8's `DockerFixtureBackend` supports inline fixtures and
`execute_repository`. Only selected `.py` files from a validated complete scan are
staged; their bytes must still match the snapshot. Host repository paths are never
mounted. The copy travels over stdin into a disposable, size-limited container tmpfs.
Select dependencies explicitly; no package installation or implicit recursive copy occurs.

```powershell
$image = 'python@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d'
.\.venv\Scripts\aura execute-repository . snapshot.json `
  --endpoint npipe:////./pipe/dockerDesktopLinuxEngine --image $image `
  --file main.py --file helper.py --entrypoint main.py --logs .aura-logs
```

Supply your own snapshot, selected paths and approved locally provisioned image.
The illustrated digest was used for this milestone's benign tests, not an automatic
update channel. Execution uses `--pull=never`. Network access, host mounts and
privilege escalation have no CLI switches. Defaults: 60 seconds, 512 MB, one CPU,
64 processes, one attempt, 1 MB retained output; timeout/memory/output have bounded
CLI overrides. Writable temporary space is 32 MiB plus 8 MiB shared memory.

Staging limits: 256 explicitly selected Python files, 1 MB per file, 8 MB total.
Links/reparse points, hardlinks, traversal, hidden paths, reserved Windows names,
case-colliding selections and obvious credential filenames are rejected. Selected
source may itself contain secrets: review the allowlist. No data/config files are
copied. Snapshot roots are metadata; the explicit local root supplies the bytes.

Exit 0 means zero-exit completion and successful container cleanup; exit 1 means
validation/administration failure; exit 2 means failed execution, a limit, or cleanup
failure. Logs and ownership journals remain in `--logs`. Temporary stages and owned
containers are removed on normal/error paths. Journals identify cleanup failures;
automatic recovery after host/process crashes is not implemented.

Docker Desktop was started and a pinned official Python 3.11 slim image provisioned
for this verification. Benign live tests verified isolation/resource controls on this
machine; this is not a kernel-escape security audit. See docs/sandbox_design.md.
