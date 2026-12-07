# ADR-0009: One workflow for the scheduled routines

Status: Accepted, 2026-12-04. Amended by ADR-0011: `REPOS_READ_TOKEN` is the token of the manual mode; the App token wins.

## Context

The digest (BR-007), the daily routine (BR-008) and the weekly metrics (BR-009) run on a schedule, once per organization, in the central repo (ADR-0001, ADR-0002). They read the open and closed PRs of every repo in the registry, which the central repo's `github.token` cannot do. GitHub runs `schedule` in UTC and ignores time zones.

## Decision

- One workflow, `.github/workflows/routines.yml`, with three crons and `workflow_dispatch` with a `routine` input. Each run starts one job.
- The job picks the routine from the trigger: the `routine` input on `workflow_dispatch`, the exact cron string on `schedule`. An unknown trigger fails the job. The script receives it as `NOTIFY_MODE`.
- The crons are written in UTC. The registry `timezone` sets business days and week bounds, never the crons.
- One fixed concurrency group per routine, without `cancel-in-progress`. ADR-0004 asked for one group per workflow; with three routines in one workflow, the group is per routine so a slow routine never holds back another.
- A new secret, `REPOS_READ_TOKEN`: a fine-grained PAT or GitHub App token with `Pull requests: Read` and `Issues: Read` (timeline) on every repo in the registry. Without it, the job uses `github.token`, which reads only the central repo.
- Without `config/repos.yml`, the routines read only the repo running them, with no base branch, so the metrics skip it.

## Consequences

- Changing a cron means changing its string in two places of the same file: `on.schedule` and the step that picks the routine.
- A single-repo org needs neither the registry nor `REPOS_READ_TOKEN`.
- A manual run and a scheduled run of the same routine use different group names, so they can overlap. Nothing is stored between runs (ADR-0003), so the overlap only doubles a card.
- A routine exits with an error when every repo failed or its channel card was not posted (BR-012).
