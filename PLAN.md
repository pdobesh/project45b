# Plan: Brief 5b — Terraform in GitHub Actions (variant C: OIDC first, CodeBuild runners as an experiment)

`terraform plan` and `terraform apply` run in GitHub Actions on GitHub-hosted runners. Each job
assumes an IAM role through the account's GitHub OIDC provider. The apply role trusts only jobs in
the protected environment `lab`. GitHub holds no AWS credential. Afterwards, a short experiment runs
the same plan on a single-use runner hosted by AWS CodeBuild. That is the pattern the brief was
written for: accounts that cannot have an OIDC provider. The experiment includes the negative tests
of the brief, and it is removed again when they are done.

Status: Phases 0–4 done (2026-12-16); variant C chosen by the owner on 2026-12-15 (section 1c).
Phase 5: the negative tests O-1 to O-3 and two Q4 checks were all refused on 2026-12-16. Test O-4 (a
fork, owner's second account) and the settings screenshots (owner) are left. Phase 8 (weekly drift
check) done on 2026-12-16. Phase 6: probe 3 passed on 2026-12-16 (GO), the experiment's Terraform
is written; next is the owner's apply with `codebuild_experiment = "pending"`. Then Phase 7.
Working folder: `C:\pokusy\project45b`.
Repository: `pdobesh/project45b`, **public**. On the GitHub free plan, environment protection rules
need a public repository.

Plan written 2026-12-14, changed to variant C on 2026-12-15. Facts marked *(checked)* were read with
the read-only profile `default` (`claude-ro`), with `gh`, and from the AWS and Terraform provider
documentation.

---

## 0. Target picture

```
GitHub (public repo pdobesh/project45b)                AWS account (Free plan, eu-north-1)
┌──────────────────────────────────────────────┐       ┌──────────────────────────────────────────────┐
│ ci.yml               GitHub-hosted, no AWS   │       │ OIDC provider token.actions.github…          │
│                                              │       │   (owned by projekt41/bootstrap, read here   │
│ terraform-plan.yml   (pull request)          │  ID   │    with a data source)                       │
│   job plan  ubuntu-24.04, id-token: write ───┼─token─► role /rl/ci/rl-ci-plan                       │
│   → masked plan as PR comment                │       │   sub = …:pull_request | …:ref:refs/heads/main│
│                                              │       │   read lab, lock, write plans/               │
│ terraform-apply.yml  (push to main)          │       │                                              │
│   job plan  ubuntu-24.04 ────────────────────┼───────► plan file → s3://<state>/project45b/plans/   │
│   job apply environment: lab (approval) ─────┼───────► role /rl/ci/rl-ci-apply                      │
│   → apply record in the job summary          │       │   sub = …:environment:lab                    │
│                                              │       │   change lab; explicit Deny on bootstrap/ci  │
│ codebuild-experiment.yml   (Phase 6 only)    │ job   │ CodeBuild project rl-ci-cb   (Phase 6 only)  │
│   job plan  runs-on codebuild-rl-ci-cb-… ────┼queued─►   webhook: JOB_QUEUED + actor + workflow   │
└──────────────────────────────────────────────┘       │   role /rl/ci/rl-ci-cb (read lab, lock)      │
Owner laptop                                           │ infra/lab state: project45b/lab/…tfstate     │
┌──────────────────────────────────────────────┐       │ bootstrap/ci: the three roles, the           │
│ tools/apply.py bootstrap/ci  (tf-admin)      ├──────►│   experiment's project, webhook, GitHub link │
│   also the break-glass path                  │       │                                              │
└──────────────────────────────────────────────┘       └──────────────────────────────────────────────┘
```

The OIDC path binds trust to signed token claims that AWS STS checks: repository, owner and their
numeric IDs, plus the event or environment. The CodeBuild path binds trust to the project and to what
its webhook filter lets in. The experiment measures the difference instead of assuming it.

---

## 1. Where things stand *(checked 2026-12-14)*

| Fact | Value | Consequence |
|---|---|---|
| Probe 1, `aws codebuild list-projects` | `[]`, no error | CodeBuild answers on the Free plan; nothing to clean up |
| Probe 2, ARM quotas | Small 15, Medium 15, Large 15, XLarge 0, 2XLarge 0 concurrent builds | `ARM_CONTAINER` small is allowed. This does **not** rule out "Cannot have more than 0 builds in queue": only probe 3 shows that |
| Probe 3, throwaway build | **GO** on 2026-12-16 (owner, admin profile): one build on `ARM_CONTAINER` small `SUCCEEDED` in 5 s, billed as 1 minute; the clean-up left nothing (`03-throwaway-build.txt`) | Gate of the CodeBuild experiment (Phase 6) only; the OIDC path does not depend on it. The account has a build quota |
| Probe 4, owner's GitHub ID | `354404008` (`pdobesh`) | Part of the OIDC `sub` and the `ACTOR_ACCOUNT_ID` pattern `^354404008$` |
| IAM | no role named `rl-*`, nothing under `/rl/`. OIDC providers: 0 at 16:38 UTC, **1 since 16:56 UTC** (section 1c). CI users with long-lived access keys and their roles, from an earlier private project (section 1b) | `rl-plan` and `rl-apply`, which the brief builds on, do not exist (section 2, decision A1) |
| CodeConnections, source credentials | none; `list-connections` answers without error | Read access works; whether `CreateConnection` is allowed shows in Phase 6 |
| State bucket | Shared `tfstate-<ACCOUNT_ID>-eu-north-1`; versioning on; no Object Lock. One lifecycle rule (noncurrent versions: 90 days, keep 10), owned by another project. Prefixes of other projects | State keys go under `project45b/`. `s3:BypassGovernanceRetention` has no effect today; it is still denied. A deleted plan file stays as a noncurrent version for 90 days |
| `claude-ro` | can call `iam:SimulatePrincipalPolicy` | The policy check of the acceptance list needs no admin |
| Earlier briefs | `projekt41` (Brief 1) applied its OIDC provider and roles `gha-plan`, `gha-apply`, `gha-cleanup` on 2026-12-14 (ADR `0002-oidc-roles.md`). `project45` (Brief 5): ADR `0001-no-aws-access-from-ci.md`. No `tools/apply.py`, `ci.yml` or lab infrastructure to reuse | This brief writes them (decisions A1–A3) |
| Local tools | Terraform 1.17.0, AWS CLI 2.39.5, `gh` 2.98.0 (scopes `repo`, `workflow`), Git, Python 3.12 | Enough |
| Documentation (CodeBuild) | The label `codebuild-<project>-${{ github.run_id }}-${{ github.run_attempt }}` is required. The project buildspec is ignored unless the label `buildspec-override:true` is present. One runner serves one job and is then terminated. Label overrides (`image:`, `instance-size:`, `fleet:`, `buildspec-override:`) have no documented off switch. `WORKFLOW_NAME` is documented for workflow-job-queued events, `BASE_REF` only for pull requests, `HEAD_REF` not for workflow jobs. Patterns are RE2, and the page gives no advice on anchoring. Workflow secrets are not masked unless the job calls `::add-mask::` | The documentation does not say that `ACTOR_ACCOUNT_ID` applies to workflow-job-queued events: the experiment has to prove it (section 8, U1) |

---

## 1b. Other CI identities in the account *(checked 2026-12-14)*

The owner's other projects reach this account from GitHub Actions too: the OIDC roles of `projekt41`,
and long-lived access keys held by an earlier private project. The details stay in the owner's private
notes, not in this public repository.

**What it means for this brief.** "GitHub holds no AWS credential" will be true for `project45b`, not
for the account. The explicit denies of the `/rl/ci/` roles bind those roles only. Another identity with
write access to IAM or CodeBuild can change `bootstrap/ci` around them. A read-only identity can read
every state file and plan file in the shared bucket, noncurrent versions included. ADR 0001 says this.

**Owner's decision (not done by Claude).** Restrict or retire the long-lived keys, and move that project
to OIDC roles like the ones here once Phase 4 works. Until then the security agent reports such
identities as WARN (section E of `.claude/agents/public-repo-security.md`).

**Taken over from earlier projects.**

| What | Where in this brief |
|---|---|
| gitleaks 8.30.1 (a pre-commit hook in an earlier project) | `ci` installs the pinned binary and scans the full history. The security agent runs it from WSL `Ubuntu-24.04`. No pre-commit hook here: commits are made from Windows, where pre-commit is not installed |
| trivy and tflint as pinned binaries with SHA-256; `.tflint.hcl` (terraform `recommended`, AWS ruleset) | Phase 2: run locally in WSL. In `ci` since 2026-12-16 (separate pull request): pinned binaries, and the AWS ruleset pinned by SHA-256 instead of `tflint --init` |
| One plan comment per pull request, found by a marker and updated | `terraform-plan.yml`, Phase 3. The text comes from `tools/mask.py`: a public repository cannot print the raw plan to the log |
| One drift issue per root; comments while it stays open | `drift.yml`, Phase 8, masked |
| `default_tags` `Project` and `ManagedBy = terraform`; a cost estimate with every plan | `bootstrap/ci` and `infra/lab`, Phases 2–3 |
| `.claude/settings.json` deny list | Tightened here. `*terraform* apply*` also catches `terraform -chdir=… apply`, `terraform.exe apply` and `wsl … terraform apply`. Also denied: `apply.py`, `create-access-key`, `gh secret set`, `gh variable set` |

**Ruled out here:**
- access keys in GitHub secrets;
- administrator access for CI;
- environments without a reviewer or with admin bypass;
- `allowed_actions: all`;
- `ubuntu-latest`;
- third-party setup actions;
- the state bucket name with the account ID in a `.tf` file.

