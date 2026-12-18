# project45b — Terraform in GitHub Actions: OIDC roles and a CodeBuild runner experiment

`terraform plan` and `terraform apply` run in GitHub Actions on GitHub-hosted runners. Each job assumes
an IAM role through the account's GitHub OIDC provider. The apply role trusts only jobs in the protected
environment `lab`, which accepts `main` only and needs the owner's approval. GitHub holds no AWS
credential.

The brief behind this repository ("Brief 5b") was written for an account that could not have an OIDC
provider. It moved the job into AWS instead, onto a single-use runner hosted by AWS CodeBuild. The Free
plan's service control policy denied OIDC until November 2026; since 2026-12-14 the account has a
provider. So this repository does both (PLAN.md, variant C):
- OIDC is the main path;
- one CodeBuild runner project, `rl-ci-cb`, is a short experiment with the brief's negative tests;
- the experiment is removed when the tests are done.

The plan and all decisions are in [PLAN.md](PLAN.md); the comparison of the two designs, with the
evidence, is [ADR 0001](docs/adr/0001-ci-identity-oidc-vs-codebuild.md). Status: Phases 0–3 done: pull requests get a
masked plan comment ([first run](docs/evidence/ci-runs/2026-12-15-first-plan-run.md)). Phase 4: a
merge to `main` plans, waits for the owner's approval in `lab` and applies the checked plan file
([first apply](docs/evidence/ci-runs/2026-12-15-first-apply-run.md)). An unchanged lab skips the apply.
Phase 5: the trust and the environment refused every wrong branch, subject and workflow, and the plan
role cannot change the lab ([negative tests](docs/evidence/negative-tests/2026-12-16-oidc-negative-tests.md)).
Phase 6: the CodeBuild runner ran the lab plan twice and passed the environment-gate test, then was
torn down ([runs](docs/evidence/ci-runs/2026-12-16-codebuild-runner-runs.md),
[teardown check](docs/evidence/ci-runs/2026-12-18-teardown-check.txt)). Two tests need a second GitHub
account and are still open: O-4 (a fork's run gets no token) and C-1 (a foreign actor against the
webhook).

| Path | What |
|---|---|
| `.github/workflows/ci.yml` | The only required check. GitHub-hosted, no AWS: unit tests, workflow and repository rules, gitleaks, tflint with the AWS ruleset, trivy (built-in checks only), `terraform fmt`/`validate`/`test`. Every tool is a pinned download with a checked SHA-256 |
| `.github/workflows/terraform-plan.yml` | Pull requests that touch `infra/lab` or its tools: plan with the OIDC role `rl-ci-plan`, one masked plan comment. Forks are skipped |
| `.github/workflows/terraform-apply.yml` | Every push to `main`, or a manual run on `main`:<br>1. Job `plan` (`rl-ci-plan`) uploads the plan file to the state bucket and shows the masked plan in its job summary.<br>2. Job `apply` waits for the owner's approval in environment `lab`.<br>3. It then assumes `rl-ci-apply`, checks the file's SHA-256 and applies exactly that file.<br>4. It deletes the file and writes the apply record to its job summary.<br>With no changes, job `apply` is skipped |
| `.github/workflows/drift.yml` | Every Monday, or a manual run on `main`: plans `main` with `rl-ci-plan`. On drift or a failed check it opens one masked issue, or comments on it while it is open |
| `bootstrap/ci/` | The roles `rl-ci-plan` and `rl-ci-apply`, and `experiment.tf`: the CodeBuild runner of Phase 6, created only while `codebuild_experiment` is not `off` (it is `off` now). Applied by the owner with `tools/apply.py`, never by the pipeline |
| `infra/lab/` | What the pipeline plans and applies: three SSM parameters and a log group under `/rl/lab/` |
| `tools/` | `oidc_env.sh` (the only code that touches the ID token), `pr_comment.py`, `apply_record.py` (job summaries of `terraform-apply`), `drift_issue.py` (the drift issue), `plan_stats.py`, `mask.py`, `apply.py` (owner and break-glass), the CI checkers, the Terraform, gitleaks, tflint and trivy installers, `probe.ps1` (gate of the experiment), `build_minutes.py` (billed minutes of CodeBuild builds) |
| `docs/adr/` | ADR 0001: OIDC roles against a CodeBuild runner |
| `docs/evidence/` | Probe outputs, GitHub settings, negative tests, policy check, run records, the apply log |

