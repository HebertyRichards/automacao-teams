"""PR event routes end to end (BR-001 to BR-005).

BR-001 new PR card in the channel, BR-002 review requested, BR-003 review
submitted, BR-004 PR comment, BR-005 PR closed. Each rule has accept and
refuse cases; run one rule with `pytest -k br003`.
"""

import pytest
import requests
from conftest import API, APP_TOKEN, CHANNEL, DM, GRAPHQL, card_text, pr, user

MEMBERS = f"{API}/orgs/org/teams/qa/members"

USERS = {
    "jane": "jane@example.com",
    "john": "john@example.com",
    "ana": "ana@example.com",
    "bob": "bob@example.com",
}


@pytest.fixture(autouse=True)
def _setup(webhooks, user_map):
    """Both flows set; a user map with emails for the test logins and no SSO."""
    user_map({"sso": False, "users": USERS})


def _pr_event(event, action, payload_pr=None, **extra):
    event("pull_request", {"action": action,
                           "pull_request": payload_pr or pr(), **extra})


# --- BR-001 --------------------------------------------------------------------

def test_br001_opened_posts_one_card_with_mentions(event, user_map, http,
                                                   run_main):
    user_map({"sso": False, "users": USERS,
              "approvers": {"John Smith": "john@example.com"},
              "reviewers": {"QA Team": "qa@example.com"}})
    _pr_event(event, "opened")
    assert run_main() == 0
    [card] = http.cards(CHANNEL)
    text = card_text(card)
    assert "Add login page" in text
    assert "jane" in text
    assert "feature/login → main" in text
    assert "<at>John Smith</at>" in text and "<at>QA Team</at>" in text
    emails = {e["mentioned"]["id"] for e in card["msteams"]["entities"]}
    assert emails == {"john@example.com", "qa@example.com"}
    assert http.dms() == []


def test_br001_author_is_not_mentioned(event, user_map, http, run_main):
    user_map({"sso": False, "users": USERS,
              "approvers": {"Jane Doe": "JANE@example.com",
                            "John Smith": "john@example.com"}})
    _pr_event(event, "opened")
    run_main()
    [card] = http.cards(CHANNEL)
    names = {e["mentioned"]["name"] for e in card["msteams"]["entities"]}
    assert names == {"John Smith"}
    assert "<at>Jane Doe</at>" not in card_text(card)


@pytest.mark.parametrize("action", ["reopened", "ready_for_review"])
def test_br001_reopened_and_ready_for_review_post(action, event, http,
                                                  run_main):
    _pr_event(event, action)
    run_main()
    assert len(http.cards(CHANNEL)) == 1


@pytest.mark.parametrize("action", ["opened", "reopened", "ready_for_review"])
def test_br001_draft_posts_nothing(action, event, http, run_main, out):
    _pr_event(event, action, pr(draft=True))
    assert run_main() == 0
    assert http.posts() == []
    assert "Draft PR" in out.text()


def test_br001_no_mentions_makes_no_email_lookup(event, user_map, env, http,
                                                 run_main):
    # SSO on and token set, but nothing to mention: no GraphQL call.
    user_map({"users": USERS})
    env(SSO_TOKEN=APP_TOKEN, GITHUB_ORG="org")
    _pr_event(event, "opened")
    run_main()
    assert len(http.cards(CHANNEL)) == 1
    assert http.posts(GRAPHQL) == []


# --- BR-002 --------------------------------------------------------------------

def test_br002_user_review_request_dms_the_reviewer(event, http, run_main):
    _pr_event(event, "review_requested", requested_reviewer=user("john"),
              sender=user("jane"))
    run_main()
    [(email, card)] = http.dms()
    assert email == "john@example.com"
    assert "jane requested your review" in card_text(card)
    assert http.cards(CHANNEL) == []


def test_br002_team_request_dms_members_except_author_and_bots(
        event, env, user_map, http, run_main):
    user_map({"sso": False, "email_domain": "example.com"})
    env(SSO_TOKEN=APP_TOKEN, GITHUB_ORG="org")
    http.add("GET", MEMBERS, [user("john"), user("jane"), user("ana"),
                              user("ci-helper", "Bot"),
                              user("dependabot[bot]")])
    _pr_event(event, "review_requested", requested_team={"slug": "qa"},
              sender=user("jane"))
    assert run_main() == 0
    assert http.gets(MEMBERS)  # paged: the last page is empty
    recipients = sorted(email for email, _ in http.dms())
    assert recipients == ["ana@example.com", "john@example.com"]


def test_br002_team_without_sso_token_sends_nothing(event, user_map, http,
                                                    run_main, out):
    _pr_event(event, "review_requested", requested_team={"slug": "qa"})
    assert run_main() == 0
    assert http.dms() == []
    assert http.gets(API) == []
    assert "SSO_TOKEN not set" in out.text()


def test_br002_team_members_error_sends_nothing(event, env, http, run_main,
                                                out):
    env(SSO_TOKEN=APP_TOKEN, GITHUB_ORG="org")
    http.add("GET", MEMBERS, {"message": "boom"}, status=500)
    _pr_event(event, "review_requested", requested_team={"slug": "qa"})
    assert run_main() == 0
    assert http.dms() == []
    assert "not listed" in out.text()


