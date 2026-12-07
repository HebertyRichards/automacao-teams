import json
import os
import sys
import traceback

import cards
import deploy
import github_pr
import mapping
import registry
import routines
from mapping import EmailResolver
from models import (
    IssueCommentEvent,
    PullRequestEvent,
    ReviewCommentEvent,
    ReviewEvent,
)
# The DM path is shared with the daily routine (BR-008).
from notify import PrRef, is_bot as _is_bot, pr_ref as _ref, send_dm as _send_dm
from settings import Settings
from teams import TeamsClient


def _load_event() -> dict:
    path = os.environ.get("GITHUB_EVENT_PATH")
    if not path or not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _without_author(mentions: list[dict[str, str]], author: str,
                    resolver: EmailResolver) -> list[dict[str, str]]:
    """BR-001: the PR author is not @mentioned on their own new PR card.

    Matches by email, since the mentions carry no login. An empty list or an
    author with no email keeps the list as is; only a non-empty list costs an
    email lookup (ADR-0006).
    """
    if not mentions:
        return mentions
    email = resolver.email_for(author).lower()
    if not email:
        return mentions
    return [m for m in mentions if m["email"].lower() != email]


def _dm_team(event: PullRequestEvent, teams: TeamsClient,
             resolver: EmailResolver, settings: Settings) -> None:
    """BR-002: a review requested from a team DMs each member except the
    author. Listing members needs the App token in SSO_TOKEN (ADR-0011),
    whatever the `sso` switch says; the payload has no members, so
    the author and bot filters cannot move to the job `if:`."""
    pr = event.pull_request
    slug = event.requested_team.slug
    if not settings.sso_token:
        print(f"Review requested from team {slug}; SSO_TOKEN not set "
              "(no App token), team members not notified.")
        return
    if not settings.github_org:
        print(f"Review requested from team {slug}; GITHUB_ORG not set, "
              "team members not notified.")
        return
    if not teams.dm_webhook:
        # Checked before listing members so no API call is made for nothing.
        print("TEAMS_DM_WEBHOOK is not set; DM skipped.")
        return
    try:
        members = github_pr.team_members(settings.github_org, slug,
                                         settings.sso_token)
    except Exception as exc:  # BR-012; str(exc) may hold the URL
        print(f"Team {slug} members not listed ({type(exc).__name__}); "
              "team members not notified.")
        return
    requester = event.sender.login if event.sender else pr.user.login
    card = cards.pr_review_requested(pr, requester)
    author = pr.user.login.lower()
    for member in members:
        if member.login.lower() == author or _is_bot(member):
            continue
        _send_dm(teams, resolver, member.login, card, _ref(pr),
                 "review requested")


def handle_pull_request(event: PullRequestEvent, teams: TeamsClient,
                        resolver: EmailResolver,
                        mentions: list[dict[str, str]],
                        settings: Settings) -> None:
    pr = event.pull_request

    if event.action in ("opened", "reopened", "ready_for_review"):
        if pr.draft:
            print("Draft PR; ignored.")
            return
        mentions = _without_author(mentions, pr.user.login, resolver)
        teams.post_channel(cards.pr_opened(pr, mentions))

    elif event.action == "closed":
        if pr.merged:
            card, kind = cards.pr_merged(pr), "PR merged"
        else:
            card, kind = cards.pr_closed(pr), "PR closed"
        _send_dm(teams, resolver, pr.user.login, card, _ref(pr), kind)

    elif event.action == "review_requested":
        # Covers both the first request and a re-request (BR-002).
        if event.requested_reviewer:
            requester = event.sender.login if event.sender else pr.user.login
            card = cards.pr_review_requested(pr, requester)
            _send_dm(teams, resolver, event.requested_reviewer.login, card,
                     _ref(pr), "review requested")
        elif event.requested_team:
            _dm_team(event, teams, resolver, settings)


def handle_review(event: ReviewEvent, teams: TeamsClient,
                  resolver: EmailResolver) -> None:
    if event.action != "submitted":
        return
    pr = event.pull_request
    reviewer = event.review.user.login
    state = event.review.state.lower()

    if state == "approved":
        card, kind = cards.pr_approved(pr, reviewer), "PR approved"
    elif state == "changes_requested":
        card, kind = cards.pr_changes_requested(pr, reviewer), "changes requested"
    else:
        return
    _send_dm(teams, resolver, pr.user.login, card, _ref(pr), kind)


def handle_issue_comment(event: IssueCommentEvent, teams: TeamsClient,
                         resolver: EmailResolver) -> None:
    # Conversation comment: DM to the PR author (BR-004).
    if event.action != "created" or not event.issue.pull_request:
        return  # an issue that is not a PR
    issue = event.issue
    commenter = event.comment.user
    if commenter.login.lower() == issue.user.login.lower():
        return  # author commenting on their own PR
    if _is_bot(commenter):
        return  # a bot never triggers a DM
    card = cards.pr_commented(issue.number, issue.title, commenter.login,
                              event.comment.html_url, event.comment.body)
    repo = event.repository.full_name if event.repository else ""
    ref = PrRef(issue.number, issue.title, issue.html_url, repo)
    _send_dm(teams, resolver, issue.user.login, card, ref,
             "conversation comment")


