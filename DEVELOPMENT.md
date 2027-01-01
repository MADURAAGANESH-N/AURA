# Development

Target: Python 3.11 on Windows 11. Use the explicit `py -3.11` launcher because
the host default Python is a different version. Setup commands are in README.md.
Runtime dependencies: none. Development tools: pytest and Ruff, installed only
in the project virtual environment. Setuptools builds the package.

Checks:

```powershell
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\ruff check .
.\.venv\Scripts\ruff format --check .
```

Milestone 1: package, CLI, configuration, JSON logging, bounded static inspection,
tests and documentation. Tests use disposable fixtures, never execute inspected code.
Milestone 2 adds richer AST symbols and structured traceback analysis,
with fixtures and explicit source locations. Report each milestone before
starting the next. Sandbox execution must precede any untrusted test execution.

No Git repository existed at initialization; no commit checkpoint was created.

## Milestone 1 verification

Verified with Python 3.11.9: 7 pytest tests passed; Ruff lint and formatting
checks passed. Installed CLI smoke test (`aura inspect src`) completed successfully;
`pip check` found no broken requirements. Development tool versions installed:
pytest 9.2.0 and Ruff 0.17.8. The initial check was attempted before installation
finished and failed to find the tools; the completed installation was then tested.

Coverage includes non-execution of source, AST counts/imports, invalid syntax,
oversized files, exclusions, source encoding, traversal budgets, invalid configuration,
root validation and CLI status/output. Link-race resistance and hard parser resource
isolation are not provided or verified. No next milestone has been started.

## Milestone 2 verification

Python 3.11 virtual environment: 17 tests passed (including all seven original
tests). Ruff lint and formatting checks passed for src and tests. No dependencies
were added. Checks executed: `python -m pytest -q`, `python -m ruff check src tests`,
and `python -m ruff format --check src tests`; Ruff formatting was applied first.
New cases cover nested/async symbols, parameter order, line ranges, repository
integration, Windows frame paths, cause/context chains, incomplete/unsupported
traces, limits, and CLI JSON/status behavior.

Milestone 3 implements explicit repository/frame correlation and deterministic
investigation reports with evidence references.

## Milestone 3 verification

All 29 tests passed on the existing Python 3.11 environment. Ruff lint and formatting
checks passed. Commands: `python -m pytest -q`, `python -m ruff check src tests`,
`python -m ruff format --check src tests`; formatting was applied before final checks.
No dependencies added. Twelve new cases cover POSIX/Windows paths, root boundaries,
traversal/virtual/outside paths, ambiguous case matches, no suffix guessing, nested
symbol correlation, evidence references, partial inputs and CLI integration.

Milestone 4 implements metadata snapshots with content hashes and explicit checkout
path mappings.

## Milestone 4 verification

38 tests passed in the Python 3.11 environment. Ruff lint and format checks passed.
Commands: `python -m pytest -q`, `python -m ruff check src tests`, and
`python -m ruff format --check src tests`; lint fixes/formatting ran before verification.
Nine new cases cover byte hashes, repeated snapshot equality, JSON round trips,
tamper detection, changed-content detection, checkout-independent manifests,
invalid mapping rules, mapping overlap/boundaries and the snapshot CLI.
No dependencies added. No next milestone started.

Milestone 5 adds persisted snapshot loading with schema validation and manifest comparison.

## Milestone 5 verification

50 tests passed on the Python 3.11 environment; final Ruff lint and formatting checks
passed. Commands: `python -m pytest -q`, `python -m ruff check src tests`, and
`python -m ruff format --check src tests`. Ruff fixes/formatting ran before final
verification and resolved the initial formatting/lint findings. No dependencies added.
Twelve new cases cover change categories, partial manifests, re-signed malformed
schemas/types/paths/duplicates/digests/derived fields, malformed JSON, duplicate JSON
keys, non-finite numbers, BOM loading, CLI status, size limits and tampering.

Milestone 6 implements deterministic bounded traversal and completeness diagnostics.

## Milestone 6 verification

