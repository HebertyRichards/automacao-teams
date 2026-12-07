# PRD: automacao-teams

Template that notifies Microsoft Teams about GitHub pull requests and Jenkins deploys. Any organization that uses Teams can copy and configure it. It needs no server and no Azure Bot: GitHub Actions and Jenkins POST to Power Automate flows, and the flows post to Teams.

The terms used here are defined in [`CONTEXT.md`](../CONTEXT.md). The decisions behind this document are in [`docs/adr/`](adr/).

## 1. Problem

The current design was made for a single repo and copied to each project. This has four effects:

1. GitHub bills each job rounded up to 1 minute, and the jobs here last 7 to 12 seconds. The cost is the number of jobs, not the duration. Today a job starts for events that send no message at all (every conversation comment, every "commented" review, every bot comment).
2. Each repo that copies the template gets its own cron. With N repos, the open PR list runs N times per business day.
3. The pinned list needs a third Power Automate flow, a PAT to write a variable and the `TEAMS_PR_MESSAGE_ID` variable in each repo.
4. There is a single concurrency group per repo, and GitHub keeps only one pending run per group. When two events arrive together, the older one is canceled and the notification is lost.

## 2. Goals

- Every notification rule described here as a BR, with an accept criterion and a refused case.
- No job for an event that sends no message (BR-013).
- Scheduled jobs running once per organization, not once per repo (BR-007 to BR-009).
- No notification lost to concurrency (BR-014).
- Neutral template, with no company name in code, comments or docs (BR-015).

## 3. Out of scope

- Integration with ticket or issue tracking systems.
- Automatic labels, PR title lint, reviewer rotation.
- Other chats (Slack, Discord) and CIs other than GitHub Actions and Jenkins.
- Card translation. Card text is English.
- DM to a guest of the Teams tenant. The Flow bot DMs only native users; `users` must hold the email of a tenant member, and the SSO only returns org members.
- Email lookup through Microsoft Graph or any other directory outside GitHub.

## 4. Usage model

The organization creates its own **central repo** from this template (ADR-0001). The central repo holds the code, `config/user-map.yml`, the repo registry and the scheduled workflows. The template ships only `config/user-map.example.yml` and `config/repos.example.yml`; each installation creates the real files from them in its own central repo. Each project repo adds a short stub that calls the reusable workflow of the central repo. An organization with a single repo uses its own central repo as the caller. The central repo can be private: its `Settings > Actions > General > Access` allows the org's repos to call it, and the checkout reads it with `CENTRAL_REPO_TOKEN` (ADR-0008).

The Jenkins of each project calls the deploy mode of the same code (BR-010, BR-011). Its pipeline downloads the central repo at a pinned commit SHA (`TEAMS_CENTRAL_REF`), like the Actions stub.

## 5. Business rules

Status of each rule in the current code: **done**, **partial** or **todo**. The "today" line cites the code that was read.

### PR events (reusable workflow)

#### BR-001 New PR in the channel

When a PR is opened, reopened or leaves draft, the channel gets a card with an @mention of the approvers and reviewer groups from `user-map.yml`.

- Accept: a non-draft PR by a human author is opened; the card reaches the channel with title, author, branch `source → target` and @mentions.
- Accept: the PR author does not appear among the @mentioned.
- Refuse: a PR opened as a draft does not start a job.
- Refuse: a PR by a bot author (`type == Bot` or a login ending in `[bot]`) does not start a job.
- Today: **done**. The author is left out of the mentions by email (`src/main.py:33`, called at `src/main.py:96`); the author's email is looked up only when the mention list is not empty. Draft and bot author are filtered in the job `if:` (`.github/workflows/pr-notify.yml:39`).

#### BR-002 Review requested

When someone requests a review (or requests it again), the reviewer gets a DM.

- Accept: a review requested from a user; they get a DM with the PR and who requested it.
- Accept: a review requested from a GitHub team; each member gets a DM, except the PR author. Needs the App token (automatic mode, ADR-0011); without it, the case is logged and ignored. The `sso` switch does not turn this off.
- Refuse: a bot reviewer (e.g. Copilot) gets nothing.
- Today: **done**. `src/main.py:108` handles `requested_reviewer`. A team (`src/main.py:113`) lists its members with the App token in `SSO_TOKEN` (`src/github_pr.py:105`, filled at `.github/workflows/pr-notify.yml:119`) and DMs each one except the author and bots (`src/main.py:49`); without it (manual mode, or a PR event of a project repo, which does not see the App secrets) it is logged and ignored (`src/main.py:57`). The payload has no team members, so those two filters stay in the script. A bot reviewer and a bot author are filtered in the job `if:` (`.github/workflows/pr-notify.yml:45`).

