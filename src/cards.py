import re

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


def open_prs_list(repo: str, prs: list[PullRequest]) -> dict:
    """Open, non-draft PRs of one repo. Kept for the digest (BR-007)."""
    if not prs:
        body = [
            {"type": "TextBlock", "size": "Large", "weight": "Bolder",
             "text": "✅ No open PRs", "wrap": True},
            {"type": "TextBlock", "text": repo, "isSubtle": True, "wrap": True},
        ]
    else:
        body = [
            {"type": "TextBlock", "size": "Large", "weight": "Bolder",
             "text": f"📋 Open PRs ({len(prs)})", "wrap": True},
            {"type": "TextBlock", "text": repo, "isSubtle": True, "wrap": True,
             "spacing": "None"},
        ]
        for pr in prs[:_MAX_ITEMS]:
            # PR link and author
            body.append({
                "type": "TextBlock", "wrap": True, "spacing": "Small",
                "text": f"[#{pr.number} {_md(pr.title)}]({pr.html_url}) — "
                        f"_{pr.user.login}_",
            })
        hidden = len(prs) - _MAX_ITEMS
        if hidden > 0:
            body.append({"type": "TextBlock", "wrap": True, "spacing": "Small",
                         "isSubtle": True, "text": f"… and {hidden} more PR(s)"})

    return {"type": "AdaptiveCard",
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "version": "1.4", "body": body, "actions": []}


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
