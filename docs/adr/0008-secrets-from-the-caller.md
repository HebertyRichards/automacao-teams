# ADR-0008: Secrets come from the caller; a token reads a private central repo

Status: Accepted, 2026-12-04. Amended by ADR-0011: no `SSO_TOKEN` secret; the App secrets live in the central repo only.

## Context

ADR-0001 said the webhook secrets live in the central repo. That is wrong for a reusable workflow: with `secrets: inherit`, the called workflow receives the secrets of the caller, not the secrets of the repo that holds the workflow. A secret saved only in the central repo is empty when a project repo calls it.

The called workflow also checks out the central repo to run its scripts and read `config/user-map.yml`. The caller's `github.token` can read only the caller. It reads the central repo when they are the same repo or when the central repo is public.

## Decision

- `TEAMS_CHANNEL_WEBHOOK`, `TEAMS_DM_WEBHOOK` and `SSO_TOKEN` are org secrets visible to the project repos, or secrets of each project repo. The stub passes them with `secrets: inherit` and declares none.
- A new optional secret, `CENTRAL_REPO_TOKEN`, reads the central repo: a fine-grained PAT or GitHub App token with `Contents: Read` on that repo only. The checkout uses it when it is set, and `github.token` otherwise.
- The checkout targets `job.workflow_repository` at `job.workflow_sha`, so the template names no repo and the caller's pin covers the code and the config.

## Consequences

- An org with a single repo needs no `CENTRAL_REPO_TOKEN`.
- A private central repo needs both `CENTRAL_REPO_TOKEN` and `Settings > Actions > Access` allowing the org's repos to call it.
- The scheduled routines run in the central repo itself, so they read the central repo's own secrets (BR-007 to BR-009).
