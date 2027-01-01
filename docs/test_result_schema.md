# Structured test results — schema 1

AURA currently accepts its native JSON format only. It does not infer results from
console text or accept pytest/JUnit XML directly. Convert producer output explicitly
or use the built-in standard-library fixture runner. No new dependency is required.

```json
{
  "schema_version": 1,
  "producer": "example-runner/1",
  "cases": [
    {
      "id": "tests.test_addition",
      "outcome": "passed",
      "duration_seconds": 0.01,
      "message": ""
    }
  ]
}
```

All fields shown are required; extra fields are rejected. Outcome is exactly one of
`passed`, `failed`, `error`, `skipped`. IDs must be unique nonempty strings of at most
256 characters with no ASCII control characters. Producer length is 1–128 characters;
messages are strings of at most 4096 characters. Durations are finite nonnegative
numbers up to 86400 seconds, never booleans. At most 1000 cases and 65536 input bytes
are accepted. UTF-8 with an optional BOM is supported; duplicate keys, malformed JSON,
non-finite numbers and unsupported schema versions are rejected.

Counts and summed case durations are derived from validated cases. They are reported
test data, not independent wall-clock measurements. Input SHA-256 identifies the exact
bytes, so whitespace or BOM changes also change the digest.

## Assessment

`ingest-results FILE --journal RUN.json` loads only those two explicitly named files.
It validates the relevant execution-journal fields and compares result size/digest
against collected artifact metadata without following any stored artifact path.

- A case failure/error produces reported_outcome=failed; otherwise at least one passing
  case produces passed; no cases or only skipped cases produces inconclusive.
- Assessment is passed only with a matching artifact, completed execution, zero exit,
  successful cleanup and no collection error.
- Assessment is failed only with matching evidence and a nonzero exit consistent with
  reported failures/errors.
- Missing evidence, unmatched bytes, execution limits/errors, incomplete cleanup,
  collection errors or inconsistent exit codes produce inconclusive.
- Empty/all-skipped reports stay inconclusive even with a clean zero exit.

CLI exit codes: 0 assessed pass, 1 malformed/unreadable input, 2 failed or inconclusive.
A result can be syntactically valid without being assessed as passing. Without a
journal the command reports validated counts but always gives inconclusive assessment.

Digest binding proves only internal consistency. A caller able to fabricate both a
journal and artifact can fabricate claims; this is not cryptographic authentication.
Even a genuine repository test can be ineffective or dishonest. Do not use an assessed
pass alone as proof of a correct repair, meaningful coverage or absence of regressions.