From `project42`: `sha_pinning_required = true` and `can_admins_bypass = false` on the environment.
`projekt41` got both on 2026-12-15.

---

## 1c. The OIDC premise changed on 2026-12-14 *(checked; `docs/evidence/ci-probe/05-oidc-provider-appeared.txt`)*

| Time (UTC) | Event |
|---|---|
| 2026-11-11 14:34 | `tf-admin` calls `iam:CreateOpenIDConnectProvider` → `AccessDenied`, explicit deny (the Free plan SCP) |
| 2026-12-14 16:56 | `tf-admin` calls it again → **success**. In the same second, the provider `token.actions.githubusercontent.com` (audience `sts.amazonaws.com`) and the `projekt41` roles `gha-plan`, `gha-apply`, `gha-cleanup` are created |
| 2026-12-14 17:18 | Account plan still `FREE`, `ACTIVE`, about 200 USD credit, ends 2027-05-09 |

The brief's reason, "this account cannot have an IAM OIDC provider", is no longer true.

Options:
- **A**: continue as written.
- **B**: switch to OIDC.
- **C**: both. OIDC is the main path, and the CodeBuild runner becomes a short experiment with the negative tests.

**Owner's decision, 2026-12-15: C.** What changes compared with the original plan:
- `rl-ci-plan` and `rl-ci-apply` are OIDC roles for GitHub-hosted runners, not CodeBuild service roles. The apply role trusts only `environment:lab` of this repository (decision O2).
- One CodeBuild project, `rl-ci-cb`, exists only during Phase 6. Its role can read the lab and lock the state, nothing more. It carries the CodeBuild negative tests and the build-minute measurement. The GitHub link (CodeConnections) and the webhook exist only for it.
- Probe 3 gates Phase 6, not the brief.
- No `examples/github-oidc/`: the real roles are the example. The ADR compares both designs with evidence from this repository.
- The notifier (N1) is dropped. Every apply needs the owner's approval in `lab`, and GitHub e-mails that request.

Phases 0–1 survive unchanged: `ci.yml`, the checkers, `mask.py`, `apply.py`, the security agent, `probe.ps1`.

---

## 2. Decisions fixed up front

| # | Topic | Decision | Why |
|---|---|---|---|
| A1 | Missing `rl-plan` / `rl-apply` | The permissions of `rl-ci-plan`, `rl-ci-apply` and `rl-ci-cb` are written here from scratch, scoped to `infra/lab`. They follow the split of `projekt41/bootstrap/iam_policies.tf`: state, read, manage, guardrails | There is nothing to inherit from |
| A2 | What the pipeline manages | New root `infra/lab/`: three `aws_ssm_parameter` under `/rl/lab/` and one `aws_cloudwatch_log_group` `/rl/lab/demo`. Later briefs add resources and widen the roles through `bootstrap/ci` | Costs nothing and applies in seconds. Every action has a resource-level ARN, and a console edit makes visible drift |
| A3 | `tools/apply.py` | Written here for the owner. It runs `init`, `plan -out` and show, asks for a typed confirmation, runs `apply <plan file>`, deletes the plan file and appends a masked record to `docs/evidence/apply-log.md`. Allowed roots: `bootstrap/ci`; `infra/lab` only with `--break-glass`. Claude never runs it | `bootstrap/ci` needs it on day one |
| A4 | ADR | `docs/adr/0001-ci-identity-oidc-vs-codebuild.md`. Numbering restarts per repository, as in `project45`. It covers the choice (OIDC), the measured comparison with the CodeBuild runner, and what the account still allows around it (section 1b) | One record, with evidence from both paths |
| O1 | OIDC provider | Not created here. `data "aws_iam_openid_connect_provider"` by URL. An account has one provider per URL, and it is owned by `projekt41/bootstrap`. Every pipeline role is explicitly denied changes to it | Two owners of one provider would fight; the data source fails loudly if it disappears |
| O2 | Trust | `sts:AssumeRoleWithWebIdentity`, `StringEquals` only. `aud = sts.amazonaws.com`. `sub` with the numeric owner and repository IDs, `repo:pdobesh@354404008/project45b@<repo-id>:…`; the prefix format was confirmed for this owner by `projekt41`'s Phase 1 probe. `max_session_duration = 3600`. One statement per subject, all `StringEquals`:<br>- `rl-ci-plan` `PullRequest`: `…:pull_request` and `workflow = terraform-plan`;<br>- `rl-ci-plan` `Main`: `…:ref:refs/heads/main` and `job_workflow_ref` = `terraform-apply.yml` or `drift.yml` at `refs/heads/main`;<br>- `rl-ci-apply` `LabEnvironment`: `…:environment:lab`, `job_workflow_ref` = `terraform-apply.yml@refs/heads/main`, `ref = refs/heads/main`.<br>`job_workflow_ref` (file and ref) was confirmed in a real token in Phase 3 (question Q4). A pull request runs its branch's own file, so there the name is enough | The apply role is unreachable without the environment, and so without the reviewer and the `main`-only branch rule. IDs make a renamed or re-created repository a different subject. On `main`, only the reviewed workflow files get a role: another workflow on `main` that names environment `lab` gets nothing, even after approval |
| O3 | Getting credentials in a job | `tools/oidc_env.sh <role>`:<br>- runs with `set +x`;<br>- requests the ID token with `curl` from `ACTIONS_ID_TOKEN_REQUEST_URL` (audience `sts.amazonaws.com`);<br>- registers it with `::add-mask::`;<br>- writes it to a mode-600 file under `$RUNNER_TEMP` and never prints it;<br>- exports `AWS_ROLE_ARN`, `AWS_WEB_IDENTITY_TOKEN_FILE`, `AWS_ROLE_SESSION_NAME=gha-<run id>-<attempt>` and `AWS_REGION` through `$GITHUB_ENV`.<br>Terraform and the AWS CLI assume the role themselves. No `aws-actions/configure-aws-credentials` | Jobs with AWS access run only `actions/checkout` and `actions/setup-python` (T1). The token never reaches the log |
| R0 | Runners of the OIDC path | `ubuntu-24.04`, GitHub-hosted. `id-token: write` only at job level and only in the jobs that assume a role | Free for public repositories; no runner to secure |
| S1 | State and plan files | Shared bucket, keys `project45b/bootstrap-ci/terraform.tfstate` and `project45b/lab/terraform.tfstate`, with `use_lockfile`. Plan files go to `project45b/plans/<commit sha>-<run id>-<attempt>.tfplan`, never to a GitHub artifact: artifacts of a public repository can be downloaded by any signed-in user. The apply job deletes the plan file after a successful apply. Versioning keeps a deleted plan file for 90 days as a noncurrent version, and read-only identities of other projects can read it (section 1b) | One bucket, one convention, no second lifecycle owner. A plan file holds state values. A key with the run ID cannot be placed in advance |
| S2 | Account ID out of the public repository and logs | The one repository secret is `ACCOUNT_ID`, an identifier rather than a credential, set by the owner. GitHub masks it in every log, and runs from forks do not receive it. Jobs build the role ARN, the bucket name (`-backend-config="bucket=tfstate-${ACCOUNT_ID}-eu-north-1"`) and `MASK_ACCOUNT_ID` from it. Terraform output goes to files; only `tools/mask.py` output is printed, posted or summarised. `ci` fails if a tracked file contains a 12-digit number | A role ARN in a variable would print unmasked in the first step that uses it (as `projekt41` found). `::add-mask::` covers the log only, not text sent through the API |
| S3 | The plan that is applied is the plan that was shown | Job `plan` of `terraform-apply.yml` (on `main`) computes the SHA-256 of the plan file and publishes it and the S3 key as job outputs. Job `apply` reads both from `needs.plan.outputs`, downloads the file and compares the hash before `terraform apply`; a mismatch stops the job. Pull-request plans are never uploaded | `rl-ci-plan` can write `plans/`, and the `pull_request` subject shares that role. Without the hash, a branch job could replace the file between plan and approval |
| T1 | Terraform and actions | `tools/install_terraform.sh` installs the version from `.terraform-version`, checked against `tools/terraform.sha256` (`linux_amd64` and `linux_arm64`). Used by every workflow; no `hashicorp/setup-terraform`. Jobs that hold AWS credentials or run on CodeBuild use only `actions/*` actions pinned by SHA, no `container:` or `services:` | Every step of such a job can use the role |
| T2 | Lock files | `terraform providers lock -platform=windows_amd64 -platform=linux_amd64 -platform=linux_arm64`; CI runs `init -lockfile=readonly` | GitHub-hosted is amd64, the CodeBuild runner ARM |
| G1 | Workflow guards | Jobs that assume a role skip fork pull requests (`if:` same repository). `tools/check_workflows.py`, run by `ci`, enforces the CI rules of `CLAUDE.md`:<br>- a list of workflows, their names tied to their file names, and their triggers;<br>- a list of reviewed action SHAs;<br>- which workflow may assume which role, and `environment: lab` for the apply role;<br>- the exact CodeBuild label;<br>- jobs with AWS access: only checkout and setup-python, no downloads, no tracing or environment dumps, `terraform` and `aws` output to a file or through `mask.py`;<br>- `ACCOUNT_ID` as the only secret, only through `env:`.<br>On pull requests `ci` also runs the checker of the base branch, so a rule change is merged on its own first. Not checkable statically: that the apply job applies the reviewed plan and checks the hash (S3). That is covered by review and by the Phase 4–5 evidence | The `if:` is comfort: a pull request can delete it. The trust policy, the environment, the GitHub settings and the owner's review are the security |
| C1 | Concurrency | `terraform-apply.yml`: `concurrency: terraform-apply`, no cancel. `terraform-plan.yml`: per pull request, cancel in progress | One apply at a time. Terraform rejects a stale saved plan, and the run is started again |
| C2 | No change, no apply | Job `plan` uses `-detailed-exitcode`. Exit 0 → output `changes=false`; job `apply` is skipped and no approval is asked | Saves approvals |
| L1 | GitHub link (Phase 6) | Variable `codebuild_experiment`: `off` → `pending` → `connection` → back to `off`; fallback `pat`. `pending` creates the connection, the role and the log group. After the console handshake, `connection` adds the project and the webhook. `pat` uses a token imported into the account and no connection. `source.auth { type = "CODECONNECTIONS" }` at project level | A webhook cannot be created while the connection is `PENDING`. Two plain applies instead of `-target`. `off` removes everything, including the link |
| W1 | Webhook filter (Phase 6) | One filter group: `EVENT = WORKFLOW_JOB_QUEUED`, `ACTOR_ACCOUNT_ID = ^354404008$`, `WORKFLOW_NAME = ^codebuild-experiment$` | Anchored; the experiment workflow only |
| R1 | Runner project `rl-ci-cb` (Phase 6) | As in the brief: `GITHUB` source, `ARM_CONTAINER`, `BUILD_GENERAL1_SMALL`, `aws/codebuild/amazonlinux-aarch64-standard:3.0`, inline no-op buildspec, `privileged_mode = false`, `concurrent_build_limit = 1`, `build_timeout = 20`, `queued_timeout = 5`, no VPC, no artifacts, own log group with 7 days retention. Role read-only plus the state lock | Enough to plan; a filter that fails hands out no write access |
| X1 | Guard rails for Claude | `.claude/settings.json` copied from `project45`, plus denies on `apply.py`, `import-source-credentials`, `create-access-key`, `gh secret set` and `gh variable set` | Owner-only rules enforced by the harness |