# --- BR-003 --------------------------------------------------------------------

def _review(event, state, payload_pr=None):
    event("pull_request_review", {
        "action": "submitted", "pull_request": payload_pr or pr(),
        "review": {"state": state, "user": user("john")}})


def test_br003_approved_dms_the_author(event, http, run_main):
    _review(event, "approved")
    run_main()
    [(email, card)] = http.dms()
    assert email == "jane@example.com"
    assert "approved" in card_text(card)


def test_br003_changes_requested_dms_the_author(event, http, run_main):
    _review(event, "changes_requested")
    run_main()
    [(email, card)] = http.dms()
    assert email == "jane@example.com"
    assert "requested changes" in card_text(card)


@pytest.mark.parametrize("state", ["commented", "dismissed"])
def test_br003_other_states_send_nothing(state, event, http, run_main):
    _review(event, state)
    run_main()
    assert http.dms() == []


# --- BR-004 --------------------------------------------------------------------

COMMENT_URL = "https://github.com/org/repo/pull/1#discussion_r1"


def _comment(by="john", body="Please rename this", kind="User"):
    return {"html_url": COMMENT_URL, "body": body, "user": user(by, kind)}


def _code_comment(event, **kw):
    event("pull_request_review_comment", {
        "action": "created", "pull_request": pr(), "comment": _comment(**kw)})


def _issue_comment(event, is_pr=True, **kw):
    issue = {"number": 1, "title": "Add login page",
             "html_url": "https://github.com/org/repo/pull/1",
             "user": user("jane")}
    if is_pr:
        issue["pull_request"] = {"url": f"{API}/repos/org/repo/pulls/1"}
    event("issue_comment", {"action": "created", "issue": issue,
                            "comment": _comment(**kw),
                            "repository": {"full_name": "org/repo"}})


@pytest.mark.parametrize("route", ["code", "conversation"])
def test_br004_comment_dms_the_author_with_link(route, event, http, run_main):
    (_code_comment if route == "code" else _issue_comment)(event)
    run_main()
    [(email, card)] = http.dms()
    assert email == "jane@example.com"
    text = card_text(card)
    assert "john commented on your PR" in text
    assert "Please rename this" in text
    assert COMMENT_URL in text


def test_br004_long_comment_is_cut_at_200_characters(event, http, run_main):
    _code_comment(event, body="x" * 250)
    run_main()
    [(_, card)] = http.dms()
    text = card_text(card)
    assert "x" * 200 + "…" in text
    assert "x" * 201 not in text


def test_br004_comment_of_exactly_200_characters_is_not_cut(event, http,
                                                            run_main):
    _issue_comment(event, body="y" * 200)
    run_main()
    [(_, card)] = http.dms()
    assert "y" * 200 in card_text(card)
    assert "…" not in card_text(card)


@pytest.mark.parametrize("route", ["code", "conversation"])
def test_br004_comment_by_the_author_sends_nothing(route, event, http,
                                                   run_main):
    (_code_comment if route == "code" else _issue_comment)(event, by="jane")
    run_main()
    assert http.dms() == []


@pytest.mark.parametrize("route", ["code", "conversation"])
@pytest.mark.parametrize("login,kind", [("ci-helper", "Bot"),
                                        ("dependabot[bot]", "User")])
def test_br004_comment_by_a_bot_sends_nothing(route, login, kind, event,
                                              http, run_main):
    (_code_comment if route == "code" else _issue_comment)(
        event, by=login, kind=kind)
    run_main()
    assert http.dms() == []


def test_br004_comment_on_an_issue_that_is_not_a_pr_sends_nothing(
        event, http, run_main):
    _issue_comment(event, is_pr=False)
    run_main()
    assert http.dms() == []


# --- BR-005 --------------------------------------------------------------------

def _closed(event, merged, closer="john"):
    _pr_event(event, "closed", pr(merged=merged, head="feature/login",
                                  base="main"), sender=user(closer))


def test_br005_merged_dms_the_author_with_both_branches(event, http,
                                                        run_main):
    _closed(event, merged=True)
    run_main()
    [(email, card)] = http.dms()
    assert email == "jane@example.com"
    text = card_text(card)
    assert "merged" in text
    assert "feature/login → main" in text


def test_br005_closed_without_merge_dms_the_author(event, http, run_main):
    _closed(event, merged=False)
    run_main()
    [(email, card)] = http.dms()
    assert email == "jane@example.com"
    text = card_text(card)
    assert "closed without merge" in text
    assert "feature/login → main" in text
    assert "was merged" not in text


@pytest.mark.parametrize("merged", [True, False])
def test_br005_author_closing_own_pr_still_gets_the_dm(merged, event, http,
                                                       run_main):
    _closed(event, merged=merged, closer="jane")
    run_main()
    assert [email for email, _ in http.dms()] == ["jane@example.com"]


def test_br005_failed_dm_post_logs_and_exits_zero(event, http, run_main,
                                                  out):
    http.add("POST", DM, error=requests.ConnectionError())
    _closed(event, merged=True)
    assert run_main() == 0
    assert "failed" in out.text()