56 tests passed in the existing Python 3.11 environment. Final Ruff lint and format
checks passed. Commands: `python -m pytest -q`, `python -m ruff check src tests`,
`python -m ruff format --check src tests`. Initial formatting findings were resolved
before final checks. No dependencies added.
Six new tests cover differing creation order, listing overflow, exact processed-entry
boundaries, sorted child traversal, diagnostic codes, legacy snapshot compatibility,
comparison completeness reasons and invalid listing limits.

Milestone 7 adds isolated execution design contracts and environment capability checks.

## Milestone 7 verification

71 tests passed on Python 3.11.9; final Ruff lint and formatting checks passed.
Commands: `python -m pytest -q`, `python -m ruff check src tests`,
`python -m ruff format --check src tests`, and
`python -m aura capabilities --probe-daemon` in the project virtual environment.
The initial tests exposed Windows platform.system() launching a shell internally;
host detection now uses sys.platform. All tests passed after that fix.
Fifteen added cases cover policy validation, passive/missing CLI discovery,
Linux/Windows daemon responses, malformed responses, failure/timeout and CLI status.

Observed environment: Docker CLI installed, daemon probe unavailable, execution_ready
false. This does not establish whether Docker is stopped, misconfigured or inaccessible.
No dependencies added, containers run, images downloaded or services started.
Recommended next milestone: implement the isolated backend and verify its lifecycle
with benign integration fixtures once a usable local Linux engine is available.
No next milestone has been started.

## Milestone 8 initial attempt — historical blocked result

75 tests passed and 1 live integration test skipped on Python 3.11.9. Final Ruff lint
and formatting checks passed. Commands: `python -m aura capabilities --probe-daemon`,
`python -m pytest -q`, `python -m ruff check src tests`, and
`python -m ruff format --check src tests`; initial formatting findings were fixed.
Docker CLI exists, but daemon query remains unavailable. No engine startup or image
download was attempted. No dependencies added.

Created docker_backend.py and test_docker_backend.py; updated README, architecture,
development, changelog, security and sandbox design documentation.
The backend supports benign inline fixtures only. Repository staging and full
containment/timeout/resource integration verification remain unfinished. Next step
is to finish Milestone 8 against an available local Linux engine and approved image,
then implement validated disposable repository staging. No later milestone started.

## Milestone 8 completed verification

The Docker context pointed at the local Desktop Linux named pipe, but Docker Desktop
was not running. Started the installed application with a hidden window; the engine
became reachable without reinstalling Docker, changing context or altering WSL settings.
Provisioned official python:3.11-slim separately because only MongoDB was cached.
Execution uses local `python@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d`
with pulls disabled. Docker Desktop remains running and the image remains cached.

Environment: host Python 3.11.9, Docker Desktop 4.77.0, Linux Engine 29.5.3 on WSL2.
Final result: **104 tests passed, zero skipped**, including nine live Docker tests.
Ruff lint and formatting passed; `pip check` found no broken requirements. A final
`docker ps -a --filter label=aura.managed=true` returned no containers. Test-created
containers and temporary stages were removed; bounded logs/journals are retained
in pytest's temporary test directories under its normal retention policy.

Verification commands (PowerShell):

```powershell
$env:AURA_TEST_DOCKER_ENDPOINT = 'npipe:////./pipe/dockerDesktopLinuxEngine'
$env:AURA_TEST_DOCKER_IMAGE = 'python@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d'
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m ruff check src tests
.\.venv\Scripts\python -m ruff format --check src tests
.\.venv\Scripts\python -m pip check
.\.venv\Scripts\python -m aura capabilities --probe-daemon
docker --host npipe:////./pipe/dockerDesktopLinuxEngine ps -a --filter label=aura.managed=true
```

Implemented explicit allowlist staging with content verification, bounded archive
transfer, disposable writable tmpfs source copies, execute-repository CLI, container
configuration verification, minimal container environment and ownership journals.
Created staging.py, test_staging.py and test_docker_integration.py. Modified
docker_backend.py, sandbox.py, cli.py, test_docker_backend.py and the six maintained
implementation/security documentation files. No Python dependencies added.