---

## 3. Who does what

| | Owner | Claude |
|---|---|---|
| AWS | Every `tools/apply.py` run (profile `tf-admin`); probe 3; the console handshake of the connection or `import-source-credentials` (Phase 6) | All Terraform and scripts; `fmt`, `validate`, `terraform test`; `plan -lock=false` with `default`; read-only checks; `verify.ps1` |
| GitHub | Creating the repository, or a go-ahead for Claude to create it; the secret `ACCOUNT_ID`; environment `lab`; every approval; the second account for the fork tests (Phases 5–6) | Workflows; pull requests; on request the `gh api` calls for settings and for saving evidence |
| Never | — | `tf-admin`, `terraform apply`, `apply.py`, approving a deployment, setting a secret or variable, entering a token |

---

## 4. Repository layout

```
.
├── .github/workflows/
│   ├── ci.yml                    # GitHub-hosted, no AWS: tests, checkers, gitleaks, fmt/validate/test. Required check
│   ├── terraform-plan.yml        # pull request → rl-ci-plan (OIDC) → masked plan comment
│   ├── terraform-apply.yml       # push to main → plan (rl-ci-plan) → approval in lab → apply (rl-ci-apply)
│   ├── codebuild-experiment.yml  # Phase 6 only: plan on the rl-ci-cb runner; deleted afterwards
│   └── drift.yml                 # SHOULD: weekly plan of main, opens or comments one issue
├── bootstrap/ci/                 # owner applies with tools/apply.py; the pipeline never touches it
│   ├── oidc.tf                   # data source of the provider; roles rl-ci-plan, rl-ci-apply
│   ├── policies.tf               # inline policies via jsonencode, shared deny statements
│   ├── experiment.tf             # Phase 6: count on var.codebuild_experiment: connection, rl-ci-cb role, project, log group, webhook
│   ├── variables.tf  outputs.tf  providers.tf  backend.hcl.example   # variables have public defaults: no tfvars
│   ├── tests/ci.tftest.hcl       # mocked provider: exact sub, aud, denies, anchored patterns, no privileged mode
│   └── verify.ps1                # reads IAM (and CodeBuild); policy simulator for every role
├── infra/lab/                    # what the pipeline plans and applies (decision A2)
├── tools/
│   ├── apply.py                  # owner: bootstrap and break-glass
│   ├── oidc_env.sh               # decision O3; also prints the token's claim names and trust-relevant values (Q4)
│   ├── install_terraform.sh  terraform.sha256  install_gitleaks.sh  gitleaks.sha256
│   ├── mask.py                   # 12-digit numbers → <account-id>; used for every public text
│   ├── plan_stats.py             # add/change/destroy counts from `terraform show -json`
│   ├── pr_comment.py             # create or update the one plan comment (urllib, GITHUB_TOKEN)
│   ├── drift_issue.py            # Phase 8: open or comment the one drift issue (urllib, GITHUB_TOKEN)
│   ├── apply_record.py           # UTC time, commit, run ID, changed resources → job summary
│   ├── check_workflows.py  check_repo.py  tf_check.sh
│   ├── probe.ps1                 # probe 3: throwaway role + project + one build + clean-up
│   └── build_minutes.py          # Phase 6: billed minutes of rl-ci-cb (read-only)
├── docs/
│   ├── adr/0001-ci-identity-oidc-vs-codebuild.md
│   └── evidence/  ci-probe/  ci-runs/  github-settings/  negative-tests/  policy-check/  no-aws-secrets/  apply-log.md
├── .claude/settings.json  .claude/agents/public-repo-security.md
└── .gitattributes (* text=auto eol=lf)  .gitignore  .terraform-version  .tflint.hcl  CLAUDE.md  PLAN.md  README.md
```

---

## 5. Roles

All roles: path `/rl/ci/`, `max_session_duration = 3600`, every Allow carries `aws:RequestedRegion =
eu-north-1` where the service is regional. `rl-ci-plan` and `rl-ci-apply` trust the OIDC provider
(decision O2). `rl-ci-cb` trusts `codebuild.amazonaws.com` with `aws:SourceArn` = the ARN of its own
project and `aws:SourceAccount`; the project ARN is built from the name, so there is no cycle.

| Statements | `rl-ci-plan` | `rl-ci-apply` | `rl-ci-cb` |
|---|---|---|---|
| Trust | OIDC: `pull_request` in `terraform-plan`; `ref:refs/heads/main` in `terraform-apply.yml` or `drift.yml` | OIDC: `environment:lab` in `terraform-apply.yml` on `main` | CodeBuild, own project |
| State: `s3:ListBucket` with prefix `project45b/lab/`; `GetObject` on the lab state key; `Get/Put/DeleteObject` on its `.tflock` | yes | yes | yes |
| State write: `PutObject` on the lab state key | no | yes | no |
| `project45b/plans/*` | `PutObject` | `GetObject`, `DeleteObject` | no |
| Read lab: SSM get, describe, list tags on `/rl/lab/*`; logs describe, list tags | yes | yes | yes |
| Change lab: SSM put, delete, tag on `parameter/rl/lab/*`; logs create, delete, retention, tag on `/rl/lab/*` | no | yes | no |
| Own log group `/aws/codebuild/rl-ci-cb`: `CreateLogStream`, `PutLogEvents`; connection: `codeconnections:GetConnection`, `GetConnectionToken` (absent with `pat`) | no | no | yes |
| **Deny** every IAM action except `Get*`, `List*` on `role/rl/ci/*` and on the OIDC provider | yes | yes | yes |
| **Deny** every changing CodeBuild action on `project/rl-ci-*` (this covers the webhook); CodeConnections: every action for the OIDC roles, every action except the two above for `rl-ci-cb` | yes | yes | yes |
| **Deny** delete and retention changes on `/aws/codebuild/rl-ci-*` | yes | yes | yes |
| **Deny** any S3 action on `project45b/bootstrap-ci/*`; `s3:BypassGovernanceRetention` everywhere | yes | yes | yes |

`verify.ps1` runs `simulate-principal-policy` for every pair of {changing action} × {resource of
`bootstrap/ci`} and expects `explicitDeny`. For the lab actions it expects `allowed` on `rl-ci-apply`
and `implicitDeny` on the other two. Its masked output is the acceptance evidence. A trust policy is
not simulated: Phase 5 tests it with real runs.

---

## 6. Phases

About seven hours: owner ≈ 2 h, Claude ≈ 5 h. Each phase ends with a checkpoint.

### Phase 0 — Facts (done)
- [x] Probes 1, 2 and 4 saved (masked) in `docs/evidence/ci-probe/01-…`, `02-…`, `04-…`.
- [x] OIDC provider found and its history read from CloudTrail: `05-oidc-provider-appeared.txt`.
- [x] `tools/probe.ps1` written for probe 3. It is ASCII-only and parses in PowerShell 5.1. A `-DryRun` with the read-only profile found no leftovers and printed the role, the trust (`aws:SourceArn` = the probe project), the log policy and the project. It runs in Phase 6.

### Phase 1 — Repository and `ci` (Claude done; owner 15 min)
- [x] Skeleton, `CLAUDE.md`, `README.md`, `.claude/settings.json`, the security agent; `git init` with the noreply identity.
- [x] `tools/` with unit tests:
  - `mask.py`, `plan_stats.py`, `check_workflows.py`, `check_repo.py`, `apply.py`, `tf_check.sh` and a hashed `requirements-ci.txt`;
  - `install_terraform.sh` + `terraform.sha256`, from HashiCorp's SHA256SUMS, signature verified with key `C874 011F … 72D7 468F`;
  - `install_gitleaks.sh` + `gitleaks.sha256`.
