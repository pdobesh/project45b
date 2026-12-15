# First run of `terraform-plan` (2026-12-15)

The first workflow run of this repository with AWS access. It answers PLAN.md questions Q4 and U8 and
proves the secret `ACCOUNT_ID`. Account IDs are masked (`tools/mask.py`).

- Pull request: [#3](https://github.com/pdobesh/project45b/pull/3), "Add infra/lab and the plan workflow (Phase 3)".
- Run: [terraform-plan 49615284995, attempt 1](https://github.com/pdobesh/project45b/actions/runs/49615284995/attempts/1), event `pull_request`, ubuntu-24.04.
- Result: every step succeeded. The plan has 4 to add, 0 to change, 0 to destroy. One plan comment was posted by `github-actions[bot]`.

## ID token claims (log of the step "Assume rl-ci-plan (OIDC)")

`tools/oidc_env.sh` prints the claim names, and the values of a fixed list of claims. It never prints the
token, its `jti` or its signature.

```text
ID token claims: actor, actor_id, aud, base_ref, check_run_id, event_name, exp, head_ref, iat, iss, job_workflow_ref, job_workflow_sha, jti, nbf, ref, ref_protected, ref_type, repository, repository_id, repository_owner, repository_owner_id, repository_visibility, run_attempt, run_id, run_number, runner_environment, sha, sub, workflow, workflow_ref, workflow_sha
  sub = repo:pdobesh@354404008/project45b@1497788619:pull_request
  aud = sts.amazonaws.com
  event_name = pull_request
  ref = refs/pull/3/merge
  ref_type = branch
  workflow = terraform-plan
  workflow_ref = pdobesh/project45b/.github/workflows/terraform-plan.yml@refs/pull/3/merge
  job_workflow_ref = pdobesh/project45b/.github/workflows/terraform-plan.yml@refs/pull/3/merge
  repository_id = 1497788619
  repository_owner_id = 354404008
  runner_environment = github-hosted
Assumed role: arn:aws:sts::<account-id>:assumed-role/rl-ci-plan/gha-49615284995-1
```

**Q4.** The token of a plain workflow, not only of a reusable one, carries `job_workflow_ref` (and
`job_workflow_sha`). Its form is `<owner>/<repo>/<workflow file>@<ref>`.

**Decision:**
- The trust statements for `main` and for environment `lab` pin `job_workflow_ref` with
  `StringEquals`.
- The pull request statement keeps `workflow = terraform-plan`. A pull request runs the branch's own
  workflow file, so pinning the file adds nothing there. Its ref, `refs/pull/<n>/merge`, would also
  need `StringLike`.

See `bootstrap/ci/oidc.tf`.

## U8: the S3 backend and the missing lab state

- **Listing.** The Terraform 1.17.0 source (`internal/backend/remote-state/s3`) shows that `Workspaces()`
  lists `<workspace_key_prefix>/`. With `workspace_key_prefix = "project45b/lab/env:"` that is
  `project45b/lab/env:/`, which the role may list. `init` and `plan` succeeded.
- **Missing state.** The backend reads the state with `HeadObject` and then `GetObject`. Only a 404
  (`NotFound`, `NoSuchKey`) counts as "no state yet"; a 403 is an error. The lab state did not exist,
  and the plan succeeded with 4 to add. So S3 answered **404, not 403**, although `rl-ci-plan` may call
  `s3:ListBucket` only with an `s3:prefix` condition. No change to the roles is needed.
- **After the run**, read with the read-only profile: no object under `project45b/lab/`. The lock file
  `terraform.tfstate.tflock` was released, and a plan writes no state.

## CloudTrail, session `gha-49615284995-1`

- 4 × `sts:AssumeRoleWithWebIdentity` into `rl-ci-plan`, all successful: the AWS CLI in `oidc_env.sh`,
  then Terraform's init, plan and show.
- 6 × `sts:GetCallerIdentity`, all successful.
- No denied call. S3 object reads are data events, which the account's trail does not record, so the
  `HeadObject` answer is inferred from the result above.

## `ACCOUNT_ID`

The value is right. The role ARN and the state bucket name are built from it, the role was assumed, and
the backend found the bucket. In the log the account ID appears only as `***` (GitHub masks secrets) or
`<account-id>` (`mask.py`). GitHub prints the variables written to `$GITHUB_ENV` in the header of every
later step, `AWS_ROLE_ARN` included. That stays masked only while the account ID comes from a secret.

## Scan of the public output

The plan job log (484 lines), the `ci` log (382 lines) and the plan comment were checked. They contain:
- no 12-digit number other than the AWS documentation examples, and no run of 13 or more digits;
- no JWT, no `AKIA`/`ASIA` key ID and no GitHub token;
- no e-mail address and no local path.
