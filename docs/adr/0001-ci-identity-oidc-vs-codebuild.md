# ADR 0001: How the pipeline gets AWS access: OIDC roles, with a CodeBuild runner as the measured alternative

- Status: accepted, 2026-12-18
- Deciders: the repository owner
- Evidence: `docs/evidence/` (every claim below links to its file)

## Context

`terraform plan` and `terraform apply` run in GitHub Actions in a **public** repository. Job logs, pull
request comments and job summaries are public, and a fork can open a pull request. The pipeline
therefore needs two things at once: AWS access for the owner's own jobs, and none for anyone else.

The brief behind this repository was written for an AWS account that cannot have an IAM OIDC provider
(the Free plan's service control policy denied `iam:CreateOpenIDConnectProvider`). It solved the problem
by moving the job into AWS: a single-use runner hosted by CodeBuild, with the project's service role.
On 2026-12-14 the account's policy changed and a provider appeared (PLAN.md section 1c,
`docs/evidence/ci-probe/05-oidc-provider-appeared.txt`). Both designs became possible, so this
repository built the OIDC one as the main path and the CodeBuild one as a short experiment, to compare
them with measurements instead of assumptions.

## Decision

**GitHub-hosted runners assume IAM roles through the account's GitHub OIDC provider.**

- `rl-ci-plan` (read the lab, lock the state, write plan files) answers to a pull request of this
  repository in the workflow `terraform-plan`, and to `main` in `terraform-apply.yml` or `drift.yml`.
- `rl-ci-apply` (change the lab) answers only to the environment `lab` of this repository, in
  `terraform-apply.yml` on `main`. The environment needs the owner's approval, accepts `main` only and
  has no administrator bypass.
- Every trust statement is `StringEquals` on `aud`, on `sub` with the numeric owner and repository IDs,
  and on the workflow: `workflow` for pull requests, `job_workflow_ref` for `main` and the environment. No wildcard.
- The apply job applies the plan file that was shown to the approver; it checks the file's SHA-256
  first.
- `bootstrap/ci`, which defines the roles, is changed only by the owner (`tools/apply.py`). Every
  pipeline role has an explicit Deny on its resources and on the OIDC provider.
- GitHub holds no AWS credential. The one repository secret is the account ID, an identifier.

**The CodeBuild runner is not used by the pipeline.** It stays the answer for accounts that forbid
OIDC. Its experiment ran on 2026-12-16 to 2026-12-18 and was torn down.

## What was measured

### OIDC path (Phase 5, `docs/evidence/negative-tests/2026-12-16-oidc-negative-tests.md`)

| Test | Attempt | Result |
|---|---|---|
| O-1 | Deploy to `lab` from a branch other than `main` | GitHub refused before the job started, so no token was requested |
| Q4-b | `rl-ci-plan` with the subject of a branch push | `AccessDenied` |
| O-2 | `rl-ci-apply` from a pull request | `AccessDenied` |
| Q4-a | `rl-ci-plan` from a pull request in a workflow not named `terraform-plan` | `AccessDenied` |
| O-3 | `rl-ci-plan` tries to change the lab | `AccessDeniedException` on both actions |

The role simulator check of the policies (222 checks, 0 failed, `docs/evidence/policy-check/`) shows
that no pipeline role can change `bootstrap/ci`, its roles, the provider or the runner project.

### CodeBuild runner (Phase 6, `docs/evidence/ci-runs/2026-12-16-codebuild-runner-runs.md`)

| Question | Answer |
|---|---|
| Does the account allow it? | A build on ARM small ran (probe 3, `docs/evidence/ci-probe/03-throwaway-build.txt`). `CreateConnection` is allowed on the Free plan. |
| Does it work? | A pull request run and a dispatch run each started one build about a second after the job was queued. The job planned the lab as the project's role and saw "No changes" (builds of 19–39 s, billed 1 minute each). |
| Is `CODEBUILD_BUILD_ID` visible to workflow steps? | Yes (U3). |
| Does the webhook appear on the repository? | Yes: CodeBuild creates an ordinary repository webhook, and its deliveries and answers can be read with `gh api` (U4). |
| Does the workflow-name filter hold? | Yes: queued jobs of `ci` and `terraform-apply` by the same actor started nothing. |
| Does GitHub's environment gate hold on the runner? | Yes (C-2): a job waiting for a reviewer sends `waiting` and `queued` events at once; CodeBuild starts nothing until the approval. |
| Does the actor filter stop another account (U1)? | **Not tested.** No second GitHub account was available (test C-1). |
| Who is `sender` of a job queued after an approval (U2)? | **Not decided.** In C-2 the owner dispatched and approved, so every sender was the owner. |
| How long does a job wait for a runner that never comes (U6)? | **Not tested** (C-1). |
| Cost | 6 builds, 6 billed minutes (`docs/evidence/ci-runs/2026-12-18-billed-minutes.txt`), plus 1 for the probe: about 7 of the 100 free minutes. Cost Explorer shows nothing for CodeBuild in December. |
| Did it leave anything behind? | No project, source credentials, connection, log group or repository webhook (`docs/evidence/ci-runs/2026-12-18-teardown-check.txt`). The GitHub App stays installed, without a connection. |

