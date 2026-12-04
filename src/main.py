import json
import os
import sys
import traceback

import cards
import deploy
import mapping
from mapping import EmailResolver
from models import (
    IssueCommentEvent,
    PullRequest,
    PullRequestEvent,
    ReviewCommentEvent,
    ReviewEvent,
)
from settings import Settings
from teams import Delivery, TeamsClient


def _load_event() -> dict:
    path = os.environ.get("GITHUB_EVENT_PATH")
    if not path or not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _send_dm(teams: TeamsClient, resolver: EmailResolver, login: str,
             card: dict, pr: PullRequest, kind: str) -> None:
    """Resolve the login, post the DM and report a failed POST (BR-012).

    The error card goes through a plain channel post. If that post fails too,
    only the log remains: there is no error card about the error card.
    """
    if not teams.dm_webhook:
        # Checked before resolving so the SSO is not queried for nothing.
        print("TEAMS_DM_WEBHOOK is not set; DM skipped.")
        return
    email = resolver.email_for(login)
    if not email:
        return  # skip already logged by the resolver
    if teams.post_dm(email, card) is not Delivery.FAILED:
        return
    print(f"DM to {login} failed ({kind}); posting an error card to the channel.")
    if not teams.post_channel(cards.delivery_error(pr, login, kind)):
        print("Error card not posted; the failure stays in this log only.")


def handle_pull_request(event: PullRequestEvent, teams: TeamsClient,
                        resolver: EmailResolver,
                        mentions: list[dict[str, str]]) -> None:
    pr = event.pull_request

    if event.action in ("opened", "reopened", "ready_for_review"):
        if pr.draft:
            print("Draft PR; ignored.")
            return
        teams.post_channel(cards.pr_opened(pr, mentions))

    elif event.action == "closed":
        if pr.merged:
            card, kind = cards.pr_merged(pr), "PR merged"
        else:
            card, kind = cards.pr_closed(pr), "PR closed"
        _send_dm(teams, resolver, pr.user.login, card, pr, kind)

    elif event.action == "review_requested" and event.requested_reviewer:
        # Covers both the first request and a re-request (BR-002).
        requester = event.sender.login if event.sender else pr.user.login
        card = cards.pr_review_requested(pr, requester)
        _send_dm(teams, resolver, event.requested_reviewer.login, card, pr,
                 "review requested")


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
    _send_dm(teams, resolver, pr.user.login, card, pr, kind)


def handle_issue_comment(event: IssueCommentEvent) -> None:
    # Conversation comments belong to BR-004, not implemented yet.
    print("Conversation comments are handled by BR-004 (not implemented yet); "
          "nothing to do.")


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
    _send_dm(teams, resolver, pr.user.login, card, pr, "code comment")


def handle_deploy(settings: Settings, teams: TeamsClient) -> bool:
    """Deploy card from Jenkins (BR-010). Returns False when the POST failed."""
    base = settings.deploy_base or os.environ.get("GIT_PREVIOUS_SUCCESSFUL_COMMIT", "")
    head = settings.deploy_head or os.environ.get("GIT_COMMIT", "")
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


def _is_bot(user) -> bool:
    return user.type.lower() == "bot" or user.login.lower().endswith("[bot]")


def _handle_pr_event(settings: Settings, teams: TeamsClient) -> None:
    user_map = mapping.load(settings.user_map_path)
    # No network call here: the SSO is fetched on the first DM (ADR-0006).
    resolver = EmailResolver(settings.github_org, settings.sso_token, user_map)
    mentions = mapping.approvers(user_map) + mapping.reviewers(user_map)

    event_name = os.environ.get("GITHUB_EVENT_NAME", "")
    raw = _load_event()

    if event_name == "pull_request":
        handle_pull_request(PullRequestEvent.model_validate(raw), teams,
                            resolver, mentions)
    elif event_name == "pull_request_review":
        handle_review(ReviewEvent.model_validate(raw), teams, resolver)
    elif event_name == "issue_comment":
        handle_issue_comment(IssueCommentEvent.model_validate(raw))
    elif event_name == "pull_request_review_comment":
        handle_review_comment(ReviewCommentEvent.model_validate(raw), teams,
                              resolver)
    else:
        print(f"Event '{event_name}' not handled; nothing to do.")


def main() -> None:
    settings = Settings()
    teams = TeamsClient(settings.teams_channel_webhook, settings.teams_dm_webhook,
                        settings.teams_deploy_webhook)

    mode = (settings.notify_mode or os.environ.get("NOTIFY_MODE", "")).lower()
    if mode == "deploy" or "--deploy" in sys.argv:
        if not handle_deploy(settings, teams):
            # Jenkins turns this into an unstable stage (BR-012).
            sys.exit(1)
        return

    # BR-012: a PR event always ends with exit 0. Only the exception class and
    # the failing line are logged; str(exc) may hold a URL or an email.
    try:
        _handle_pr_event(settings, teams)
    except Exception as exc:
        here = os.path.dirname(os.path.abspath(__file__))
        frames = traceback.extract_tb(exc.__traceback__)
        own = [f for f in frames if os.path.abspath(f.filename).startswith(here)]
        frame = (own or frames)[-1]
        print(f"Notification aborted: {type(exc).__name__} at "
              f"{os.path.basename(frame.filename)}:{frame.lineno}.")


if __name__ == "__main__":
    main()
