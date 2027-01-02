# AURA

Milestones 1–10 provide deterministic Python repository analysis and isolated execution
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
failure or artifact collection failure. Logs and ownership journals remain in `--logs`.
Temporary stages and owned containers are removed on normal/error paths. Interrupted
runs can be reconciled explicitly using `recover-run` as described below.

Docker Desktop was started and a pinned official Python 3.11 slim image provisioned
for this verification. Benign live tests verified isolation/resource controls on this
machine; this is not a kernel-escape security audit. See docs/sandbox_design.md.

## Recovering an interrupted run

```powershell
.\.venv\Scripts\aura recover-run .aura-logs/aura-fixture-RUN_ID.json `
  --endpoint npipe:////./pipe/dockerDesktopLinuxEngine --image $image
```

Use the actual journal filename emitted under your logs directory. Recovery acquires
the run's OS lock, validates journal schema/endpoint/image, verifies the container's
name and ownership labels, and removes that container by its exact ID. It removes
only the run's known `sources.zip` staging archive and empty stage directory. Unknown
stage contents, ownership mismatch or an active run cause refusal. Missing containers
and repeated recovery are safe. Exit 0 means cleanup succeeded; exit 1 means recovery
was refused or failed. No global container cleanup is performed.

Journals are atomically replaced with file fsync; locks release when a process dies.
Bounded logs are flushed incrementally. `.lock` files remain as harmless lock anchors.
Recovery is explicit cleanup, not resuming execution or retrying user code. It requires
a reachable engine. Legacy Milestone 8 journals lack ownership tokens and cannot be
automatically recovered. Abrupt power loss and missing/corrupt journals require manual
review; leftover temporary journal files are not automatically deleted.

## Collecting selected artifacts

Add repeatable `--artifact results/report.json` options to `execute-repository`.
Allowed suffixes are `.txt`, `.json`, `.csv`, and `.log`; paths must be exact, relative,
non-hidden ASCII paths. No globs or recursive directory exports are supported.
Limits: 16 files, 64 KiB per file, 256 KiB total; transport is capped at 512 KiB.
The collector rejects missing/non-regular files, symlinks and hardlinks. Host validation
independently checks paths, names, duplicates, structure, base64 data and byte budgets.

Validated files are written only into a new `<run>.artifacts` directory under `--logs`.
Existing files are never overwritten. Result JSON and journals include artifact paths,
sizes, SHA-256 hashes and `artifact_error`. Artifact errors cause CLI exit 2 even if
the script exited zero. No files are published if transport validation fails; host I/O
failure during publication can leave an incomplete new directory for manual review.

Collection runs after the script exits, including a nonzero exit. Timeout/OOM/output
limit/interruption may prevent collection; partial envelopes are not published. Artifact
content is untrusted and never executed or automatically opened. Hashes identify bytes,
not truthful test results; a repository can fabricate its own output. Logs and artifact
payloads have separate limits, and the existing execution watchdog also bounds collection.

## Test results and reproducible evaluation

```powershell
.\.venv\Scripts\aura ingest-results test-results.json --journal run.json
.\.venv\Scripts\aura evaluate-fixtures `
  --endpoint npipe:////./pipe/dockerDesktopLinuxEngine --image $image --logs .aura-evaluation
```

`ingest-results` accepts the native JSON schema documented in docs/test_result_schema.md.
It derives pass/fail/error/skip counts, validates durations and IDs, hashes the raw
input, and checks consistency with explicitly supplied execution evidence. It does
not open paths found in that evidence. Exit 0 means an evidence-consistent pass;
exit 1 malformed input; exit 2 failure or inconclusive evidence. Empty/all-skipped
suites and reports without matching execution evidence cannot pass.

`evaluate-fixtures` runs five built-in synthetic Python fixtures sequentially in the
existing Docker backend: correct addition, seeded addition bug, unexpected exception,
all-skipped and empty suites. Repeat `--fixture ID` to select a subset. Sources are
materialized in disposable directories, snapshotted, staged and executed only inside
Docker. A standard-library runner emits `test-results.json`, which is collected and
ingested against its execution journal. No packages are installed inside containers.