## Comparison

| | OIDC on a GitHub-hosted runner | CodeBuild runner |
|---|---|---|
| What binds the credential to a job | Claims that GitHub signs and STS checks: repository (numeric IDs), event or environment, workflow file | Only what the webhook lets in: event, actor account ID, workflow name. No branch, no environment, no workflow file |
| Who can use the role | A job that matches the trust statement, checked by AWS | Any step of a job that GitHub routes to the runner label, checked by GitHub and the webhook filter |
| Credential in the job | A short-lived web-identity token, requested only by `tools/oidc_env.sh` | The project role's credentials, in every step, from the container credentials endpoint |
| Other reach of a step | Only the role | The role, **and** the GitHub App connection: CodeBuild itself calls `GetConnectionToken` with the role, so the permission cannot be removed. A step may be able to obtain a token with repository administration rights. Not tried, so counted as possible |
| Environment gate | The environment name is in the token: AWS verifies it | GitHub holds the job until approval (C-2), but AWS cannot check it |
| Label override | Not applicable | Cannot be switched off: any workflow can name the label, so the webhook filter and the fork approval carry the weight |
| Setup | One provider (owned elsewhere), two roles | A connection with a console handshake (the Free plan's console hides the Connections page; the direct URL works), a GitHub App with repository rights, a webhook |
| Pitfalls found | None specific | `CreateProject` made CodeBuild call `codestar-connections:GetConnection` with the role, so a Deny on that old prefix broke it, and IAM took seconds to propagate the fix. The IAM simulator never matches an action of one prefix to an ARN of the other |
| Cost | Free for public repositories | 1 billed minute per build, free tier 100 minutes a month |

## Consequences

- The default path has no standing credential and no extra GitHub App. A fork run gets no ID token or
  secret (to be shown by test O-4, still open).
- Approving a **fork** run stays the owner's decision, with one rule: never approve a fork run whose
  diff touches `.github/workflows/`. This rule is the control that tests U1 and U2 would have replaced
  with a measured one. They are open, so the rule stays and the CodeBuild design is not recommended for
  a public repository until they are answered with a second account.
- The workflow-name filter and the `if:` guards on a job do **not** stop a hostile pull request: a fork
  can change its own copy of both. What stops it is the fork approval setting for all external
  contributors, the actor filter (unproven here) and the owner's click.
- The owner approves their own applies in `lab`; the approval stops a wrong merge, not a compromised
  owner. That is accepted for a one-person repository.
- Every job with AWS access uses only pinned first-party actions and pinned downloads, and every text
  it prints goes through `tools/mask.py`. `tools/check_workflows.py` enforces this in `ci`, also in the
  base branch's version.

## What the account still allows around both designs

The pipeline's explicit Denies bind the pipeline's own roles. They do not bind other identities in the
account (PLAN.md section 1b):
- Any identity with write access to IAM can change `bootstrap/ci` around the Denies. Any identity with
  read access to the shared state bucket can read every state and plan file in it.
- The OIDC provider belongs to another project's bootstrap root. If that root is destroyed or the
  provider's audience changes, no role of this pipeline can be assumed. It fails closed.
- Other identities in the account, and the account's own settings, are outside this pipeline. The
  owner reviews them separately; this repository does not describe them.

## Not done, and why

- Test O-4 (a fork's run gets no token or secret) and test C-1 (a foreign actor against the CodeBuild
  webhook) need a second GitHub account that the owner does not have.
- The GitHub App "AWS Connector for GitHub" was not uninstalled after the teardown. It has no
  connection on the AWS side, so nothing can mint its token. The owner can remove it at any time in
  the GitHub settings.