#### BR-003 Review submitted

An approved review or a changes-requested review sends a DM to the PR author.

- Accept: `approved` arrives as "approved your PR"; `changes_requested` arrives as "requested changes".
- Refuse: a `commented` or `dismissed` review does not start a job.
- Refuse: a bot review does not start a job.
- Today: **done**. The rule is at `src/main.py:117`. The state and bot filters are in the job `if:` (`.github/workflows/pr-notify.yml:49`); the script keeps the state check as a safeguard.

#### BR-004 PR comment

A comment on the PR by someone else sends a DM to the PR author. It covers both kinds of comment: a code comment (`pull_request_review_comment`) and a conversation comment (`issue_comment` on a PR).

- Accept: a human who is not the author comments on a code line; the author gets a DM with an excerpt of the comment and a link to it.
- Accept: a human who is not the author comments on the PR conversation; the author gets the same DM.
- Refuse: a comment by the author does not start a job.
- Refuse: a bot comment does not start a job.
- Refuse: an `issue_comment` on an issue that is not a PR does not start a job.
- Today: **done**. `src/main.py:153` sends the code comment DM and `src/main.py:134` sends the conversation comment DM, with the same card. Both filter author and bot inside the script, and the conversation comment also skips an issue that is not a PR (`src/main.py:137`). The job `if:` applies the same filters, plus a bot PR author (`.github/workflows/pr-notify.yml:56`, `.github/workflows/pr-notify.yml:63`).

#### BR-005 PR closed

A closed PR sends a DM to the author: "merged" with the branch `source → target`, or "closed without merge".

- Accept: someone else merges; the author gets a merge DM with both branches.
- Accept: the author closes or merges their own PR; the author still gets the DM. It confirms the action and records it in the chat.
- Refuse: bot author; no job.
- Today: **done**. `src/main.py:99` sends a DM on every close, the author's own included. A bot author is filtered in the job `if:` (`.github/workflows/pr-notify.yml:39`).

#### BR-006 Email resolution

The recipient of a DM is the person's Teams email, resolved in this order: org SSO, `users` from `user-map.yml`, the `email_domain` convention (ADR-0006).

The installation runs in one of two modes (ADR-0011):

| Mode | Credential, in the central repo only | Email |
|---|---|---|
| Automatic | GitHub App created by an org owner, read-only (`Members`, `Pull requests`, `Issues`); secrets `TEAMS_APP_CLIENT_ID` and `TEAMS_APP_PRIVATE_KEY`. A job step turns them into a token the script reads as `SSO_TOKEN` | SSO, then `users`, then `email_domain` |
| Manual | none for the email | `users`, then `email_domain` |

The SAML identities exist only when the org has SAML SSO (GitHub Enterprise Cloud) set on the org itself. A PR event in a project repo runs with that repo's secrets (ADR-0008), so it gets no App token and resolves from the user map; the SSO serves the routines and the PR events of the central repo.

