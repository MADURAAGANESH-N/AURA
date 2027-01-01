# Architecture

Implemented flow: CLI -> validated ScanConfig -> repository inspector -> ScanReport.
Dataclasses provide structured outputs, with JSON serialization at the CLI boundary.
Logging configuration is owned by the CLI; inspection can be used as a library.
The inspector uses iterative traversal, bounded reads and Python AST parsing.
Results and directory traversal are sorted. Oversized directory listings stop the scan.

The evaluation store uses Python's standard-library SQLite driver to persist runs
and named baselines. API, agent orchestration and model adapters are planned for
later milestones.

The current implementation uses argparse to avoid a runtime CLI dependency.
Repository execution is available only through the explicit Docker backend. No host
repository imports/execution, patching or deployment is implemented.

Milestone 2 adds an iterative lexical symbol extractor to repository reports and a
separate pure-text traceback parser. Both return dataclasses. The traceback CLI
uses bounded binary reads and explicit UTF-8 decoding. These tools report source
locations and observed exceptions; they do not infer root causes or resolve frame paths.

Milestone 3 composes ScanReport and TracebackReport in a pure investigation layer.
Path matching is lexical and uses an index of already-inspected files. FrameEvidence
preserves original frames, matching status and containing symbols. Findings reference
evidence IDs; the schema-versioned report retains both inputs and their diagnostics.
The CLI owns file reads and serialization. Correlation performs no additional I/O.

Milestone 4 hashes the same bounded bytes used for AST parsing. Repository manifests
identify successfully parsed Python files; scan configuration is serialized separately.
Explicit PathMapping objects transform absolute traceback prefixes into repository
relative paths before index lookup; overlapping rules are never resolved by guessing.
The snapshots module serializes report dataclasses into a versioned canonical JSON
payload and digest envelope. It performs no filesystem writes and adds no dependencies.

Milestone 5 adds snapshot_loading: bounded UTF-8 JSON loading, strict dataclass
shape validation, manifest validation and recomputation of derived investigation
fields. Comparison validates both inputs and compares path-to-hash maps without
accessing archived repository roots. The current schema's analysis rules are used
for derived-field validation; future schema changes require explicit version support.

Milestone 6 separates processed-entry and per-directory enumeration budgets. A
bounded listing is fully collected before sorting; overflow stops traversal without
processing a nondeterministic prefix. Sorted child paths are pushed in reverse order
onto the iterative stack. Diagnostic codes remain string-valued issue fields, so
legacy report shapes remain compatible. Scan settings record the traversal revision;
the loader explicitly accepts legacy and current settings.

Milestone 7 introduces sandbox policy/request/result contracts and an IsolatedBackend
protocol. Capability checks are separate from execution authorization: a reachable
daemon is insufficient. The detailed
lifecycle and verification requirements are in docs/sandbox_design.md.

Milestone 8 adds docker_backend.DockerFixtureBackend and staging.stage_repository.
The staging context validates the snapshot, reads explicitly selected regular files,
checks their hashes, and creates a bounded ZIP in a newly owned temporary directory.
The backend verifies local endpoint, image and container settings, starts a mount-free
container, and streams the archive over stdin. A trusted bootstrap creates a writable
copy in tmpfs and invokes the selected Python entrypoint inside the container.
Reader/writer threads support bounded output and input transfer; a watchdog enforces
elapsed execution time. Finally removes the owned container and the context removes
staging; retained logs and JSON ownership records describe results. The CLI exposes
execute-repository with explicit image/endpoint/file selection. Generic capability
discovery remains conservative because it lacks those per-run inputs.

Milestone 9 adds lifecycle.RunRecord/RunLease for atomically updated ownership journals
and OS process locks. Repository stages live beside the journal in a deterministic,
run-specific directory, created only after the initial journal exists. Recovery is
explicit and idempotent: acquire the lease, query one named container, verify ownership,
remove by ID, clean only known staging files, then update the journal. It never resumes
code and does not sweep other runs or old journals.

artifacts.ArtifactStream separates ordinary logs from a bounded final export envelope.
When exports are requested, a container supervisor executes the staged entrypoint in
a child Python process, then collects the requested regular files. Host parsing treats
the entire envelope as untrusted, validates it before publishing, and writes exclusively
to a new per-run artifact directory. No Docker cp/tar extraction or host mounts are used.
ExecutionResult adds artifacts and artifact_error; previous fields remain unchanged.

Milestone 10 adds test_results as a pure bounded JSON parser plus evidence assessment
layer, independent of Docker. It derives summary counts and compares exact content
hashes with an explicitly supplied run journal; journal paths are never followed.
evaluation_fixtures defines versioned synthetic source/expectation specifications.
evaluation materializes and snapshots them, invokes the existing isolated backend
sequentially, then ingests the collected results. Stable fixture/configuration hashes
are separate from variable timing/run identifiers. The fixture suite is tool evaluation,
not an AI agent or repair orchestrator.

### Evaluation persistence

The evaluation store commits validated reports to local SQLite storage. The canonical report digest identifies each run and is checked when the report is loaded. Baseline names reference stored IDs. Comparisons join records by fixture identity and report added and missing fixtures separately.
