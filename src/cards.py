import re
from collections.abc import Callable
from datetime import date

from models import DeployCommit, PullRequest

# An Adaptive Card breaks at about 28 KB, so listed items are capped.
_MAX_ITEMS = 100

_MD_SPECIAL = re.compile(r"([\\`*_~\[\]()])")


def _md(text: str) -> str:
    return _MD_SPECIAL.sub(r"\\\1", text or "")


def _card(title: str, facts: list[tuple[str, str]], link: str | None,
          subtitle: str | None = None, link_label: str = "Open PR") -> dict:
    body: list[dict] = [
        {"type": "TextBlock", "size": "Large", "weight": "Bolder",
         "text": title, "wrap": True},
    ]
    if subtitle:
        body.append({"type": "TextBlock", "text": subtitle, "wrap": True,
                     "spacing": "None", "isSubtle": True})
    if facts:
        body.append({"type": "FactSet",
                     "facts": [{"title": k, "value": v} for k, v in facts]})

    actions = []
    if link:
        actions.append({"type": "Action.OpenUrl", "title": link_label, "url": link})

    return {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "version": "1.4",
        "body": body,
        "actions": actions,
    }


# --- Channel -----------------------------------------------------------------

def _mentions(approvers: list[dict[str, str]]) -> tuple[str, list[dict]]:
    """Text with <at>...</at> tags and the Teams mention entities."""
    tags: list[str] = []
    entities: list[dict] = []
    for a in approvers:
        tag = f"<at>{a['name']}</at>"
        tags.append(tag)
        entities.append({
            "type": "mention",
            "text": tag,
            "mentioned": {"id": a["email"], "name": a["name"]},
        })
    return " ".join(tags), entities


def pr_opened(pr: PullRequest, mentions: list[dict[str, str]] | None = None) -> dict:
    """New PR card in the channel, @mentioning approvers and reviewer groups (BR-001)."""
    card = _card(
        title="🆕 New PR waiting for review",
        subtitle=_md(pr.title),
        facts=[
            ("Author", pr.user.login),
            ("Repository", pr.base.repo.full_name),
            ("Branch", f"{pr.head.ref} → {pr.base.ref}"),
        ],
        link=pr.html_url,
        link_label="Review PR",
    )
    if mentions:
        text, entities = _mentions(mentions)
        card["body"].insert(1, {
            "type": "TextBlock", "wrap": True, "spacing": "Small",
            "text": f"{text} please review 👀",
        })
        card["msteams"] = {"entities": entities}
    return card


def _adaptive(body: list[dict]) -> dict:
    return {"type": "AdaptiveCard",
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "version": "1.4", "body": body, "actions": []}


def _header(title: str, subtitle: str) -> list[dict]:
    return [
        {"type": "TextBlock", "size": "Large", "weight": "Bolder",
         "text": title, "wrap": True},
        {"type": "TextBlock", "text": subtitle, "isSubtle": True, "wrap": True,
         "spacing": "None"},
    ]


def _pr_line(pr: PullRequest, extra: str = "") -> str:
    line = f"[#{pr.number} {_md(pr.title)}]({pr.html_url}) — _{pr.user.login}_"
    return f"{line} · {extra}" if extra else line


def _grouped(body: list[dict], groups: list[tuple[str, list]],
             line: Callable[[object], str]) -> None:
    """One bold heading per repo, then its lines. At most _MAX_ITEMS lines
    across all repos, so the card stays under the size limit."""
    shown = 0
    for heading, items in groups:
        if shown >= _MAX_ITEMS:
            break
        body.append({"type": "TextBlock", "weight": "Bolder", "wrap": True,
                     "spacing": "Medium", "text": heading})
        for item in items[:_MAX_ITEMS - shown]:
            body.append({"type": "TextBlock", "wrap": True, "spacing": "Small",
                         "text": line(item)})
            shown += 1
    total = sum(len(items) for _, items in groups)
    if total > shown:
        body.append({"type": "TextBlock", "wrap": True, "spacing": "Small",
                     "isSubtle": True, "text": f"… and {total - shown} more"})