- Accept: with SSO on, the email comes from the SSO even if the login is also in `users`.
- Accept: the login is not in the SSO, or the SSO is off; the email comes from `users`.
- Accept: the login is in neither the SSO nor `users`, and `email_domain` is set; the email is `<login>@<email_domain>`.
- Accept: the SSO is queried only when the route needs a person's email: a DM recipient, or the author of a new PR card to leave them out of the mentions (BR-001).
- Accept: `sso: false` in `config/user-map.yml`, with the App set; the SSO is never queried and the email comes from `users`, then `email_domain`. The log shows no SSO lookup.
- Accept: the App token asks only read permissions; no `permission-*: write` in `.github/workflows/`.
- Accept: `config/user-map.example.yml` documents every key, `sso` included. The template ships no `config/user-map.yml`; each installation creates it from the example.
- Refuse: no `sso` key; the SSO is on.
- Refuse: no source resolves the login; the DM is skipped and the log names the login.
- Refuse: the SSO query fails, or the App token cannot be created, or the App secrets are absent (manual mode, or a PR event in a project repo); the script continues with `user-map.yml` and the job stays green.
- Refuse: the org query returns no SAML IdP (no SAML on the org, SAML set at the enterprise level, or a token that cannot see it); the log names these causes and the script continues with `user-map.yml`.
- Refuse: `config/user-map.yml` does not exist; the script logs it and continues with the SSO only, with no @mentions.
- Today: **done**. `EmailResolver` (`src/mapping.py:54`) resolves SSO, then `users`, then `email_domain` (`src/mapping.py:87`). The SSO is fetched on the first lookup only, once per run, and a failure falls back to the user map (`src/mapping.py:73`). The `sso` switch is read by `sso_enabled` (`src/mapping.py:36`); with `sso: false` the SSO is never queried (`src/mapping.py:76`), and a missing key means on. An org query with no IdP logs the three causes (`src/sso.py:63`). The user map is read once per run and a missing file is logged (`src/mapping.py:15`). Every DM route goes through `send_dm` (`src/notify.py:32`). The step "Create the App token" (`.github/workflows/pr-notify.yml:88`, `.github/workflows/routines.yml:80`) runs only when `TEAMS_APP_CLIENT_ID` is visible, asks only read permissions (`members` for PR events; `members`, `pull-requests` and `issues` for the routines) and does not stop the job (`continue-on-error`). Its token fills `SSO_TOKEN` (`.github/workflows/pr-notify.yml:119`, `.github/workflows/routines.yml:110`) and, in the routines, `GITHUB_TOKEN` before `REPOS_READ_TOKEN` (`.github/workflows/routines.yml:108`). `config/user-map.example.yml` states the same order and the `sso` key (`config/user-map.example.yml:19`), and the template ships no `config/user-map.yml`.

### Scheduled routines (run once, in the central repo)

They read the repos in `config/repos.yml` (the registry) with the App token in automatic mode, or with `REPOS_READ_TOKEN` in manual mode (ADR-0011). In a single-repo org, `github.token` is enough. They run from `.github/workflows/routines.yml` (ADR-0009).

#### BR-007 Open PR digest

A card in the channel lists the open, non-draft PRs of all repos in the registry, grouped by repo, with a link and days open.

- Accept: with `workflow_dispatch`, a single card arrives with all repos in the registry.
- Accept: configurable schedule. GitHub runs `schedule` in UTC and ignores any timezone, so the cron is written in UTC. Default `0 11 * * 1,3,5`: Monday, Wednesday and Friday at 11:00 UTC, which is 8am in `America/Sao_Paulo`. The `timezone` key does not move the cron.
- Refuse: no open PR in any repo; nothing is posted.
- Refuse: an unreachable repo is logged and the others continue. The job fails only if all repos fail.
- Today: **done**. `run_digest` (`src/routines.py:72`) reads each repo of the registry with `github_pr.list_open_prs` (`src/github_pr.py:43`, drafts left out) and posts one card, `cards.digest` (`src/cards.py:127`), grouped by repo with days open; a repo with no open PR stays off the card (`src/routines.py:86`) and no open PR at all posts nothing (`src/routines.py:93`). A failed repo is logged and skipped (`src/routines.py:40`). The crons and `workflow_dispatch` are in `.github/workflows/routines.yml:23` (ADR-0009). A missing registry falls back to the current repo (`src/registry.py:83`).

#### BR-008 Daily routine

Once per business day (default cron `0 18 * * 1-5`, 18:00 UTC, which is 3pm in `America/Sao_Paulo`), for each repo in the registry:

- Backlog: with `backlog_threshold` or more open PRs (default 25), the channel gets a full-queue card.
- Stale PR: a PR whose accumulated time out of draft passed `stale_days` (default 7) goes into a card in the channel. A `changes_requested` gives the author 1 more business day from the request; a later `ready_for_review` cancels that grace period.
- Conflict: a PR with a merge conflict sends a DM to the author.

Criteria:

- Accept: a PR open for 10 days, 5 of them in draft, does not show as stale with `stale_days: 7`.
- Accept: the card keeps coming every day while the PR is above the limit. Nothing is stored between runs.
- Refuse: below the backlog threshold, no card.
- Refuse: a bot author gets no conflict DM.
- Today: **done**. `run_daily` (`src/routines.py:194`). Backlog: one card for every repo at or above the threshold (`src/routines.py:212`, `src/cards.py:140`). Stale: `waiting_time` (`src/routines.py:100`) replays `convert_to_draft` and `ready_for_review` from the issue timeline (`src/github_pr.py:56`); `in_grace` (`src/routines.py:134`) gives one business day, Saturday and Sunday skipped in the registry timezone, from the latest `changes_requested`, unless a later `ready_for_review`; one card for all repos (`src/cards.py:151`). Conflict: `mergeable` false (`src/routines.py:187`, `src/github_pr.py:65`) DMs a human author with `cards.pr_conflict` (`src/cards.py:243`); `mergeable` null is skipped until the next run, and without `TEAMS_DM_WEBHOOK` the check makes no API call (`src/routines.py:203`). Holidays are not known.

#### BR-009 Weekly metrics

Every Monday (default cron `30 11 * * 1`, 11:30 UTC, which is 8:30am in `America/Sao_Paulo`), a card in the channel lists the PRs merged in the previous week in each repo, counting only merges into the base branch declared in the registry.

- Accept: the week runs from Monday 00:00 to Sunday 23:59 in the configured timezone.
- Refuse: a PR whose source branch is long-lived (e.g. `develop` to `main`) does not count.
- Refuse: a repo with no `base` in the registry is skipped with a log, without guessing `main`.
- Today: **done**. `run_metrics` (`src/routines.py:250`) skips a repo without `base` with a log (`src/routines.py:252`), takes the previous complete Monday to Monday week in the registry timezone (`src/routines.py:240`), lists closed PRs into the base until the list is older than the week (`src/github_pr.py:75`) and leaves out a head branch that is long-lived (`src/routines.py:267`, `src/registry.py:29`). The card shows every repo with a base, zeros included (`src/cards.py:163`).

### Deploy (Jenkins)

#### BR-010 Successful deploy

At the end of a successful build, the deploy channel gets a card with project, environment, range `base..head` and the commits of the range (author, message, link).

- Accept: the range goes from `GIT_PREVIOUS_SUCCESSFUL_COMMIT` to `GIT_COMMIT`.
- Accept: with `TEAMS_DEPLOY_WEBHOOK` set, the card goes to it; without it, it goes to the PR channel.
- Refuse: first build, no baseline; the card shows only the last commit.
- Today: **done**. `handle_deploy` (`src/main.py:169`) builds the range from `GIT_PREVIOUS_SUCCESSFUL_COMMIT` to `GIT_COMMIT`, shows only the last commit on the first build (`src/main.py:200`) and posts through `post_deploy`, which prefers `TEAMS_DEPLOY_WEBHOOK` (`src/teams.py:60`). The `Jenkinsfile` calls it from `post { success }` (`Jenkinsfile:60`).

#### BR-011 Failed deploy

A failed build sends a failure card to the deploy channel with project, environment, commit and build link.

- Accept: a build broken in the deploy stage; the failure card arrives with the build link.
- Refuse: a build aborted manually sends no card.
- Today: **done**. `DEPLOY_STATUS=failure` (set by the `Jenkinsfile` helper) posts `deploy_failed` (`src/cards.py:217`) with environment, commit (left out when the build failed before the checkout) and an "Open build" link from `BUILD_URL`, with no GitHub API call (`src/main.py:177`). Any other status, such as `aborted`, posts nothing (`src/main.py:187`); the `Jenkinsfile` has no `post { aborted }` (`Jenkinsfile:62`).

### Cross-cutting rules

#### BR-012 Notification breaks nothing

- Accept: a failure to post to Teams during a PR event is logged and the job ends green.
- Accept: a failure to post the deploy card makes the stage unstable, never the build red.
- Accept: when a DM POST fails, the channel gets an error card. If the POST that failed was the channel's own, only the log remains.
- Accept: a scheduled routine whose channel card fails to post ends with an error. A failed conflict DM follows the DM rule above and does not change the exit code.
- Refuse: a scheduled routine in which all repos failed ends with an error (it does not block a PR, and a silent error would hide the problem).
- Today: **done**. A failed POST is logged and never raises (`src/teams.py:32`). A PR event always exits 0 (`src/main.py:256`). A failed DM POST posts an error card to the channel, and a failed error card is only logged (`src/notify.py:50`, `src/cards.py:264`). Deploy mode exits 1 when the card is not posted or on an unexpected error (`src/main.py:270`), and the `Jenkinsfile` `catchError` turns that into an unstable post stage, never a red build (`Jenkinsfile:69`). A routine exits 1 only when every repo failed (`src/routines.py:51`) or its channel card was not posted (`src/routines.py:235`), and on an unexpected error (`src/main.py:225`); otherwise 0.

