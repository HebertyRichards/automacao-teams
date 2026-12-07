# automacao-teams

Template that notifies Microsoft Teams about GitHub pull requests and Jenkins deploys. GitHub Actions and Jenkins POST to Power Automate flows, and the flows post to Teams. There is no server and no Azure Bot.

The rules live in [`docs/PRD.md`](docs/PRD.md), the vocabulary in [`CONTEXT.md`](CONTEXT.md) and the decisions in [`docs/adr/`](docs/adr/). This README covers installation and troubleshooting.

## What it sends

| Trigger | Destination | Card | Rule |
|---|---|---|---|
| PR opened, reopened or out of draft | channel | New PR, with @mentions of the approvers and reviewer groups | BR-001 |
| Review requested from a user or a team | DM to each reviewer | Review requested | BR-002 |
| Review submitted as approved or changes requested | DM to the author | Approved / changes requested | BR-003 |
| Code comment or conversation comment by someone else | DM to the author | Comment, with an excerpt and a link | BR-004 |
| PR closed | DM to the author | Merged (with `source → target`) or closed without merge | BR-005 |
| Monday, Wednesday and Friday | channel | Open PRs of every repo in the registry | BR-007 |
| Every business day | channel, DM | Full review queue, stale PRs; DM to the author of a PR with conflicts | BR-008 |
| Every Monday | channel | PRs merged into each base branch last week | BR-009 |
| Jenkins build succeeded | deploy channel | Deploy, with the commits of the range | BR-010 |
| Jenkins build failed | deploy channel | Deploy failed, with the build link | BR-011 |

Bots never trigger a notification and never get a DM. A draft PR is not announced. A comment by the author on their own PR does not notify.

## How it is laid out

```
project repo (stub)  --workflow_call-->  central repo: pr-notify.yml  --POST-->  Power Automate  -->  Teams
central repo: routines.yml (cron)                                     --POST-->  Power Automate  -->  Teams
Jenkins post block (downloads the central repo)                       --POST-->  Power Automate  -->  Teams
```

- The organization creates its own central repo from this template. It holds the code, `config/user-map.yml`, `config/repos.yml` and the scheduled routines (ADR-0001).
- Each project repo has a stub, [`examples/notify-stub.yml`](examples/notify-stub.yml), that declares the PR events and calls the reusable workflow of the central repo, pinned by SHA.
- Every filter (draft, bot, author, review state) is in the job `if:`, so an event that sends no message starts no job and is not billed (BR-013, ADR-0002).
- The routines run once per organization, in the central repo, never in the project repos (ADR-0009).
- A single-repo organization uses the central repo as its own caller: [`.github/workflows/notify.yml`](.github/workflows/notify.yml) already does that.

## Installation

### 1. Create the central repo

Create a repo in your organization from this template, for example `org/teams-central`. Everything below happens in it unless a step says otherwise.

### 2. Create the Power Automate flows

In Power Automate, create one flow per destination. Each one uses the trigger "When a Teams webhook request is received" and the action "Post card in a chat or channel".

In the trigger, set "Who can trigger the flow?" to "Anyone". With "Any user in my tenant", the URL comes without the `sig` parameter and GitHub gets HTTP 401.

| Flow | Post as | Post in | Recipient | Adaptive Card | Secret |
|---|---|---|---|---|---|
| Channel | Flow bot | Group chat or Channel, pick yours | | `triggerBody()?['card']` | `TEAMS_CHANNEL_WEBHOOK` |
| DM | Flow bot | Chat with Flow bot | `triggerBody()?['recipient']` | `triggerBody()?['card']` | `TEAMS_DM_WEBHOOK` |
| Deploy (optional) | Flow bot | Group chat or Channel | | `triggerBody()?['card']` | `TEAMS_DEPLOY_WEBHOOK` (Jenkins) |

Save each flow, open the trigger and copy the HTTP POST URL. It must end with `&sig=...`. The payloads are `{"card": {...}}` for the channel and deploy flows and `{"recipient": "<email>", "card": {...}}` for the DM flow.

The Flow bot DMs only native users of the tenant. A guest gets nothing, and the flow run history shows the failure.

### 3. Fill in the config

Copy the examples and fill them in. The template ships only the examples.

```bash
cp config/user-map.example.yml config/user-map.yml
cp config/repos.example.yml config/repos.yml
```

`config/user-map.yml` maps GitHub logins to Teams emails and lists the approvers and reviewer groups mentioned on the new PR card. The email of a person is resolved in this order (BR-006, ADR-0006):

1. the org SAML SSO, in automatic mode (step 4) and unless the user map says `sso: false`;
2. `users` in the user map;
3. `<login>@<email_domain>`, when `email_domain` is set.

