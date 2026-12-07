"""Email resolution (BR-006): SSO, then `users`, then `email_domain`.

Covers the order, the once-per-run SSO query, the `sso` switch, the
fallbacks on SSO errors and the refusals (no source, no user map).
"""

import pytest
import requests
from conftest import APP_TOKEN, CHANNEL, GRAPHQL, card_text, pr, user

import mapping
from mapping import EmailResolver


def idp(*pairs: tuple[str, str]) -> dict:
    nodes = [{"user": {"login": login}, "samlIdentity": {"nameId": email}}
             for login, email in pairs]
    return {"data": {"organization": {"samlIdentityProvider": {
        "externalIdentities": {
            "pageInfo": {"hasNextPage": False, "endCursor": None},
            "nodes": nodes}}}}}


def resolver(user_map: dict | None = None) -> EmailResolver:
    return EmailResolver("org", APP_TOKEN, user_map or {})


# --- order ---------------------------------------------------------------------

def test_br006_sso_wins_over_users(http):
    http.add("POST", GRAPHQL, idp(("jane", "jane.sso@example.com")))
    r = resolver({"users": {"jane": "jane.users@example.com"}})
    assert r.email_for("jane") == "jane.sso@example.com"


def test_br006_login_match_ignores_case(http):
    http.add("POST", GRAPHQL, idp(("Jane", "jane.sso@example.com")))
    assert resolver().email_for("JANE") == "jane.sso@example.com"


def test_br006_login_missing_in_sso_falls_back_to_users(http):
    http.add("POST", GRAPHQL, idp(("john", "john.sso@example.com")))
    r = resolver({"users": {"jane": "jane.users@example.com"}})
    assert r.email_for("jane") == "jane.users@example.com"


def test_br006_missing_in_both_uses_email_domain(http):
    http.add("POST", GRAPHQL, idp())
    r = resolver({"users": {"john": "john@example.com"},
                  "email_domain": "example.com"})
    assert r.email_for("Jane") == "jane@example.com"


def test_br006_users_wins_over_email_domain(http):
    http.add("POST", GRAPHQL, idp())
    r = resolver({"users": {"jane": "jane.users@example.com"},
                  "email_domain": "example.com"})
    assert r.email_for("jane") == "jane.users@example.com"


def test_br006_sso_is_posted_once_for_two_lookups(http):
    http.add("POST", GRAPHQL, idp(("jane", "jane.sso@example.com"),
                                  ("john", "john.sso@example.com")))
    r = resolver()
    assert r.email_for("jane") == "jane.sso@example.com"
    assert r.email_for("john") == "john.sso@example.com"
    assert len(http.posts(GRAPHQL)) == 1


def test_br006_sso_is_posted_once_per_run_end_to_end(
        webhooks, env, user_map, event, http, run_main):
    # Author lookup (to leave them out) plus the mention list: one query.
    env(SSO_TOKEN=APP_TOKEN, GITHUB_ORG="org")
    user_map({"approvers": {"John": "john@example.com"}})
    http.add("POST", GRAPHQL, idp(("jane", "jane.sso@example.com")))
    event("pull_request", {"action": "opened", "pull_request": pr()})
    run_main()
    assert len(http.posts(GRAPHQL)) == 1
    assert len(http.cards(CHANNEL)) == 1


def test_br006_sso_receives_org_and_bearer_token(http):
    http.add("POST", GRAPHQL, idp())
    resolver().email_for("jane")
    [call] = http.posts(GRAPHQL)
    assert call.headers["Authorization"] == f"Bearer {APP_TOKEN}"
    assert call.json["variables"]["org"] == "org"


# --- when SSO is queried -------------------------------------------------------

def test_br006_no_sso_call_when_no_email_is_needed(http):
    resolver({"users": {"jane": "jane@example.com"}})
    assert http.posts(GRAPHQL) == []


def test_br006_no_sso_call_for_new_pr_without_mentions(
        webhooks, env, user_map, event, http, run_main):
    env(SSO_TOKEN=APP_TOKEN, GITHUB_ORG="org")
    user_map({"users": {"jane": "jane@example.com"}})
    event("pull_request", {"action": "opened", "pull_request": pr()})
    run_main()
    assert http.posts(GRAPHQL) == []
    assert len(http.cards(CHANNEL)) == 1