#### BR-013 Cost

- Accept: every filter of BR-001 to BR-005 (draft, bot, author, review state, issue or PR) is in the job `if:`, not in the script. A skipped job is not billed.
- Accept: a PR event starts at most one job.
- Accept: no workflow called by the project repos has `schedule`.
- Refuse: an event with no matching rule does not appear in the stub `on:`.
- Today: **done**. One job, `notify`, whose `if:` holds every filter of BR-001 to BR-005 (`.github/workflows/pr-notify.yml:38`). The reusable workflow has only `workflow_call` (`.github/workflows/pr-notify.yml:23`), and the stub declares only the events of BR-001 to BR-005 (`examples/notify-stub.yml`, `.github/workflows/notify.yml`).

#### BR-014 Concurrency

- Accept: the concurrency group is per repo, event and action, without `cancel-in-progress`. Leaving draft fires `ready_for_review` and `review_requested` together, and both messages arrive.
- Today: **done**. `.github/workflows/pr-notify.yml:81`, ADR-0004.

#### BR-015 Neutrality

- Accept: code, comments, docs and examples do not name a company, client or tenant. Examples use `example.com` and `org/repo`.
- Accept: real data (emails, logins, webhooks) lives only in `config/user-map.yml`, `config/repos.yml` and in secrets. The `*.example.yml` files carry only neutral examples.
- Accept: the template ships no `config/user-map.yml` and no `config/repos.yml`, only their `*.example.yml`.
- Today: **done**. The template ships only `config/user-map.example.yml` and `config/repos.example.yml`; the `Jenkinsfile` uses `org/repo` and `my-app`; the README, rewritten from this PRD, uses only `org/...` examples (`README.md`).

## 6. Configuration

| Name | Type | Where | Required | Used by |
|---|---|---|---|---|
| `TEAMS_CHANNEL_WEBHOOK` | secret | org or each project repo (ADR-0008), central repo for the routines, and Jenkins | yes | BR-001, BR-007, BR-008, BR-009, BR-012 |
| `TEAMS_DM_WEBHOOK` | secret | org or each project repo, central repo for the routines | no | BR-002 to BR-005, BR-008 |
| `TEAMS_DEPLOY_WEBHOOK` | credential | Jenkins | no | BR-010, BR-011 |
| `TEAMS_APP_CLIENT_ID`, `TEAMS_APP_PRIVATE_KEY` | secrets of a GitHub App with `Members`, `Pull requests` and `Issues` read only (ADR-0011) | central repo only | no; automatic mode | BR-002 (teams), BR-006, BR-007 to BR-009 |
| `CENTRAL_REPO_TOKEN` | secret, fine-grained PAT or GitHub App, `Contents: Read` on the central repo | org or each project repo | only when the central repo is private and is not the caller | BR-001 to BR-006 (checkout of the scripts, ADR-0008) |
| `REPOS_READ_TOKEN` | secret, PAT of an org member authorized for the org SSO, reading the PRs and the timeline of every repo in the registry | central repo | manual mode with more than one repo; `github.token` reads the central repo alone (ADR-0009, ADR-0011) | BR-007 to BR-009 |
| `GITHUB_TOKEN` | credential | Jenkins; reads the project repo and, when private, the central repo | yes for deploy | BR-010 |
| `TEAMS_CENTRAL_REPO`, `TEAMS_CENTRAL_REF` | Jenkinsfile `environment`; the ref is a commit SHA | Jenkins | yes for deploy | BR-010, BR-011 |
| `config/user-map.yml` | file, created from `config/user-map.example.yml`; its `sso` key (default `true`) turns the SSO lookup off | central repo | yes | BR-001 to BR-006 |
| `config/repos.yml` | file, created from `config/repos.example.yml` | central repo | yes for routines | BR-007 to BR-009 |

Removed: `TEAMS_LIST_WEBHOOK`, `GH_VARS_TOKEN`, the `TEAMS_PR_MESSAGE_ID` variable and the `/github` command (ADR-0003), and the `SSO_TOKEN` secret (ADR-0011; `SSO_TOKEN` is now only the environment variable the workflow fills with the App token).

