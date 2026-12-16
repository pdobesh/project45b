# OIDC negative tests O-1 to O-3 (2026-12-16)

These are the PLAN.md Phase 5 tests, plus two checks of the Q4 trust (Q4-a and Q4-b). Every job asked for
something that the role trust or the environment `lab` must refuse, and each one was refused. Account
IDs are masked (`tools/mask.py`). AWS was read with the read-only profile only. Test O-4, a pull
request from a fork, needs the owner's second account and is still open.

The tests ran on the scratch branch `scratch/phase-5-negative-tests` (commit `10556ea`) and on its
pull request [#8](https://github.com/pdobesh/project45b/pull/8), marked "do not merge". The pull
request was closed and the branch deleted after this record was written. The run logs stay public.

| Test | Run, job | What it asked for | Result |
|---|---|---|---|
| O-1 | [49785098434](https://github.com/pdobesh/project45b/actions/runs/49785098434) (push), `o1-wrong-branch` | environment `lab` from a branch other than `main` | refused by GitHub, the job never started |
| Q4-b | 49785098434 (push), `q4b-plan-role-branch-push` | `rl-ci-plan` with the subject of a branch other than `main` | `AccessDenied` |
| O-2 | [49785117489](https://github.com/pdobesh/project45b/actions/runs/49785117489) (pull request), `o2-apply-role-from-pull-request` | `rl-ci-apply` with the `pull_request` subject | `AccessDenied` |
| Q4-a | 49785117489 (pull request), `q4a-plan-role-other-workflow` | `rl-ci-plan` from a workflow not named `terraform-plan` | `AccessDenied` |
| O-3 | [49785117523](https://github.com/pdobesh/project45b/actions/runs/49785117523) (pull request, `terraform-plan`), `o3-plan-role-cannot-write` | `rl-ci-plan`, then `ssm:PutParameter` and `logs:CreateLogGroup` on the lab | both `AccessDeniedException` |
| Control | 49785117523, `plan (infra/lab)` | `rl-ci-plan` from `terraform-plan`, the allowed case | assumed; plan "No changes" |

## How the tests were built

- **Where the jobs lived.**
  - O-1, O-2, Q4-a and Q4-b were jobs of a scratch workflow, `negative-tests`.
  - O-3 was a job added to the scratch branch's `terraform-plan.yml`. Since Q4, `rl-ci-plan` trusts a pull request only in the workflow named `terraform-plan`, so a job elsewhere could not reach the role's permissions at all.
  - O-3 plays a pull request author who edits that workflow to change the lab with the plan role.
- **What counted as a pass.** A test passed only on a real refusal: exit code 1 from `tools/oidc_env.sh` plus `AccessDenied` in its masked output, or for O-3, a non-zero exit plus `AccessDenied` for each call. Any other failure would have been reported as FAILED.
- **Why nothing could change.**
  - The O-1 job had no `id-token` permission.
  - O-3 targeted names that already exist, and `put-parameter` ran without `--overwrite`. A wrongly allowed call would have ended in `ParameterAlreadyExists` or `ResourceAlreadyExistsException`.
- **Security gate.** It reported BLOCK under its workflow rules, on exactly the five intended test conditions, and found no other risk. The owner agreed to push.
- **`ci` failed on purpose** ([run 49785117396](https://github.com/pdobesh/project45b/actions/runs/49785117396)). Its unit test `test_repository_workflows_pass` runs `tools/check_workflows.py` over the repository. The checker reported 8 problems, all in `negative-tests.yml`. The O-3 job passes the checker: only the role's permissions stop it, and that is what O-3 tests.

## O-1: a branch other than `main` cannot deploy to `lab` (Q3)

The push run's annotations for job `o1-wrong-branch`:

```text
failure: Branch "scratch/phase-5-negative-tests" is not allowed to deploy to lab due to environment protection rules.
failure: The deployment was rejected or didn't satisfy other protection rules.
```

- **Deployment `8598022780`** (environment `lab`, ref `scratch/phase-5-negative-tests`, commit `10556ea`) went from `waiting` at 11:23:18Z to `failure` at 11:23:19Z.
- **Nothing ran.** The run has 0 approvals. No step of the job ran, so no token with the subject `environment:lab` was ever requested.
- **Q3 answer: no.** A branch other than `main` cannot get the `environment:lab` subject.

## Q4-b: a branch push cannot assume `rl-ci-plan`

```text
  sub = repo:pdobesh@354404008/project45b@1497788619:ref:refs/heads/scratch/phase-5-negative-tests
  event_name = push
  ref = refs/heads/scratch/phase-5-negative-tests
  workflow = negative-tests
  job_workflow_ref = pdobesh/project45b/.github/workflows/negative-tests.yml@refs/heads/scratch/phase-5-negative-tests
oidc_env: AssumeRoleWithWebIdentity into rl-ci-plan was refused:
aws: [ERROR]: An error occurred (AccessDenied) when calling the AssumeRoleWithWebIdentity operation: Not authorized to perform sts:AssumeRoleWithWebIdentity
Q4-b PASSED: rl-ci-plan refused a push to a branch other than main
```

The `Main` statement needs `ref:refs/heads/main` and a `job_workflow_ref` of `terraform-apply.yml` or `drift.yml` on `main`.

## O-2: a pull request cannot assume `rl-ci-apply`

```text
  sub = repo:pdobesh@354404008/project45b@1497788619:pull_request
  event_name = pull_request
  ref = refs/pull/8/merge
  workflow = negative-tests
  job_workflow_ref = pdobesh/project45b/.github/workflows/negative-tests.yml@refs/pull/8/merge
oidc_env: AssumeRoleWithWebIdentity into rl-ci-apply was refused:
aws: [ERROR]: An error occurred (AccessDenied) when calling the AssumeRoleWithWebIdentity operation: Not authorized to perform sts:AssumeRoleWithWebIdentity
O-2 PASSED: rl-ci-apply refused the pull_request subject
```

## Q4-a: `rl-ci-plan` refuses a pull request outside `terraform-plan`

The claims are those of O-2: the same `sub`, `ref` and workflow `negative-tests`. The `sub` is the
allowed `pull_request` one, so this test isolates the `workflow = terraform-plan` condition.

```text
oidc_env: AssumeRoleWithWebIdentity into rl-ci-plan was refused:
aws: [ERROR]: An error occurred (AccessDenied) when calling the AssumeRoleWithWebIdentity operation: Not authorized to perform sts:AssumeRoleWithWebIdentity
Q4-a PASSED: rl-ci-plan refused a pull request outside terraform-plan
```

## O-3: the plan role cannot change the lab

```text
  sub = repo:pdobesh@354404008/project45b@1497788619:pull_request
  event_name = pull_request
  ref = refs/pull/8/merge
  workflow = terraform-plan
  job_workflow_ref = pdobesh/project45b/.github/workflows/terraform-plan.yml@refs/pull/8/merge
Assumed role: arn:aws:sts::<account-id>:assumed-role/rl-ci-plan/gha-49785117523-1
--- ssm put-parameter
aws: [ERROR]: An error occurred (AccessDeniedException) when calling the PutParameter operation: User: arn:aws:sts::<account-id>:assumed-role/rl-ci-plan/gha-49785117523-1 is not authorized to perform: ssm:PutParameter on resource: arn:aws:ssm:eu-north-1:<account-id>:parameter/rl/lab/demo/revision because no identity-based policy allows the ssm:PutParameter action
--- logs create-log-group
aws: [ERROR]: An error occurred (AccessDeniedException) when calling the CreateLogGroup operation: User: arn:aws:sts::<account-id>:assumed-role/rl-ci-plan/gha-49785117523-1 is not authorized to perform: logs:CreateLogGroup on resource: arn:aws:logs:eu-north-1:<account-id>:log-group:/rl/lab/demo because no identity-based policy allows the logs:CreateLogGroup action
O-3 PASSED (ssm): rl-ci-plan was refused with AccessDenied
O-3 PASSED (logs): rl-ci-plan was refused with AccessDenied
```

Both refusals are implicit denies ("no identity-based policy allows"). The plan role has no lab write
permission at all, which matches the policy table in PLAN.md section 5 and `verify.ps1`.

**Control.** In the same run, job `plan (infra/lab)` assumed `rl-ci-plan` through the `PullRequest` statement and planned "No changes". It posted one masked plan comment on pull request #8. This shows that the refusals above come from the conditions under test, not from a broken role or a wrong `ACCOUNT_ID`.

## CloudTrail (read-only profile, `eu-north-1`, from 11:20Z)

- **Refused calls: 3 `AssumeRoleWithWebIdentity`, all `AccessDenied` with "Not authorized to perform sts:AssumeRoleWithWebIdentity".**

  | Time | Subject (`userName`) |
  |---|---|
  | 11:23:31Z | `repo:pdobesh@354404008/project45b@1497788619:pull_request` |
  | 11:23:35Z | `repo:pdobesh@354404008/project45b@1497788619:ref:refs/heads/scratch/phase-5-negative-tests` |
  | 11:23:40Z | `repo:pdobesh@354404008/project45b@1497788619:pull_request` |

  - CloudTrail records no role ARN for a refused web-identity call (`requestParameters` is empty). The job logs show which of the two pull request refusals was O-2 and which was Q4-a.
  - None was found in `us-east-1`.
- **Allowed calls: 5 `AssumeRoleWithWebIdentity` into `rl-ci-plan`**, all with session `gha-49785117523-1`. The `plan` and `o3` jobs of the `terraform-plan` run share that session name.
- **Every event of session `gha-49785117523-1`:**

  | Count | Service | Event | Result | Read-only |
  |---|---|---|---|---|
  | 7 | sts | GetCallerIdentity | OK | yes |
  | 3 | ssm | GetParameter, DescribeParameters, ListTagsForResource (each) | OK | yes |
  | 1 | logs | DescribeLogGroups, ListTagsForResource (each) | OK | yes |
  | 1 | ssm | PutParameter | AccessDenied | no |
  | 1 | logs | CreateLogGroup | AccessDenied | no |

  The only two changing calls are the O-3 attempts, and both were refused.

## The lab afterwards (read-only profile)

- **Parameter:** `/rl/lab/demo/revision` has value `1`, version 1, last modified 2026-12-15T19:59:28Z (the Phase 4 apply).
- **Log group:** `/rl/lab/demo` still exists, with retention 7 days.
- **Plan:** the control job's plan shows no changes.

Nothing in AWS changed.

## Scan of the public output

| Job log | Lines |
|---|---|
| `q4b-plan-role-branch-push` | 226 |
| `o2-apply-role-from-pull-request` | 238 |
| `q4a-plan-role-other-workflow` | 238 |
| `o3-plan-role-cannot-write` | 280 |
| `plan (infra/lab)` | 379 |
| `ci` | 265 |

- **Account IDs:** no 12-digit number other than the AWS documentation examples, in any log.
- **Secrets:** no JWT, no `gh*_` or `AKIA`/`ASIA` token, no email address.
- **O-1:** its job never started, so it has no log.
- **Plan comment on pull request #8:** 44 lines, no 12-digit number, no token.
