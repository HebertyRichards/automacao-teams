# AGENTS.md

Template that notifies Microsoft Teams about GitHub PRs (via GitHub Actions) and deploys (via Jenkins), posting to Power Automate flows. Python 3.12, no server.

## Read before changing anything

1. `CONTEXT.md`: vocabulary. Use these names in code, comments and cards.
2. `docs/PRD.md`: BR-NNN rules, accept criteria, status of each rule.
3. `docs/adr/`: decisions already made. Do not contradict an accepted ADR in silence; if the change needs it, stop and ask.

`README.md` is the installation and troubleshooting guide, written from the PRD. It is not a source of truth for rules: when a rule changes, change the PRD first, then the README.

## Spec before code

- A new or changed rule goes into `docs/PRD.md` first, with a BR-NNN id, an accept criterion and a refused case. Code comes after.
- An architecture decision (dependency, new secret, new workflow, change of usage model) becomes a new ADR in `docs/adr/` and one line in `docs/adr/README.md`.
- When you finish a BR, update its status in the PRD (`done`, `partial`, `todo`) and its "Today" line with `file:line`.
- A new domain term goes into `CONTEXT.md`.

## Project rules

- Neutrality (BR-015). Code, comments, docs and examples do not name a company, client, tenant or other repo. Examples use `example.com`, `org/repo`, `jane`. Real data lives only in `config/` and in secrets.
- Do not copy comments or texts from other projects. Write the ones here from the PRD.
- Cost (ADR-0002). A filter that can be expressed with the payload goes in the job `if:`, with a comment citing the BR. Never add `schedule` to a workflow called by the project repos. Never add an event to `on:` without a matching BR.
- Best-effort (BR-012). A notification error on a PR event is logged and the process exits 0. A scheduled routine exits with an error only when all repos failed.
- Nothing is stored between runs: no repo variable, no file, no message id (ADR-0003).
- Pin third-party actions by SHA, with the version in a comment.
- Never log a secret or an email. A GitHub login is fine.
- A new Python dependency needs an ADR.
- Docs, code comments, log messages and card text are in English.

## Structure

```
.github/workflows/pr-notify.yml  reusable workflow for PR events; filters in the job if:
.github/workflows/notify.yml     this repo calling its own reusable workflow
.github/workflows/routines.yml   scheduled routines: digest, daily routine, metrics
.github/actionlint.yaml          actionlint exceptions
examples/notify-stub.yml         stub a project repo copies
src/main.py                      entry point; routes by event, deploy mode or routine
src/routines.py                  digest, daily routine and weekly metrics
src/registry.py                  reads config/repos.yml
src/notify.py                    DM path shared by PR events and routines
src/models.py                    GitHub payloads (Pydantic)
src/settings.py                  environment variables
src/cards.py                     Adaptive Cards
src/teams.py                     POST to the Power Automate flows
src/mapping.py                   reads config/user-map.yml
src/sso.py                       login to email via SAML SSO
src/github_pr.py                 PRs, timeline and team members (REST API)
src/deploy.py                    commits of the deploy range
config/user-map.example.yml      user map template, neutral; the template ships no config/user-map.yml
config/repos.example.yml         registry template, neutral
tests/                           pytest, offline (ADR-0012); conftest.py fakes HTTP and checks the log
Jenkinsfile                      example post block for the deploy notification
docs/PRD.md                      business rules
docs/adr/                        decisions
```

The target design (central repo, stub, registry, scheduled routines) is in the PRD, section 4, and in ADR-0001.

## Commands

```bash
pip install -r requirements-dev.txt               # requirements.txt plus pytest
python -m py_compile src/*.py                     # minimum check
python -m pytest                                  # offline; -k br006 runs one rule

# simulate a PR event with a saved payload
GITHUB_EVENT_NAME=pull_request GITHUB_EVENT_PATH=/tmp/event.json \
GITHUB_REPOSITORY=org/repo USER_MAP_PATH=config/user-map.yml \
TEAMS_CHANNEL_WEBHOOK=... python src/main.py

# simulate a deploy
NOTIFY_MODE=deploy GITHUB_REPOSITORY=org/repo GITHUB_TOKEN=... \
DEPLOY_STATUS=success DEPLOY_HEAD=<sha> DEPLOY_BASE=<sha> TEAMS_CHANNEL_WEBHOOK=... python src/main.py

# simulate a failed deploy (no GitHub call)
NOTIFY_MODE=deploy DEPLOY_STATUS=failure GITHUB_REPOSITORY=org/repo \
DEPLOY_HEAD=<sha> BUILD_URL=https://jenkins.example.com/job/my-app/1/ \
TEAMS_CHANNEL_WEBHOOK=... python src/main.py

# simulate a routine (digest, daily or metrics)
NOTIFY_MODE=digest GITHUB_REPOSITORY=org/repo GITHUB_TOKEN=... TEAMS_CHANNEL_WEBHOOK=... python src/main.py

actionlint                                       # if installed; reads .github/actionlint.yaml
```

Tests (ADR-0012): each test name carries its rule id (`test_br006_...`), uses only neutral data and reads the log through the `out` fixture. A test that reaches a URL with no fake route, or logs a webhook, a token or an email, fails. pytest fakes GitHub and Power Automate, so the manual check stays: a test PR in the repo, the channel and the DM in Teams, and the flow run history in Power Automate.

## Definition of done

- Each accept criterion of the BR was checked on a real PR or build, and so was the refused case.
- `python -m py_compile src/*.py` and `python -m pytest` pass, and `actionlint` reports nothing on the changed workflows.
- The BR status in the PRD was updated.
- No commit without an explicit request.