`config/repos.yml` (new) holds, per repo, `base` (the integration branch). At the top it holds the routine settings. Each one is optional and falls back to its default:

| Key | Default | Used by |
|---|---|---|
| `timezone` | `America/Sao_Paulo` | BR-008 (business days, grace period), BR-009 (week bounds). It does not move the crons, which are in UTC in `.github/workflows/` |
| `backlog_threshold` | `25` | BR-008 |
| `stale_days` | `7` | BR-008 |

## 7. Non-functional requirements

- Python 3.12, no build step (ADR-0005). Current dependencies: `requests`, `pydantic`, `pydantic-settings`, `PyYAML`. A new dependency needs an ADR.
- Third-party actions pinned by SHA, with the version in a comment.
- Each job ends in under 1 minute.
- The Power Automate flow answers 202 and can fail later. That failure does not show in Actions; the diagnosis is the flow run history.

## 8. Open questions (UNKNOWN)

- Whether a GitHub App with `Members: read` can list the members of a team (BR-002). The REST reference does not name the permission. Confirm on a real org.
- Whether an App installation token reads the SAML identities without any SSO authorization step. The GraphQL reference lists the App as a reader; confirm on a real org.
- Whether a member's PAT for `REPOS_READ_TOKEN` can be read-only on private repos. A classic PAT needs the `repo` scope, which also writes; a fine-grained PAT has `Pull requests: Read` and `Issues: Read`. The README must say which one the manual mode uses.

## 9. Next phases

Phases 0 to 6 implemented BR-001 to BR-015 and rewrote the README. Phase 7 wrote the two modes (GitHub App or user map) and the `sso` switch into BR-006 and ADR-0011, and phase 8 implemented them; the open questions of section 8 still need a real org. Phase 9 added the offline pytest suite (ADR-0012); the check on a real PR stays (AGENTS.md, "Definition of done").

### Phase 8: App token, `sso` switch and docs (BR-006, ADR-0011)

| Story | Files | Accept |
|---|---|---|
| 8.1 App token step | `.github/workflows/routines.yml`, `.github/workflows/pr-notify.yml` | A step `actions/create-github-app-token`, pinned by SHA, runs only when the App secrets are set, asks only `permission-members`, `permission-pull-requests` and `permission-issues` as `read`, and does not stop the job on failure. Routines: `GITHUB_TOKEN` gets the App token, else `REPOS_READ_TOKEN`, else `github.token`; `SSO_TOKEN` gets the App token. PR events: `SSO_TOKEN` gets the App token; no `secrets.SSO_TOKEN` left. `actionlint` reports nothing and `grep -rnE "permission-.*: write" .github/workflows` is empty (BR-006, BR-012, BR-013) |
| 8.2 IdP log and token comments | `src/sso.py`, `src/settings.py`, `src/main.py` | `grep -rn "admin:org" src` is empty; an empty `samlIdentityProvider` logs the causes of BR-006 instead of "has no SAML IdP"; `python -m py_compile src/*.py` passes (BR-006) |
| 8.3 `sso` switch | `src/mapping.py`, `config/user-map.example.yml` | With `sso: false` and `SSO_TOKEN` set, no SSO call and the email comes from `users`; without the key, the SSO is on; `py_compile` passes (BR-006) |
| 8.4 Install guide | `README.md`, `examples/notify-stub.yml` | The README explains both modes, the App permissions and that its secrets live in the central repo only; `grep -n "SSO_TOKEN" README.md examples/notify-stub.yml` shows no secret to create (BR-006, BR-015) |
| 8.5 Rule status | `docs/PRD.md` | BR-006 and BR-002 "Today" lines cite the new `file:line`; BR-006 is **done** |

### Phase 9: automated tests (pytest)

Status: **done**. ADR-0012, `requirements-dev.txt`, `pytest.ini` and `tests/`: 164 tests, every rule from BR-001 to BR-012 selectable with `-k brNNN`. `tests/conftest.py` fakes `requests.get` and `requests.post`, fails a test that reaches a URL with no fake route, and fails a test whose log holds a webhook, a token or an email; `tests/test_guards.py` proves both guards.

Goal: every accept and refuse criterion of BR-001 to BR-012 that lives in the Python code has a pytest test, so a change that breaks a rule fails before it reaches a real PR.