- [x] `ci.yml`: `actions/checkout` v7.0.1 and `actions/setup-python` v7.1.0 pinned by SHA; tests, both checkers, gitleaks over the full history, Terraform checks.
- [x] Security gate before creation, 2026-12-14: WARN, no BLOCK. Findings fixed, or recorded in section 1b.
- [x] 2026-12-15: rules, checker and agent changed to variant C (`CLAUDE.md`, `check_workflows.py`). Second gate: WARN, no BLOCK. Fixed:
  - in the checker: triggers, name ↔ file, reviewed action SHAs, artifacts, token and environment dumps, tracing, unmasked `terraform`/`aws` output, injection through `format()`/`github[...]`/`head_ref`, secrets as a whole, downloads in jobs with AWS access, the fork guard;
  - in `ci`: the base-branch checker;
  - in this plan: environment `lab` before the roles, plan file keys, fork test O-4 before any fork run is approved, Q4.
- [x] Third pass on the checker after a re-review (WARN, no BLOCK):
  - `runs-on` only as a literal label;
  - no redirects to public sinks (job summary, outputs, stdout), and stderr goes with the output;
  - `xtrace`, `SHELLOPTS`, `BASH_ENV` and `TF_LOG` are refused;
  - in jobs with AWS access: no `pip`, `apt`, `gh`, `eval` or inline interpreters;
  - scripts expand only a fixed allow-list of `${{ }}` values;
  - checkout and setup-python options are limited;
  - `terraform init -lockfile=readonly`; no `destroy`, `-auto-approve` or state surgery;
  - `push` of `ci` and `terraform-apply` is limited to `main`;
  - `.yml` only; duplicate YAML keys are refused.

  Known limit, recorded in the checker's docstring: it is a text check against mistakes, not a sandbox.
- [x] 2026-12-15, on the owner's go-ahead: public repository `pdobesh/project45b` created. The two local commits were squashed into one (`11dd5a4`) before the first push, so the history holds no detail of other projects. Fork approval, Actions policy, token and security features were set before the push, the ruleset `main-protection` after it. Gates: WARN before the push (known limits only), WARN after the settings (environment `lab` comes in Phase 2).
- [x] First `ci` run on GitHub (push to `main`): green, both installers included. The log holds no account ID, e-mail or path.

**Checkpoint:** `ci` is green on a pull request. A scratch branch with an unpinned action, and one with a 12-digit number, make it fail.

### Phase 2 — `bootstrap/ci`, OIDC part (Claude 45 min, owner 20 min)
- Read the repository ID (`gh api repos/pdobesh/project45b --jq .id`) and the `sub` customization (`gh api repos/pdobesh/project45b/actions/oidc/customization/sub`). If the customization is not the default, stop and record it.
- Q4: find out whether IAM accepts `token.actions.githubusercontent.com:job_workflow_ref` as a condition key. If it does, add it to both trust policies (`…/.github/workflows/terraform-apply.yml@refs/heads/main` and so on). If it does not, the owner decides whether to customise the `sub` claim to include `job_workflow_ref`.
- Terraform as in sections 2 and 5 with `codebuild_experiment = "off"`. Run `terraform test` with a mocked provider, then `plan -lock=false` with `default`.
- `check_repo.py`: providers only `hashicorp/aws` (lock files), modules only local paths. Provider code runs with the role during `plan`.
- Owner, in this order:
  1. Environment `lab`: required reviewer = owner, deployment branch `main` only, administrators cannot bypass. It comes first because GitHub creates a missing environment unprotected when a workflow names it.
  2. `python tools/apply.py bootstrap/ci`.
  3. `gh secret set ACCOUNT_ID` (from a prompt, not on the command line).
- `verify.ps1` → `docs/evidence/policy-check/`.

Progress (2026-12-15, branch `phase-2-bootstrap-ci`):
- [x] Q1: repository ID 1497788619; the `sub` customization is `use_default: true` with the immutable prefix `repo:pdobesh@354404008/project45b@1497788619`.
- [x] Q4, first half: STS accepts `job_workflow_ref`; whether this repository's tokens carry it is checked in Phase 3 (section 8). Meanwhile the trust requires `workflow` and, for `rl-ci-apply`, `ref = refs/heads/main`. The extra keys are ANDed with `sub`, so they can only narrow the trust.
- [x] Terraform: `oidc.tf`, `policies.tf`, `providers.tf`, `variables.tf`, `outputs.tf`, `backend.hcl.example`, the lock file for three platforms, and `tests/ci.tftest.hcl` (5 runs). A run with a wrong repository ID fails, as it should.
- [x] `plan -lock=false` with `default`: 9 to add (2 roles, 7 inline policies), nothing else. The real OIDC provider was found.
- [x] Access Analyzer `validate-policy` on the planned documents: no errors. One finding fixed: a Deny with `s3:prefix` that a shorter prefix bypasses. Two findings remain by design:
  - `SPECIFIC_GITHUB_REPO_AND_BRANCH_RECOMMENDED` on `rl-ci-plan`: the `pull_request` subject has no branch;
  - `CONFIRM_AUDIENCE_CLAIM_TYPE`: a suggestion; `aud` is already a plain `StringEquals`.
- [x] Inline policy size: `rl-ci-plan` 3,317 and `rl-ci-apply` 4,270 characters, against the limit of 10,240.
- [x] `check_repo.py`: lock files may hold only `hashicorp/aws`; module sources only `./` or `../`, also in `.tftest.hcl`.
- [x] `.tflint.hcl` (terraform `recommended`, AWS ruleset 0.50.0); tflint and trivy config are clean, run in WSL. Adding them to `ci` is a separate pull request.
  - Done on 2026-12-16. `tools/install_tflint.sh` and `tools/install_trivy.sh` accept only the SHA-256 in `tools/tflint.sha256` and `tools/trivy.sha256`. These are the digests GitHub reports for the release assets; the tflint and trivy releases are immutable. The versions are those of the WSL install: tflint 0.65.0, ruleset 0.50.0, trivy 0.76.1.
  - The ruleset is placed where `tflint --init` would put it, so nothing is fetched at run time. The installer refuses a ruleset version that differs from `.tflint.hcl`.
  - `trivy config` runs with `--skip-check-update`, so it uses the checks built into the pinned binary, not a bundle pulled from a registry. It also runs without telemetry or a version check, and fails on any finding.
  - `ci` lints every directory with `.tf` files. In a copy of `infra/lab`, a removed `#trivy:ignore:AVD-AWS-0017` and an unused variable were both caught.
  - `test_pinned_tools.py` checks that every `*.sha256` file covers amd64 and arm64 and matches `.terraform-version` and `.tflint.hcl`.
- `experiment.tf` and `var.codebuild_experiment` are deferred to Phase 6: there is nothing to switch before then. Written on 2026-12-16 (Phase 6 progress).
- [x] Pull request #1 merged (rebase), `ci` green on the pull request and on `main`; the base-branch checker ran for the first time.
- [x] Step 1: environment `lab` created by Claude through the API at the owner's request, 2026-12-15. Settings gate: PASS. `prevent_self_review` is off on purpose: the owner is the only reviewer.
- [x] Step 2: the owner applied `bootstrap/ci`: 9 added (`docs/evidence/apply-log.md`).
- [x] Step 3: the owner set the secret `ACCOUNT_ID` through the web UI. `gh.exe` started from WSL in the app's terminal did not see the owner's login. Its value is proven by the first run of Phase 3. The repository has exactly one secret and no variables.
- [x] `verify.ps1`: 124 checks, 0 failed (`docs/evidence/policy-check/verify-2026-12-15.txt`). The roles with their exact trust conditions are in `roles-2026-12-15.txt`. The policy simulator matches `CreateConnection` only against `*`, so that check uses `*`.

**Checkpoint:** two roles under `/rl/ci/` with the exact `sub` values (`aws iam get-role`, masked); `verify.ps1` all PASS.

### Phase 3 — `infra/lab` and the plan workflow (45 min)
- `infra/lab/` with `backend "s3" {}`; `tools/oidc_env.sh`, `tools/pr_comment.py`; `terraform-plan.yml`.
- First pull request with a lab change. If `init` fails on `ListBucket`, record the prefix it lists (U8).
- Q4: a one-off step in that run prints the claim names of the ID token and the value of `job_workflow_ref` only (decoded by a reviewed `tools/` script, never the token). Then decide the extra trust pin in `bootstrap/ci`.
- Until test O-4 (Phase 5) is saved, the owner approves **no** fork run at all. With approval required for all external contributors, no fork run can request a token before that.

Progress (2026-12-15, branch `phase-3-plan-workflow`):
- [x] `infra/lab`:
  - three `String`/`Standard` parameters under `/rl/lab/demo/` (`insecure_value`, so the plan comment shows changes) and the log group `/rl/lab/demo` with 7 days retention;
  - the backend block fixes everything except the bucket;
  - `tests/lab.tftest.hcl` (3 runs) fails when a name leaves `/rl/lab/`.
  - `plan -lock=false` with `default`: 4 to add.
  - tflint clean; trivy clean after one recorded exception: AWS-0017, no customer-managed KMS key for an empty demo group.
- [x] `tools/oidc_env.sh` (decision O3).
  - It sends the request token as a header through stdin and never prints the ID token, only `::add-mask::`.
  - It prints, masked, the claim names and the values that the trust checks. That is the evidence for Q4 on every run, so no extra step is needed.
  - It refuses static AWS credentials or a profile in the job.
  - It checks the role once with `sts get-caller-identity` before it writes `$GITHUB_ENV`.
  - 13 tests with a fake `curl` and `aws`, Linux only (`ci`, WSL).