def test_br006_no_sso_call_without_token(http):
    r = EmailResolver("org", "", {"users": {"jane": "jane@example.com"}})
    assert r.email_for("jane") == "jane@example.com"
    assert http.posts(GRAPHQL) == []


# --- the `sso` switch ----------------------------------------------------------

def test_br006_sso_false_makes_no_graphql_post(http, out):
    r = resolver({"sso": False, "users": {"jane": "jane.users@example.com"}})
    assert r.email_for("jane") == "jane.users@example.com"
    assert http.posts(GRAPHQL) == []
    assert "SSO off" in out.text()


@pytest.mark.parametrize("value", ["off", "no", False, "false", "0"])
def test_br006_off_values_turn_sso_off(value, http):
    data = {"sso": value, "users": {"jane": "jane@example.com"}}
    assert mapping.sso_enabled(data) is False
    assert resolver(data).email_for("jane") == "jane@example.com"
    assert http.posts(GRAPHQL) == []


@pytest.mark.parametrize("data", [{}, {"sso": None}, {"sso": True},
                                  {"sso": "on"}])
def test_br006_missing_or_on_sso_key_keeps_sso_on(data, http):
    assert mapping.sso_enabled(data) is True
    http.add("POST", GRAPHQL, idp(("jane", "jane.sso@example.com")))
    assert resolver(data).email_for("jane") == "jane.sso@example.com"
    assert len(http.posts(GRAPHQL)) == 1


# --- refusals and fallbacks ----------------------------------------------------

def test_br006_no_source_skips_the_dm_and_names_the_login(
        webhooks, user_map, event, http, run_main, out):
    user_map({"sso": False})
    event("pull_request", {"action": "closed",
                           "pull_request": pr(merged=True),
                           "sender": user("john")})
    assert run_main() == 0
    assert http.dms() == []
    log = out.text()
    assert "No email for jane" in log
    assert "DM to jane skipped" in log


def test_br006_no_source_returns_empty(http):
    http.add("POST", GRAPHQL, idp())
    assert resolver().email_for("jane") == ""


def test_br006_sso_http_error_falls_back_to_users(http, out):
    http.add("POST", GRAPHQL, {"message": "boom"}, status=500)
    r = resolver({"users": {"jane": "jane.users@example.com"}})
    assert r.email_for("jane") == "jane.users@example.com"
    assert "SSO lookup failed" in out.text()


def test_br006_sso_connection_error_falls_back_to_users(http):
    http.add("POST", GRAPHQL, error=requests.ConnectionError())
    r = resolver({"users": {"jane": "jane.users@example.com"}})
    assert r.email_for("jane") == "jane.users@example.com"


def test_br006_graphql_errors_fall_back_to_users(http, out):
    http.add("POST", GRAPHQL, {"errors": [{"message": "forbidden"}]})
    r = resolver({"users": {"jane": "jane.users@example.com"}})
    assert r.email_for("jane") == "jane.users@example.com"
    assert "SSO lookup failed" in out.text()


def test_br006_sso_error_keeps_the_job_exit_zero(
        webhooks, env, user_map, event, http, run_main):
    env(SSO_TOKEN=APP_TOKEN, GITHUB_ORG="org")
    user_map({"users": {"jane": "jane@example.com"}})
    http.add("POST", GRAPHQL, {"message": "boom"}, status=500)
    event("pull_request", {"action": "closed",
                           "pull_request": pr(merged=True)})
    assert run_main() == 0
    assert [email for email, _ in http.dms()] == ["jane@example.com"]


def test_br006_no_saml_idp_falls_back_to_users(http, out):
    http.add("POST", GRAPHQL,
             {"data": {"organization": {"samlIdentityProvider": None}}})
    r = resolver({"users": {"jane": "jane.users@example.com"}})
    assert r.email_for("jane") == "jane.users@example.com"
    assert "No SAML IdP visible" in out.text()


def test_br006_missing_user_map_is_logged_and_no_mentions(
        webhooks, env, event, http, run_main, out):
    # Relative path: an absolute tmp path could hold an @ and trip the log check.
    env(USER_MAP_PATH="missing.yml")
    event("pull_request", {"action": "opened", "pull_request": pr()})
    assert run_main() == 0
    [card] = http.cards(CHANNEL)
    assert "msteams" not in card
    assert "<at>" not in card_text(card)
    assert "User map not found" in out.text()