## Local checks

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install --require-hashes -r tools/requirements-ci.txt
.venv\Scripts\python -m pytest tools/tests
.venv\Scripts\python tools/check_workflows.py
.venv\Scripts\python tools/check_repo.py
```

## Apply from the owner's machine

`tools/apply.py` is the only way `bootstrap/ci` changes, and the break-glass path for `infra/lab`.
It plans to a file, shows it, asks you to type the root's name, applies exactly that file and
appends a masked record to `docs/evidence/apply-log.md`.

Before the first apply of a root, copy its `backend.hcl.example` to `backend.hcl` (gitignored) and
replace `<account-id>`. For `infra/lab` that file holds only the bucket: the key and the lock settings
are fixed in its `providers.tf`, the same for the pipeline and for break-glass. After applying `bootstrap/ci`, `bootstrap/ci/verify.ps1` (read-only profile)
checks the roles with the IAM policy simulator and saves the masked result under
`docs/evidence/policy-check/`.

```powershell
$env:AWS_PROFILE = "tf-admin"
python tools/apply.py bootstrap/ci
python tools/apply.py infra/lab --break-glass "pipeline down: <why>"
Remove-Item Env:AWS_PROFILE
```

## Probe 3 (owner, once, before the CodeBuild experiment)

```powershell
$env:AWS_PROFILE = "tf-admin"
.\tools\probe.ps1          # one throwaway build; writes docs\evidence\ci-probe\03-throwaway-build.txt
Remove-Item Env:AWS_PROFILE
```

Exit code 2 means "Cannot have more than 0 builds in queue": the account has no build quota yet. The
experiment is then skipped and the result recorded. `.\tools\probe.ps1 -DryRun` shows what it would
create, with any profile; `-CleanupOnly` removes leftovers of an interrupted run.

Result on 2026-12-16: **GO**. One build on ARM small succeeded in 5 s (billed as 1 minute), and the
clean-up left nothing ([evidence](docs/evidence/ci-probe/03-throwaway-build.txt)).

## The CodeBuild experiment (Phase 6, finished)

`bootstrap/ci/experiment.tf` creates the runner only while `codebuild_experiment` is not `off`. The
owner sets the mode in `bootstrap/ci/terraform.tfvars` (gitignored) and applies with `tools/apply.py`:
`pending` (connection, role, log group), then, after the console handshake, `connection` (project and
webhook), and `off` again for the teardown. `pat` is the token fallback if no connection can be created.
The experiment ran on 2026-12-16 to 2026-12-18 and was removed; the file stays as the record, and the
default mode is `off`. The results are in ADR 0001.

## Build minutes and cost

`tools/build_minutes.py` reads the builds from `aws codebuild batch-get-builds` and rounds each one up
to the started minute, as CodeBuild bills it
([output](docs/evidence/ci-runs/2026-12-18-billed-minutes.txt)).

| Activity | Builds | Billed minutes |
|---|---|---|
| Probe 3 (throwaway project) | 1 | 1 |
| Runner runs: three pull request runs, two dispatch runs, the C-2 job | 6 | 6 |
| **Total** | **7** | **7 of the 100 free minutes a month** (ARM small is covered) |

No price is calculated: the Price List API returns no CodeBuild products and the pricing page names no
figure for the ARM small type. Cost Explorer shows no CodeBuild cost for December. GitHub-hosted minutes
are free for public repositories.

## Understanding check

1. **Why OIDC after all, and why still a CodeBuild runner?** The account's policy forbade an OIDC
   provider until November 2026 and allows one since 2026-12-14. OIDC binds trust to claims that
   GitHub signs and STS checks: the apply role answers only to a job of this repository in the
   environment `lab`. The CodeBuild runner is the pattern for accounts that still forbid OIDC. It ran
   as an experiment, to measure the difference in control.
2. **A stranger's pull request points a workflow at the apply role or the runner. What stops it?**
   - OIDC: a fork's run gets no ID token or secret (test O-4, still to be shown). The apply role trusts only the environment `lab`: `main` only, with the owner's approval (test O-1).
   - CodeBuild: the fork approval for all external contributors, so no job is queued without the owner's click; the actor filter, which was **not** tested; the owner's rule never to approve a fork run that touches workflows.
   - The workflow-name filter and the `if:` guard do not stop it: a fork changes its own copy of both.
3. **What can a job with a role reach?** The role, from every step after `tools/oidc_env.sh` (OIDC) or
   through the container credentials (CodeBuild). A CodeBuild step may also reach a token of the GitHub
   App, because CodeBuild itself uses `GetConnectionToken` with the role. So such jobs use only pinned
   first-party actions, no `container:` or `services:`, and nothing that is downloaded without a hash.
4. **Why apply a saved plan?** The approver approves what was shown. A second plan could differ (new
   commit, drift, changed data). The hash in the job output ties the applied file to the reviewed one.
5. **Where is the CodeBuild runner weaker than OIDC bound to an environment?** No filter binds the
   runner to a branch or an environment, so only GitHub enforces the gate and AWS cannot check it. The
   label cannot be locked to one workflow. One account-wide GitHub link replaces a short-lived token
   per job. How much of this is more than theory depends on tests U1 and U2, which need a second
   GitHub account.
