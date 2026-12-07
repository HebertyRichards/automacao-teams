"""User map (config/user-map.yml) and email resolution (BR-006, ADR-0006).

The file is read once per process. Layout: see config/user-map.example.yml.
"""

import functools
import os

import yaml

import sso


@functools.lru_cache(maxsize=None)
def load(path: str) -> dict:
    """Parsed user map. A missing file behaves as an empty map (BR-006)."""
    if not path or not os.path.exists(path):
        print(f"User map not found at {path or '(USER_MAP_PATH not set)'}; "
              "continuing with SSO only, no mentions.")
        return {}
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return data if isinstance(data, dict) else {}


def _mentions(data: dict, key: str) -> list[dict[str, str]]:
    """Entries `Display name: email`. The name is the text of the @mention."""
    items = data.get(key) or {}
    return [
        {"name": str(name), "email": str(email)}
        for name, email in items.items()
        if name and email
    ]


def sso_enabled(data: dict) -> bool:
    """The `sso` switch (BR-006, ADR-0011). Missing or empty: on."""
    value = data.get("sso")
    if value is None:
        return True
    return str(value).strip().lower() not in ("false", "no", "off", "0")


def approvers(data: dict) -> list[dict[str, str]]:
    """People @mentioned on the new PR card (BR-001)."""
    return _mentions(data, "approvers")


def reviewers(data: dict) -> list[dict[str, str]]:
    """Reviewer groups @mentioned together with the approvers (BR-001)."""
    return _mentions(data, "reviewers")


class EmailResolver:
    """GitHub login to Teams email: SSO, then `users`, then `email_domain`.

    The SSO map is fetched on the first lookup and kept for the process, so a
    route that needs no email never queries the SSO (ADR-0006). With
    `sso: false` in the user map, the SSO is never queried (ADR-0011). Logs
    name the login and the source, never the email.
    """

    def __init__(self, org: str, sso_token: str, user_map: dict):
        self._org = org
        self._sso_token = sso_token
        self._sso_on = sso_enabled(user_map)
        users = user_map.get("users") or {}
        self._users = {str(login).lower(): str(email)
                       for login, email in users.items() if login and email}
        self._domain = str(user_map.get("email_domain") or "")
        self._sso: dict[str, str] | None = None

    def _sso_map(self) -> dict[str, str]:
        if self._sso is None:
            self._sso = {}
            if not self._sso_on:
                print("SSO off in the user map (sso: false); "
                      "using the user map.")
            elif self._org and self._sso_token:
                try:
                    self._sso = sso.resolve_emails(self._org, self._sso_token)
                except Exception as exc:  # BR-006: SSO failure is not fatal
                    print(f"SSO lookup failed ({type(exc).__name__}); "
                          "using the user map.")
        return self._sso

    def email_for(self, login: str) -> str:
        key = (login or "").lower()
        if not key:
            print("No GitHub login.")
            return ""
        email = self._sso_map().get(key)
        source = "SSO"
        if not email:
            email, source = self._users.get(key, ""), "users"
        if not email and self._domain:
            email, source = f"{key}@{self._domain}", "email_domain"
        if not email:
            print(f"No email for {login}.")
            return ""
        print(f"Email for {login} resolved from {source}.")
        return email
