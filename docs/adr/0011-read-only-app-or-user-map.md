# ADR-0011: A read-only GitHub App in the central repo; the user map stays the manual mode

Status: Accepted, 2026-12-07. Supersedes ADR-0010.

## Context

Two things need a token that reads more than the repo running the job:

- The email lookup (BR-006) and the team members of a review request (BR-002) read the org. The GitHub GraphQL reference says `Organization.samlIdentityProvider` is visible to org owners, to the classic personal access tokens of org owners, and to a GitHub App installation token with read or write access to members. A regular member's PAT does not see the SAML identities.
- The scheduled routines (BR-007 to BR-009) read the open and closed PRs of every repo in the registry. ADR-0009 gave them `REPOS_READ_TOKEN`, a PAT that someone must renew when it expires.

A GitHub App has no fixed token. An installation token lives at most one hour and is created from the App client id and private key; `actions/create-github-app-token` creates it in a job step and revokes it at the end of the job. The private key does not expire. The default `github.token` cannot read org members, so it cannot replace the App.

The SAML identities exist only when the org has SAML SSO (GitHub Enterprise Cloud) set on the org itself. With SAML set at the enterprise level, `organization.samlIdentityProvider` is empty.

## Decision

Two modes. The installation picks one by the secrets it creates.

**Automatic mode, the GitHub App.**

- An org owner creates a GitHub App and installs it on the org. Permissions, all read: `Members` (SAML identities, team members), `Pull requests` and `Issues` (routines, timeline). No write permission.
- Its client id and private key are secrets of the central repo only, `TEAMS_APP_CLIENT_ID` and `TEAMS_APP_PRIVATE_KEY`. They are not org secrets and are not given to project repos. When the central repo is also the only caller, they are secrets of that repo.
- A step of the existing job creates the installation token with `actions/create-github-app-token`, pinned by SHA, asking only those three read permissions. The step does not stop the job when it fails (BR-012) and adds no job (BR-013).
- The script reads the token as `SSO_TOKEN` and, in the routines, as `GITHUB_TOKEN`. `SSO_TOKEN` is only the name of the environment variable, not a secret.

**Manual mode, the user map.**

- No App. Emails come from `users`, then `email_domain`, in `config/user-map.yml`.
- The routines read the registry with `REPOS_READ_TOKEN`, a PAT of an org member authorized for the org SSO, as in ADR-0009.

**The `sso` switch.** `config/user-map.yml` gets a top-level `sso` key, `true` by default. With `sso: false`, the email lookup never queries the SSO, even with the App set; the App token still reads the routines and the team members.

## Consequences

- ADR-0010 is replaced. Its owner PAT as `SSO_TOKEN` is dropped, the App also reads the routines, and its secrets live in the central repo only.
- ADR-0008 named `SSO_TOKEN` an org secret visible to the project repos. That line is replaced: there is no `SSO_TOKEN` secret, and the App secrets live only in the central repo.
- ADR-0009 made `REPOS_READ_TOKEN` the token of the routines. It is now the token of the manual mode only; the App token wins when both exist.
- The reusable workflow runs with the caller's secrets (ADR-0008). A PR event in a project repo gets no App secrets, so its DMs resolve from `config/user-map.yml` and a review requested from a team is logged and skipped. The SSO serves the routines and the PR events of the central repo itself.
- An org without an owner willing to create the App, or without SAML SSO on the org, uses the manual mode. Nothing breaks.
- With SAML set at the enterprise level, the org query returns no IdP and the script falls back to the user map. The log names the possible causes.
- Whether `Members: read` is enough to list the members of a team is not stated by the REST reference. If it is not, a team review request is logged and skipped (BR-012).