Reports include expected/observed outcomes, fixture revision/content hash, source
manifest hash, pinned image, execution policy/configuration hash, host Python version,
elapsed time and retained log/artifact references. Expectation-match rate uses all
requested fixtures as its denominator, including backend and ingestion failures.
Exit 0 means every fixture matched its expected outcome; a deliberately failing bug
fixture can correctly match expectations. Exit 2 means a mismatch/failure; exit 1
means invalid invocation or setup. Fixture/configuration hashes are repeatable;
durations, temporary roots and run IDs intentionally vary.

This is a synthetic evaluation of the engineering tools, not autonomous repair success.
JSON results and journal digests establish consistency, not truthful tests. JUnit/XML
adapters, repair benchmarks and agent comparisons are not implemented. See
docs/research_methodology.md for experimental scope and limitations.

### Persist and compare evaluations

Pass `--db evaluations.db` to `evaluate-fixtures` to save the report and receive its run ID. To import a previously exported evaluation report and compare two runs, use PowerShell as follows.

```powershell
$baseline = (aura save-evaluation baseline.json --db evaluations.db | ConvertFrom-Json).run_id
$candidate = (aura save-evaluation candidate.json --db evaluations.db | ConvertFrom-Json).run_id
aura set-baseline reference $baseline --db evaluations.db
aura compare-evaluations $candidate --baseline reference --db evaluations.db
```

Use `list-evaluations` to find run IDs and `show-evaluation` to retrieve a verified report. Changing an existing baseline to another run requires `--replace`.

### Run a CI check

After saving both evaluations in the same database, run this as a PowerShell CI step.

```powershell
aura compare-evaluations $candidate --db evaluations.db --baseline reference --ci
exit $LASTEXITCODE
```

Use `--baseline-run` with a run ID to pin the comparison. The JSON output includes both run IDs, fixture findings, the coverage flag `partial`, and a `ci_verdict`.

| Exit | CI verdict | Meaning |
| --- | --- | --- |
| 0 | `passed` | Complete comparison with zero new expectation regressions. Existing mismatches can remain. |
| 3 | `confirmed_regression` | At least one comparable fixture stopped matching its expectation. Inspect `partial` for additional gaps. |
| 4 | `incomplete` | No confirmed regression and at least one added, missing, incomparable or unavailable fixture. |

An operational error exits 1 and invalid CLI syntax exits 2. Both require correcting the invocation or its inputs before a verdict is available.

### Transfer a pinned baseline to CI

On the source machine, export a named baseline to a new file.

```powershell
aura export-baseline reference baseline.json --db evaluations.db
```

Record the returned lowercase SHA-256 run ID in trusted CI configuration as `AURA_BASELINE_RUN`. Transfer the JSON file byte-for-byte. Its digest covers the complete canonical evaluation report, including recorded paths. The runner can use the report independently of those paths, the source database and the original baseline name.

On the runner, import the file and save the current candidate report before comparing the two IDs.

```powershell
aura import-baseline baseline.json --expected-run $env:AURA_BASELINE_RUN --db runner.db
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$saved = aura save-evaluation candidate.json --db runner.db
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$candidate = ($saved | ConvertFrom-Json).run_id
aura compare-evaluations $candidate --baseline-run $env:AURA_BASELINE_RUN --ci --db runner.db
exit $LASTEXITCODE
```

Import checks the expected digest and validates the report before writing to the database. Importing the same baseline again reuses the stored run. The existing CI check still assesses fixture comparability across environments.

### Hosted portable baseline verification

After **Tests and static analysis** passes on `main`, the same run calls **Portable baseline** on the tested commit. You can also dispatch **Portable baseline** manually on `main`. The Ubuntu job imports `ci/baseline.json` into a fresh SQLite database, evaluates all built-in fixtures and emits the comparison JSON in its log. The `aura-baseline` GitHub environment supplies the expected run ID through its `AURA_BASELINE_RUN` variable and admits deployments from the `main` branch. Pin rotation requires an environment update after reviewing the replacement export.

The job summary shows the verdict, coverage, outcome counts and both run IDs. Each run retains the full JSON in its `baseline-comparison-<attempt>` artifact for 30 days, including comparisons that report a regression or incomplete coverage.

### Merging changes to main

Open a pull request targeting `main`. The required GitHub Actions job `check` in **Tests and static analysis** runs Ruff lint and formatting checks, compiles the Python sources and tests, and runs the full pytest suite with live Docker fixtures. GitHub waits for this job to pass before allowing the merge.
