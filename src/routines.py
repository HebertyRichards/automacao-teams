"""Scheduled routines: open PR digest (BR-007), daily routine (BR-008) and
weekly metrics (BR-009). They run once, in the central repo (ADR-0009).

Each routine returns the process exit code (BR-012). A repo that fails is
logged and the others continue. The exit code is 1 only when every repo
failed or when a channel card the routine had to post was not posted.
Nothing is stored between runs (ADR-0003).
"""

from collections.abc import Callable, Iterable
from datetime import datetime, time, timedelta, timezone
from typing import NamedTuple, TypeVar
from zoneinfo import ZoneInfo

import cards
import github_pr
import mapping
from mapping import EmailResolver
from models import PullRequest, TimelineEvent
from notify import is_bot, pr_ref, send_dm
from registry import Registry
from settings import Settings
from teams import TeamsClient

T = TypeVar("T")

_DAY = timedelta(days=1)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _reason(exc: Exception) -> str:
    """Exception class and HTTP status. Never str(exc): it may hold the URL."""
    status = getattr(getattr(exc, "response", None), "status_code", None)
    return f"{type(exc).__name__}, HTTP {status}" if status else type(exc).__name__


def _each_repo(repos: Iterable[str],
               fetch: Callable[[str], T]) -> tuple[dict[str, T], bool]:
    """Run `fetch` per repo. A failed repo is logged and skipped (BR-007).
    Returns the results and whether every repo failed (BR-012)."""
    names = list(repos)
    results: dict[str, T] = {}
    for repo in names:
        try:
            results[repo] = fetch(repo)
        except Exception as exc:
            print(f"{repo}: not read ({_reason(exc)}); other repos continue.")
    all_failed = bool(names) and not results
    if all_failed:
        print("Every repo failed; the routine ends with an error (BR-012).")
    return results, all_failed


def _no_token(settings: Settings) -> bool:
    if settings.github_token:
        return False
    print("GITHUB_TOKEN is not set; no repo can be read.")
    return True


def _post(teams: TeamsClient, card: dict, what: str) -> bool:
    ok = teams.post_channel(card)
    print(f"{what} card {'posted' if ok else 'NOT posted'}.")
    return ok


# --- BR-007 digest -----------------------------------------------------------