A login none of them resolves gets no DM, and the log names the login. `sso: false` turns the SSO lookup off even with the App set; a missing `sso` key means `true`.

`config/repos.yml` is the registry: the repos the routines read, the base branch of each one and the routine settings (`timezone`, `backlog_threshold`, `stale_days`). A repo without `base` is left out of the weekly metrics. Without the file, the routines read the central repo only.

### 4. Add the secrets

| Secret | Where | Needed | Value |
|---|---|---|---|
| `TEAMS_CHANNEL_WEBHOOK` | org, or each project repo and the central repo | yes | URL of the channel flow |
| `TEAMS_DM_WEBHOOK` | same | no; DMs are skipped without it | URL of the DM flow |
| `TEAMS_APP_CLIENT_ID` | central repo only | automatic mode | Client ID of the read-only GitHub App |
| `TEAMS_APP_PRIVATE_KEY` | central repo only | automatic mode | Private key (`.pem`) of the same App |
| `REPOS_READ_TOKEN` | central repo | manual mode with more than one repo in the registry | PAT of an org member with read access to every repo of the registry |
| `CENTRAL_REPO_TOKEN` | org or each project repo | only when the central repo is private and is not the caller | Fine-grained PAT or GitHub App with `Contents: Read` on the central repo |

The reusable workflow gets the secrets of the caller through `secrets: inherit`, not the secrets of the central repo (ADR-0008). Org secrets visible to every project repo are the shortest path for the webhooks. The routines run in the central repo, so it needs the webhooks too.

There is no `SSO_TOKEN` secret. `SSO_TOKEN` is only the variable the workflow fills with the App token.

#### Automatic mode: the read-only GitHub App

An org owner creates the App (org Settings > Developer settings > GitHub Apps > New GitHub App):

- Webhook: off. The App receives no event; it only gives the workflows a token.
- Repository permissions: `Pull requests: Read` and `Issues: Read`.
- Organization permissions: `Members: Read`.
- No write permission. A leaked token then cannot change code, settings or secrets, and it expires within one hour anyway.

Install it on the org, on all repos or on the repos of the registry. Copy its Client ID into `TEAMS_APP_CLIENT_ID`, generate a private key and paste the whole `.pem` into `TEAMS_APP_PRIVATE_KEY`, both in the central repo.

Each job of the central repo turns them into a token (step "Create the App token"), revoked at the end of the job. The workflows ask only read permissions. The token feeds:

- the SSO email lookup (BR-006) and the members of a team review request (BR-002);
- the routines' reads of every repo in the registry (BR-007 to BR-009), so `REPOS_READ_TOKEN` is not needed.

The SAML identities exist only when the org has SAML SSO (GitHub Enterprise Cloud) set on the org itself. Without it, the App still reads the repos and the emails come from the user map.

The App secrets stay in the central repo, so the PR events of a project repo run without them: their emails come from the user map, and a review requested from a team is logged and skipped. The central repo's own PR events and the routines use the App.

#### Manual mode: user map and a member's PAT

Without the App, emails come from `users` and `email_domain`. For the routines to read more than the central repo, an org member creates `REPOS_READ_TOKEN`:

- fine-grained PAT, resource owner the org, `Pull requests: Read` and `Issues: Read` on the repos of the registry. It can be read-only;
- or a classic PAT. It needs the `repo` scope to read private repos, and that scope also writes.

When the org uses SAML SSO, authorize the PAT for the org (Settings > Developer settings > Personal access tokens, then "Configure SSO" next to the token). A PAT expires, so someone must renew it; the App token does not need that.

### 5. Let the project repos call a private central repo

When the central repo is private, open its Settings > Actions > General > Access and allow access from repositories in the organization. The checkout of the scripts then uses `CENTRAL_REPO_TOKEN`.

### 6. Add the stub to each project repo

Copy [`examples/notify-stub.yml`](examples/notify-stub.yml) to `.github/workflows/teams-notify.yml` in the project repo. Replace `org/teams-central` with your central repo and the zeros with a commit SHA of it.

A PR that adds the stub already runs it for its own `pull_request` events. GitHub runs `issue_comment` workflows from the default branch only, so conversation comments notify after the stub is merged.

Do not add events to the stub. Each event in `on:` has a rule in the PRD, and the filters in the reusable workflow assume these events only.

### 7. Turn on the routines

[`.github/workflows/routines.yml`](.github/workflows/routines.yml) runs the routines in the central repo. GitHub runs `schedule` in UTC, and the registry `timezone` does not move the crons.

