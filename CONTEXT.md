# Context and glossary

Project vocabulary. Code, docs and cards use these names. The full rules live in [`docs/PRD.md`](docs/PRD.md).

## Parts

| Term | Meaning |
|---|---|
| Central repo | The repo the organization creates from this template. Holds the code, the config and the scheduled routines (ADR-0001). |
| Project repo | An organization repo that receives the notifications. Has only the stub. |
| Stub | A short workflow in the project repo. Declares the events and calls the reusable workflow of the central repo, pinned by SHA. |
| Registry | `config/repos.yml`, created by each installation from `config/repos.example.yml`. The template ships only the example. Lists the repos the scheduled routines walk, the base branch of each and the routine settings. |
| User map | `config/user-map.yml`, created by each installation from `config/user-map.example.yml`. The template ships only the example. GitHub login to Teams email (`users`), approvers, reviewer groups, `email_domain` and the `sso` switch. |
| Flow | A Power Automate flow with the trigger "When a Teams webhook request is received". Receives the POST and posts to Teams. There is the channel flow, the DM flow and, optionally, the deploy flow. |
| Card | Adaptive Card posted by the flow. Built in `src/cards.py`. |
| Read app | GitHub App created by an org owner, read-only (`Members`, `Pull requests`, `Issues`). Its secrets live in the central repo only. A job step turns them into the App token (ADR-0011). |
| App token | Installation token created from the read app in each job, revoked at the end of it. The script reads it as `SSO_TOKEN` (SAML identities, team members) and, in the routines, as `GITHUB_TOKEN`. |
| Automatic mode | Installation with the read app: emails from the SSO, routines read with the App token. |
| Manual mode | Installation without the read app: emails from the user map, routines read with `REPOS_READ_TOKEN`. |
| SSO switch | `sso` key of the user map, `true` by default. `false` stops the email lookup in the SSO; `users` and `email_domain` resolve. |
| Code comment | A comment on a line of the PR diff (`pull_request_review_comment`). |
| Conversation comment | A comment on the PR conversation tab (`issue_comment` whose issue is a PR). |

## Destinations

| Term | Meaning |
|---|---|
| Channel | The team group chat or channel. Receives new PR, digest, daily routine, metrics and errors. |
| DM | Message from the Flow bot to one person, addressed by Teams email. Works only for a native user of the tenant. |
| Deploy channel | Destination of the deploy cards. It is `TEAMS_DEPLOY_WEBHOOK` when set; otherwise, the channel. |

## People

| Term | Meaning |
|---|---|
| Author | Who opened the PR (`pull_request.user`). |
| Actor | Who triggered the event (`sender`). A comment by the author on their own PR does not notify. Closing or merging their own PR does notify the author. |
| Reviewer | GitHub user or team the review was requested from. |
| Approver | Person listed in `approvers`. Gets an @mention on the new PR card. |
| Reviewer group | Entry in `reviewers` of the user map (e.g. QA, with the email of a distribution list). Gets an @mention together with the approvers. |
| Bot | User with `type == Bot` or a login ending in `[bot]`. A bot never triggers a notification and never gets a DM. |

## States and measures

| Term | Meaning |
|---|---|
| Draft | PR marked as a draft. Does not announce in the channel and does not count waiting time. |
| Waiting time | Sum of the time the PR spent out of draft. Going back to draft pauses the count without resetting it. |
| Stale PR | PR whose waiting time passed `stale_days`. |
| Grace period | One business day given to the author from a `changes_requested`. A later `ready_for_review` cancels it. |
| Backlog | Number of open, non-draft PRs of a repo. Becomes an alert from `backlog_threshold`. |
| Base branch | Integration branch of a repo, declared in the registry. The metrics count merges into it. |
| Long-lived branch | `main`, `master`, `develop`, `development` and any base branch in the registry. A PR coming from one of them only moves work already counted. |
| Digest | Card with the open PRs of all repos in the registry. Replaces the pinned list (ADR-0003). |
| Deploy range | Commits between the last successful build (`GIT_PREVIOUS_SUCCESSFUL_COMMIT`) and the current one (`GIT_COMMIT`). |
| Baseline | The commit of the last successful build. The first build has none, and the card shows only the last commit. |

## Behavior

| Term | Meaning |
|---|---|
| Best-effort | The notification never changes the result of a PR or a build. A failure becomes a log, an error card or an unstable stage (BR-012). |
| Async failure | The flow answers 202 and fails later, inside Power Automate. It does not show in Actions; only in the flow run history. |

## Retired terms

They appear in the old code and must not come back.

| Term | Status |
|---|---|
| Pinned list / single list | Removed, replaced by the digest (ADR-0003). |
| Vars token, `TEAMS_PR_MESSAGE_ID`, `GH_VARS_TOKEN` | Removed with the pinned list. |
| `TEAMS_LIST_WEBHOOK` | Removed with the pinned list. |
| `/github` command | Removed. The digest runs by `workflow_dispatch`. |