def run_digest(settings: Settings, teams: TeamsClient, reg: Registry) -> int:
    """One channel card with the open, non-draft PRs of every repo."""
    if not reg.repos:
        print("No repo in the registry; digest skipped.")
        return 0
    if _no_token(settings):
        return 1
    now = _now()
    results, all_failed = _each_repo(
        reg.repos, lambda repo: github_pr.list_open_prs(repo, settings.github_token))

    groups = []
    for repo, prs in results.items():
        print(f"{repo}: {len(prs)} open PR(s).")
        if prs:  # a repo with no open PR stays off the card
            aged = [(pr, (now - pr.created_at) // _DAY if pr.created_at else None)
                    for pr in prs]
            aged.sort(key=lambda item: -(item[1] or 0))  # oldest first
            groups.append((repo, aged))
    if not groups:
        print("No open PR in any repo read; digest not posted.")
        return 1 if all_failed else 0
    posted = _post(teams, cards.digest(groups), "Digest")
    return 1 if all_failed or not posted else 0


# --- BR-008 daily routine ----------------------------------------------------

def waiting_time(pr: PullRequest, events: list[TimelineEvent],
                 now: datetime) -> timedelta:
    """Time the PR spent out of draft since it was created (CONTEXT.md).

    Replays `convert_to_draft` and `ready_for_review`. The first toggle tells
    the state at creation: `ready_for_review` first means it was created as a
    draft. With no toggle, the current draft flag held since creation.
    """
    created = pr.created_at or now
    toggles = sorted(
        (max(e.created_at, created), e.event) for e in events
        if e.event in ("convert_to_draft", "ready_for_review") and e.created_at)
    in_draft = toggles[0][1] == "ready_for_review" if toggles else pr.draft
    total = timedelta(0)
    since = created
    for at, event in toggles:
        if event == "ready_for_review" and in_draft:
            in_draft, since = False, at
        elif event == "convert_to_draft" and not in_draft:
            in_draft, total = True, total + (at - since)
    if not in_draft:
        total += now - since
    return total


def _next_business_day(moment: datetime, tz: ZoneInfo) -> datetime:
    """Same wall-clock time one business day later; Saturday and Sunday are
    skipped, holidays are not known."""
    later = moment.astimezone(tz) + _DAY
    while later.weekday() >= 5:
        later += _DAY
    return later


def in_grace(events: list[TimelineEvent], now: datetime, tz: ZoneInfo) -> bool:
    """One business day from the latest `changes_requested`, unless a
    `ready_for_review` came after it (BR-008)."""
    requested = [e.submitted_at for e in events
                 if e.event == "reviewed" and e.submitted_at
                 and e.state.lower() == "changes_requested"]
    if not requested:
        return False
    last = max(requested)
    if any(e.event == "ready_for_review" and e.created_at and e.created_at > last
           for e in events):
        return False
    return now < _next_business_day(last, tz)


class _Day(NamedTuple):
    backlog: int
    stale: list[tuple[PullRequest, int]]   # PR and waiting days
    conflicts: list[PullRequest]


def _daily_repo(repo: str, settings: Settings, reg: Registry, now: datetime,
                check_conflicts: bool) -> _Day:
    token = settings.github_token
    prs = github_pr.list_open_prs(repo, token)
    limit = timedelta(days=reg.stale_days)
    stale: list[tuple[PullRequest, int]] = []
    conflicts: list[PullRequest] = []
    for pr in prs:
        where = f"{repo}#{pr.number}"
        # Waiting time never exceeds the age, so a younger PR needs no
        # timeline call.
        if pr.created_at and now - pr.created_at > limit:
            try:
                events = github_pr.pr_timeline(repo, pr.number, token)
            except Exception as exc:
                print(f"{where}: timeline not read ({_reason(exc)}); "
                      "stale check skipped.")
            else:
                waited = waiting_time(pr, events, now)
                if waited > limit:
                    if in_grace(events, now, reg.timezone):
                        print(f"{where}: stale but in the grace period.")
                    else:
                        stale.append((pr, waited // _DAY))
        if check_conflicts and not is_bot(pr.user):
            try:
                mergeable = github_pr.is_mergeable(repo, pr.number, token)
            except Exception as exc:
                print(f"{where}: mergeable not read ({_reason(exc)}); "
                      "conflict check skipped.")
            else:
                # None: GitHub is still computing it; the next run sees it.
                if mergeable is False:
                    conflicts.append(pr)
    print(f"{repo}: {len(prs)} open PR(s), {len(stale)} stale, "
          f"{len(conflicts)} with conflicts.")
    return _Day(len(prs), stale, conflicts)


def run_daily(settings: Settings, teams: TeamsClient, reg: Registry) -> int:
    """Backlog card, stale PR card and conflict DMs."""
    if not reg.repos:
        print("No repo in the registry; daily routine skipped.")
        return 0
    if _no_token(settings):
        return 1
    now = _now()
    # Without the DM flow, no conflict DM can go out: skip the extra calls.
    check_conflicts = bool(teams.dm_webhook)
    if not check_conflicts:
        print("TEAMS_DM_WEBHOOK is not set; conflict check skipped.")
    results, all_failed = _each_repo(
        reg.repos,
        lambda repo: _daily_repo(repo, settings, reg, now, check_conflicts))

    posted = True
    full = [(repo, day.backlog) for repo, day in results.items()
            if day.backlog >= reg.backlog_threshold]
    if full:
        posted = _post(teams, cards.backlog_full(full, reg.backlog_threshold),
                       "Review queue full") and posted
    else:
        print("No repo at the backlog threshold; no queue card.")

    stale = [(repo, sorted(day.stale, key=lambda item: -item[1]))
             for repo, day in results.items() if day.stale]
    if stale:
        posted = _post(teams, cards.stale_prs(stale, reg.stale_days),
                       "Stale PRs") and posted
    else:
        print("No stale PR; no stale card.")

    conflicts = [pr for day in results.values() for pr in day.conflicts]
    if conflicts:
        # A DM failure becomes an error card (BR-012), never the exit code.
        resolver = EmailResolver(settings.github_org, settings.sso_token,
                                 mapping.load(settings.user_map_path))
        for pr in conflicts:
            send_dm(teams, resolver, pr.user.login, cards.pr_conflict(pr),
                    pr_ref(pr), "merge conflict")
    return 1 if all_failed or not posted else 0


# --- BR-009 weekly metrics ---------------------------------------------------

def last_week(now: datetime, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """Previous complete week, Monday 00:00 (inclusive) to the next Monday
    00:00 (exclusive), in the registry timezone."""
    today = now.astimezone(tz).date()
    monday = today - timedelta(days=today.weekday())
    end = datetime.combine(monday, time(0), tzinfo=tz)
    start = datetime.combine(monday - timedelta(days=7), time(0), tzinfo=tz)
    return start, end


def run_metrics(settings: Settings, teams: TeamsClient, reg: Registry) -> int:
    """PRs merged last week into each repo's base branch."""
    for repo, base in reg.repos.items():
        if not base:
            print(f"{repo}: no base in the registry; skipped by the metrics.")
    bases = {repo: base for repo, base in reg.repos.items() if base}
    if not bases:
        print("No repo with a base branch; metrics not posted.")
        return 0
    if _no_token(settings):
        return 1
    start, end = last_week(_now(), reg.timezone)
    long_lived = reg.long_lived()

    def merged(repo: str) -> list[PullRequest]:
        prs = github_pr.merged_prs(repo, bases[repo], start, end,
                                   settings.github_token)
        counted = [pr for pr in prs if pr.head.ref not in long_lived]
        print(f"{repo}: {len(counted)} merged into {bases[repo]}, "
              f"{len(prs) - len(counted)} from a long-lived branch left out.")
        return counted

    results, all_failed = _each_repo(bases, merged)
    if not results:
        return 1 if all_failed else 0
    groups = [(repo, bases[repo], prs) for repo, prs in results.items()]
    card = cards.merged_last_week(groups, start.date(), (end - _DAY).date(),
                                  reg.timezone.key)
    posted = _post(teams, card, "Weekly metrics")
    return 1 if all_failed or not posted else 0


ROUTINES: dict[str, Callable[[Settings, TeamsClient, Registry], int]] = {
    "digest": run_digest,
    "daily": run_daily,
    "metrics": run_metrics,
}
