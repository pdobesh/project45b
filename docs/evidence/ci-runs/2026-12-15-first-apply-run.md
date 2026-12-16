# First run of `terraform-apply` (2026-12-15)

The first apply of `infra/lab` by the pipeline (PLAN.md Phase 4). It is also the first real use of
the three trust statements pinned in Q4. Account IDs are masked (`tools/mask.py`). AWS was read with
the read-only profile only.

## The pull request run proves the `PullRequest` statement

[Pull request #6](https://github.com/pdobesh/project45b/pull/6) touched `tools/plan_stats.py`, so
`terraform-plan` ran: [run 49632013329](https://github.com/pdobesh/project45b/actions/runs/49632013329).

```text
  sub = repo:pdobesh@354404008/project45b@1497788619:pull_request
  ref = refs/pull/6/merge
  workflow = terraform-plan
  job_workflow_ref = pdobesh/project45b/.github/workflows/terraform-plan.yml@refs/pull/6/merge
Assumed role: arn:aws:sts::<account-id>:assumed-role/rl-ci-plan/gha-49632013329-1
```

The plan was 4 to add. One plan comment was posted by `github-actions[bot]`.

## `terraform-apply` run 49632675359

[Run 49632675359, attempt 1](https://github.com/pdobesh/project45b/actions/runs/49632675359/attempts/1)
was started by the push of the merge commit `c6d4119` to `main`. The run took 6 min 24 s, most of it
waiting for the approval. Both jobs succeeded.

### Job `plan`: the `Main` statement

```text
  sub = repo:pdobesh@354404008/project45b@1497788619:ref:refs/heads/main
  event_name = push
  ref = refs/heads/main
  workflow = terraform-apply
  job_workflow_ref = pdobesh/project45b/.github/workflows/terraform-apply.yml@refs/heads/main
Assumed role: arn:aws:sts::<account-id>:assumed-role/rl-ci-plan/gha-49632675359-1
Plan: 4 to add, 0 to change, 0 to destroy.
  PLAN_KEY: project45b/plans/c6d41198a82d735176ecbc325c9c87b5b84597d2-49632675359-1.tfplan
  PLAN_SHA256: 12861ed277731fed6def49b9213b23934dffeee7eb061535cfd639dd077a6e9d
```

- The job summary held the plan record: the result, cost, commit, run, plan file and SHA-256, and the four
  resources to create.
- While job `apply` waited, the read-only profile listed exactly one object under `project45b/plans/`,
  this key, 5632 bytes.
- The SHA-256 of that object, downloaded with the read-only profile, was
  `12861ed277731fed6def49b9213b23934dffeee7eb061535cfd639dd077a6e9d`, the same as the job output.

### Approval

The run page lists one deployment protection rule: `pdobesh` approved environment `lab`.

### Job `apply`: the `LabEnvironment` statement and the checked plan file

```text
  sub = repo:pdobesh@354404008/project45b@1497788619:environment:lab
  environment = lab
  ref = refs/heads/main
  job_workflow_ref = pdobesh/project45b/.github/workflows/terraform-apply.yml@refs/heads/main
Assumed role: arn:aws:sts::<account-id>:assumed-role/rl-ci-apply/gha-49632675359-1
infra/lab/tfplan: OK
aws_cloudwatch_log_group.demo: Creation complete after 1s [id=/rl/lab/demo]
aws_ssm_parameter.demo["environment"]: Creation complete after 1s [id=/rl/lab/demo/environment]
aws_ssm_parameter.demo["message"]: Creation complete after 1s [id=/rl/lab/demo/message]
aws_ssm_parameter.demo["revision"]: Creation complete after 1s [id=/rl/lab/demo/revision]
Apply complete! Resources: 4 added, 0 changed, 0 destroyed.
```

`infra/lab/tfplan: OK` is the output of `sha256sum --check --strict` against the plan job's hash. It ran
before the apply.

The job summary held this apply record:

| | |
|---|---|
| Result | Applied. |
| Time (UTC) | 2026-12-15T19:59:31Z |
| Commit | `c6d41198a82d735176ecbc325c9c87b5b84597d2` |
| Event | `push` |
| Environment | `lab` |
| Plan file | `project45b/plans/c6d41198…-49632675359-1.tfplan`, deleted after the apply |
| SHA-256 | `12861ed2…a6e9d`, checked before the apply |
| Changes | 4 to add, 0 to change, 0 to destroy |

No warning was raised: the job has 0 annotations.

## The lab afterwards (read-only profile)

```text
--- plans/ (expected empty)
--- project45b/lab/
2026-12-15 20:59:30       6875 project45b/lab/terraform.tfstate
--- SSM /rl/lab/
/rl/lab/demo/environment	String	lab	1
/rl/lab/demo/message	String	Planned by terraform-plan on a pull request, applied by terraform-apply after approval in lab.	1
/rl/lab/demo/revision	String	1	1
--- SSM tags (message)
Project	project45b
Repository	pdobesh/project45b
ManagedBy	terraform
Component	lab
--- log group
/rl/lab/demo	7	0
```

- The state exists. No lock file was left behind.
- `plans/` is empty again. The bucket is versioned, so a noncurrent copy remains for 90 days (decision S1).
- A local `plan -lock=false` with the read-only profile: "No changes. Your infrastructure matches the configuration."

## CloudTrail

Only the sessions of these runs are counted, and only logins into the pipeline roles.

`AssumeRoleWithWebIdentity` since 19:50Z, all successful:

| Role | Session | Calls |
|---|---|---|
| `rl-ci-plan` | `gha-49632013329-1` (pull request #6) | 4 |
| `rl-ci-plan` | `gha-49632675359-1` (job `plan`) | 4 |
| `rl-ci-apply` | `gha-49632675359-1` (job `apply`) | 4 |

Events of the sessions `gha-49632675359-1`: 28 in total, none denied.

| Role | Calls |
|---|---|
| `rl-ci-apply` | `logs:CreateLogGroup`, `DescribeLogGroups`, `ListTagsForResource`, `PutRetentionPolicy` (1 each) |
| `rl-ci-apply` | `ssm:PutParameter`, `GetParameter`, `ListTagsForResource`, `DescribeParameters` (3 each) |
| `rl-ci-apply` | `sts:GetCallerIdentity` (6) |
| `rl-ci-plan` | `sts:GetCallerIdentity` (6) |

The account's trail does not record S3 object reads and writes (data events). The plan file upload,
download and deletion are shown by the job logs and the listings above.

## Scan of the public output

The following were checked:
- the logs of job `plan` (503 lines) and job `apply` (463 lines);
- the logs of the `terraform-plan` run (484 lines) and the `ci` run (382 lines) of pull request #6;
- both job summaries, including their collapsed output.

None of them contains:
- a 12-digit number other than the AWS documentation examples, or a run of 13 or more digits;
- a JWT, an `AKIA`/`ASIA` key ID or a GitHub token;
- an `::add-mask::` line, an e-mail address or a local path.

## Follow-up on 2026-12-16: an unchanged lab skips the apply (C2)

Pull request [#7](https://github.com/pdobesh/project45b/pull/7) added only this record. Its merge
pushed `0b1afad` to `main` and started
[run 49782087290](https://github.com/pdobesh/project45b/actions/runs/49782087290).

```text
  sub = repo:pdobesh@354404008/project45b@1497788619:ref:refs/heads/main
Assumed role: arn:aws:sts::<account-id>:assumed-role/rl-ci-plan/gha-49782087290-1
No changes. Your infrastructure matches the configuration.
```

- **Job `plan`** succeeded. Its step "Upload the plan file" was skipped, so no plan file was written to S3.
- **Job `apply`** was skipped (`changes` was not `true`).
- **No approval:** the run has 0 pending deployments and 0 approvals, so no approval was requested in `lab`.
- **Log scan:** the plan job log (365 lines) holds no 12-digit number, no run of 13 or more digits, no JWT and no token.
