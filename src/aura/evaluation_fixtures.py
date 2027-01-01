"""Versioned synthetic fixtures, run only through the isolated backend."""

from dataclasses import dataclass

RUNNER = """import json, time, unittest
import checks
cases = []
for name in sorted(n for n in vars(checks) if n.startswith('test_')):
    started = time.perf_counter()
    outcome, message = 'passed', ''
    try:
        getattr(checks, name)()
    except unittest.SkipTest as exc:
        outcome, message = 'skipped', str(exc)
    except AssertionError as exc:
        outcome, message = 'failed', str(exc)
    except Exception as exc:
        outcome, message = 'error', type(exc).__name__ + ': ' + str(exc)
    cases.append({'id': name, 'outcome': outcome,
        'duration_seconds': time.perf_counter() - started, 'message': message[:4096]})
with open('test-results.json', 'w', encoding='utf-8') as output:
    json.dump({'schema_version': 1, 'producer': 'aura-fixture-runner/1', 'cases': cases}, output)
raise SystemExit(1 if any(c['outcome'] in ('failed', 'error') for c in cases) else 0)
"""


@dataclass(frozen=True)
class EvaluationFixture:
    id: str
    revision: int
    subject: str
    checks: str
    expected: dict[str, str]

    def sources(self) -> dict[str, str]:
        return {"subject.py": self.subject, "checks.py": self.checks, "run_tests.py": RUNNER}


FIXTURES = {
    fixture.id: fixture
    for fixture in [
        EvaluationFixture(
            "addition-correct",
            1,
            "def add(a, b): return a + b\n",
            "from subject import add\ndef test_addition(): assert add(2, 3) == 5\n",
            {"test_addition": "passed"},
        ),
        EvaluationFixture(
            "addition-bug",
            1,
            "def add(a, b): return a - b\n",
            "from subject import add\ndef test_addition(): assert add(2, 3) == 5\n",
            {"test_addition": "failed"},
        ),
        EvaluationFixture(
            "unexpected-error",
            1,
            "def divide(a, b): return a / b\n",
            "from subject import divide\ndef test_division(): divide(1, 0)\n",
            {"test_division": "error"},
        ),
        EvaluationFixture(
            "all-skipped",
            1,
            "",
            'import unittest\ndef test_optional(): raise unittest.SkipTest("optional fixture")\n',
            {"test_optional": "skipped"},
        ),
        EvaluationFixture("empty-suite", 1, "", "# No test functions are defined.\n", {}),
    ]
}