- [x] `tools/pr_comment.py`: one comment per pull request, found by a marker. It updates only a comment of `github-actions[bot]` and masks the whole body again before sending. `tools/plan_stats.py` now has a command line: counts, resource types and a cost note, never values.
- [x] `terraform-plan.yml`:
  - `pull_request` with a `paths` filter and the fork guard;
  - Terraform installed before the role is assumed;
  - init and plan output to a file, the exit codes to step outputs;
  - a comment also when init or plan fails;
  - the job fails afterwards.
- [x] `check_workflows.py`, tightened: in a job with AWS access, secrets only in a step's `env:`, and the GitHub token only in a step whose one command is `pr_comment.py` or `drift_issue.py`. The base branch's checker accepts the new workflow too.
- [x] U8, from the Terraform 1.17.0 source (`internal/backend/remote-state/s3`):
  - `Workspaces()` lists `<workspace_key_prefix>/`. With the default `env:`, an `AccessDenied` is swallowed and only `default` is returned. `workspace_key_prefix = "project45b/lab/env:"` keeps the listing allowed and CloudTrail free of denied calls.
  - The state is read with `HeadObject` and then `GetObject`. Only `NotFound` and `NoSuchKey` mean "no state yet"; a 403 is an error. Whether S3 answers 403 for the missing lab state (`ListBucket` only with an `s3:prefix` condition) is open until the first run.

- [x] Pull request #3: `ci` green, and the first `terraform-plan` run green with one masked plan comment (4 to add). Merged with rebase; `ci` green on `main`. Evidence: `docs/evidence/ci-runs/2026-12-15-first-plan-run.md`.
  - **Q4 answered:** the token of a plain workflow carries `job_workflow_ref` (`…/terraform-plan.yml@refs/pull/3/merge`).
  - **U8 answered:** S3 returned 404 for the missing lab state although `ListBucket` has an `s3:prefix` condition. The listing stayed under `project45b/lab/env:/`.
  - **`ACCOUNT_ID` proven:** the role was assumed and the bucket found.
  - No object was left under `project45b/lab/`. The session has no denied call in CloudTrail.