Benign live fixtures verify repository imports, original source preservation, excluded
files/host environment, non-root UID, no-new-privileges, dropped capabilities, seccomp,
network isolation, read-only root, configured cgroup limits, actual memory/PID/tmpfs
exhaustion, elapsed timeout, output truncation, nonzero exits, CLI JSON and cleanup.
Unit tests exercise stale hashes, paths/size budgets, staging cleanup, invalid backend
settings, interruption, administration failure and failed cleanup reporting.

No environment blocker remains for this verified Python-only workflow. Limitations:
no non-Python data staging, dependency installation, artifact export, automatic crash
reconciliation or log retention quota. The trusted engine/image and stable host source
assumptions still apply; benign testing is not a hostile-code escape audit.
Recommended next milestone: recoverable execution lifecycle and controlled artifact
collection, before autonomous repair orchestration. No later milestone started.

## Milestone 9 verification

**138 tests passed, zero skipped**, including all 16 live Docker integration tests.
Final Ruff lint/format checks passed; `pip check` found no broken requirements.
The final `docker ps -a --filter label=aura.managed=true` returned no containers.
Test containers and known staging archives were removed; logs, journals, lock anchors
and selected artifacts remain in pytest-managed temporary result directories.
Host Python 3.11.9 and the existing pinned image/endpoint from Milestone 8 were used.
No Python dependencies or additional images were installed.

Commands executed:

```powershell
$env:AURA_TEST_DOCKER_ENDPOINT = 'npipe:////./pipe/dockerDesktopLinuxEngine'
$env:AURA_TEST_DOCKER_IMAGE = 'python@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d'
.\.venv\Scripts\python -m pytest -q --tb=short
.\.venv\Scripts\python -m ruff check src tests
.\.venv\Scripts\python -m ruff format --check src tests
.\.venv\Scripts\python -m pip check
docker --host npipe:////./pipe/dockerDesktopLinuxEngine ps -a --filter label=aura.managed=true
```

Initial live execution encountered a missing Docker pipe after Docker Desktop stopped;
relaunching the installed application restored it without configuration changes.
A later full run exposed a Windows journal read/replace sharing race. Atomic journal
replacement now retries transient sharing violations for at most one second; the live
status observer tolerates the same transient read condition. Final full verification
passed after these fixes. Docker remains running. No current environment blocker remains.

Created: src/aura/artifacts.py, src/aura/lifecycle.py, tests/test_artifacts.py,
tests/test_lifecycle.py, tests/test_recovery_integration.py.
Modified: docker_backend.py, staging.py, sandbox.py, cli.py, README.md,
ARCHITECTURE.md, DEVELOPMENT.md, CHANGELOG.md, docs/security.md, docs/sandbox_design.md.

New verification covers artifact path/type/size rejection, no-overwrite publication,
split export framing, independent log/transport budgets, atomic journal updates,
active leases, unknown-stage refusal, ownership mismatch, daemon failure preservation,
idempotent recovery, actual killed-owner recovery, artifact CLI, selected output on
zero/nonzero exit, and rejected missing/oversized/symlinked outputs. The existing
repository, snapshot and isolation tests remain passing.

Recovery intentionally cleans a selected run rather than resuming it. Legacy tokenless
journals, corrupt/missing journals, machine power loss and unexpected stage contents
need manual review. Artifact publication is bounded and validated, not authenticated;
host I/O failure can leave an incomplete newly created artifact directory. There is no
global cleanup daemon or aggregate log/artifact retention quota. Non-Python inputs and
dependency installation remain outside the execution interface.
Recommended next milestone: structured execution/test-result ingestion and reproducible
evaluation fixtures, using collected outputs as evidence rather than trusted claims.
No later milestone has been started.

## Milestone 10 verification