def _days(n: int | None) -> str:
    return "" if n is None else f"{n} day{'' if n == 1 else 's'}"


def digest(groups: list[tuple[str, list[tuple[PullRequest, int | None]]]]) -> dict:
    """Open, non-draft PRs of every repo, grouped by repo, with days open
    (BR-007). The caller leaves out repos with no open PR."""
    count = sum(len(prs) for _, prs in groups)
    body = _header(f"📋 Open PRs ({count})",
                   f"Waiting for review in {len(groups)} "
                   f"repo{'' if len(groups) == 1 else 's'}")
    _grouped(body, groups,
             lambda item: _pr_line(item[0], f"open {_days(item[1])}"
                                   if item[1] is not None else ""))
    return _adaptive(body)


def backlog_full(repos: list[tuple[str, int]], threshold: int) -> dict:
    """Repos whose open, non-draft PRs reached `backlog_threshold` (BR-008)."""
    body = _header("🚦 Review queue full",
                   f"These repos have {threshold} or more open PRs waiting.")
    for repo, count in repos:
        body.append({"type": "TextBlock", "wrap": True, "spacing": "Small",
                     "text": f"[{_md(repo)}](https://github.com/{repo}/pulls) — "
                             f"{count} open PRs (limit {threshold})"})
    return _adaptive(body)


def stale_prs(groups: list[tuple[str, list[tuple[PullRequest, int]]]],
              stale_days: int) -> dict:
    """PRs whose waiting time passed `stale_days`, grouped by repo (BR-008)."""
    count = sum(len(prs) for _, prs in groups)
    body = _header(f"⏳ Stale PRs ({count})",
                   f"Out of draft for more than {_days(stale_days)} "
                   "without being merged.")
    _grouped(body, groups,
             lambda item: _pr_line(item[0], f"waiting {_days(item[1])}"))
    return _adaptive(body)


def merged_last_week(groups: list[tuple[str, str, list[PullRequest]]],
                     start: date, end: date, timezone: str) -> dict:
    """PRs merged into each repo's base branch in the previous week (BR-009).
    `groups` holds (repo, base, merged PRs); a repo with none still shows its
    zero."""
    count = sum(len(prs) for _, _, prs in groups)
    body = _header(f"📊 PRs merged last week ({count})",
                   f"{start:%a %Y-%m-%d} to {end:%a %Y-%m-%d} ({timezone})")
    _grouped(body,
             [(f"{_md(repo)} → {_md(base)}: {len(prs)}", prs)
              for repo, base, prs in groups],
             _pr_line)
    return _adaptive(body)


# --- Deploy (Jenkins) --------------------------------------------------------

def deploy_card(repo: str, project: str, base: str, head: str,
                commits: list[DeployCommit], environment: str = "") -> dict:
    """Deploy card: project, environment, range and its commits (BR-010)."""
    facts: list[tuple[str, str]] = []
    if environment:
        facts.append(("Environment", environment))
    facts += [
        ("Repository", repo),
        ("Range", f"{base[:7]} → {head[:7]}"),
        ("Commits", str(len(commits))),
    ]

    body: list[dict] = [
        {"type": "TextBlock", "size": "Large", "weight": "Bolder",
         "text": f"🚀 Deploy — {_md(project or repo)}", "wrap": True},
        {"type": "FactSet",
         "facts": [{"title": k, "value": v} for k, v in facts]},
    ]

    for c in commits[:_MAX_ITEMS]:
        subject = (c.commit.message or c.sha).splitlines()[0]
        line = f"[`{c.sha[:7]}`]({c.html_url}) {_md(subject)}"
        if c.author:
            line += f" — _{c.author.login}_"
        body.append({"type": "TextBlock", "wrap": True, "spacing": "Small",
                     "text": line})

    hidden = len(commits) - _MAX_ITEMS
    if hidden > 0:
        body.append({"type": "TextBlock", "wrap": True, "spacing": "Small",
                     "isSubtle": True, "text": f"… and {hidden} more commit(s)"})

    return {"type": "AdaptiveCard",
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "version": "1.4", "body": body, "actions": []}


