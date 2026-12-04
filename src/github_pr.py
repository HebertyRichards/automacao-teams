from datetime import datetime

import requests

from models import GitHubUser, PullRequest, TimelineEvent

API = "https://api.github.com"


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _get_all(url: str, token: str, params: dict | None = None) -> list[dict]:
    """Every page of a list endpoint, 100 items per page. Raises on HTTP error."""
    raw: list[dict] = []
    page = 1
    while True:
        resp = requests.get(
            url,
            headers=_headers(token),
            params={**(params or {}), "per_page": 100, "page": page},
            timeout=20,
        )
        resp.raise_for_status()
        batch = resp.json()
        if not batch:
            break
        raw.extend(batch)
        page += 1
    return raw


def _require(token: str) -> None:
    if not token:
        raise RuntimeError("GITHUB_TOKEN is not set.")


def list_open_prs(repo: str, token: str) -> list[PullRequest]:
    """Open, non-draft PRs of the repo (owner/name). The digest (BR-007) and
    the daily routine (BR-008) look only at PRs out of draft."""
    _require(token)
    raw = _get_all(f"{API}/repos/{repo}/pulls", token, {"state": "open"})
    prs = [PullRequest.model_validate(item) for item in raw]
    return [pr for pr in prs if not pr.draft]


# The timeline events the waiting time and the grace period read (BR-008).
_TIMELINE_EVENTS = {"convert_to_draft", "ready_for_review", "reviewed"}


def pr_timeline(repo: str, number: int, token: str) -> list[TimelineEvent]:
    """Draft toggles and reviews of a PR, from the issue timeline (BR-008).
    Raises on HTTP error; the caller handles it."""
    _require(token)
    raw = _get_all(f"{API}/repos/{repo}/issues/{number}/timeline", token)
    return [TimelineEvent.model_validate(item) for item in raw
            if item.get("event") in _TIMELINE_EVENTS]


def is_mergeable(repo: str, number: int, token: str) -> bool | None:
    """`mergeable` of one PR: False means merge conflicts (BR-008). None means
    GitHub has not computed it yet. Raises on HTTP error."""
    _require(token)
    resp = requests.get(f"{API}/repos/{repo}/pulls/{number}",
                        headers=_headers(token), timeout=20)
    resp.raise_for_status()
    return resp.json().get("mergeable")


def merged_prs(repo: str, base: str, start: datetime, end: datetime,
               token: str) -> list[PullRequest]:
    """PRs merged into `base` with start <= merged_at < end (BR-009).

    The list is sorted by `updated_at`, newest first, and a PR is always
    updated when it merges, so the walk stops at the first page that ends
    before `start`. Raises on HTTP error: a partial list would under-count.
    """
    _require(token)
    url = f"{API}/repos/{repo}/pulls"
    params = {"state": "closed", "base": base, "sort": "updated",
              "direction": "desc", "per_page": 100}
    merged: list[PullRequest] = []
    page = 1
    while True:
        resp = requests.get(url, headers=_headers(token),
                            params={**params, "page": page}, timeout=20)
        resp.raise_for_status()
        batch = [PullRequest.model_validate(item) for item in resp.json()]
        if not batch:
            break
        merged += [pr for pr in batch
                   if pr.merged_at and start <= pr.merged_at < end]
        oldest = batch[-1].updated_at
        if oldest is not None and oldest < start:
            break
        page += 1
    return merged


def team_members(org: str, slug: str, token: str) -> list[GitHubUser]:
    """Members of an org team, for a review requested from a team (BR-002).

    The token needs read access to org members. Raises on HTTP error; the
    caller handles it.
    """
    raw = _get_all(f"{API}/orgs/{org}/teams/{slug}/members", token)
    return [GitHubUser.model_validate(item) for item in raw]
