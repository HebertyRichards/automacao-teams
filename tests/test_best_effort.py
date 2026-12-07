"""Best-effort delivery: BR-012. A notification error never breaks a PR event;
a routine or deploy that cannot post exits 1; the log never holds a URL."""

import requests

from conftest import API, CHANNEL, DM, GITHUB_TOKEN, NOW, card_text, iso, pr, user

HEAD = "b" * 40


def _closed_event(event, user_map):
    user_map({"users": {"jane": "jane@example.com"}})
    event("pull_request", {"action": "closed",
                           "pull_request": pr(merged=True), "sender": user()})


def test_br012_failed_channel_post_on_pr_event_exits_0(
        http, webhooks, event, user_map, out, run_main):
    user_map({})
    event("pull_request", {"action": "opened", "pull_request": pr(),
                           "sender": user()})
    http.add("POST", CHANNEL, status=500)
    assert run_main() == 0
    assert "Teams POST failed: HTTP 500" in out.text()


def test_br012_connection_error_logs_class_only(
        http, webhooks, event, user_map, out, run_main):
    user_map({})
    event("pull_request", {"action": "opened", "pull_request": pr(),
                           "sender": user()})
    http.add("POST", CHANNEL, error=requests.ConnectionError("boom"))
    assert run_main() == 0
    assert "Teams POST failed: ConnectionError" in out.text()


def test_br012_failed_dm_posts_error_card_to_channel(
        http, webhooks, event, user_map, out, run_main):
    _closed_event(event, user_map)
    http.add("POST", DM, status=500)
    assert run_main() == 0
    cards = http.cards(CHANNEL)
    assert len(cards) == 1
    text = card_text(cards[0])
    assert "Teams notification failed" in text
    assert "jane" in text and "#1" in text and "org/repo" in text
    assert "jane@example.com" not in text


def test_br012_failed_error_card_is_only_logged(
        http, webhooks, event, user_map, out, run_main):
    _closed_event(event, user_map)
    http.add("POST", DM, status=500)
    http.add("POST", CHANNEL, status=500)
    assert run_main() == 0
    assert len(http.posts(CHANNEL)) == 1  # no error card about the error card
    assert len(http.posts(DM)) == 1
    assert "Error card not posted" in out.text()


def test_br012_exception_in_pr_event_exits_0(
        http, webhooks, event, user_map, out, run_main):
    user_map({})
    event("pull_request", {"action": "closed"})  # no pull_request: invalid
    assert run_main() == 0
    assert "Notification aborted" in out.text()
    assert http.posts() == []


def test_br012_routine_with_failed_channel_card_exits_1(
        http, env, clock, out, run_main):
    env(NOTIFY_MODE="digest", GITHUB_TOKEN=GITHUB_TOKEN,
        GITHUB_REPOSITORY="org/repo", TEAMS_CHANNEL_WEBHOOK=CHANNEL)
    http.add("GET", f"{API}/repos/org/repo/pulls", [pr(created_at=NOW)])
    http.add("POST", CHANNEL, status=500)
    assert run_main() == 1
    assert "NOT posted" in out.text()


def test_br012_routine_with_posted_card_exits_0(http, env, clock, run_main):
    env(NOTIFY_MODE="digest", GITHUB_TOKEN=GITHUB_TOKEN,
        GITHUB_REPOSITORY="org/repo", TEAMS_CHANNEL_WEBHOOK=CHANNEL)
    http.add("GET", f"{API}/repos/org/repo/pulls", [pr(created_at=NOW)])
    assert run_main() == 0
    assert len(http.cards(CHANNEL)) == 1


def test_br012_routine_with_all_repos_failed_exits_1(
        http, env, clock, out, run_main):
    env(NOTIFY_MODE="digest", GITHUB_TOKEN=GITHUB_TOKEN,
        GITHUB_REPOSITORY="org/repo", TEAMS_CHANNEL_WEBHOOK=CHANNEL)
    http.add("GET", f"{API}/repos/org/repo/pulls", status=500)
    assert run_main() == 1
    assert http.posts() == []
    assert "Every repo failed" in out.text()


def test_br012_failed_deploy_card_exits_1(http, env, out, run_main):
    env(NOTIFY_MODE="deploy", GITHUB_REPOSITORY="org/repo",
        TEAMS_CHANNEL_WEBHOOK=CHANNEL, DEPLOY_STATUS="failure",
        GIT_COMMIT=HEAD, BUILD_URL="https://jenkins.example.com/job/my-app/1/")
    http.add("POST", CHANNEL, status=500)
    assert run_main() == 1
    assert "Teams POST failed: HTTP 500" in out.text()


def test_br012_deploy_exception_exits_1(http, env, out, run_main):
    env(NOTIFY_MODE="deploy", GITHUB_REPOSITORY="org/repo",
        TEAMS_CHANNEL_WEBHOOK=CHANNEL, GITHUB_TOKEN=GITHUB_TOKEN,
        GIT_COMMIT=HEAD, GIT_PREVIOUS_SUCCESSFUL_COMMIT="a" * 40)
    http.add("GET", f"{API}/repos/org/repo/compare/{'a' * 40}...{HEAD}",
             status=500)
    assert run_main() == 1
    assert "Deploy notification aborted" in out.text()
    assert http.posts() == []
