"""Card limit (100 listed items) and Markdown escape of titles; the rules
that use the cards are BR-007 (digest), BR-010 (deploy) and BR-001 (new PR)."""

import cards
from models import DeployCommit, PullRequest

from conftest import card_text, pr

TITLE = "Fix *a* _b_ [c] (d) `e`"
ESCAPED = r"Fix \*a\* \_b\_ \[c\] \(d\) \`e\`"


def _prs(count: int, start: int = 1) -> list[tuple[PullRequest, int | None]]:
    return [(PullRequest.model_validate(pr(number=n, title=f"Change {n}")), 1)
            for n in range(start, start + count)]


def _lines(card: dict) -> list[str]:
    return [b["text"] for b in card["body"]
            if b["type"] == "TextBlock" and b["text"].startswith("[#")]


def _commit(i: int) -> DeployCommit:
    return DeployCommit.model_validate({
        "sha": f"{i:040x}", "html_url": f"https://github.com/org/repo/c/{i}",
        "commit": {"message": f"Commit {i}"}, "author": None})


def test_br007_digest_caps_at_100_items():
    card = cards.digest([("org/repo", _prs(130))])
    assert len(_lines(card)) == 100
    assert "… and 30 more" in card_text(card)
    assert "Open PRs (130)" in card_text(card)


def test_br007_digest_cap_spans_repos():
    card = cards.digest([("org/a", _prs(60)), ("org/b", _prs(60, 100))])
    assert len(_lines(card)) == 100
    assert "… and 20 more" in card_text(card)


def test_br007_digest_at_limit_has_no_more_line():
    card = cards.digest([("org/repo", _prs(100))])
    assert len(_lines(card)) == 100
    assert "more" not in card_text(card)


def test_br010_deploy_card_caps_commits_at_100():
    commits = [_commit(i) for i in range(1, 121)]
    card = cards.deploy_card("org/repo", "my-app", "a" * 40, "b" * 40, commits,
                             "production")
    text = card_text(card)
    assert text.count("Commit ") == 100
    assert "… and 20 more commit(s)" in text
    assert "120" in text  # Commits fact keeps the real total


def test_br010_deploy_card_at_limit_has_no_more_line():
    commits = [_commit(i) for i in range(1, 101)]
    card = cards.deploy_card("org/repo", "my-app", "a" * 40, "b" * 40, commits)
    assert "more commit(s)" not in card_text(card)


def test_br001_title_markdown_is_escaped():
    card = cards.pr_opened(PullRequest.model_validate(pr(title=TITLE)))
    assert ESCAPED in card_text(card)
    assert TITLE not in card_text(card)


def test_br007_digest_line_title_is_escaped():
    p = PullRequest.model_validate(pr(title=TITLE))
    card = cards.digest([("org/repo", [(p, 2)])])
    assert ESCAPED in card_text(card)
    assert TITLE not in card_text(card)
