# Research methodology

Milestone 10 implements reproducible synthetic tool evaluation. No autonomous repair
benchmark or agent comparison is implemented yet.
Record repository revision, fixture identity, Python/tool versions, model identity,
configuration, seed where supported, prompts, tool results and timing for each run.
Use reproducible isolated bug fixtures and independent regression checks.

Measure root cause accuracy against labeled causes, reproduction rate, verified patch
success, regression rate, repair attempts, elapsed repair time and token consumption.
Define denominators and timeouts before experiments; preserve failed runs.
Compare single-agent and multi-agent workflows on identical fixtures and budgets.
Current unit/integration tests and fixture evaluation establish tool behavior only,
not repair effectiveness.

## Implemented evaluation protocol

Five versioned fixtures cover a correct implementation, a seeded assertion failure,
unexpected exception, skipped-only suite and empty suite. Their Python source and
expected case outcomes are part of the fixture hash. Runner changes also change that
hash; increment fixture/evaluation revisions when changing semantics. No random input
is used in this suite. Run one container at a time with the same pinned image and
ExecutionPolicy (15-second execution limit, remaining resource defaults).

Each run records fixture ID/revision/hash, source manifest hash, image, policy and
configuration hash, host Python version, elapsed time, raw execution result and
validated ingestion assessment. Collected logs/artifacts/journals retain raw evidence.
Temporary source roots are disposable; fixture specifications regenerate their bytes.
Configuration identity excludes temporary paths and timing but includes runner/source
identity, image and limits. The image digest identifies the container runtime contents.

The implemented metric is expectation-match rate = fixtures whose exact case outcomes,
exit code and evidence checks match expectations / all requested fixtures. Backend
errors, missing/malformed artifacts and mismatches remain unsuccessful records; none
are removed from the denominator. Empty/all-skipped cases are expected to be
inconclusive and can therefore correctly match a fixture expectation without claiming
any passing tests. Durations are observations, not stable snapshot identity fields.

These five fixtures are deliberately small. They do not measure bug localization,
patch success, regression rate, repair latency, token use or generalization. Independent
held-out benchmarks, repeated trials and richer producer adapters remain future
work. Test-generated messages/outcomes and hashes are evidence,
not proof of test quality or semantic correctness.

### Baseline comparisons

Interpret a regression as a change from meeting a fixture expectation to missing it. Review the per-fixture evidence and the partial flag before interpreting summary counts. Unavailable evidence and differing configurations have separate classifications. Elapsed-time differences describe individual observations.