| Routine | Default cron (UTC) | In America/Sao_Paulo |
|---|---|---|
| Digest (BR-007) | `0 11 * * 1,3,5` | Mon, Wed, Fri 8:00 |
| Daily routine (BR-008) | `0 18 * * 1-5` | Mon to Fri 15:00 |
| Weekly metrics (BR-009) | `30 11 * * 1` | Mon 8:30 |

To change a time, edit the cron and the same string in the "Pick the routine" step of the workflow. To test a routine, run the workflow by hand (Actions > Teams routines > Run workflow) and pick it.

The daily routine skips Saturday and Sunday in the grace period. It does not know holidays.

### 8. Add the deploy notification to Jenkins

Paste the `post` block and the `notifyTeams` helper of the [`Jenkinsfile`](Jenkinsfile) into the real pipeline, then set:

- `GITHUB_REPOSITORY` and `DEPLOY_PROJECT` for the project;
- `TEAMS_CENTRAL_REPO` and `TEAMS_CENTRAL_REF`, the central repo and a commit SHA of it;
- the Jenkins credentials `github-token` and `teams-channel-webhook` (Secret text), and optionally `teams-deploy-webhook-<env>` for a separate deploy channel.

The agent needs `curl`, `tar` and `python3` with `venv`. The helper downloads the central repo at the pinned SHA into `.teams-notify`, installs the requirements in a venv and runs the deploy mode.

| Build result | Card |
|---|---|
| success | deploy card with the commits from `GIT_PREVIOUS_SUCCESSFUL_COMMIT` to `GIT_COMMIT`; the first build shows only the last commit |
| failure | failure card with environment, commit and an "Open build" link |
| aborted | none |

A Teams failure turns only the post stage unstable. It never changes the build result (BR-012).

## Updating

The stubs and the Jenkinsfile run the central repo at a pinned SHA, so a change in the central repo reaches a project only when its pin moves. To roll out a new version, update the SHA in each stub and `TEAMS_CENTRAL_REF` in each Jenkinsfile. The config files are read at the same SHA, so a new person in `user-map.yml` also needs the pin moved.

## Troubleshooting

A notification error never fails a PR job (BR-012). Look at the job log first, then at the flow run history.

| Log line or symptom | Where | Cause |
|---|---|---|
| No job ran | Actions tab | Expected for a draft, a bot or an author's own comment. Otherwise, the stub is missing or not on the branch, or the event is not in `on:` |
| Job skipped | Actions tab | The job `if:` filtered the event, as designed |
| `Teams POST failed: HTTP 401` | job log | The flow trigger is not set to "Anyone", or the URL has no `sig` |
| `TEAMS_DM_WEBHOOK is not set; DM skipped.` | job log | The secret is not visible to the caller repo |
| `No email for <login>.` | job log | The login is in neither the SSO nor `users`, and `email_domain` is not set |
| Step "Create the App token" failed, job green | job log | Wrong `TEAMS_APP_CLIENT_ID` or `TEAMS_APP_PRIVATE_KEY`, or the App is not installed on the org; SSO and team members were skipped and the user map was used |
| `SSO lookup failed (...)` | job log | The App token lacks `Members: Read` or the query failed; the user map was used instead |
| `No SAML IdP visible for org <org>: ...` | job log | No SAML SSO on the org, SAML set at the enterprise level, or a token that cannot see it; the user map was used instead |
| `SSO off in the user map (sso: false); using the user map.` | job log | Expected with `sso: false` |
| `Review requested from team <slug>; SSO_TOKEN not set (no App token), ...` | job log | A PR event of a project repo (the App secrets live in the central repo only), manual mode, or the App token step failed |
| `DM to <login> failed (...)` | job log and channel | The DM POST failed; the channel got an error card |
| `<repo>: not read (...)` | routine log | The App is not installed on that repo, or `REPOS_READ_TOKEN` does not reach it; the other repos continue |
| Job green, DM never arrives | Power Automate run history | The flow answered 202 and failed later, usually because the email is a guest or not in the tenant |

The flow always answers 202 first, so a failure inside Power Automate never shows in Actions.

## Cost

GitHub bills each job rounded up to one minute, and these jobs last a few seconds. The cost is the number of jobs:

- every filter is in the job `if:`, and a skipped job is not billed;
- a PR event starts at most one job;
- the routines run once per organization, not once per repo.

## Development

See [`AGENTS.md`](AGENTS.md) for the project rules and the commands that simulate a PR event, a routine or a deploy locally.

Run the tests before a PR. They need no network and no secret (ADR-0012):

```bash
pip install -r requirements-dev.txt
python -m pytest            # all rules
python -m pytest -k br006   # one rule
```
