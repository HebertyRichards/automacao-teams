// Example deploy notification for a Jenkins pipeline (BR-010, BR-011, BR-012,
// ADR-0007). Paste the `post` block and the `notifyTeams` helper into the real
// pipeline; the stages below are placeholders.
//
// - success: posts the deploy card with the commits of the build (BR-010).
// - failure: posts the failure card with the build link (BR-011).
// - aborted: no card (BR-011).
// - A Teams failure never changes the build result: only the post stage turns
//   unstable (BR-012).
//
// Jenkins credentials:
//   github-token (Secret text)            reads the project repo (compare API)
//                                         and, when the central repo is
//                                         private, downloads it
//   teams-channel-webhook (Secret text)   Power Automate flow of the channel
//   teams-deploy-webhook-<env> (optional) a separate deploy channel
//
// TEAMS_CENTRAL_REF must be pinned to a commit SHA of the central repo, like
// the stub in Actions. GIT_COMMIT, GIT_PREVIOUS_SUCCESSFUL_COMMIT and
// BUILD_URL are exported by Jenkins.

pipeline {
  agent any

  parameters {
    choice(
      name: 'DEPLOY_ENV',
      choices: ['dev', 'staging', 'production'],
      description: 'Target environment'
    )
  }

  environment {
    GITHUB_TOKEN          = credentials('github-token')
    GITHUB_REPOSITORY     = 'org/repo'
    DEPLOY_PROJECT        = 'my-app'
    DEPLOY_ENV            = "${params.DEPLOY_ENV}"

    // Default: the deploy card goes to the same channel as the PR cards.
    TEAMS_CHANNEL_WEBHOOK = credentials('teams-channel-webhook')

    // Separate deploy channel per environment? Uncomment: when set, it takes
    // priority over the channel above.
    // TEAMS_DEPLOY_WEBHOOK = credentials("teams-deploy-webhook-${params.DEPLOY_ENV}")

    TEAMS_CENTRAL_REPO    = 'org/teams-central'
    TEAMS_CENTRAL_REF     = '0000000000000000000000000000000000000000' // central repo commit
  }

  stages {
    stage('Deploy') {
      steps {
        echo "Deploying to ${params.DEPLOY_ENV}"
        // ... your real deploy here ...
      }
    }
  }

  post {
    success { notifyTeams('success') }
    failure { notifyTeams('failure') }
    // aborted: no card (BR-011)
  }
}

def notifyTeams(String status) {
  // BR-012: a Teams failure never changes the build result; only the post
  // stage turns unstable.
  catchError(buildResult: currentBuild.currentResult, stageResult: 'UNSTABLE') {
    withEnv(["NOTIFY_MODE=deploy", "DEPLOY_STATUS=${status}"]) {
      // Single quotes: Groovy does not interpolate the secrets; the shell
      // reads them from the environment and Jenkins masks them in the log.
      sh '''
        set -eu
        rm -rf .teams-notify && mkdir .teams-notify
        curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" \
          "https://api.github.com/repos/$TEAMS_CENTRAL_REPO/tarball/$TEAMS_CENTRAL_REF" \
          | tar -xz --strip-components=1 -C .teams-notify
        python3 -m venv .teams-notify/.venv
        .teams-notify/.venv/bin/pip install -q --disable-pip-version-check -r .teams-notify/requirements.txt
        .teams-notify/.venv/bin/python .teams-notify/src/main.py
      '''
    }
  }
}
