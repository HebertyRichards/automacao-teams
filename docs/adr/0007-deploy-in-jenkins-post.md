# ADR-0007: Deploy card in the Jenkins `post`

Status: Accepted, 2026-12-04

## Context

The current `Jenkinsfile` notifies in its own stage after the deploy. If the POST fails, the build turns red even though the deploy is done, and a deploy that breaks tells nobody.

## Decision

The notification moves out of the stages into the pipeline `post` block: `success` sends the deploy card (BR-010) and `failure` sends the failure card (BR-011). Both calls sit inside `catchError(buildResult: <current result>, stageResult: 'UNSTABLE')`, so a Teams failure never changes the build result. `aborted` does not notify.

## Consequences

- The template `Jenkinsfile` becomes an example `post` block to paste into the real pipeline, not a complete pipeline.
- Deploy mode needs a success or failure signal (`DEPLOY_STATUS`) and the build URL (`BUILD_URL`, which Jenkins already exports).
