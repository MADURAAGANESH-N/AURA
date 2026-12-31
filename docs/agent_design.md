# Agent design (planned)

No AI agents are implemented in Milestone 1.

Repository Agent will supply repository facts; Investigation Agent will collect
failure evidence; Root Cause Agent will rank hypotheses; Repair Agent will propose
patches; Test Agent will propose regression tests; Review Agent will review changes;
Verification Agent will assess deterministic test and analysis results.

Each will require structured inputs/outputs, restricted tool permissions, logging,
error handling and unit tests. LangGraph will orchestrate bounded sequential runs.
Only sandbox tools may execute repository code. Model output cannot certify a fix.
