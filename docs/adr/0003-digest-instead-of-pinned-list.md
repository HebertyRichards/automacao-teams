# ADR-0003: Stateless digest instead of the pinned list

Status: Accepted, 2026-12-04

## Context

The pinned list is a single message updated in place. To work it needs a third Power Automate flow (with a condition and an HTTP response), a PAT that can write repo variables (`GH_VARS_TOKEN`) and the `TEAMS_PR_MESSAGE_ID` variable in every repo. Without the PAT, each event posts a new list and the channel fills up. It is also rebuilt on every PR opened or closed and on a daily cron per repo, and the `/github` command requires every `issue_comment` to start a job.

## Decision

Remove the pinned list, `TEAMS_LIST_WEBHOOK`, `GH_VARS_TOKEN`, `TEAMS_PR_MESSAGE_ID` and the `/github` command. In their place, a scheduled digest in the central repo posts a new card in the channel with the open PRs of all repos in the registry (BR-007). Nothing is stored between runs.

## Consequences

- The channel gets one card per digest run instead of one message that updates itself. The default schedule (three times a week) limits the volume.
- The only PAT with write permission in the project goes away.
- The digest uses the existing channel flow; Power Automate now has two flows (channel and DM), plus an optional one for deploy.
- Whoever wants the list on demand runs the digest with `workflow_dispatch`.