def handle_review_comment(event: ReviewCommentEvent, teams: TeamsClient,
                          resolver: EmailResolver) -> None:
    # Code comment: DM to the PR author.
    if event.action != "created":
        return
    pr = event.pull_request
    commenter = event.comment.user
    if commenter.login.lower() == pr.user.login.lower():
        return  # author commenting on their own code
    if _is_bot(commenter):
        return  # a bot never triggers a DM
    card = cards.pr_commented(pr.number, pr.title, commenter.login,
                              event.comment.html_url, event.comment.body)
    _send_dm(teams, resolver, pr.user.login, card, _ref(pr), "code comment")


def handle_deploy(settings: Settings, teams: TeamsClient) -> bool:
    """Deploy card from Jenkins (BR-010, BR-011).

    Returns False when the POST failed. The status comes from DEPLOY_STATUS
    and defaults to success.
    """
    status = (settings.deploy_status or "success").strip().lower()
    head = settings.deploy_head or os.environ.get("GIT_COMMIT", "")

    if status == "failure":
        # BR-011: no GitHub API call; head may be empty when the build failed
        # before the checkout.
        card = cards.deploy_failed(settings.github_repository,
                                   settings.deploy_project,
                                   settings.deploy_env, head,
                                   settings.build_url)
        return teams.post_deploy(card)

    if status != "success":
        print(f"Deploy status '{status}': no card (BR-011).")
        return True

    base = settings.deploy_base or os.environ.get("GIT_PREVIOUS_SUCCESSFUL_COMMIT", "")
    if not head:
        raise RuntimeError("Deploy: set DEPLOY_HEAD (or run in Jenkins with GIT_COMMIT).")

    if base:
        commits = deploy.commits_between(settings.github_repository, base, head,
                                         settings.github_token)
    else:
        # First build: no previous successful build, so no baseline.
        print("Deploy: no baseline (first build); showing the last commit only.")
        commits = deploy.latest_commit(settings.github_repository, head,
                                       settings.github_token)

    card = cards.deploy_card(settings.github_repository, settings.deploy_project,
                             base or head, head, commits, settings.deploy_env)
    return teams.post_deploy(card)


def _handle_pr_event(settings: Settings, teams: TeamsClient) -> None:
    user_map = mapping.load(settings.user_map_path)
    # No network call here: the SSO is fetched on the first email lookup
    # (ADR-0006).
    resolver = EmailResolver(settings.github_org, settings.sso_token, user_map)
    mentions = mapping.approvers(user_map) + mapping.reviewers(user_map)

    event_name = os.environ.get("GITHUB_EVENT_NAME", "")
    raw = _load_event()

    if event_name == "pull_request":
        handle_pull_request(PullRequestEvent.model_validate(raw), teams,
                            resolver, mentions, settings)
    elif event_name == "pull_request_review":
        handle_review(ReviewEvent.model_validate(raw), teams, resolver)
    elif event_name == "issue_comment":
        handle_issue_comment(IssueCommentEvent.model_validate(raw), teams,
                             resolver)
    elif event_name == "pull_request_review_comment":
        handle_review_comment(ReviewCommentEvent.model_validate(raw), teams,
                              resolver)
    else:
        print(f"Event '{event_name}' not handled; nothing to do.")


def _where(exc: Exception) -> str:
    """File and line of the failure, preferring this project's own frames.
    Used instead of str(exc), which may hold a URL or an email."""
    here = os.path.dirname(os.path.abspath(__file__))
    frames = traceback.extract_tb(exc.__traceback__)
    own = [f for f in frames if os.path.abspath(f.filename).startswith(here)]
    frame = (own or frames)[-1]
    return f"{os.path.basename(frame.filename)}:{frame.lineno}"


def _run_routine(mode: str, settings: Settings, teams: TeamsClient) -> int:
    """Scheduled routine (BR-007 to BR-009). Returns the process exit code.

    An unexpected error ends with 1: a routine blocks no PR, and a silent
    failure would hide the problem (BR-012).
    """
    try:
        reg = registry.load(settings.repos_path, settings.github_repository)
        return routines.ROUTINES[mode](settings, teams, reg)
    except Exception as exc:
        print(f"Routine {mode} aborted: {type(exc).__name__} at {_where(exc)}.")
        return 1


def main() -> None:
    settings = Settings()
    teams = TeamsClient(settings.teams_channel_webhook, settings.teams_dm_webhook,
                        settings.teams_deploy_webhook)

    mode = (settings.notify_mode or os.environ.get("NOTIFY_MODE", "")).lower()
    if mode == "deploy" or "--deploy" in sys.argv:
        # Exit 1 (not posted, or an error) makes the Jenkinsfile post stage
        # unstable, never the build red (BR-012). Only the exception class and
        # the failing line are logged; str(exc) may hold a URL.
        try:
            ok = handle_deploy(settings, teams)
        except Exception as exc:
            print(f"Deploy notification aborted: {type(exc).__name__} "
                  f"at {_where(exc)}.")
            sys.exit(1)
        if not ok:
            sys.exit(1)
        return

    if mode in routines.ROUTINES:
        sys.exit(_run_routine(mode, settings, teams))

    # BR-012: a PR event always ends with exit 0. Only the exception class and
    # the failing line are logged; str(exc) may hold a URL or an email.
    try:
        _handle_pr_event(settings, teams)
    except Exception as exc:
        print(f"Notification aborted: {type(exc).__name__} at {_where(exc)}.")


if __name__ == "__main__":
    main()
