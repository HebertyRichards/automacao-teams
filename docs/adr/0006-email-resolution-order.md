# ADR-0006: SSO before the manual map in email resolution

Status: Accepted, 2026-12-04. Amended by ADR-0011: source of the SSO token and the `sso` switch.

## Context

A DM needs the person's Teams email, and GitHub only gives the login. There are three sources: the org SAML SSO (GraphQL `externalIdentities`), the `users` map in `config/user-map.yml` and the `email_domain` convention. The current code gives priority to the SSO, but the comment in `user-map.yml` says the manual map wins.

## Decision

Order: SSO, then `users`, then `email_domain`. A login the SSO does not know, or every login when `SSO_TOKEN` is not set, falls back to `users`. The SSO is queried only when the route needs a person's email (a DM, or the author on the new PR card), once per run. An SSO failure is logged and the script continues with the manual map.

The SSO wins because it reflects the IdP. A forgotten entry in `users` would send the DM to the old address of someone who changed email.

## Consequences

- Whoever needs to override the SSO for a specific login cannot do it through `users`. If that comes up, it becomes a new ADR with its own exception key.
- The template ships no `config/user-map.yml`, only the example, so no installation inherits a comment that contradicts this order.
- `config/user-map.example.yml` states this order at the top, so whoever installs the template reads it before filling in `users`.
- `SSO_TOKEN` only needs read access to org members. It exposes the login and email map of everyone, so it must never have code scope.
