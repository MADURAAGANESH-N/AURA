# Security boundary

Milestone 8 supports explicitly selected snapshot-validated Python repository files
inside a local Linux Docker container. Benign integration tests verify non-root UID,
network isolation, read-only root, no-new-privileges, dropped capabilities, seccomp,
cgroup limits, bounded writable storage, timeout/output handling and cleanup.
Approved images, the local daemon and the host staging environment remain trusted.
No host repository mounts or inherited host environment values reach executed code.
Selected source can contain secrets; filename filtering is not secret detection.
Staging assumes a stable host repository: hashes bind the transferred bytes, but
concurrent hostile filesystem mutation is not a supported threat model.
Containers share the engine kernel. Testing is not a proof against kernel escapes.
Abrupt host crashes can leave owned containers or staging files; journals aid manual
recovery, but automated reconciliation and log retention quotas are not implemented.

Milestone 7 capability discovery does not certify isolation. The optional Docker
probe executes a trusted PATH-resolved administration CLI and may contact the active
context's endpoint. It does not run repository code. Explicit execution separately
checks the local endpoint, pinned image and container settings.

Milestone 6 caps each directory listing at a configured entry count plus one probe.
Overflow stops the scan before processing that directory. These limits bound work
counts and buffering, not execution time or whole-process memory. Sorting assumes
a stable filesystem; link replacement races and concurrent changes remain possible.
Excluded directories are intentional scope exclusions, not proof of repository-wide
coverage. Scan issue codes and comparison reasons expose incomplete coverage.

Milestone 5 reads only explicitly supplied snapshot files with a configurable byte
limit. JSON is data, never executable serialization. Duplicate keys and non-finite
numbers are rejected; schema and internal consistency are checked. Stored paths
are never opened. Byte limits and recursion error handling are not hard CPU/memory
isolation. Valid signatures are not provided: an author can fabricate a consistent
snapshot. Manifest absence is not proof of file deletion.

Milestone 4 hashes bytes already read; hashes provide content identification and
envelope consistency, not authentication. An editor can change both payload and hash.
Mapping rules are lexical and never open source or destination paths. Snapshots
retain paths, messages and metadata; they do not redact secrets or archive source.
Partial manifests omit unparsed files and are not whole-repository integrity checks.

Milestone 3 correlates frame paths against already-inspected paths without opening
them. Traversal and outside-root paths are unmatched, not followed. Reports embed
the repository/traceback metadata and inherit their confidentiality limitations.
Matching is lexical, not a filesystem identity or revision guarantee; input source
can change between the original exception and inspection.

Milestone 2 parses traceback text without opening any frame paths or executing
source. Traceback reports include exception messages and paths, which may contain
secrets; no automatic redaction is provided. Symbol reports include parameter names.
The traceback CLI limits input bytes; the library parser limits input characters.

Milestone 1 reads source files and parses ASTs; it never imports or executes them.
It skips symlinks and Windows reparse points, excludes common generated directories,
and limits bytes per file and total directory entries. It does not read file contents
into reports, but paths/import names/parser diagnostics may expose repository details.
Keep reports local when source is sensitive.

Static analysis itself is not a security sandbox. Concurrent path replacement can race filesystem
checks. AST parsing has no hard CPU/memory limit, and deeply nested or malicious
inputs may exhaust resources. Inspect only trusted, stable local repositories in
this milestone. Entry budgets bound work counts, not wall-clock time. Network paths
are not blocked. File diagnostics and link skips produce partial-result status.

Before executing untrusted code, add disposable copies/worktrees inside a properly
isolated environment with CPU, memory and time limits, network disabled by default,
no host secrets or credentials, limited retries, retained logs and cleanup.
Host subprocess execution alone is not isolation. Production deployment is out of scope.
