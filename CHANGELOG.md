# Changelog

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
