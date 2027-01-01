# Isolated execution backend — Milestones 7–9

Implemented: resource-policy validation, execution request/result dataclasses,
an IsolatedBackend protocol, and passive/read-only environment capability checks.
Milestone 7 supplied no adapter. Milestone 8 implements inline fixture and explicitly
selected Python repository execution via DockerFixtureBackend.

The proposed first adapter targets Linux containers with a locally provisioned,
digest-pinned image. Provisioning is separate from execution: no automatic image
pulls, package downloads, daemon startup, or service configuration changes.

Execution lifecycle and design requirements:

1. Verify a local engine and required isolation controls; reject remote contexts.
2. Stage an allowlisted disposable repository copy. Reject links/reparse points and
   omit credentials, environment files and unrelated host data. Never mount a host
   home directory, original repository, Docker socket or credential store.
3. Create a container with network disabled, read-only root filesystem, non-root
   user, dropped capabilities, no-new-privileges, limited writable temporary storage,
   private namespaces and enforced CPU, memory, process and disk limits.
4. Run a structured argument vector with a minimal environment and no shell parsing.
   A host watchdog must enforce elapsed time and terminate the entire container.
5. Stream bounded stdout/stderr to retained logs; report truncation, timeout, exit
   status and resource failures distinctly. Copy out only allowlisted artifacts.
6. Remove the owned container and disposable workspace in a finally path; record
   cleanup failure and retain enough ownership metadata for crash recovery.

ExecutionPolicy caps defaults for a small laptop: 60 seconds, 512 MB, one CPU,
64 processes, 1 MB output, one attempt. Validation is not enforcement. Network,
host mounts and privilege escalation are not configurable escape hatches.
The request/result records are design contracts, not a public execution endpoint.
Repository snapshots are validated and file hashes checked by the staging layer.

Capability discovery searches the trusted host PATH. Optional `--probe-daemon`
runs only `docker version --format ...` with shell=False and a ten-second timeout.
It uses the active Docker context and can contact its configured endpoint; it
does not verify context locality or alter that context. Raw daemon errors and
endpoint configuration are not emitted. Captured output is checked after completion;
the probe is for a trusted installed CLI, not a hard-bounded untrusted process.

Generic capability readiness remains false: CLI discovery and a reachable Linux daemon do not
prove resource enforcement, network isolation, secret exclusion or cleanup safety.
Before enabling execution, integration tests must demonstrate those controls with
benign fixtures, including timeout, output overflow, interruption and cleanup failure.
Containers share an engine kernel; stronger VM isolation may be required by the
threat model. No hostile-code containment claim is made at this design milestone.

## Milestone 8 implementation and verification

DockerFixtureBackend supports explicit `python -c` fixtures and staged Python files.
It requires an explicit local Unix/named-pipe endpoint and an
already-local digest-pinned image. It never pulls images or mounts host directories.
Images declaring volumes are rejected. Image configuration is trusted: use an approved
minimal Python image with no secrets baked into its environment or filesystem.
For inline fixtures snapshot_id is caller metadata. Repository execution validates
the supplied snapshot and binds the journal to its digest. Only an explicit allowlist
of regular, non-hardlinked `.py` files is read. Source bytes must match their snapshot
hashes. Hidden paths, links/reparse points, traversal and credential filenames are
rejected. Limits: 256 files, 1 MB/file, 8 MB total. A context-owned temporary ZIP is
streamed over stdin and extracted into /tmp/work, never mounted from the host.
The container uses a cleared environment with fixed PATH/HOME and isolated Python.

Implemented create/start/inspect/remove lifecycle: non-root user, network none,
read-only root, dropped capabilities, no-new-privileges, CPU/memory/swap/process
limits, 32 MiB writable tmpfs plus 8 MiB /dev/shm, disabled daemon logs, bounded retained output and
wall-clock watchdog. Every owned container receives a unique name; finally attempts
forced removal, stops the attachment process and retains the bounded fixture log.
Cleanup failure is returned for completed attempts. Administrative exceptions propagate
after cleanup is attempted. Per-run JSON ownership journals record container name,
endpoint, image, snapshot ID, status and cleanup outcome. Milestone 9 adds explicit
recovery for journals left incomplete after abrupt termination.
No retries are supported. No host-command fallback exists.

The unavailable engine was traced to Docker Desktop not running. Starting the installed
application restored the named pipe; no reinstall or global context change was needed.
Official python:3.11-slim was provisioned separately and execution pinned to
sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d.
Live benign fixtures passed for non-root execution, no-new-privileges, dropped
capabilities, seccomp, absent network interfaces/routes, read-only root, host secret
exclusion, imports from staged files, cgroup limits, memory exhaustion, PID exhaustion,
tmpfs exhaustion, timeout, output overflow, nonzero exit and cleanup. Failure injection
tests cover interruption, cleanup failure and refused isolation configurations.

Tests opt in via AURA_TEST_DOCKER_ENDPOINT and AURA_TEST_DOCKER_IMAGE. The execution
watchdog begins at attachment and does not include staging/administration; admin calls
have separate 15-second timeouts. Images must already contain their dependencies.
Only Python sources are staged; package installers, arbitrary shell commands and non-Python
input data files are not supported. No hostile-code escape audit was
performed. The filesystem/daemon/image are trusted prerequisites, not claims established
by the content hashes or generic capability report.

Docker controls reference: https://docs.docker.com/reference/cli/docker/container/run/
and tmpfs semantics: https://docs.docker.com/engine/storage/tmpfs/.

## Milestone 9 lifecycle and collection

Journal schema 1 adds an unpredictable owner token paired with a Docker ownership label.
The journal is written before staging or container creation, then updated at creating,
starting, running and terminal phases. An OS-backed lease spans staging, execution,
publication and cleanup; it is automatically released on process death. Staging now
uses `<run>.stage/sources.zip` alongside the journal so recovery can derive the exact
owned location without trusting arbitrary filesystem paths. Ordinary completion removes
the stage; interrupted runs are handled by `recover-run JOURNAL --endpoint ... --image ...`.

Recovery queries the exact name, validates the full container ID/name/image/owner label,
then removes by ID. It refuses live leases and ownership mismatches. Repeated recovery
is harmless. Daemon failure leaves recovery evidence intact. Only known stage files
are deleted; no recursive sweep is used. Legacy tokenless journals are unsupported.
Logs are flushed incrementally; journal updates use fsync and atomic replace. Recovery
does not resurrect missing output, resume execution, or guarantee durability after
power loss. Temporary journal files from crashes can require manual cleanup.

Artifact requests are an explicit list of up to 16 relative text-like output paths,
with 64 KiB per file and 256 KiB aggregate decoded bytes. A separate child interpreter
runs the staged script when collection is enabled. A supervisor then reads selected
regular files and sends a bounded JSON/base64 envelope over the existing output channel.
The host splits logs and export data with separate budgets, validates the untrusted
envelope, and writes to a new owned artifact directory without overwriting anything.
Collector failures, malformed envelopes and limits produce artifact_error; CLI success
requires both successful execution/cleanup and no artifact_error. A nonzero script can
still yield diagnostics, but it is never reported as successful execution.

Timeout/resource termination may prevent artifact collection. Container descendants
can interfere with output framing; this fails validation rather than granting broader
host writes. Artifact contents are not authenticated or trusted. No executable outputs,
directory globs, arbitrary host paths, background recovery daemon or log retention policy
are implemented in this milestone.
