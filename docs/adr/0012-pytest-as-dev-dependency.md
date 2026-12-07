# ADR-0012: pytest as a development dependency, run by hand

Status: Accepted, 2026-12-07

## Context

Validation has been manual: a test PR, the channel and the DM in Teams, the flow run history (AGENTS.md). A change that breaks a rule of BR-001 to BR-012 shows up only on a real PR or build. Most of those rules live in the Python code and can be checked offline with fake HTTP answers.

ADR-0005 asks for an ADR before any new dependency. The workflows and the Jenkinsfile install `requirements.txt`, so a test dependency there would cost every job a download it never uses. ADR-0002 forbids work in the project repos that sends no message.

## Decision

- `pytest` is the test runner. It goes into `requirements-dev.txt`, which includes `requirements.txt`. `requirements.txt` does not change.
- The tests live in `tests/`, with `pytest.ini` at the root putting `src` on the import path. They run offline: a fixture replaces `requests.get` and `requests.post`, and a test that reaches an unregistered URL fails.
- No other test library. The clock is fixed by patching `routines._now` or passing `now`; HTTP answers are fakes in the tests or JSON files under `tests/fixtures/`.
- No workflow runs the tests for now. They run by hand before a PR, as `py_compile` and `actionlint` do. A workflow for them needs a new ADR; if it comes, it runs only in the central repo, on PRs that touch `src/`, `config/*.example.yml` or `tests/`, never from a stub (ADR-0002).

## Consequences

- The definition of done in AGENTS.md adds "pytest passes".
- The job `if:` filters and the concurrency groups (BR-013, BR-014) are GitHub expressions; pytest does not cover them. actionlint and a real PR keep validating them.
- The manual check on a real PR stays: pytest fakes GitHub and Power Automate, so it cannot see a wrong permission, a flow that answers 202 and fails later, or a guest that gets no DM.
