# Research methodology (planned)

No repair benchmark or agent evaluation is implemented yet.
Record repository revision, fixture identity, Python/tool versions, model identity,
configuration, seed where supported, prompts, tool results and timing for each run.
Use reproducible isolated bug fixtures and independent regression checks.

Measure root cause accuracy against labeled causes, reproduction rate, verified patch
success, regression rate, repair attempts, elapsed repair time and token consumption.
Define denominators and timeouts before experiments; preserve failed runs.
Compare single-agent and multi-agent workflows on identical fixtures and budgets.
Current unit tests establish tool behavior only, not repair effectiveness.
