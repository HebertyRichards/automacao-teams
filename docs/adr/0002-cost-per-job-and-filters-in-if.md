# ADR-0002: Cost measured in jobs; filters in the job `if:`

Status: Accepted, 2026-12-04

## Context

GitHub bills each job rounded up to whole minutes. The notification jobs last 7 to 12 seconds, so each job costs 1 minute, and optimizing duration does not change the bill. In the current workflow, every conversation comment on a PR, every "commented" review and every bot comment starts a job that ends without sending anything, because the filter is inside the Python code.

## Decision

- Every filter that can be expressed with the event payload (draft, bot author, commenter equal to author, review state, issue or PR, action) goes in the job `if:`. A skipped job is not billed.
- A PR event starts at most one job.
- The stub declares in `on:` only the events that have a rule in the PRD. `issue_comment` stays for BR-004, and its `if:` lets through only a comment on a PR by a human who is not the author.
- No workflow called by the project repos has `schedule`. A scheduled routine runs once, in the central repo (ADR-0001).
- The script repeats the filters as a safeguard, but the `if:` decides the cost.

## Consequences

- The `if:` gets long. Each condition carries a comment with the BR it implements.
- Changing a filter means changing the workflow and the script together.
- The monthly cost becomes proportional to the number of messages sent, plus one job per scheduled routine.
