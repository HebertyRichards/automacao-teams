"""GitHub login to email through the org SAML SSO (BR-006, ADR-0006).

With SAML SSO, each GitHub user is linked to an external identity, the
email or UPN from the IdP. The GraphQL API exposes that link at
`organization.samlIdentityProvider.externalIdentities`.

Needs a token that sees the org SAML identities: the installation token of
the read-only GitHub App, `Members: read` (automatic mode, ADR-0011). The
default Actions GITHUB_TOKEN cannot see them.
"""

import requests

GRAPHQL = "https://api.github.com/graphql"

_QUERY = """
query($org: String!, $cursor: String) {
  organization(login: $org) {
    samlIdentityProvider {
      externalIdentities(first: 100, after: $cursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          user { login }
          samlIdentity { nameId }
        }
      }
    }
  }
}
"""


def resolve_emails(org: str, token: str) -> dict[str, str]:
    """`{login: email}` from the SSO. Empty without org, token or IdP."""
    if not org or not token:
        return {}

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    emails: dict[str, str] = {}
    cursor: str | None = None

    while True:
        resp = requests.post(
            GRAPHQL,
            headers=headers,
            json={"query": _QUERY, "variables": {"org": org, "cursor": cursor}},
            timeout=20,
        )
        resp.raise_for_status()
        payload = resp.json()

        if payload.get("errors"):
            msgs = "; ".join(e.get("message", "") for e in payload["errors"])
            raise RuntimeError(f"SSO query (GraphQL) failed: {msgs}")

        org_data = (payload.get("data") or {}).get("organization") or {}
        idp = org_data.get("samlIdentityProvider")
        if not idp:
            # BR-006: GitHub returns null for all three causes alike.
            print(f"No SAML IdP visible for org {org}: no SAML SSO on the org, "
                  "SAML set at the enterprise level, or a token that cannot "
                  "see it. Using the user map.")
            return {}

        conn = idp.get("externalIdentities") or {}
        for node in conn.get("nodes") or []:
            login = ((node.get("user") or {}).get("login") or "").lower()
            name_id = (node.get("samlIdentity") or {}).get("nameId") or ""
            if login and name_id:
                emails[login] = name_id

        page = conn.get("pageInfo") or {}
        if not page.get("hasNextPage"):
            break
        cursor = page.get("endCursor")

    return emails
