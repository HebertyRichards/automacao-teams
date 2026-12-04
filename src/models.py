from datetime import datetime

from pydantic import BaseModel


class GitHubUser(BaseModel):
    login: str
    type: str = ""   # "User" or "Bot"; a bot never triggers a notification


class Repo(BaseModel):
    full_name: str


class Base(BaseModel):
    ref: str
    repo: Repo


class Head(BaseModel):
    ref: str


class PullRequest(BaseModel):
    number: int
    title: str
    html_url: str
    draft: bool = False
    merged: bool = False
    user: GitHubUser
    head: Head
    base: Base
    # Used by the scheduled routines: days open (BR-007), waiting time
    # (BR-008) and the merged week (BR-009).
    created_at: datetime | None = None
    updated_at: datetime | None = None
    merged_at: datetime | None = None


class GitHubTeam(BaseModel):
    slug: str
    name: str = ""


class Review(BaseModel):
    state: str = ""
    user: GitHubUser


class PullRequestEvent(BaseModel):
    action: str
    pull_request: PullRequest
    # On review_requested, GitHub sends either a user or a team (BR-002).
    requested_reviewer: GitHubUser | None = None
    requested_team: GitHubTeam | None = None
    sender: GitHubUser | None = None  # the actor


class ReviewEvent(BaseModel):
    action: str
    pull_request: PullRequest
    review: Review


class Comment(BaseModel):
    html_url: str
    body: str = ""
    user: GitHubUser


class IssueRef(BaseModel):
    number: int
    title: str
    html_url: str
    user: GitHubUser
    pull_request: dict | None = None


class IssueCommentEvent(BaseModel):
    action: str
    issue: IssueRef
    comment: Comment
    repository: Repo | None = None  # names the repo on the error card (BR-012)


class ReviewCommentEvent(BaseModel):
    action: str
    pull_request: PullRequest
    comment: Comment


class CommitDetail(BaseModel):
    message: str = ""


class DeployCommit(BaseModel):
    """Commit item returned by the GitHub `compare` API."""
    sha: str
    html_url: str = ""
    commit: CommitDetail = CommitDetail()
    author: GitHubUser | None = None  # null when the author has no GitHub account


class TimelineEvent(BaseModel):
    """Item of the issue timeline API, reduced to what BR-008 reads.

    `convert_to_draft` and `ready_for_review` carry `created_at`; a `reviewed`
    event carries `state` and `submitted_at`.
    """
    event: str = ""
    created_at: datetime | None = None
    submitted_at: datetime | None = None
    state: str = ""
