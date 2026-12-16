# CodeBuild runner: the first two runs (PLAN.md Phase 6, step 3)

Date: 2026-12-16. Workflow `codebuild-experiment.yml`, job `plan (infra/lab) on CodeBuild`, on the
label `codebuild-rl-ci-cb-${{ github.run_id }}-${{ github.run_attempt }}`. Project `rl-ci-cb` and its
webhook as in `bootstrap/ci/experiment.tf` (mode `connection`). All values were read with the
read-only profile or `gh api` and masked; the account ID never appears.

## The runs

| Run | Trigger | Commit | GitHub run (queued → done) | CodeBuild build | Build time | Result |
|---|---|---|---|---|---|---|
| 49892722235 | `pull_request` (PR #15, which added the workflow) | `25f5d0c` | 20:06:30Z → 20:07:08Z | `rl-ci-cb:53d7a2e2-9407-43bf-9151-7d57081672f1` | 37 s (provisioning 2 s, job 30 s) | `SUCCEEDED`; plan "No changes" |
| 49894689413 | `workflow_dispatch` on `main` | `271a158` | 20:15:55Z → 20:16:34Z | `rl-ci-cb:f5694b09-c8d6-4d16-92f9-aa5ed67a5cf1` | 36 s | `SUCCEEDED`; plan "No changes" |

Both builds have the initiator `GitHub-Hookshot/GHA/…`: the webhook started them. From the queued job to
a running build took about one second. CodeBuild bills by the started minute, so each run is billed as
1 minute of `ARM_CONTAINER` small.

## What the job showed (masked job log)

- Runner: `aarch64`, Python 3.12.16, a new runner name per build (the build ID).
- **U3, `CODEBUILD_BUILD_ID` in workflow steps: set**, in both runs. The step tests the variable and
  never prints the environment.
- Caller identity: `arn:aws:sts::<account-id>:assumed-role/rl-ci-cb/AWSCodeBuild-<build id>`. The
  steps hold the credentials of the project's service role. No OIDC token is involved.
- Terraform 1.17.0 (arm64, pinned SHA-256) initialised the lab backend. The plan took the state
  lock with `rl-ci-cb` and reported "No changes. Your infrastructure matches the configuration."
- Log scan of both job logs (222 and 234 lines): no account ID, no access key ID, no JWT, no GitHub
  token, no mention of the container credentials endpoint.
- CodeBuild also posted a commit status, "AWS CodeBuild eu-north-1 (rl-ci-cb)", on the pull request.

## The webhook (U4)

**U4: yes.** With the GitHub App connection, CodeBuild created an ordinary repository webhook, so
`gh api repos/pdobesh/project45b/hooks` lists it, with its deliveries:
- events `workflow_job` and `issue_comment`, payload URL on `codebuild.eu-north-1.amazonaws.com`;
- the URL carries an encrypted token, so it is not copied here.

Every `workflow_job` event of the repository reaches CodeBuild. Its answer to each `queued` delivery
(`.response.payload` of the delivery):

| Delivered (UTC) | Workflow | Sender | Labels | CodeBuild's answer |
|---|---|---|---|---|
| 20:06:31.633 | `ci` | `pdobesh` (354404008) | `ubuntu-24.04` | "No build triggered for specified payload" |
| 20:06:32.116 | `codebuild-experiment` | `pdobesh` (354404008) | `codebuild-rl-ci-cb-49892722235-1` | "Webhook received and build started" (`rl-ci-cb:53d7a2e2…`) |
| 20:15:14.932 | `terraform-apply` | `pdobesh` (354404008) | `ubuntu-24.04` | "No build triggered for specified payload" |
| 20:15:15.128 | `ci` | `pdobesh` (354404008) | `ubuntu-24.04` | "No build triggered for specified payload" |
| 20:15:58.954 | `codebuild-experiment` | `pdobesh` (354404008) | `codebuild-rl-ci-cb-49894689413-1` | "Webhook received and build started" (`rl-ci-cb:f5694b09…`) |

So the `WORKFLOW_NAME` filter works: jobs of other workflows by the same actor start nothing. Whether
`ACTOR_ACCOUNT_ID` filters these events (U1) needs a sender other than the owner: test C-1.

## Webhook settings CodeBuild chose

`batch-get-projects` shows the webhook as `ACTIVE`, `manualCreation: false`, with
`pullRequestBuildPolicy.requiresCommentApproval = ALL_PULL_REQUESTS` and approver roles
`GITHUB_WRITE`, `GITHUB_MAINTAIN`, `GITHUB_ADMIN`. Terraform did not set this; it is CodeBuild's
default. The owner's own pull request run was not held back. Test C-1 shows whether it holds back a
workflow job from a fork.