def deploy_failed(repo: str, project: str, environment: str, head: str,
                  build_url: str) -> dict:
    """Failed deploy card: project, environment, commit and build link (BR-011).

    `head` may be empty (build failed before the checkout): the commit fact
    is then left out.
    """
    facts: list[tuple[str, str]] = []
    if environment:
        facts.append(("Environment", environment))
    facts.append(("Repository", repo))
    if head:
        short = head[:7]
        if repo:
            commit = f"[`{short}`](https://github.com/{repo}/commit/{head})"
        else:
            commit = f"`{short}`"
        facts.append(("Commit", commit))
    return _card(f"❌ Deploy failed: {_md(project or repo)}", facts,
                 build_url or None, link_label="Open build")


# --- DM ----------------------------------------------------------------------

def pr_merged(pr: PullRequest) -> dict:
    facts = _author_facts(pr) + [("Merged", f"{pr.head.ref} → {pr.base.ref}")]
    return _card("🎉 Your PR was merged", facts, pr.html_url)


def pr_closed(pr: PullRequest) -> dict:
    facts = _author_facts(pr) + [("Branch", f"{pr.head.ref} → {pr.base.ref}")]
    return _card("🚫 Your PR was closed without merge", facts, pr.html_url)


def pr_approved(pr: PullRequest, reviewer: str) -> dict:
    return _card(f"✅ {reviewer} approved your PR", _author_facts(pr), pr.html_url)


def pr_changes_requested(pr: PullRequest, reviewer: str) -> dict:
    return _card(f"📝 {reviewer} requested changes on your PR",
                 _author_facts(pr), pr.html_url, link_label="View comments")


def pr_review_requested(pr: PullRequest, requester: str) -> dict:
    return _card(f"🔍 {requester} requested your review",
                 _author_facts(pr), pr.html_url, link_label="Review PR")


def pr_conflict(pr: PullRequest) -> dict:
    """DM to the author of a PR with merge conflicts (BR-008)."""
    facts = _author_facts(pr) + [("Branch", f"{pr.head.ref} → {pr.base.ref}")]
    return _card("⚠️ Your PR has merge conflicts", facts, pr.html_url,
                 subtitle="Update the branch so it can be reviewed and merged.")


def pr_commented(number: int, title: str, commenter: str,
                 comment_url: str, body: str = "") -> dict:
    card = _card(f"💬 {commenter} commented on your PR",
                 [("PR", f"#{number} — {_md(title)}")], comment_url,
                 link_label="View comment")
    if body:
        snippet = body if len(body) <= 200 else body[:200] + "…"
        card["body"].insert(1, {"type": "TextBlock", "wrap": True,
                                "text": _md(snippet), "isSubtle": True})
    return card


# --- Errors ------------------------------------------------------------------

def delivery_error(number: int, title: str, url: str, repo: str,
                   recipient_login: str, kind: str) -> dict:
    """Channel card for a DM whose POST failed (BR-012). Names the GitHub
    login of the recipient, never the email. Takes plain fields so a
    conversation comment, which has no PullRequest, can use it too."""
    facts = [("PR", f"#{number} — {_md(title)}")]
    if repo:
        facts.append(("Repository", repo))
    facts += [("Recipient", recipient_login), ("Message", kind)]
    return _card("⚠️ Teams notification failed", facts, url or None,
                 subtitle="A DM could not be delivered. See the job log.")


def _author_facts(pr: PullRequest) -> list[tuple[str, str]]:
    return [
        ("PR", f"#{pr.number} — {_md(pr.title)}"),
        ("Repository", pr.base.repo.full_name),
    ]
