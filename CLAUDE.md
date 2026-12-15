# project45b

Learning project "Brief 5b: Terraform in GitHub Actions, without OIDC", done as variant C: plan and apply use OIDC roles; a CodeBuild-hosted runner follows as a short experiment with the negative tests. The plan, phases and decisions are in PLAN.md.

This repository is **public**. Every commit on every branch is published and stays in history. Job logs,
pull request comments, job summaries and issues of its workflows are public too.

## Security gate

- Run the `public-repo-security` subagent (`.claude/agents/public-repo-security.md`):
  - before the GitHub repository is created ("pre-create": every commit becomes public with the first push);
  - before every `git push`, on the commits being pushed and the working tree;
  - before a commit that touches `.github/workflows/`, `bootstrap/`, `infra/`, `tools/`, `.gitignore` or this file;
  - after a change to the GitHub repository settings (ruleset, Actions policy, environment `lab`, secrets).
- Verdict BLOCK: do not commit or push. Tell the owner every BLOCK finding and propose the fix.
- Verdict WARN: tell the owner the findings and push only after the owner agrees.
- Verdict PASS: go ahead, and say in one line that the check passed.
- If the agent reports that a secret is already on GitHub, the first step is to revoke or rotate it. Rewriting history comes after and is the owner's decision.

## Never commit

- AWS access keys, any token or password, private keys. The GitHub token of the fallback link never goes into a file, into Terraform or onto a command line.
- Terraform state, plan files, `*.tfvars`, `backend.hcl`. Only the `*.example` files are committed.
- The AWS account ID. Write `<account-id>`, take it from a variable or a data source, or pipe text through `tools/mask.py`. `tools/check_repo.py` fails `ci` on any 12-digit number other than the AWS documentation examples.
- The owner's personal email address or absolute paths with the Windows user name. Commits use the GitHub noreply address set in the local git config.

## CI rules (the point of this brief)

- `ci.yml` runs on a GitHub-hosted runner without AWS access and stays the only required check.
- AWS access from CI exists only in these jobs:
  - `rl-ci-plan` (OIDC): `terraform-plan.yml`, the plan job of `terraform-apply.yml`, `drift.yml`;
  - `rl-ci-apply` (OIDC): the apply job of `terraform-apply.yml`, which declares `environment: lab`;
  - `rl-ci-cb` (CodeBuild runner, PLAN.md Phase 6 only): `codebuild-experiment.yml`.
- A job assumes an OIDC role only through `tools/oidc_env.sh <role>`, on `ubuntu-24.04`, with `id-token: write` at job level. Never at workflow level, never in any other job.
- The CodeBuild `runs-on` is exactly `codebuild-rl-ci-cb-${{ github.run_id }}-${{ github.run_attempt }}`: no second label, no `image:`, `instance-size:`, `fleet:` or `buildspec-override:`.
- Every workflow is listed in `tools/check_workflows.py` with its triggers, and its `name:` equals its file name. Every action is a reviewed version listed there, pinned by commit SHA.
- Jobs with AWS access use only `actions/checkout` and `actions/setup-python`, no `container:` or `services:`, download nothing (that is done by a script in `tools/` that checks a pinned hash), never trace the shell or dump the environment, and never touch the ID token outside `tools/oidc_env.sh`. Anything else runs in a job without AWS access.
- Every text a job with AWS access prints, posts or writes to the job summary goes through `tools/mask.py`. Terraform output goes to files, never straight to the log. Plan files go to S3, never to a GitHub artifact: artifacts of a public repository can be downloaded by anyone signed in.
- No `pull_request_target`, no `workflow_run`, no `aws-actions/*`, no AWS credentials in secrets or variables. Besides `GITHUB_TOKEN`, the only secret a workflow may read is `ACCOUNT_ID`, an identifier that GitHub masks in logs (PLAN.md decision S2). The owner sets it.
- The pipeline never changes `bootstrap/ci`. Every role under `/rl/ci/` has an explicit Deny on every resource there and on the OIDC provider, which belongs to `projekt41`.
- `tools/check_workflows.py` enforces these rules in `ci`. Change the rule and the checker together. On pull requests `ci` also runs the checker of the base branch, so a change that loosens the checker is merged in its own pull request before the workflows that need it.

## AWS

- Everything stays in `eu-north-1`.
- Claude uses the read-only profile `default` for checks, `tools/probe.ps1 -DryRun` and `terraform plan -lock=false`.
- Owner-only: `tools/apply.py`, `tools/probe.ps1` without `-DryRun`, `terraform apply`, changes to `~/.aws/config`, anything in the AWS console (including the CodeConnections handshake), `aws codebuild import-source-credentials`, the repository secret `ACCOUNT_ID`, approvals in environment `lab`.
- Claude never uses the admin profile `tf-admin`, not even for a read-only call. `.claude/settings.json` enforces this and denies `terraform apply`, `destroy`, `import`, `state rm|mv|push`, `taint` (also with `-chdir`, `.exe` or through `wsl`), any command that mentions `apply.py`, `import-source-credentials`, `create-access-key`, `gh secret set` and `gh variable set`. Use `git add -A` rather than naming `tools/apply.py`.
- An earlier private project still has GitHub-held access keys into this account (PLAN.md section 1b; the details are in Claude's project memory, never in this repository). Never use, copy or rotate them; the owner decides what happens to them.
- gitleaks, trivy and tflint live in the WSL distribution `Ubuntu-24.04`: `wsl -d Ubuntu-24.04 --cd <repo> -e bash -lc 'gitleaks git --redact --no-banner .'` (a login shell puts `~/.local/bin` on the PATH).

## Conventions

- `main` is protected by the ruleset `main-protection` with the required check `ci`. Work on a branch and merge through a pull request; direct pushes to `main` are rejected.
- Merge pull requests with the rebase method only (`gh pr merge --rebase`). After every merge, check the new commits' author emails.
- Repository files are written in English. PowerShell scripts are ASCII only.
- Python 3.12; test dependencies pinned with hashes: `.venv\Scripts\python -m pip install --require-hashes -r tools/requirements-ci.txt`, then `.venv\Scripts\python -m pytest tools/tests`.
- Terraform version pinned in `.terraform-version`. Lock files are committed with hashes for `windows_amd64`, `linux_amd64` and `linux_arm64` (the CodeBuild runner is ARM).
- Owner-only steps in PLAN.md are not done by Claude unless the owner asks.
