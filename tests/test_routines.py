"""Scheduled routines: BR-007 (digest), BR-008 (daily routine: backlog,
stale PRs, conflicts) and BR-009 (weekly metrics)."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from conftest import (API, CHANNEL, DM, GITHUB_TOKEN, NOW, card_text, iso, pr,
                      user)
from models import PullRequest, TimelineEvent
from routines import in_grace, last_week, waiting_time

SP = ZoneInfo("America/Sao_Paulo")
DAY = timedelta(days=1)


def _ago(days: float, now: datetime = NOW) -> datetime:
    return now - timedelta(days=days)


def _routine(env, mode: str, **extra) -> None:
    env(NOTIFY_MODE=mode, GITHUB_TOKEN=GITHUB_TOKEN,
        GITHUB_REPOSITORY="org/repo", TEAMS_CHANNEL_WEBHOOK=CHANNEL, **extra)


def _pulls(repo: str) -> str:
    return f"{API}/repos/{repo}/pulls"


def _timeline(repo: str, number: int) -> str:
    return f"{API}/repos/{repo}/issues/{number}/timeline"


def _event(kind: str, at: datetime) -> dict:
    return {"event": kind, "created_at": iso(at)}


def _changes_requested(at: datetime) -> dict:
    return {"event": "reviewed", "state": "changes_requested",
            "submitted_at": iso(at)}


def _model(**kw) -> PullRequest:
    return PullRequest.model_validate(pr(**kw))


def _events(*items: dict) -> list[TimelineEvent]:
    return [TimelineEvent.model_validate(i) for i in items]


# --- BR-007 digest -----------------------------------------------------------

def test_br007_digest_one_card_grouped_by_repo_oldest_first(
        env, registry_file, clock, http, run_main):
    _routine(env, "digest")
    registry_file({"repos": {"org/api": {}, "org/web": {}}})
    clock()
    http.add("GET", _pulls("org/api"), [
        pr(1, "Newer api", created_at=_ago(2)),
        pr(2, "Older api", created_at=_ago(9)),
        pr(3, "Draft api", draft=True, created_at=_ago(30)),
    ])
    http.add("GET", _pulls("org/web"), [pr(4, "Web work", repo="org/web",
                                          created_at=_ago(1))])

    assert run_main() == 0

    [card] = http.cards(CHANNEL)
    text = card_text(card)
    assert "org/api" in text and "org/web" in text
    assert text.index("Older api") < text.index("Newer api")
    assert "open 9 days" in text and "open 2 days" in text
    assert "open 1 day" in text
    assert "Draft api" not in text


def test_br007_digest_repo_without_open_pr_stays_off_the_card(
        env, registry_file, clock, http, run_main):
    _routine(env, "digest")
    registry_file({"repos": {"org/api": {}, "org/web": {}}})
    clock()
    http.add("GET", _pulls("org/api"), [pr(1, "Api work", created_at=_ago(3))])
    http.add("GET", _pulls("org/web"), [])

    assert run_main() == 0

    [card] = http.cards(CHANNEL)
    text = card_text(card)
    assert "org/api" in text
    assert "org/web" not in text


def test_br007_digest_no_open_pr_anywhere_posts_nothing(
        env, registry_file, clock, http, run_main, out):
    _routine(env, "digest")
    registry_file({"repos": {"org/api": {}, "org/web": {}}})
    clock()
    http.add("GET", _pulls("org/api"), [])
    # Only drafts: the open list drops them, so nothing is left.
    http.add("GET", _pulls("org/web"), [pr(1, "Draft", draft=True)])

    assert run_main() == 0

    assert http.posts() == []
    assert "digest not posted" in out.text()


def test_br007_digest_one_repo_fails_others_continue(
        env, registry_file, clock, http, run_main, out):
    _routine(env, "digest")
    registry_file({"repos": {"org/api": {}, "org/web": {}}})
    clock()
    http.add("GET", _pulls("org/api"), [pr(1, "Api work", created_at=_ago(3))])
    http.add("GET", _pulls("org/web"), None, status=500)

    assert run_main() == 0

    [card] = http.cards(CHANNEL)
    text = card_text(card)
    assert "Api work" in text and "org/web" not in text
    assert "org/web: not read" in out.text()


def test_br007_digest_every_repo_fails_exits_1(
        env, registry_file, clock, http, run_main, out):
    _routine(env, "digest")
    registry_file({"repos": {"org/api": {}, "org/web": {}}})
    clock()
    http.add("GET", _pulls("org/api"), None, status=500)
    http.add("GET", _pulls("org/web"), None, status=500)

    assert run_main() == 1

    assert http.posts() == []
    assert "Every repo failed" in out.text()


def test_br007_digest_without_github_token_exits_1_and_reads_nothing(
        env, registry_file, clock, http, run_main, out):
    env(NOTIFY_MODE="digest", GITHUB_REPOSITORY="org/repo",
        TEAMS_CHANNEL_WEBHOOK=CHANNEL)
    registry_file({"repos": {"org/api": {}}})
    clock()

    assert run_main() == 1

    assert http.gets() == []
    assert http.posts() == []
    assert "GITHUB_TOKEN is not set" in out.text()


# --- BR-008 waiting time and grace (unit) --------------------------------------

def test_br008_waiting_time_10_days_open_5_in_draft_is_not_stale():
    created = _ago(10)
    pull = _model(created_at=created)
    events = _events(_event("convert_to_draft", _ago(10)),
                     _event("ready_for_review", _ago(5)))
    waited = waiting_time(pull, events, NOW)
    assert waited == 5 * DAY
    assert not waited > timedelta(days=7)


def test_br008_waiting_time_without_toggles_is_the_age():
    pull = _model(created_at=_ago(10))
    assert waiting_time(pull, [], NOW) == 10 * DAY


def test_br008_waiting_time_created_as_draft_counts_from_ready():
    pull = _model(created_at=_ago(10))
    events = _events(_event("ready_for_review", _ago(8)))
    assert waiting_time(pull, events, NOW) == 8 * DAY


def test_br008_waiting_time_back_in_draft_stops_the_clock():
    pull = _model(created_at=_ago(10), draft=True)
    events = _events(_event("convert_to_draft", _ago(6)))
    assert waiting_time(pull, events, NOW) == 4 * DAY


def test_br008_grace_friday_request_lasts_until_monday_same_time():
    friday = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)  # 12:00 in SP
    events = _events(_changes_requested(friday))
    monday = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
    assert in_grace(events, friday + timedelta(hours=1), SP)
    assert in_grace(events, friday + 2 * DAY, SP)  # Sunday
    assert in_grace(events, monday - timedelta(minutes=1), SP)
    assert not in_grace(events, monday, SP)


def test_br008_grace_midweek_request_lasts_one_day():
    wednesday = datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc)
    events = _events(_changes_requested(wednesday))
    assert in_grace(events, wednesday + timedelta(hours=23), SP)
    assert not in_grace(events, wednesday + DAY, SP)


def test_br008_grace_uses_the_registry_timezone():
    # Friday 23:00 in Sao Paulo is Saturday 02:00 UTC; the weekend is still
    # skipped in the registry timezone, so the grace ends Monday 23:00 there.
    friday_night = datetime(2026, 12, 5, 2, 0, tzinfo=timezone.utc)
    events = _events(_changes_requested(friday_night))
    monday_before = datetime(2026, 12, 8, 1, 59, tzinfo=timezone.utc)
    monday_after = datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc)
    assert in_grace(events, monday_before, SP)
    assert not in_grace(events, monday_after, SP)


def test_br008_grace_later_ready_for_review_cancels_it():
    friday = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
    events = _events(_changes_requested(friday),
                     _event("ready_for_review", friday + timedelta(hours=2)))
    assert not in_grace(events, friday + timedelta(hours=3), SP)


def test_br008_grace_ready_for_review_before_the_request_keeps_it():
    friday = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
    events = _events(_event("ready_for_review", friday - DAY),
                     _changes_requested(friday))
    assert in_grace(events, friday + timedelta(hours=3), SP)


def test_br008_grace_without_changes_requested_is_false():
    events = _events({"event": "reviewed", "state": "approved",
                      "submitted_at": iso(_ago(0.1))})
    assert not in_grace(events, NOW, SP)
    assert not in_grace([], NOW, SP)


# --- BR-008 daily routine (end to end) -----------------------------------------

def _daily(env, registry_file, clock, **registry):
    _routine(env, "daily")
    registry_file({"repos": {"org/repo": {}}, **registry})
    clock()


def test_br008_daily_pr_out_of_draft_more_than_stale_days_is_on_stale_card(
        env, registry_file, clock, http, run_main):
    _daily(env, registry_file, clock, stale_days=7)
    http.add("GET", _pulls("org/repo"), [
        pr(1, "Slow PR", created_at=_ago(10)),
        pr(2, "Fresh PR", created_at=_ago(2)),
    ])
    # Created as a draft, ready 8 days ago: waited 8 days.
    http.add("GET", _timeline("org/repo", 1),
             [_event("ready_for_review", _ago(8))])

    assert run_main() == 0

    [card] = http.cards(CHANNEL)
    text = card_text(card)
    assert "Stale PRs" in text and "Slow PR" in text
    assert "waiting 8 days" in text
    assert "Fresh PR" not in text


def test_br008_daily_10_days_open_5_in_draft_is_not_on_stale_card(
        env, registry_file, clock, http, run_main, out):
    _daily(env, registry_file, clock, stale_days=7)
    http.add("GET", _pulls("org/repo"), [pr(1, "Mostly draft",
                                           created_at=_ago(10))])
    http.add("GET", _timeline("org/repo", 1),
             [_event("convert_to_draft", _ago(10)),
              _event("ready_for_review", _ago(5))])

    assert run_main() == 0

    assert http.posts() == []
    assert "no stale card" in out.text()


def test_br008_daily_changes_requested_on_friday_keeps_pr_out_until_monday(
        env, registry_file, clock, http, run_main, out):
    _daily(env, registry_file, clock, stale_days=7)
    friday = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
    http.add("GET", _pulls("org/repo"), [pr(1, "Reviewed", created_at=_ago(20))])
    http.add("GET", _timeline("org/repo", 1), [_changes_requested(friday)])

    # Sunday: inside the grace period.
    clock(datetime(2026, 12, 6, 15, 0, tzinfo=timezone.utc))
    assert run_main() == 0
    assert http.posts() == []
    assert "grace period" in out.text()

    # Monday, same wall-clock time: the PR is stale again.
    clock(datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc))
    assert run_main() == 0
    [card] = http.cards(CHANNEL)
    assert "Reviewed" in card_text(card)


def test_br008_daily_ready_for_review_after_request_cancels_the_grace(
        env, registry_file, clock, http, run_main):
    _daily(env, registry_file, clock, stale_days=7)
    friday = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
    http.add("GET", _pulls("org/repo"), [pr(1, "Reworked", created_at=_ago(20))])
    http.add("GET", _timeline("org/repo", 1),
             [_changes_requested(friday),
              _event("convert_to_draft", friday + timedelta(minutes=30)),
              _event("ready_for_review", friday + timedelta(hours=1))])
    clock(datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc))

    assert run_main() == 0

    [card] = http.cards(CHANNEL)
    assert "Reworked" in card_text(card)


def test_br008_daily_pr_younger_than_stale_days_has_no_timeline_get(
        env, registry_file, clock, http, run_main):
    _daily(env, registry_file, clock, stale_days=7)
    http.add("GET", _pulls("org/repo"), [pr(1, "Young", created_at=_ago(3))])

    assert run_main() == 0

    assert http.gets(f"{API}/repos/org/repo/issues") == []
    assert http.posts() == []


def test_br008_daily_backlog_card_at_exactly_the_threshold(
        env, registry_file, clock, http, run_main):
    _daily(env, registry_file, clock, backlog_threshold=3)
    http.add("GET", _pulls("org/repo"),
             [pr(n, f"Work {n}", created_at=_ago(1)) for n in (1, 2, 3)])

    assert run_main() == 0

    [card] = http.cards(CHANNEL)
    text = card_text(card)
    assert "Review queue full" in text
    assert "3 open PRs (limit 3)" in text


def test_br008_daily_below_threshold_posts_no_backlog_card(
        env, registry_file, clock, http, run_main, out):
    _daily(env, registry_file, clock, backlog_threshold=3)
    http.add("GET", _pulls("org/repo"),
             [pr(n, f"Work {n}", created_at=_ago(1)) for n in (1, 2)])

    assert run_main() == 0

    assert http.posts() == []
    assert "no queue card" in out.text()


def test_br008_daily_backlog_ignores_drafts(
        env, registry_file, clock, http, run_main):
    _daily(env, registry_file, clock, backlog_threshold=3)
    http.add("GET", _pulls("org/repo"), [
        pr(1, "One", created_at=_ago(1)), pr(2, "Two", created_at=_ago(1)),
        pr(3, "Draft", draft=True, created_at=_ago(1)),
    ])

    assert run_main() == 0

    assert http.posts() == []


def test_br008_daily_mergeable_false_sends_conflict_dm_to_the_author(
        env, webhooks, user_map, registry_file, clock, http, run_main):
    _daily(env, registry_file, clock)
    user_map({"users": {"jane": "jane@example.com"}})
    http.add("GET", _pulls("org/repo"), [pr(1, "Conflicted",
                                           created_at=_ago(1))])
    http.add("GET", f"{_pulls('org/repo')}/1", {"mergeable": False})

    assert run_main() == 0

    [(recipient, card)] = http.dms()
    assert recipient == "jane@example.com"
    assert "merge conflicts" in card_text(card)
    assert "Conflicted" in card_text(card)


def test_br008_daily_mergeable_true_sends_no_dm(
        env, webhooks, user_map, registry_file, clock, http, run_main):
    _daily(env, registry_file, clock)
    user_map({"users": {"jane": "jane@example.com"}})
    http.add("GET", _pulls("org/repo"), [pr(1, "Clean", created_at=_ago(1))])
    http.add("GET", f"{_pulls('org/repo')}/1", {"mergeable": True})

    assert run_main() == 0

    assert http.posts(DM) == []


def test_br008_daily_mergeable_null_sends_no_dm(
        env, webhooks, user_map, registry_file, clock, http, run_main):
    _daily(env, registry_file, clock)
    user_map({"users": {"jane": "jane@example.com"}})
    http.add("GET", _pulls("org/repo"), [pr(1, "Computing",
                                           created_at=_ago(1))])
    http.add("GET", f"{_pulls('org/repo')}/1", {"mergeable": None})

    assert run_main() == 0

    assert http.posts(DM) == []


def test_br008_daily_bot_author_gets_no_conflict_dm_and_no_mergeable_get(
        env, webhooks, user_map, registry_file, clock, http, run_main):
    _daily(env, registry_file, clock)
    user_map({"users": {"dependabot[bot]": "bot@example.com"}})
    http.add("GET", _pulls("org/repo"), [
        pr(1, "Bump deps", author="dependabot[bot]", author_type="Bot",
           created_at=_ago(1))])
    http.add("GET", f"{_pulls('org/repo')}/1", {"mergeable": False})

    assert run_main() == 0

    assert http.posts(DM) == []
    assert http.gets(f"{_pulls('org/repo')}/") == []


def test_br008_daily_without_dm_webhook_makes_no_mergeable_get(
        env, registry_file, clock, http, run_main, out):
    _daily(env, registry_file, clock)  # channel flow only, no TEAMS_DM_WEBHOOK
    http.add("GET", _pulls("org/repo"), [pr(1, "Any", created_at=_ago(1))])

    assert run_main() == 0

    assert http.gets(f"{_pulls('org/repo')}/") == []
    assert "TEAMS_DM_WEBHOOK is not set" in out.text()


# --- BR-009 weekly metrics -----------------------------------------------------

def test_br009_last_week_bounds_are_monday_to_monday_in_the_registry_timezone():
    start, end = last_week(NOW, SP)
    assert start.tzinfo == SP and end.tzinfo == SP
    assert start == datetime(2026, 11, 30, 0, 0, tzinfo=SP)
    assert end == datetime(2026, 12, 7, 0, 0, tzinfo=SP)
    assert start.weekday() == 0 and end.weekday() == 0
    assert end - start == 7 * DAY


def test_br009_last_week_on_monday_midnight_the_week_just_ended():
    monday = datetime(2026, 12, 7, 0, 0, tzinfo=SP)
    start, end = last_week(monday, SP)
    assert end == monday
    # One minute earlier is still the week before.
    start_before, end_before = last_week(monday - timedelta(minutes=1), SP)
    assert end_before == monday - 7 * DAY


def test_br009_last_week_uses_the_wall_clock_of_the_timezone_not_utc():
    # Monday 01:00 UTC is still Sunday 22:00 in Sao Paulo.
    now = datetime(2026, 12, 7, 1, 0, tzinfo=timezone.utc)
    start, end = last_week(now, SP)
    assert end == datetime(2026, 11, 30, 0, 0, tzinfo=SP)


def _metrics(env, registry_file, clock, repos=None):
    _routine(env, "metrics")
    registry_file({"repos": repos or {"org/repo": {"base": "main"}}})
    clock()


def test_br009_metrics_week_edges_start_counts_end_does_not(
        env, registry_file, clock, http, run_main):
    _metrics(env, registry_file, clock)
    start, end = last_week(NOW, SP)
    http.add("GET", _pulls("org/repo"), [
        pr(1, "At end", merged_at=end, updated_at=end),
        pr(2, "Inside", merged_at=_ago(4), updated_at=_ago(4)),
        pr(3, "At start", merged_at=start, updated_at=start),
        pr(4, "Before start", merged_at=start - timedelta(seconds=1),
           updated_at=start - timedelta(seconds=1)),
    ])

    assert run_main() == 0

    [card] = http.cards(CHANNEL)
    text = card_text(card)
    assert "At start" in text and "Inside" in text
    assert "At end" not in text and "Before start" not in text
    assert "PRs merged last week (2)" in text
    assert "America/Sao_Paulo" in text
    assert "Mon 2026-11-30 to Mon 2026-12-07" not in text  # end is inclusive day
    assert "Mon 2026-11-30 to Sun 2026-12-06" in text


def test_br009_metrics_walk_stops_at_first_page_older_than_the_week(
        env, registry_file, clock, http, run_main):
    _metrics(env, registry_file, clock)
    start, _ = last_week(NOW, SP)
    old = start - DAY
    http.add("GET", _pulls("org/repo"), pages=[
        [pr(1, "This week", merged_at=_ago(3), updated_at=_ago(3)),
         pr(2, "Old", merged_at=old, updated_at=old)],
        [pr(3, "Never read", merged_at=_ago(3), updated_at=_ago(3))],
    ])

    assert run_main() == 0

    gets = http.gets(_pulls("org/repo"))
    assert [g.params["page"] for g in gets] == [1]
    assert gets[0].params["state"] == "closed"
    assert gets[0].params["base"] == "main"
    assert gets[0].params["sort"] == "updated"
    text = card_text(http.cards(CHANNEL)[0])
    assert "This week" in text and "Never read" not in text


def test_br009_metrics_walk_continues_while_pages_are_newer_than_the_week(
        env, registry_file, clock, http, run_main):
    _metrics(env, registry_file, clock)
    http.add("GET", _pulls("org/repo"), pages=[
        [pr(1, "Page one", merged_at=_ago(3), updated_at=_ago(3))],
        [pr(2, "Page two", merged_at=_ago(4), updated_at=_ago(4))],
    ])

    assert run_main() == 0

    gets = http.gets(_pulls("org/repo"))
    assert [g.params["page"] for g in gets] == [1, 2, 3]
    text = card_text(http.cards(CHANNEL)[0])
    assert "Page one" in text and "Page two" in text


def test_br009_metrics_head_on_a_long_lived_branch_is_not_counted(
        env, registry_file, clock, http, run_main, out):
    _metrics(env, registry_file, clock,
             {"org/repo": {"base": "main"}, "org/web": {"base": "release"}})
    when = _ago(3)
    http.add("GET", _pulls("org/repo"), [
        pr(1, "Feature work", merged_at=when, updated_at=when),
        pr(2, "From main", head="main", merged_at=when, updated_at=when),
        pr(3, "From develop", head="develop", merged_at=when, updated_at=when),
        pr(4, "From other base", head="release", merged_at=when,
           updated_at=when),
    ])
    http.add("GET", _pulls("org/web"), [
        pr(5, "Web feature", repo="org/web", merged_at=when, updated_at=when)])

    assert run_main() == 0

    text = card_text(http.cards(CHANNEL)[0])
    assert "Feature work" in text and "Web feature" in text
    for left_out in ("From main", "From develop", "From other base"):
        assert left_out not in text
    assert "3 from a long-lived branch left out" in out.text()


def test_br009_metrics_repo_without_base_is_skipped_with_a_log(
        env, registry_file, clock, http, run_main, out):
    _metrics(env, registry_file, clock,
             {"org/api": {}, "org/repo": {"base": "main"}})
    http.add("GET", _pulls("org/repo"),
             [pr(1, "Counted", merged_at=_ago(3), updated_at=_ago(3))])

    assert run_main() == 0

    assert "org/api: no base in the registry" in out.text()
    assert http.gets(_pulls("org/api")) == []
    assert "Counted" in card_text(http.cards(CHANNEL)[0])


def test_br009_metrics_no_repo_with_base_posts_nothing(
        env, registry_file, clock, http, run_main, out):
    _metrics(env, registry_file, clock, {"org/api": {}, "org/web": None})

    assert run_main() == 0

    assert http.gets() == []
    assert http.posts() == []
    assert "No repo with a base branch" in out.text()


def test_br009_metrics_without_github_token_exits_1_and_reads_nothing(
        env, registry_file, clock, http, run_main):
    env(NOTIFY_MODE="metrics", GITHUB_REPOSITORY="org/repo",
        TEAMS_CHANNEL_WEBHOOK=CHANNEL)
    registry_file({"repos": {"org/repo": {"base": "main"}}})
    clock()

    assert run_main() == 1

    assert http.gets() == []
