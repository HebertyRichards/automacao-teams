"""Lists the commits of a deploy (range base..head) through the GitHub API.

Used by deploy mode (run by Jenkins in the post block). The range comes from
the build itself: in Jenkins, `GIT_PREVIOUS_SUCCESSFUL_COMMIT`..`GIT_COMMIT`.
"""

import requests

from models import DeployCommit

API = "https://api.github.com"


def commits_between(repo: str, base: str, head: str, token: str) -> list[DeployCommit]:
    """Commits between `base` and `head` (excludes `base`, includes `head`)."""
    if not token:
        raise RuntimeError("GITHUB_TOKEN is not set.")
    if not base or not head:
        raise RuntimeError("Deploy: base/head refs are missing.")

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    raw: list[dict] = []
    page = 1
    while True:
        resp = requests.get(
            f"{API}/repos/{repo}/compare/{base}...{head}",
            headers=headers,
            params={"per_page": 100, "page": page},
            timeout=20,
        )
        resp.raise_for_status()
        batch = resp.json().get("commits") or []
        raw.extend(batch)
        if len(batch) < 100:      # last page of the commits array
            break
        page += 1

    return [DeployCommit.model_validate(item) for item in raw]


def latest_commit(repo: str, head: str, token: str) -> list[DeployCommit]:
    """Only the `head` commit: fallback for the first build (no baseline)."""
    if not token:
        raise RuntimeError("GITHUB_TOKEN is not set.")
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    resp = requests.get(f"{API}/repos/{repo}/commits/{head}", headers=headers,
                        timeout=20)
    resp.raise_for_status()
    return [DeployCommit.model_validate(resp.json())]
