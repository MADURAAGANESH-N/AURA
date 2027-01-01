# Changelog

## Unreleased — Milestone 10

- Added bounded native JSON test-result ingestion and execution-evidence assessment.
- Added derived case counts and strict schema, ID, duration and digest checks.
- Added five versioned, reproducible synthetic evaluation fixtures and sequential runner.
- Added ingest-results and evaluate-fixtures CLI commands.
- Kept empty/skipped/missing-evidence results inconclusive and failed runs in metrics.
- No dependencies added; see DEVELOPMENT.md for final verification results.

## Unreleased — Milestone 9

- Added atomic ownership journals, OS run leases and journal-scoped recover-run CLI.
- Added safe, idempotent recovery of owned containers and known staging archives.
- Added incremental bounded logs and deterministic recoverable staging locations.
- Added allowlisted, bounded artifact collection with independent host validation.
- Added artifact metadata/errors to execution results and journals.
- Added malformed-output, ownership, active-run and actual process-crash tests.
- 138 tests passed, including 16 live Docker tests; final Ruff/dependency checks passed.
- Fixed transient Windows journal sharing races with bounded retry.
- No dependencies added; no AURA-managed containers remained after verification.

## Unreleased — Milestone 8

- Added experimental mount-free Docker backend for benign inline Python fixtures.
- Added explicit endpoint/image validation, container limits, output cap and cleanup.
- Restored local Docker availability by starting installed Docker Desktop.
- Added bounded allowlist staging with snapshot hash verification and stdin transfer.
- Added execute-repository CLI, isolation configuration checks and ownership journals.
- Verified benign live isolation, resource limits, timeout, output caps and cleanup.
- Added staging/failure-path/integration tests; see DEVELOPMENT.md for final results.

## Unreleased — Milestone 7

- Added validated execution policy and backend design contracts (no adapter).
- Added passive capability discovery and optional timeout-limited Docker probe.
- Added capability CLI and isolated execution lifecycle design documentation.
- No dependencies installed and no containers or services started.

## Unreleased — Milestone 6

- Added deterministic directory ordering and bounded per-directory enumeration.
- Added listing-budget CLI options and structured scan issue codes.
- Added comparison completeness reasons and legacy scan-setting compatibility.
- Corrected POSIX symlink skipping precedence in the existing link guard.
- All 56 tests and final Ruff checks passed; no dependencies added.

## Unreleased — Milestone 5

- Added bounded validated snapshot loading and `validate-snapshot` CLI.
- Added `compare-snapshots` with sorted added/changed/missing/unchanged manifests.
- Added strict shape, digest, path and derived-evidence consistency checks.
- Flagged partial scans and different scan configurations in comparisons.
- All 50 tests and final Ruff checks passed; no dependencies added.

## Unreleased — Milestone 4

- Added per-file content hashes, portable parsed-file manifest hashes and scan settings.
- Added canonical metadata snapshot envelopes and digest verification.
- Added explicit checkout path mappings with validation and overlap ambiguity.
- Investigation schema advanced to 2; snapshot schema starts at 1.
- All 38 tests and Ruff checks passed; no dependencies added.

## Unreleased — Milestone 3

- Added exact lexical repository/frame correlation and containing symbol evidence.
- Added schema-versioned investigation reports and `aura investigate` CLI.
- Preserved ambiguous/unmatched frames and propagated scan/parser diagnostics.
- Added twelve cases; all 29 tests and Ruff checks passed; no dependencies added.

## Unreleased — Milestone 2

- Added source-located lexical class/function symbols and parameter names.
- Added bounded traceback-file CLI and structured frame/exception/chain parsing.
- Added ten test cases; all 17 tests and Ruff checks pass.
- Documented supported traceback formats and analysis limitations.

## 0.1.0 — Milestone 1

- Added Python 3.11 package and CLI with JSON outputs and logs.
- Added bounded static AST inspection, exclusions and per-file diagnostics.
- Added configuration validation, regression tests and architecture/security docs.
- No autonomous repair, LLM integration or sandbox execution yet.

## Milestone 11

Added validated SQLite evaluation history, explicit named baselines and fixture-level comparisons with evidence availability and coverage reporting.

## Milestone 12

Added an opt-in CI verdict to stored evaluation comparisons. A confirmed regression takes precedence over missing evidence elsewhere in the run.

## Milestone 13

Added portable named baseline export and pinned import. A fresh runner can verify the exported file against a separately configured run ID and use the imported report directly in CI comparisons.

## Milestone 14

Added and exercised a manually dispatched hosted baseline check using an environment-scoped run ID and a five-fixture portable baseline.
