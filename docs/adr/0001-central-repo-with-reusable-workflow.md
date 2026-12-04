# ADR-0001: Central repo with reusable workflow

Status: Accepted, 2026-12-04

## Context

The current README tells each repo that wants notifications to copy `src/`, `config/` and the workflow. Each copy evolves on its own, with its own cron and its own secrets. Fixing a bug means repeating the fix in every repo.

## Decision

The organization creates a central repo from this template. The central repo has:

- the reusable workflow for PR events (`on: workflow_call`);
- the scheduled workflows (digest, daily routine, metrics), which are not reusable and run only there;
- `src/`, `config/user-map.yml` and `config/repos.yml`.

Each project repo has only a stub that declares the events and calls the central repo workflow, pinned by SHA, with `secrets: inherit`. The reusable workflow checks out its own repo (`job.workflow_repository`) at its own SHA (`job.workflow_sha`), not the default branch, so the caller's pin also covers the code.

An org with a single repo uses the central repo as its own caller.

## Consequences

- Changing a rule is one PR in the central repo. Callers change only when they update the pin.
- The registry `config/repos.yml` becomes the official list of repos served by the scheduled routines.
- A private central repo can only be called by repos in the same org that have access enabled in `Settings > Actions > Access`.
- The webhook secrets come from the caller, not the central repo. Superseded in this point by ADR-0008.