Before code:

- An ADR for the test dependency. `pytest` goes into `requirements-dev.txt`; `requirements.txt`, which the workflows and Jenkins install, does not change. The ADR also decides whether a workflow runs the tests: if it does, it runs only in the central repo, on PRs that touch `src/`, `config/*.example.yml` or `tests/`, never from a stub (ADR-0002).
- AGENTS.md: "Automated tests only when requested" becomes the `pytest` command, and the definition of done adds "pytest passes".

Constraints:

- No network. A fixture replaces `requests.get` and `requests.post` and fails any test that reaches a real URL. HTTP answers come from fakes defined in the test or JSON files under `tests/fixtures/`.
- No real secrets or data. Payloads and maps use `org/repo`, `jane`, `example.com` (BR-015).
- Fixed clock. A test that depends on time patches `routines._now` or passes `now` to `waiting_time`, `in_grace` and `last_week`. No extra library for the clock.
- Each test name carries the rule id, such as `test_br003_commented_review_sends_nothing`, so `pytest -k br003` runs one rule.
- An autouse fixture checks the captured output of every test: no webhook URL, no token and no email in the log (AGENTS.md, BR-012).

Out of scope for pytest: the job `if:` and the concurrency group (BR-013, BR-014) are GitHub expressions, not Python. actionlint and a real PR keep validating them.

Scenarios:

| Rule | Accept | Refuse |
|---|---|---|
| BR-001 | Non-draft PR opened: one channel card with title, author, branch and @mentions; the author is not among the mentioned | Draft PR: no POST (script safeguard) |
| BR-002 | Review requested from a user: DM to the reviewer. From a team with the App token in `SSO_TOKEN`: one DM per member, except the author and bots | Team without `SSO_TOKEN`: logged, no DM |
| BR-003 | `approved` and `changes_requested`: DM to the author with the matching title | `commented`: no DM |
| BR-004 | Code comment and conversation comment by someone else: DM with an excerpt cut at 200 characters and the comment link | Comment by the author, by a bot, or on an issue that is not a PR: no DM |
| BR-005 | Merged and closed without merge, the author's own close included: DM with the matching card | |
| BR-006 | Order SSO, then `users`, then `email_domain`; the SSO is called once per run, and only when a route needs an email; `sso: false` with a token set makes no SSO call | No source resolves: DM skipped and the log names the login. SSO error or no IdP visible: falls back to the user map. Missing `config/user-map.yml`: logged, no @mentions. No `sso` key: SSO on |
| BR-007 | One card grouped by repo with days open; a repo with no open PR stays off the card | No open PR anywhere: no POST. One repo fails: the others continue. Every repo fails: exit 1 |
| BR-008 | 10 days open with 5 in draft is not stale at `stale_days: 7`; the backlog card at exactly `backlog_threshold`; the grace period skips the weekend and a later `ready_for_review` cancels it; `mergeable: false` with a human author sends a conflict DM | One PR below the threshold: no backlog card. Bot author or `mergeable: null`: no conflict DM. No `TEAMS_DM_WEBHOOK`: no `mergeable` call |
| BR-009 | Week bounds from Monday 00:00 to the next Monday 00:00 in the registry timezone; the closed-PR walk stops at the first page older than the week | A head branch that is long-lived does not count. A repo without `base` is skipped with a log |
| BR-010 | Range from `GIT_PREVIOUS_SUCCESSFUL_COMMIT` to `GIT_COMMIT`; `TEAMS_DEPLOY_WEBHOOK` wins over the channel | First build: only the last commit |
| BR-011 | `DEPLOY_STATUS=failure`: failure card with the build link and no GitHub call; an empty head leaves out the commit fact | `aborted`: no card, exit 0 |
| BR-012 | A failed POST on a PR event exits 0; a failed DM posts an error card; a failed routine channel card exits 1; a failed deploy card exits 1 | A failed error card is only logged, with no second error card |

Also covered: the registry defaults and fallbacks (missing file, invalid `timezone`, non-positive numbers, `repos` that is not a map), the card limit of 100 items with "… and N more", and the Markdown escape of PR titles.

Accept for the phase:

- `pytest` passes offline, with no environment variable set.
- BR-001 to BR-012 each have at least one accept test and, where the table lists one, one refuse test.
- A test that makes a real HTTP call fails.
