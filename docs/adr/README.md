# Architecture decisions

One decision per file, numbered in order. An accepted decision is not edited: whoever changes their mind writes a new ADR that replaces it and marks the old one as "Superseded by ADR-NNNN".

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-central-repo-with-reusable-workflow.md) | Central repo with reusable workflow | Accepted |
| [0002](0002-cost-per-job-and-filters-in-if.md) | Cost measured in jobs; filters in the job `if:` | Accepted |
| [0003](0003-digest-instead-of-pinned-list.md) | Stateless digest instead of the pinned list | Accepted |
| [0004](0004-concurrency-per-event-and-action.md) | Concurrency per repo, event and action | Accepted |
| [0005](0005-python-without-build.md) | Python without a build step | Accepted |
| [0006](0006-email-resolution-order.md) | SSO before the manual map in email resolution | Accepted, amended by ADR-0011 |
| [0007](0007-deploy-in-jenkins-post.md) | Deploy card in the Jenkins `post` | Accepted |
| [0008](0008-secrets-from-the-caller.md) | Secrets come from the caller; a token reads a private central repo | Accepted, amended by ADR-0011 |
| [0009](0009-scheduled-routines-workflow.md) | One workflow for the scheduled routines | Accepted, amended by ADR-0011 |
| [0010](0010-org-read-token-and-sso-switch.md) | A read-only GitHub App feeds the SSO token; a switch turns the SSO off | Superseded by ADR-0011 |
| [0011](0011-read-only-app-or-user-map.md) | A read-only GitHub App in the central repo; the user map stays the manual mode | Accepted |
| [0012](0012-pytest-as-dev-dependency.md) | pytest as a development dependency, run by hand | Accepted |
