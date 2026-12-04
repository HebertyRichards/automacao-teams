"""DM path shared by the PR events and the daily routine.

Lives apart from main.py so routines.py can use it without an import cycle.
"""

from typing import NamedTuple

import cards
from mapping import EmailResolver
from models import GitHubUser, PullRequest
from teams import Delivery, TeamsClient


class PrRef(NamedTuple):
    """The PR fields the error card needs (BR-012). A conversation comment
    has no PullRequest object, only the issue fields."""
    number: int
    title: str
    url: str
    repo: str


def pr_ref(pr: PullRequest) -> PrRef:
    return PrRef(pr.number, pr.title, pr.html_url, pr.base.repo.full_name)


def is_bot(user: GitHubUser) -> bool:
    """A bot never triggers a notification and never gets a DM (CONTEXT.md)."""
    return user.type.lower() == "bot" or user.login.lower().endswith("[bot]")


def send_dm(teams: TeamsClient, resolver: EmailResolver, login: str,
            card: dict, ref: PrRef, kind: str) -> None:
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
        print(f"DM to {login or '(no login)'} skipped ({kind}).")
        return
    if teams.post_dm(email, card) is not Delivery.FAILED:
        return
    print(f"DM to {login} failed ({kind}); posting an error card to the channel.")
    error = cards.delivery_error(ref.number, ref.title, ref.url, ref.repo,
                                 login, kind)
    if not teams.post_channel(error):
        print("Error card not posted; the failure stays in this log only.")
