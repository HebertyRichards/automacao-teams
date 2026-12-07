"""Deploy card from Jenkins: BR-010 (commit range, flow choice) and BR-011
(failed build card, aborted build)."""

from conftest import API, CHANNEL, DEPLOY, GITHUB_TOKEN, card_text

HEAD = "b" * 40
BASE = "a" * 40
BUILD = "https://jenkins.example.com/job/my-app/1/"


def _commit(sha: str, message: str = "Fix login", login: str = "jane") -> dict:
    return {"sha": sha, "html_url": f"https://github.com/org/repo/commit/{sha}",
            "commit": {"message": message},
            "author": {"login": login, "type": "User"}}


def _deploy_env(env, **extra) -> None:
    values = dict(NOTIFY_MODE="deploy", GITHUB_REPOSITORY="org/repo",
                  GITHUB_TOKEN=GITHUB_TOKEN, TEAMS_CHANNEL_WEBHOOK=CHANNEL,
                  DEPLOY_PROJECT="my-app", DEPLOY_ENV="production",
                  BUILD_URL=BUILD)
    values.update(extra)
    env(**values)


def _compare(base: str, head: str) -> str:
    return f"{API}/repos/org/repo/compare/{base}...{head}"


# --- BR-010 -------------------------------------------------------------------

def test_br010_range_uses_jenkins_commits(http, env, run_main):
    _deploy_env(env, GIT_COMMIT=HEAD, GIT_PREVIOUS_SUCCESSFUL_COMMIT=BASE)
    http.add("GET", _compare(BASE, HEAD),
             {"commits": [_commit("c" * 40, "Add page\n\nbody")]})
    assert run_main() == 0
    assert [c.url for c in http.gets(API)] == [_compare(BASE, HEAD)]
    text = card_text(http.cards(CHANNEL)[0])
    assert "my-app" in text and "production" in text
    assert "Add page" in text and "body" not in text
    assert "aaaaaaa → bbbbbbb" in text


def test_br010_deploy_vars_override_jenkins_vars(http, env, run_main):
    base, head = "1" * 40, "2" * 40
    _deploy_env(env, GIT_COMMIT=HEAD, GIT_PREVIOUS_SUCCESSFUL_COMMIT=BASE,
                DEPLOY_BASE=base, DEPLOY_HEAD=head)
    http.add("GET", _compare(base, head), {"commits": [_commit("c" * 40)]})
    assert run_main() == 0
    assert [c.url for c in http.gets(API)] == [_compare(base, head)]
    assert len(http.cards(CHANNEL)) == 1


def test_br010_deploy_webhook_wins_over_channel(http, env, run_main):
    _deploy_env(env, GIT_COMMIT=HEAD, GIT_PREVIOUS_SUCCESSFUL_COMMIT=BASE,
                TEAMS_DEPLOY_WEBHOOK=DEPLOY)
    http.add("GET", _compare(BASE, HEAD), {"commits": [_commit("c" * 40)]})
    assert run_main() == 0
    assert len(http.cards(DEPLOY)) == 1
    assert http.posts(CHANNEL) == []


def test_br010_without_deploy_webhook_channel_gets_card(http, env, run_main):
    _deploy_env(env, GIT_COMMIT=HEAD, GIT_PREVIOUS_SUCCESSFUL_COMMIT=BASE)
    http.add("GET", _compare(BASE, HEAD), {"commits": [_commit("c" * 40)]})
    assert run_main() == 0
    assert len(http.cards(CHANNEL)) == 1
    assert http.posts(DEPLOY) == []


def test_br010_compare_pages_when_first_page_is_full(http, env, run_main):
    _deploy_env(env, GIT_COMMIT=HEAD, GIT_PREVIOUS_SUCCESSFUL_COMMIT=BASE)
    page1 = [_commit(f"{i:040x}") for i in range(100)]
    page2 = [_commit(f"{i:040x}") for i in range(100, 103)]
    http.add("GET", _compare(BASE, HEAD),
             pages=[{"commits": page1}, {"commits": page2}])
    assert run_main() == 0
    assert [c.params["page"] for c in http.gets(API)] == [1, 2]
    text = card_text(http.cards(CHANNEL)[0])
    assert "103" in text  # Commits fact counts both pages


def test_br010_first_build_shows_last_commit_only(http, env, out, run_main):
    _deploy_env(env, GIT_COMMIT=HEAD)
    http.add("GET", f"{API}/repos/org/repo/commits/{HEAD}",
             _commit(HEAD, "Initial import"))
    assert run_main() == 0
    assert [c.url for c in http.gets(API)] == [
        f"{API}/repos/org/repo/commits/{HEAD}"]
    assert "first build" in out.text()
    assert "Initial import" in card_text(http.cards(CHANNEL)[0])


def test_br010_no_head_exits_1_without_post(http, env, out, run_main):
    _deploy_env(env, GIT_PREVIOUS_SUCCESSFUL_COMMIT=BASE)
    assert run_main() == 1
    assert http.posts() == []
    assert "Deploy notification aborted" in out.text()


# --- BR-011 -------------------------------------------------------------------

def test_br011_failure_card_has_build_link_and_no_github_call(
        http, env, run_main):
    _deploy_env(env, DEPLOY_STATUS="failure", GIT_COMMIT=HEAD)
    assert run_main() == 0
    assert http.gets() == []
    card = http.cards(CHANNEL)[0]
    text = card_text(card)
    assert "Deploy failed" in text and "production" in text
    assert "bbbbbbb" in text and f"org/repo/commit/{HEAD}" in text
    assert card["actions"] == [
        {"type": "Action.OpenUrl", "title": "Open build", "url": BUILD}]


def test_br011_failure_status_is_case_insensitive(http, env, run_main):
    _deploy_env(env, DEPLOY_STATUS="FAILURE", GIT_COMMIT=HEAD)
    assert run_main() == 0
    assert "Deploy failed" in card_text(http.cards(CHANNEL)[0])
    assert http.gets() == []


def test_br011_failure_without_head_leaves_commit_fact_out(
        http, env, run_main):
    _deploy_env(env, DEPLOY_STATUS="failure")
    assert run_main() == 0
    card = http.cards(CHANNEL)[0]
    titles = [f["title"] for b in card["body"] if b["type"] == "FactSet"
              for f in b["facts"]]
    assert "Commit" not in titles
    assert "Environment" in titles


def test_br011_failure_uses_deploy_webhook(http, env, run_main):
    _deploy_env(env, DEPLOY_STATUS="failure", GIT_COMMIT=HEAD,
                TEAMS_DEPLOY_WEBHOOK=DEPLOY)
    assert run_main() == 0
    assert len(http.cards(DEPLOY)) == 1 and http.posts(CHANNEL) == []


def test_br011_aborted_posts_nothing(http, env, out, run_main):
    _deploy_env(env, DEPLOY_STATUS="aborted", GIT_COMMIT=HEAD,
                GIT_PREVIOUS_SUCCESSFUL_COMMIT=BASE)
    assert run_main() == 0
    assert http.posts() == [] and http.gets() == []
    assert "no card" in out.text()