**166 tests passed, zero skipped**, including 17 live integration test functions.
The new evaluation integration test ran all five synthetic fixtures and repeated the
correct-addition fixture through the CLI, confirming equal configuration/source hashes.
Observed assessments: addition-correct=passed, addition-bug=failed,
unexpected-error=failed, all-skipped=inconclusive, empty-suite=inconclusive.
All five fixtures matched expectations (5/5); this is not a repair-success metric.

Final Ruff lint/format checks passed; `pip check` found no broken requirements. Final
Docker listing showed no AURA-managed containers. Docker was already reachable; the
existing Milestone 8 digest-pinned image was reused. No dependencies/images installed.
Host Python 3.11.9; Linux Engine 29.5.3. No current environment blocker remains.

Commands executed included targeted ingestion/evaluation tests, then:

```powershell
$env:AURA_TEST_DOCKER_ENDPOINT = 'npipe:////./pipe/dockerDesktopLinuxEngine'
$env:AURA_TEST_DOCKER_IMAGE = 'python@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d'
.\.venv\Scripts\python -m pytest -q --tb=short
.\.venv\Scripts\python -m ruff check src tests
.\.venv\Scripts\python -m ruff format --check src tests
.\.venv\Scripts\python -m pip check
docker --host npipe:////./pipe/dockerDesktopLinuxEngine ps -a --filter label=aura.managed=true
```

Created src/aura/test_results.py, src/aura/evaluation.py,
src/aura/evaluation_fixtures.py, tests/test_test_results.py, tests/test_evaluation.py,
and docs/test_result_schema.md. Modified cli.py, README.md, ARCHITECTURE.md,
DEVELOPMENT.md, CHANGELOG.md, docs/research_methodology.md and docs/security.md.
Initial lint/format findings were resolved before final checks.

New tests cover pass/fail/error/skip interpretation, empty suites, duplicate IDs/keys,
unknown schemas/outcomes, duration/message/input limits, booleans and oversized numeric
values, inconsistent execution evidence, tampered result bytes, CLI behavior, fixture
definition isolation, retained backend failures and live reproducibility. Existing
recovery/artifact/sandbox tests remain passing. Disposable fixtures/containers/stages
were cleaned; logs/journals/artifacts remain in pytest-managed result directories.

Limitations: native JSON only; no JUnit/pytest adapter, trusted-test-quality guarantee,
autonomous repair benchmark, agent comparison or persisted evaluation database.
Results distinguish internally consistent evidence from semantic truth. Synthetic
expectation matching must not be reported as patch success or root-cause accuracy.
Recommended next milestone: persisted evaluation runs and baseline comparisons before
introducing autonomous repair decisions. No later milestone has been started.

## Milestone 11 verification

The full pytest suite passed with the pinned local Docker image and Linux engine enabled (183 passed). The live evaluation test persisted and reloaded a repeated fixture run and compared it against the five-fixture baseline. Ruff lint, Ruff format verification and Python bytecode compilation passed. The first test run encountered an offline engine. Starting Docker Desktop restored the configured endpoint.

## Milestone 12 verification

The full suite passed with live Docker fixtures enabled (187 tests). Four CLI cases verified complete agreement, confirmed regression, incomplete coverage and mixed regression with incomplete coverage. Each also checked the default comparison output and exit code. Ruff lint, format verification and Python compilation passed.

## Milestone 13 verification

The full pytest suite passed with live Docker fixtures enabled (192 tests). The transfer test removed the source database, rejected an incorrect pin before creating the destination database, imported the baseline twice and detected a candidate regression. Additional cases rejected malformed or invalid input even when its digest matched. Ruff lint, formatting verification and Python compilation passed.

## Milestone 14 verification

GitHub Actions run 53124225598, job 164506168656, completed successfully on ubuntu-22.04 at dad4658384b1a05f5f8e8f063145218e69861f9d. The comparison recorded five unchanged matches, complete coverage and zero regressions. The same PowerShell driver passed locally and rejected an incorrect pin. The live Docker pytest suite passed all 192 tests. Ruff lint, Ruff formatting, compileall and actionlint passed.
