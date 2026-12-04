# ADR-0005: Python without a build step

Status: Accepted, 2026-12-04

## Context

The code is already Python 3.12 with Pydantic validating the GitHub payload. The same code runs in Actions and on the Jenkins agent, which usually has Python available. Rewriting in another language does not reduce the cost, which depends on the number of jobs (ADR-0002).

## Decision

Keep Python 3.12, running `python src/main.py` directly, without packaging. Dependencies: `requests`, `pydantic`, `pydantic-settings`, `PyYAML`. The workflow uses the pip cache of `actions/setup-python`. A new dependency needs an ADR.

## Consequences

- The Jenkins agent needs Python 3.12 and `pip`.
- Without a build, a type error shows up only at run time. `python -m py_compile src/*.py` is the minimum check before opening a PR.
