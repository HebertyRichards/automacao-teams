import requests

from models import GitHubUser, PullRequest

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


def list_open_prs(repo: str, token: str) -> list[PullRequest]:
    """Open, non-draft PRs of the repo (owner/name). Kept for the digest (BR-007)."""
    if not token:
        raise RuntimeError("GITHUB_TOKEN is not set.")
    raw = _get_all(f"{API}/repos/{repo}/pulls", token, {"state": "open"})
    prs = [PullRequest.model_validate(item) for item in raw]
    return [pr for pr in prs if not pr.draft]


def team_members(org: str, slug: str, token: str) -> list[GitHubUser]:
    """Members of an org team, for a review requested from a team (BR-002).

    The token needs read access to org members. Raises on HTTP error; the
    caller handles it.
    """
    raw = _get_all(f"{API}/orgs/{org}/teams/{slug}/members", token)
    return [GitHubUser.model_validate(item) for item in raw]
