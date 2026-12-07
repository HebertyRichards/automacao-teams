# ADR-0010: A read-only GitHub App feeds the SSO token; a switch turns the SSO off

Status: Superseded by ADR-0011, 2026-12-07

## Context

The email lookup (BR-006) and the team members of a review request (BR-002) need a token that reads the org. ADR-0006 asked for read access to org members only, and `src/sso.py` asked for `admin:org`. The GitHub GraphQL reference settles it: `Organization.samlIdentityProvider` is visible to org owners, to the classic personal access tokens of org owners with `read:org` or `admin:org`, and to a GitHub App installation token with read or write access to members.

So a classic PAT of a regular member does not see the SAML identities, and a classic PAT of an owner stays valid until someone revokes it. A leaked long-lived token is the risk to avoid. A GitHub App installation token lives at most one hour and `actions/create-github-app-token` revokes it at the end of the job.

The SAML identities exist only when the org has SAML SSO, which needs GitHub Enterprise Cloud. When SAML is set at the enterprise level instead of the org, `organization.samlIdentityProvider` is empty.

Some installations have an org-wide `SSO_TOKEN` they cannot delete and still want the emails from `config/user-map.yml` alone.

## Decision

- The source of the SSO token is a GitHub App created by an org owner, with one permission: `Members: read`. No write permission, no repository permission. Its client id and private key are secrets with the same visibility as `SSO_TOKEN` in ADR-0008: `TEAMS_APP_CLIENT_ID` and `TEAMS_APP_PRIVATE_KEY`.
- A step of the existing job creates the installation token with `actions/create-github-app-token`, pinned by SHA, asking only `permission-members: read`. The step does not stop the job when it fails (BR-012). It adds no job (BR-013).
- The script keeps reading `SSO_TOKEN`. The workflow fills it with the App token, or with the `SSO_TOKEN` secret when no App is set. That secret stays supported: a classic PAT of an org owner, `read:org` only, authorized for the org SSO.
- Neither the App nor the token covers `CENTRAL_REPO_TOKEN` or `REPOS_READ_TOKEN`. Those keep ADR-0008 and ADR-0009.
- `config/user-map.yml` gets a top-level `sso` key, `true` by default. With `sso: false`, the email lookup never queries the SSO and resolves from `users`, then `email_domain`. The switch does not touch the team members lookup of BR-002, which reads teams, not SAML identities.

## Consequences

- An org without an owner willing to create the App, or without SAML SSO, resolves emails from `config/user-map.yml` only. Nothing breaks.
- With SAML set at the enterprise level, the org query returns no IdP and the script falls back to the user map. The log must name the possible causes, not claim the org has no IdP.
- ADR-0006 keeps its order (SSO, then `users`, then `email_domain`); `sso: false` removes the first step for the whole installation. A per-login override is still out of scope.
- Whether `Members: read` is enough to list the members of a team (BR-002) is not stated by the REST reference. If it is not, a team review request is logged and skipped (BR-012).