- [x] Scan of the public output: the plan log, the `ci` log and the comment hold no 12-digit number (except the documentation examples), no token, no key and no path.
- [x] Q4 decision (pull request #4): the `main` and `lab` statements pin `job_workflow_ref` with `StringEquals`. The pull request statement keeps `workflow = terraform-plan`: a pull request runs its own file, and its ref would need `StringLike`.
  - `terraform test` passes and fails with a wildcard.
  - `plan -lock=false` with `default`: 0 to add, 2 to change (only `assume_role_policy`), 0 to destroy.
  - Access Analyzer: no errors. The two by-design findings of Phase 2 remain.
  - Owner applied it on 2026-12-15 (`docs/evidence/apply-log.md`): 0 to add, 2 to change, 0 to destroy.
  - Afterwards, all checks with the read-only profile:
    - `get-role` shows the three statements as designed (`docs/evidence/policy-check/roles-2026-12-15-q4.txt`);
    - `plan -lock=false` shows no changes;
    - `verify.ps1`: 124 checks, 0 failed, the same results as in Phase 2 (`verify-2026-12-15-q4.txt`).
  - Proven by real runs in Phase 4 (`docs/evidence/ci-runs/2026-12-15-first-apply-run.md`): `PullRequest` by the `terraform-plan` run of pull request #6; `Main` and `LabEnvironment` by the first `terraform-apply` run.

**Checkpoint:** the pull request shows `ci` and one masked plan comment. `gh run view --log` of the plan job contains no 12-digit number and no token.

### Phase 4 — The apply workflow (45 min)
- `terraform-apply.yml`, `tools/apply_record.py`. Merge the pull request of Phase 3; the owner approves in `lab`.
- Second merge with no lab change in the plan → `apply` is skipped (decision C2).

Progress (branch `phase-4-apply`):
- [x] `.github/workflows/terraform-apply.yml`, triggered by a push to `main` or `workflow_dispatch`.
  - **Job `plan`** (`rl-ci-plan`, no environment, skipped off `main`): `init`, then `plan -detailed-exitcode -out=tfplan`.
    - With changes, it uploads the file to `project45b/plans/<commit>-<run id>-<attempt>.tfplan`.
    - Its job outputs are `changes`, `plan_key` and `plan_sha256`.
    - Its job summary holds the masked plan record: result, cost, commit, run, file and SHA-256, the changed resources and the output.
  - **Job `apply`** (`needs: plan`, only if `changes == 'true'`, `environment: lab`, `rl-ci-apply`):
    1. `init`;
    2. the download, only of a key that names this commit and this run;
    3. `sha256sum --check --strict` against the plan job's hash;
    4. `apply -input=false tfplan` (a saved plan: no `-auto-approve`, no new plan) only if the check succeeded;
    5. the deletion of the plan file after a successful apply;
    6. the apply record in the job summary.
  - `concurrency: terraform-apply`, no cancel (decision C1).
  - A rejected or failed apply leaves its plan file in `plans/`; the record says so. The owner may delete it with `tf-admin`. Versioning keeps a noncurrent copy for 90 days either way (decision S1).
- [x] `tools/apply_record.py` writes both records, masked. `plan_stats.py` also lists the addresses and actions of the changed resources (no values).
- [x] Tests:
  - `test_apply_record.py`;
  - `test_terraform_apply_workflow.py`, which pins the order download → hash check → apply → delete, because the checker cannot see it (decision G1);
  - a checker test that refuses `workflow_call` in `terraform-apply`. The trust pins `job_workflow_ref` to this file, so a reusable version would lend the role to its callers.
- [x] Local checks:
  - the key pattern and the hash check were tested in Ubuntu bash: a foreign key, a wrong hash and a missing file are refused;
  - a local `plan -lock=false` with `default` (4 to add) gave a masked plan record;
  - pytest (Windows and Linux), both checkers (also the version on `main`), `check_repo` and gitleaks passed.
- [x] Pull request #6 touched `tools/plan_stats.py`, so `terraform-plan` ran on it (run 49632013329). `rl-ci-plan` was assumed through the `PullRequest` statement (Q4). Merged with rebase as `c6d4119`.
- [x] `terraform-apply` run 49632675359, started by the push. Evidence: `docs/evidence/ci-runs/2026-12-15-first-apply-run.md`.
  - Job `plan` assumed `rl-ci-plan` through `Main` and planned 4 to add. It uploaded the plan file; the read-only profile got the same SHA-256 from S3.
  - The owner approved in `lab`.
  - Job `apply` assumed `rl-ci-apply` through `LabEnvironment`. `sha256sum --check` printed `infra/lab/tfplan: OK`, then the apply added 4, and the plan file was deleted.
  - Both job summaries hold their records.
  - Afterwards: the three parameters and the log group exist, `plans/` is empty, and a read-only `plan` shows no changes.
  - CloudTrail shows no denied call. The public logs and summaries hold no account ID or token.
- [x] The next merge without a lab change shows job `apply` skipped (C2).
  - The merge of pull request #7 (`0b1afad`, evidence only) started run 49782087290. Its plan showed "No changes", it uploaded no plan file, `apply` was skipped, and no approval was requested.
  - Recorded at the end of the same evidence file.

**Checkpoint:** the job summary holds the apply record; the three parameters and the log group exist; the plan file is gone from `plans/`. *Met on 2026-12-15 (run 49632675359); C2 on 2026-12-16 (run 49782087290).*

### Phase 5 — OIDC negative tests and evidence (30 min, no second account needed)
- **Test O-1, wrong branch.** A scratch branch with a job that declares `environment: lab`. GitHub must refuse the deployment (branch policy), so no token with `environment:lab` exists. Save the run.
- **Test O-2, wrong subject.** A scratch pull request whose job calls `tools/oidc_env.sh rl-ci-apply` without the environment. `AssumeRoleWithWebIdentity` must fail with `AccessDenied`. Save the masked error.
- **Test O-3, plan role cannot apply.** In the same scratch pull request: `aws ssm put-parameter` on `/rl/lab/…` with `rl-ci-plan` must fail.
- **Test O-4, fork (second account, owner).** A second account opens a pull request from a fork. Its job on `ubuntu-24.04` has `id-token: write` and only prints whether `ACTIONS_ID_TOKEN_REQUEST_URL` is set and whether `ACCOUNT_ID` is empty. GitHub's terms allow one machine account next to the personal one; check before creating it. The owner approves this reviewed run. Expected: no token, empty secret (Q2). The same fork pull request carries test C-1 if Phase 6 runs.
- `gh secret list` (only `ACCOUNT_ID`) and `gh variable list` (empty) → `docs/evidence/no-aws-secrets/`.
- Owner: screenshots of the settings in section 7 → `docs/evidence/github-settings/`.
- Close the scratch pull requests and delete their branches. `ci` fails on them on purpose (`check_workflows.py`).

Progress (scratch branch `scratch/phase-5-negative-tests`, pull request #8; evidence in `docs/evidence/negative-tests/2026-12-16-oidc-negative-tests.md`):
- [x] **O-1:** the job with `environment: lab` on the scratch branch never started. GitHub rejected the deployment ("not allowed to deploy to lab due to environment protection rules"), with 0 approvals and no token. Q3 is answered: no.
- [x] **O-2:** `rl-ci-apply` refused the `pull_request` subject with `AccessDenied`.
- [x] **O-3:**
  - Since Q4, `rl-ci-plan` trusts a pull request only in the workflow named `terraform-plan`, so the test was a job added to the scratch branch's `terraform-plan.yml`.
  - With the plan role assumed, `ssm:PutParameter` and `logs:CreateLogGroup` on the lab both failed with `AccessDeniedException`.
  - Both calls targeted existing names, so even a wrongly allowed call would have changed nothing.
- [x] **Q4 checks (extra):** `rl-ci-plan` refused a pull request from another workflow (Q4-a) and a push to another branch (Q4-b).
- [x] **Control:** the plan job in the same pull request assumed `rl-ci-plan` and planned "No changes".
- [x] **AWS afterwards:** CloudTrail shows 3 refused `AssumeRoleWithWebIdentity` calls and the 2 refused O-3 calls, and no other changing call. The lab is unchanged.
- [x] **Public output:** the job logs and the plan comment hold no account ID or token.
- [x] **Gate:** BLOCK under its workflow rules, on exactly the five intended test conditions. The owner agreed to push.
- [x] `docs/evidence/no-aws-secrets/2026-12-16.md`: one secret, `ACCOUNT_ID`. No variables, and no secrets or variables in `lab`.
- [x] Pull request #8 closed, scratch branch deleted.
- [ ] O-4 (owner, second account). Until it is saved, the owner approves no fork run.
- [ ] Settings screenshots (owner).

**Checkpoint:** four saved negative results; nothing in AWS changed (CloudTrail shows only the denied calls).

### Phase 6 — CodeBuild experiment (Claude 60 min, owner 45 min)
1. **Gate.** Owner: `$env:AWS_PROFILE = "tf-admin"; .\tools\probe.ps1; Remove-Item Env:AWS_PROFILE` → `03-throwaway-build.txt`. If it fails with "Cannot have more than 0 builds in queue" (exit code 2): save the error, optionally open a support case under "Account and billing", skip to Phase 7, and record the result in the ADR.
2. Owner: `codebuild_experiment = "pending"` in `bootstrap/ci/terraform.tfvars` (gitignored; every `apply.py` run reads it) → apply → console: Developer Tools → Connections → complete the handshake, with the GitHub App installed on **this repository only** → `codebuild_experiment = "connection"` → apply.
   If `CreateConnection` is refused (U7): save the error. Then create a fine-grained token for this repository with Administration RW, Webhooks RW and Commit statuses RW. Import it with `aws codebuild import-source-credentials` from a prompt, never on the command line and never in Terraform. Set `codebuild_experiment = "pat"` and apply.
3. Claude: `codebuild-experiment.yml` (`workflow_dispatch` and `pull_request`). It runs on `codebuild-rl-ci-cb-${{ github.run_id }}-${{ github.run_attempt }}`, gets the account ID from `aws sts get-caller-identity` with `::add-mask::` first, runs the masked lab plan into the job summary, and reports whether `CODEBUILD_BUILD_ID` is set, with `[ -n "${CODEBUILD_BUILD_ID:-}" ] && echo set` (U3). It never lists the environment: the checker refuses `env`. The job guard is `github.event_name != 'pull_request' || <fork guard>`, so the dispatch run is not skipped. Run it twice: dispatch and pull request.
4. **Test C-1, foreign actor** (second account, owner). The second account of test O-4 opens a pull request from a fork. Its workflow, named `codebuild-experiment`, has one job that only prints, on `runs-on: codebuild-rl-ci-cb-…`.

   Save the run waiting for approval and no build. Then the owner approves this reviewed, harmless run. Save:
   - the webhook delivery with `sender.id` and CodeBuild's response;
   - `list-builds-for-project` with no new build (U1, U2).

   Cancel what still waits. A fork running in its own repository proves nothing, because its events never reach this webhook.
5. **Test C-2, environment gate.** A dispatch run with a job in `environment: lab` on the `rl-ci-cb` label. While it waits for approval, save the deliveries and the unchanged build list. Then approve it and save `sender` of the queued event (U2).
6. `tools/build_minutes.py` → billed minutes and price (Price List API).
7. **Teardown.** Delete `codebuild-experiment.yml` through a pull request. Owner: `codebuild_experiment = "off"` → apply; uninstall the GitHub App in the GitHub settings, or delete the imported token. Claude checks with `aws codebuild list-projects`, `list-source-credentials` and `codeconnections list-connections`.

**Checkpoint:** every U question of section 8 has an answer or a recorded "could not test". Nothing of the experiment is left in AWS or GitHub.

**Progress (2026-12-16):**
- Step 1, gate: **GO**. Probe 3 ran one build on `ARM_CONTAINER` small: `SUCCEEDED` in 5 s, billed as 1 minute. Its clean-up reported nothing left, and a read-only check confirmed it: no role under `/rl/probe/`, no CodeBuild project, no `/aws/codebuild/` log group, no connection, no source credential (`docs/evidence/ci-probe/03-throwaway-build.txt`).
- `bootstrap/ci/experiment.tf` written for step 2, with `var.codebuild_experiment` (default `off`):
  - `pending`: the connection `rl-ci-cb-github`, the role `rl-ci-cb` and the log group `/aws/codebuild/rl-ci-cb` (7 days);
  - `connection`: plus the project `rl-ci-cb` (R1, source auth `CODECONNECTIONS` with its own connection) and the webhook (W1, every pattern anchored);
  - `pat`: role, log group, project and webhook, no connection.
- `rl-ci-cb` trusts CodeBuild for its own project only, the trust shape probe 3 used. Its policies:
  - `state`: the lab state lock;
  - `read`: reading the lab;
  - `runner`: its own build logs, plus `codeconnections:GetConnection` and `GetConnectionToken` on its own connection, the two actions the CodeBuild documentation lists for a GitHub App connection;
  - `guardrails`: those of the OIDC roles, except that `rl-ci-cb` is denied every connection action but those two. The OIDC roles keep their Deny on every connection action, so their policies do not change.
- `tests/experiment.tftest.hcl` checks every mode with a mocked provider. `verify.ps1` adds `rl-ci-cb` and its connection while they exist.
- Checked without changing anything:
  - `plan -lock=false` with `default`: `pending` adds 7 resources and `connection` 9, both with 0 to change, so the live OIDC roles stay as they are;
  - `verify.ps1` on the live roles, with the new checks: 138 checks, 0 failed (`docs/evidence/policy-check/verify-2026-12-16.txt`);
  - tflint and trivy with the experiment switched on (`connection` and `pat`): clean. Without its `#trivy:ignore`, trivy reports AWS-0017 on the new log group.
- Step 2, owner (2026-12-16), first part:
  - **`pending` applied**: 7 resources. `CreateConnection` was allowed (U7: yes).
  - **Handshake:** the console of this account (the Free plan's "new AWS experience") does not offer Developer Tools → Connections in its menus. Its assistant pointed to "activate advanced features" instead. That needs the paid plan first, removes the spend limit and cannot be reversed, so the owner did not do it. The page itself opened through its direct URL (`…/codesuite/settings/connections?region=eu-north-1`), and the handshake worked there. The connection is `AVAILABLE`, with the GitHub App installed by the owner.
  - **First `connection` apply failed.** `CreateProject` returned `OAuthProviderException: User is not authorized to access connection`. CloudTrail showed why: CodeBuild had assumed `rl-ci-cb` and called **`codestar-connections:GetConnection`**, the old service prefix, on the new `codeconnections` ARN. The role's guardrail denied `codestar-connections:*`. Nothing was created; the apply log records the failure.
  - **Fix:** `rl-ci-cb` now has the two reads under both prefixes, and its Deny lists the changing actions under both prefixes. The CodeBuild documentation names only the `codeconnections:` actions, so this finding goes into the ADR.
- Step 2, second part (2026-12-16):
  - The next `connection` apply updated the two policies and failed again at `CreateProject`, 2 s later. CloudTrail showed the same explicit deny: IAM had not yet propagated the new policy.
  - A plain re-run created the project and the webhook (2 to add). Read-only checks of the result:
    - the project is private, ARM small, privileged mode off, one build at a time, timeouts 20 and 5 minutes;
    - the webhook is `ACTIVE` with the three filters;
    - a repository webhook to CodeBuild appeared under `repos/…/hooks`, with the events `workflow_job` and `issue_comment` (U4: yes);
    - CodeBuild set the webhook's pull request build policy to its default, comment approval for all pull requests (`requiresCommentApproval = ALL_PULL_REQUESTS`). Whether that also holds back workflow jobs shows in the first pull request run.
  - `verify.ps1` with all three roles: 222 checks, 0 failed (`docs/evidence/policy-check/verify-2026-12-16.txt`).
  - The IAM policy simulator never matches an action of one prefix to an ARN of the other, not even in an Allow or a Deny on `Resource "*"`. So `verify.ps1` simulates actions on connection ARNs under the new prefix only. The real `CreateProject` is the proof that the old prefix is allowed for `rl-ci-cb`.
- Step 3: `codebuild-experiment.yml` written. It uses the secret `ACCOUNT_ID` for the backend bucket, like the other workflows (decision S2), instead of reading the account ID with `sts get-caller-identity`. Its first run is the pull request that adds it.
- Step 3, runs (2026-12-16): the pull request run of PR #15 and a dispatch run on `main` both succeeded. Each was one build of 36–37 s, started by the webhook about a second after the job was queued, as role `rl-ci-cb`, and planned the lab with "No changes". U3 and U4 are answered. The webhook's deliveries show that jobs of other workflows by the same actor start nothing (`docs/evidence/ci-runs/2026-12-16-codebuild-runner-runs.md`).
- For test C-2, `codebuild-experiment.yml` gets a second job, `gate`, in environment `lab` on the runner label. It only prints. The checker allows a job with AWS access on `pull_request` no other condition than the fork guard, so `gate` runs on every dispatch. On a pull request, `lab` refuses the branch before a runner is requested (as in test O-1).
- Finding, `GetConnectionToken` (2026-12-17). The overnight security review flagged that every runner step holds the credentials of `rl-ci-cb`, and the role may call `GetConnectionToken` on its connection, which vends a token of the GitHub App (repository administration and webhooks). This permission cannot be dropped:
  - CloudTrail shows CodeBuild itself calling `codeconnections:GetConnectionToken` with the role (user agent `Coral/Netty4`, AWS addresses), at the start of each build (session `AWSCodeBuild-<build id>`) and when a webhook event is handled. That is how it gets the runner registration token.
  - The CodeBuild guide (GitHub App connections, step 2) asks for `GetConnection` and `GetConnectionToken` on the project role.
  - The AWS CLI has no `get-connection-token` command, so a step would need a hand-signed request to an undocumented API. That was not tried, so it counts as possible.

  So code that runs on the runner may be able to act with the App's rights on this repository. The controls are the ones in front of the runner: fork approval, the webhook's actor and workflow filters, and the App installed on this repository only. Keep the experiment short and approve no fork run except the reviewed C-1 run. For the ADR: a CodeBuild-hosted runner gives every step a role that can reach the GitHub App token. OIDC on a GitHub-hosted runner has no such path.
- Test C-2 (2026-12-18): done, see the evidence file. A job waiting for a reviewer sends `waiting` and `queued` events at once and CodeBuild starts nothing for them (its answer names the deployment status). The build starts on the `queued` event after the approval. All senders were the owner, who dispatched and approved, so U2 stays open for C-1.
- GitHub App scope: the owner's screenshot of the installation page shows `project45b` in the list of selected repositories; the radio button was cut off.
- Test C-1 (foreign actor): **not done**, the owner has no second GitHub account (2026-12-18). So U1, U2 and U6 stay unanswered:
  - the webhook's `ACTOR_ACCOUNT_ID` filter is not proven against another sender;
  - it is not known whether the `sender` of a job queued after the owner approves a fork run is the owner or the fork's author;
  - it is not known how long GitHub keeps a job that no runner takes.

  The ADR says so and keeps the rule of section 7: approve no fork run. The pull request guard of the job and the fork approval setting are the only controls that were seen working, and the second one is the owner's click.
- Step 6, `tools/build_minutes.py` (2026-12-18): the six builds of `rl-ci-cb` ran 19–39 s each and are billed as 1 minute each, 6 minutes in total (`docs/evidence/ci-runs/2026-12-18-billed-minutes.txt`), plus 1 minute of the probe build. The free tier is 100 minutes a month and covers ARM small. The Price List API returns no CodeBuild products and the pricing page names no figure for arm1.small, so no price is calculated. Cost Explorer shows no CodeBuild cost for December.
- Step 7, teardown, started (2026-12-18): the pull request that deletes `codebuild-experiment.yml`. The checker keeps its rules for the workflow (its tests use them) and `bootstrap/ci/experiment.tf` stays with the default mode `off`, as the record of the experiment.
- Step 7, teardown, done (2026-12-18): the workflow is deleted (PR #18) and the owner applied `bootstrap/ci` with mode `off` (9 destroyed, apply log). Read-only checks afterwards (`docs/evidence/ci-runs/2026-12-18-teardown-check.txt`): no CodeBuild project, no source credentials, no connection, no `/aws/codebuild/` log group, no repository webhook; `rl-ci-plan` and `rl-ci-apply` unchanged. The owner chose not to uninstall the GitHub App "AWS Connector for GitHub": it stays installed on this repository without a connection, and can be removed at any time. The ADR records that.
- Phase 6 is finished. Left open: tests C-1 (U1, U2, U6) and O-4 (Phase 5) need a second GitHub account.
- Next: Phase 7 (ADR and README), and the open owner items of Phase 5.

### Phase 7 — ADR, README, understanding check (45 min)
- ADR 0001, written as a comparison with the evidence of Phases 5–6:
  - why OIDC;
  - what the CodeBuild runner does differently and where it is weaker;
  - what the account still allows around both (section 1b).
- README: how it works, how to run, break-glass, evidence index, build minutes and cost, the answers to the understanding check (section 11).

**Checkpoint:** every acceptance check of section 9 has its file.

Progress (2026-12-18):
- [x] `docs/adr/0001-ci-identity-oidc-vs-codebuild.md`: decision (OIDC), the measured comparison with the CodeBuild runner, what the account still allows around both, what was not done.
- [x] README: status, build minutes and cost (7 billed minutes of 100 free), the understanding check answers (section 11, with the evidence).
- Open, owner: tests O-4 and C-1 (second GitHub account), and the decision on the long-lived keys of the earlier project. The acceptance rows for O-4, C-1 and C-2 in section 9 stay as they are: C-2 is done, the others are open.

### Phase 8 — SHOULD (30 min)
- `drift.yml`: weekly (`schedule`), `rl-ci-plan`. A scheduled run on `main` carries the `ref:refs/heads/main` subject. It runs `plan -refresh-only -detailed-exitcode` and puts the masked text into one issue through `tools/drift_issue.py` (a job with AWS access may not run `gh` or `actions/github-script`). `issues: write` only in that job.

Progress (branch `phase-8-drift`):
- [x] **`-refresh-only` replaced by a normal `plan -detailed-exitcode`.** A read-only `plan -refresh-only -lock=false` on 2026-12-16 reported all 4 lab resources as "changed outside of Terraform": `tags` went from null to `{}`, an AWS provider normalization. The normal plan of the same lab showed no changes. A refresh-only check would therefore open an issue every week for nothing. The normal plan reports what an apply would change: a change made outside Terraform, or a merged change that was never applied.
- [x] **`.github/workflows/drift.yml`.** It runs every Monday at 05:23 UTC and on `workflow_dispatch`, and only on `main`.
  - One job, `rl-ci-plan` through statement `Main` (this file at `refs/heads/main`), with permissions `contents: read`, `id-token: write` and `issues: write`.
  - `init`, then `plan -detailed-exitcode -out=tfplan`. The output goes to a file and is printed through `mask.py`. The plan file stays on the runner.
  - The issue step is the only one that gets the GitHub token. It runs even after a failed step (`!cancelled()`).
  - The run fails only when the check itself fails. Drift gives a warning annotation and the issue.
- [x] **`tools/drift_issue.py`** keeps one issue, found by a marker. It asks GitHub only for open issues created by `github-actions[bot]`, so issues filed by others can neither hide it nor stand in for it.
  - On drift or a failed check it opens the issue, or comments on it while it is open.
  - With no drift it comments only on an open issue, and leaves closing to the owner.
  - **No values in the issue.** Drift usually means a value was changed by hand, so the issue holds no plan output. It has the result, the addresses and actions that would restore the configuration (from `plan_stats.py`), a link to the run, and how to restore or keep the change. The masked plan output is in the job log, which expires with the log retention. The whole text is still masked.
  - Both points came from the security gate (WARN). The `creator` filter was checked against a public repository whose open issues come from the bot and a person: the filter returned only the bot's issues.
- [x] **Tests.**
  - `test_drift_issue.py` checks the outcomes, the foreign marker, paging, masking, the refusals, and that a failed API call does not print the token.
  - `test_drift_workflow.py` checks the triggers, the plan role only, a normal plan with no apply or upload, and that only the issue step gets the token.
  - Six deliberate faults in a copy of `drift.yml` were each refused by `check_workflows.py`: the apply role, the token in the job's `env:`, `id-token` at workflow level, a `pull_request` trigger, the plan output to the log, and a second `contents`.
- [x] Merged as `7f75229` (pull request #10).
  - The first run, by `workflow_dispatch` (run 49812273711, on 2026-12-16), assumed `rl-ci-plan` through statement `Main`, with `job_workflow_ref = pdobesh/project45b/.github/workflows/drift.yml@refs/heads/main` and `event_name = workflow_dispatch`.
  - It planned "No changes", and `drift_issue.py` reported "No drift and no open drift issue: nothing sent". There are 0 issues by `github-actions[bot]`.
  - Its log (367 lines) holds no 12-digit number, no JWT, no token and no email address.
  - The `terraform-apply` run of the same merge skipped `apply` again.

---

## 7. GitHub settings (owner; saved as screenshots and as `gh api` output)

- Fork pull requests: approval required for **all external contributors**.
- Actions: GitHub-owned actions only, verified creators off, no patterns; require full-length commit SHA (`sha_pinning_required`); default `GITHUB_TOKEN` read-only and cannot approve pull requests.
- Security: secret scanning and push protection on, Dependabot alerts on, private vulnerability reporting on; Wiki and Projects off.
- No collaborators. The owner is the only account that can push or start a workflow without approval, so the owner is the only one who can get the `pull_request` subject from a branch.
- Secrets: exactly one repository secret, `ACCOUNT_ID`. No variables.
- `pull_request_target`: GitHub has no switch for it. A pull request that adds such a file does not run it before the merge, so the owner's review is the control. `check_workflows.py` (also in the base branch's version) is the guard against mistakes.
- Optional: shorter retention for Actions logs and artifacts (the logs are public).
- Environment `lab`: required reviewer = owner, deployment branches = `main` only, administrators cannot bypass.
- Ruleset `main-protection`: pull request required, rebase merge only, no force push, no deletion, required check `ci`.
- Webhooks: none, except the CodeBuild webhook during Phase 6.
- Rule for the owner: **never approve a fork run whose diff touches `.github/workflows/`**, except the reviewed test run of Phase 6.

---

## 8. Open questions the session must answer

| # | Question | How it is answered | If the answer is bad |
|---|---|---|---|
| Q1 | Does this repository use the `sub` format with numeric IDs? | Phase 2 (customization endpoint), first plan run | Use the format the claims show; record it |
| Q2 | Does a fork's pull request get an ID token or the secret? | Phase 5, test O-4 (no fork run is approved before it) | If it gets a token, its `sub` is `…:pull_request`: remove that subject from `rl-ci-plan` at once and plan pull requests without AWS |
| Q3 | Can a branch other than `main` get the `environment:lab` subject? | **Answered in Phase 5: no.** Test O-1 (2026-12-16): GitHub rejected the deployment of the scratch branch to `lab` before the job started, so no token was requested (`docs/evidence/negative-tests/`) | Delete `rl-ci-apply`'s trust at once; the environment rule is broken |
| Q4 | Can the trust also pin the workflow file (`job_workflow_ref`)? | **Answered in Phase 3: yes.** STS accepts the condition key (Phase 2). The first plan run showed that a plain workflow's token carries `job_workflow_ref = pdobesh/project45b/.github/workflows/terraform-plan.yml@refs/pull/3/merge` (`docs/evidence/ci-runs/`). Decision O2:<br>- `rl-ci-apply` and the `main` statement of `rl-ci-plan` pin the file at `refs/heads/main`;<br>- the pull request statement keeps `workflow = terraform-plan`, because there the branch's own file runs | Without it, any workflow on `main` that names `lab` gets the apply role after approval. The owner's review of workflow changes is then the control; the ADR says so |
| U1 | Does `ACTOR_ACCOUNT_ID` filter workflow-job-queued events? | Phase 6, test C-1 (a) | The experiment role is read-only, so nothing is changed. Record it: that design would need another control |
| U2 | Who is `sender` of a job queued after an approval (fork run, environment)? | Phase 6, tests C-1 and C-2 | **Open:** C-2 had the owner as dispatcher and approver, C-1 was not done (no second account). If it is the approver, approving a fork run hands over the runner role. The rule in section 7 becomes the control, and the ADR says so |
| U3 | Is `CODEBUILD_BUILD_ID` visible to workflow steps? | **Answered in Phase 6: yes**, set in both runs of step 3 (2026-12-16) | Record it |
| U4 | Do webhook deliveries appear under `repos/…/hooks` with the GitHub App link? | **Answered in Phase 6: yes.** CodeBuild created a repository webhook (`workflow_job`, `issue_comment`); its deliveries and CodeBuild's answers are readable with `gh api` (2026-12-16) | Evidence comes from the App's delivery page (screenshot) and from the build list |
| U6 | How long does a job that no runner takes wait before GitHub fails it? | Phase 6, test C-1 | Cancel by hand; note the time |
| U7 | Is `CreateConnection` allowed on the Free plan? | **Answered in Phase 6: yes** (2026-12-16). The console of the Free plan's new experience hides the Connections page, but its direct URL works for the handshake | Token fallback, error saved |
| U8 | Which prefix does the S3 backend list during `init`, and what does `GetObject` of the not yet existing lab state return when `ListBucket` has a prefix condition? | **Answered in Phase 3.** The listing, from the source: `<workspace_key_prefix>/`, now `project45b/lab/env:/`. The read uses `HeadObject`. The first run got **404**, so "no state yet" works with the prefix condition | Listing: set `workspace_key_prefix = "project45b/lab/env:"` in the lab backend, so every listed prefix stays under `project45b/lab/`. A 403 instead of 404 on the missing state: record it, then decide between a `Null` condition on `s3:prefix` and creating the state with the first owner apply |

---

## 9. Acceptance checks and their proof

| Check | Proof |
|---|---|
| A pull request shows `ci` and a masked plan comment | Phase 3; link in the README |
| A merge waits for approval in `lab`, then applies the saved plan; the record is in the job summary | Phase 4: `docs/evidence/ci-runs/2026-12-15-first-apply-run.md` (`apply_record.py` output, hash check in the job log) |
| No AWS credential in GitHub | `docs/evidence/no-aws-secrets/2026-12-16.md`: one secret, `ACCOUNT_ID`; no variables |
| Negative tests saved | `docs/evidence/negative-tests/`: O-1 to O-3 and Q4-a/Q4-b in `2026-12-16-oidc-negative-tests.md`; C-2 in `docs/evidence/ci-runs/2026-12-16-codebuild-runner-runs.md`. **Not done on purpose:** O-4 (Phase 5) and C-1 (Phase 6) need a second GitHub account, which the owner does not have. U1, U2 (partly) and U6 stay unanswered, and ADR 0001 says so |
| `rl-ci-apply` cannot change any resource of `bootstrap/ci/` | `docs/evidence/policy-check/` (`verify.ps1`) and `terraform test` |
| Build minutes and cost of the experiment | README table from `tools/build_minutes.py` |
| The experiment left nothing behind | Phase 6 teardown output |

---

## 10. Cost and build minutes

GitHub-hosted minutes are free for public repositories. A CodeBuild runner starts in about one minute
and bills per started minute. Per the brief, small compute has 100 free minutes a month. The
per-minute price above that is read from the Price List API in Phase 6.

| Activity | Builds | Minutes (estimate) |
|---|---|---|
| Probe 3 | 1 | 1 |
| Experiment runs (dispatch, pull request, C-2) | 3 | 9 |
| Test C-1 | 0 (that is the point) | 0 |
| **Session** | | **≈ 10 of 100 free** |

Everything else is free at this size: IAM, idle projects, CodeConnections, three standard SSM
parameters, log groups with 7 days retention.

---

## 11. Understanding check — drafts

1. **Why OIDC after all, and why still a CodeBuild runner?** Until November 2026 the Free plan's SCP
   denied `iam:CreateOpenIDConnectProvider`; since 2026-12-14 it allows it (section 1c). OIDC binds
   trust to claims that GitHub signs and AWS STS checks. The apply role answers only to a job of this
   repository in environment `lab`. The CodeBuild runner is the pattern for accounts that still
   forbid OIDC: the job moves into AWS and uses the project's role. This brief measures what that
   costs in control.
2. **A stranger's pull request points a workflow at the apply role or runner. What stops it?**
   - OIDC: a fork's run gets no ID token and no secrets (test O-4). The apply role trusts only `environment:lab`, which allows `main` only and needs the owner's approval.
   - CodeBuild: the approval for all external contributors, so no job is queued; the actor filter `^354404008$`, so the event is dropped (U1); the Actions policy and the SHA rule; the rule never to approve a fork run that touches workflows.
   - The workflow-name filter and the `if:` guards do **not** stop it.
3. **What can a job with a role reach?** The role, from every step after `oidc_env.sh` (OIDC) or from
   every step through the container credentials (CodeBuild). The CodeBuild runner also reaches a
   GitHub token with repository rights through the connection. So: only pinned first-party actions in
   such jobs, and no third-party code in the apply job at all.
4. **Why apply a saved plan?** The approver approves what was shown. A second plan could differ (new
   commit, drift, changed data source). The hash in the job output ties the applied file to the
   reviewed one.
5. **Where is the CodeBuild runner weaker than OIDC bound to an environment?**
   - No filter binds the runner to a branch or an environment. Anyone who can push a branch as the owner can run code with the runner's role, and only GitHub enforces the environment gate.
   - Label overrides cannot be switched off.
   - One account-wide GitHub link replaces a short-lived, per-job token.
   - The answers to U1 and U2 decide how much of this is theory.

---

## 12. Risks

| Risk | Mitigation |
|---|---|
| The OIDC provider belongs to `projekt41/bootstrap`; destroying that root, or changing the provider's audience, breaks this pipeline | Fails closed: no role can be assumed, nothing changes. The data source makes `bootstrap/ci` plans fail loudly. Note in both READMEs. Long term: move the provider into a shared root (owner's decision) |
| A branch of this repository runs code with `rl-ci-plan` (`pull_request` subject) | Owner is the only pusher. The role reads the lab and writes only the lock and `plans/`. Decision S3 stops a swapped plan file |
| Account ID leaks into a public log or comment | Decision S2. GitHub masks only the exact value, so `mask.py` stays necessary. `check_repo.py`; the Phase 3 checkpoint greps the public log |
| A pull request changes `check_workflows.py` to let a bad workflow through | `ci` also runs the base branch's checker; the owner reviews every merge |
| A pull request adds a provider or a module that runs code with `rl-ci-plan` | `check_repo.py` allows only `hashicorp/aws` and local modules (Phase 2); lock files with hashes |
| Owner approves a malicious fork run | Fork runs get no token (Q2, test O-4). No fork run is approved before that test. Rule in section 7 for the CodeBuild experiment |
| The experiment's GitHub link (App or token with Administration rights) stays behind | Teardown in Phase 6; the security agent checks CodeConnections and source credentials (section E) |
| Zero build quota on a new account | Probe 3 gates only Phase 6 |
| Stale saved plan after a long wait for approval | Terraform refuses it; run the workflow again |
| The pipeline edits its own trust | Explicit denies in section 5, proven by `verify.ps1`; both roles cannot read the `bootstrap/ci` state |
| Another identity changes `bootstrap/ci` around the denies (section 1b) | The owner restricts or retires the long-lived keys of the earlier project; the security agent reports such identities until then; ADR 0001 names it |
| Free plan ends 2027-05-09 | Nothing here costs money when idle. The owner's exit is `terraform destroy` in `infra/lab`, then in `bootstrap/ci` |

---

## 13. Out of scope
- Agent packaging and live evaluation jobs (`rl-ci-agent`, Briefs 7 and 10).
- For the runners: a VPC and reserved fleets.
- Real lab infrastructure (EC2, k3s) from Briefs 1–4.
- Moving the OIDC provider out of `projekt41`.
