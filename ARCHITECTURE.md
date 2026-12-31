# Architecture

Implemented flow: CLI -> validated ScanConfig -> repository inspector -> ScanReport.
Dataclasses provide structured outputs, with JSON serialization at the CLI boundary.
Logging configuration is owned by the CLI; inspection can be used as a library.
The inspector uses iterative traversal, bounded reads and Python AST parsing.
Results and directory traversal are sorted. Oversized directory listings stop the scan.

Future modules will separate API, core orchestration, agents, LLM adapters,
engineering tools, database, evaluation and reporting.
These layers are not implemented yet. LangGraph begins with the agent milestone;
FastAPI, SQLite and model dependencies will be introduced only when needed.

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
