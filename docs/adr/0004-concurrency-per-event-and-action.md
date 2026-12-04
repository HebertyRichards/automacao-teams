# ADR-0004: Concurrency per repo, event and action

Status: Accepted, 2026-12-04

## Context

The current workflow uses one concurrency group per repo for all events, without canceling the running run. The reason was to serialize writes to the pinned list variable. But GitHub keeps a single pending run per group: a third run cancels the one that was waiting. When a PR leaves draft, `ready_for_review` and `review_requested` arrive together, and one of them can be dropped.

## Decision

The events job uses the group `teams-<repo>-<event>-<action>`, with `cancel-in-progress: false`. The scheduled routines use one fixed group per workflow.

## Consequences

- Different events run in parallel. This is safe only because nothing is stored between runs (ADR-0003).
- Two identical actions in quick succession (two `review_requested` in a row) still share the same group. A third one inside the window can be dropped; the risk is accepted.
