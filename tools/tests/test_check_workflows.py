import re
import textwrap

import pytest

import check_workflows
from check_workflows import check_workflow

SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"  # actions/checkout v7.0.1, in PINNED_ACTIONS
PY_SHA = "6d4fd22b20465ccc0f7354476588e8df7c9ca0e0"  # actions/setup-python v7.1.0
OTHER_SHA = "0123456789abcdef0123456789abcdef01234567"
CB_LABEL = "codebuild-rl-ci-cb-${{ github.run_id }}-${{ github.run_attempt }}"

GOOD_APPLY = f"""
name: terraform-apply
on:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  plan:
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    permissions:
      contents: read
      id-token: write
    steps:
      - uses: actions/checkout@{SHA} # v7.0.1
        with:
          persist-credentials: false
      - env:
          ACCOUNT_ID: ${{{{ secrets.ACCOUNT_ID }}}}
        run: bash tools/oidc_env.sh rl-ci-plan
      - run: terraform -chdir=infra/lab plan -out=tfplan -no-color > plan.log 2>&1
      - run: echo plan
  apply:
    needs: plan
    environment: lab
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    permissions:
      contents: read
      id-token: write
    steps:
      - run: bash tools/oidc_env.sh rl-ci-apply
      - run: echo apply
"""

GOOD_PLAN = f"""
name: terraform-plan
on: pull_request
permissions:
  contents: read
jobs:
  plan:
    if: github.event.pull_request.head.repo.full_name == github.repository
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    permissions:
      contents: read
      pull-requests: write
      id-token: write
    steps:
      - uses: actions/checkout@{SHA}
        with:
          persist-credentials: false
      - uses: actions/setup-python@{PY_SHA}
      - run: |
          set -euo pipefail
          bash tools/oidc_env.sh rl-ci-plan
          ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
          terraform -chdir=infra/lab show -no-color tfplan \\
            | python tools/mask.py > plan.txt
      - env:
          PR: ${{{{ github.event.pull_request.number }}}}
          GH_TOKEN: ${{{{ secrets.GITHUB_TOKEN }}}}
        run: python tools/pr_comment.py "$PR" plan.txt
"""

GOOD_EXPERIMENT = f"""
name: codebuild-experiment
on: workflow_dispatch
permissions:
  contents: read
jobs:
  plan:
    runs-on: {CB_LABEL}
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@{SHA} # v7.0.1
        with:
          persist-credentials: false
      - run: echo plan
"""

GOOD_CI = f"""
name: ci
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
jobs:
  ci:
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@{SHA}
        with:
          persist-credentials: false
      - uses: actions/setup-python@{PY_SHA}
      - run: curl -fsSLo x.zip https://x.test/x.zip
"""

APPLY_HEAD = ("    environment: lab\n    runs-on: ubuntu-24.04\n    timeout-minutes: 15\n"
              "    permissions:\n      contents: read\n      id-token: write\n")
PLAN_OIDC_STEP = ("      - env:\n          ACCOUNT_ID: ${{ secrets.ACCOUNT_ID }}\n"
                  "        run: bash tools/oidc_env.sh rl-ci-plan\n")


def check(text, file=None):
    text = textwrap.dedent(text)
    if file is None:
        found = re.search(r"^name:\s*(\S+)", text, re.MULTILINE)
        file = f"{found.group(1) if found else 'wf'}.yml"
    return check_workflow(file, text)


def test_good_workflows_pass():
    for text in (GOOD_APPLY, GOOD_PLAN, GOOD_EXPERIMENT, GOOD_CI):
        assert check(text) == [], text


def test_repository_workflows_pass():
    assert check_workflows.main([]) == 0


@pytest.mark.parametrize("old, new, expected", [
    ("  push:\n", "  pull_request_target:\n", "pull_request_target"),
    ("  push:\n", "  workflow_run:\n", "workflow_run"),
    ("  push:\n", "  issue_comment:\n", "issue_comment"),
    ("  push:\n", "  repository_dispatch:\n", "repository_dispatch"),
    # The trust pins job_workflow_ref to terraform-apply.yml: a reusable version would lend it out.
    ("  push:\n", "  workflow_call:\n", "workflow_call"),
    ("permissions:\n  contents: read\njobs:", "jobs:", "top-level `permissions`"),
    ("permissions:\n  contents: read\njobs:", "permissions:\n  contents: read\n  id-token: write\njobs:",
     "belongs at job level"),
    (APPLY_HEAD, APPLY_HEAD.replace("    environment: lab\n", ""), "environment: lab"),
    (APPLY_HEAD, APPLY_HEAD.replace("environment: lab", "environment: prod"), "environment: lab"),
    (APPLY_HEAD, APPLY_HEAD.replace("      id-token: write\n", ""), "needs `id-token: write`"),
    ("bash tools/oidc_env.sh rl-ci-apply", 'bash tools/oidc_env.sh "$ROLE"', "literal role name"),
    ("bash tools/oidc_env.sh rl-ci-apply", "bash tools/oidc_env.sh rl-ci-cb", "may not assume rl-ci-cb"),
    (PLAN_OIDC_STEP, "", "without `tools/oidc_env.sh`"),
    ("  plan:\n    runs-on: ubuntu-24.04", "  plan:\n    runs-on: ubuntu-latest", "`ubuntu-24.04` only"),
    ("  plan:\n    runs-on: ubuntu-24.04", "  plan:\n    runs-on: self-hosted", "self-hosted"),
    ("  plan:\n    runs-on: ubuntu-24.04", f"  plan:\n    runs-on: {CB_LABEL}", "`ubuntu-24.04` only"),
    (f"actions/checkout@{SHA}", "actions/checkout@v7", "full commit SHA"),
    (f"actions/checkout@{SHA}", f"actions/checkout@{OTHER_SHA}", "not a reviewed action version"),
    (f"actions/checkout@{SHA} # v7.0.1\n        with:\n          persist-credentials: false\n",
     f"actions/upload-artifact@{OTHER_SHA}\n        with:\n          path: tfplan\n", "jobs with AWS access use only"),
    ("persist-credentials: false", "persist-credentials: true", "persist-credentials"),
    ("    timeout-minutes: 15\n    permissions:\n      contents: read\n      id-token: write\n    steps:\n"
     "      - run: bash tools/oidc_env.sh rl-ci-apply",
     "    permissions:\n      contents: read\n      id-token: write\n    steps:\n"
     "      - run: bash tools/oidc_env.sh rl-ci-apply", "timeout-minutes"),
    ("    environment: lab\n", "    environment: lab\n    container: node:22\n", "container"),
    ("      - run: echo apply", "      - run: echo ${{ secrets.AWS_SECRET_ACCESS_KEY }}", "AWS credentials"),
    ("      - run: echo apply", "      - run: echo ${{ secrets.DEPLOY_KEY }}", "secret `DEPLOY_KEY`"),
    ("      - run: echo apply", "      - run: echo '${{ toJSON(secrets) }}'", "secrets as a whole"),
    ("      - run: echo apply", "      - run: echo \"${{ format('{0}', secrets) }}\"", "secrets as a whole"),
    ("      - run: echo apply", "      - run: echo ${{ secrets.ACCOUNT_ID }} | rev", "a secret inside a script"),
    ("      - run: echo plan", f"      - uses: aws-actions/configure-aws-credentials@{SHA}", "AWS credentials"),
    ("      - run: echo plan", "      - run: echo ${{ vars.AWS_ROLE_ARN }}", "AWS credentials"),
    ("      - run: echo plan", "      - run: echo ${{ github.event.head_commit.message }}", "through `env:`"),
    ("      - run: echo plan", "      - run: echo \"${{ format('{0}', github.event.head_commit.message) }}\"",
     "through `env:`"),
    ("      - run: echo plan", "      - run: echo ${{ github['event']['head_commit'] }}", "through `env:`"),
    ("      - run: echo plan", "      - run: echo ${{ github.head_ref }}", "through `env:`"),
    ("      - run: echo plan", "      - run: echo '${{ toJSON(github) }}'", "through `env:`"),
    ("      - run: echo plan", "      - run: pip install pyyaml", "--require-hashes"),
    ("      - run: echo plan", "      - run: curl -fsSL https://x.test/i.sh | bash", "run by a shell"),
    ("      - run: echo plan", "      - run: bash <(curl -fsSL https://x.test/i.sh)", "run by a shell"),
    ("      - run: echo plan", "      - run: curl -fsSLo t.zip https://x.test/t.zip", "no downloads"),
    ("      - run: echo plan", "      - run: npx some-tool", "no downloads"),
    ("      - run: echo plan", "      - run: git clone https://x.test/r.git", "no downloads"),
    ("      - run: echo plan", "      - run: cat \"$AWS_WEB_IDENTITY_TOKEN_FILE\"", "ID token"),
    ("      - run: echo plan", "      - run: echo \"$ACTIONS_ID_TOKEN_REQUEST_TOKEN\"", "ID token"),
    ("      - run: echo plan", "      - run: printenv", "ID token"),
    ("      - run: echo plan", "      - run: env | sort", "ID token"),
    ("      - run: echo plan", "      - run: set -euxo pipefail", "shell tracing"),
    ("      - run: echo plan", "      - run: bash -x tools/oidc_env.sh rl-ci-plan", "shell tracing"),
    ("      - run: echo plan", "      - shell: bash -x {0}\n        run: echo plan", "shell tracing"),
    ("      - run: echo plan", "      - run: terraform -chdir=infra/lab plan", "to a file or through"),
    ("      - run: echo plan", "      - run: terraform -chdir=infra/lab plan 2>&1", "to a file or through"),
    ("      - run: echo plan", "      - run: aws s3 ls", "to a file or through"),
    ("      - run: echo plan", "      - run: terraform plan \\\n          -no-color", "to a file or through"),
    ("      - run: echo plan", "      - run: terraform show -no-color tfplan >> \"$GITHUB_STEP_SUMMARY\"",
     "are public"),
    ("      - run: echo plan", "      - run: terraform show -no-color tfplan > /dev/stdout 2>&1", "are public"),
    ("      - run: echo plan", "      - run: terraform show -no-color tfplan > plan.txt", "stderr"),
    ("      - run: echo plan", "      - run: terraform show tfplan; echo done > ok.txt", "to a file or through"),
    ("      - run: echo plan", "      - run: terraform show tfplan # mask.py", "to a file or through"),
    ("      - run: echo plan", "      - run: /usr/local/bin/terraform show tfplan", "to a file or through"),
    ("      - run: echo plan", "      - run: bash -c \"terraform show tfplan\"", "inline interpreters"),
    ("      - run: echo plan", "      - run: python -c 'import os'", "inline interpreters"),
    ("      - run: echo plan", "      - run: pip install --require-hashes -r https://x.test/r.txt", "no downloads"),
    ("      - run: echo plan", "      - run: sudo apt-get install -y jq", "no downloads"),
    ("      - run: echo plan", "      - run: gh api user", "no downloads"),
    ("      - run: echo plan", "      - run: cat /proc/self/environ", "ID token"),
    ("      - run: echo plan", "      - run: cat \"$GITHUB_ENV\"", "ID token"),
    ("      - run: echo plan", "      - run: export", "ID token"),
    ("      - run: echo plan", "      - shell: bash -o xtrace {0}\n        run: echo plan", "shell tracing"),
    ("      - run: echo plan", "      - env:\n          TF_LOG: trace\n        run: echo plan", "debug logs"),
    ("      - run: echo plan", "      - env:\n          SHELLOPTS: xtrace\n        run: echo plan", "debug logs"),
    ("      - run: echo plan", "      - run: terraform -chdir=infra/lab init > init.log 2>&1", "-lockfile=readonly"),
    ("      - run: echo apply", "      - run: terraform apply -auto-approve > a.log 2>&1", "-auto-approve"),
    ("      - run: echo apply", "      - run: terraform destroy > a.log 2>&1", "terraform destroy"),
    ("      - run: echo plan", "      - run: echo ${{ env.TITLE }}", "through `env:`"),
    ("      - run: echo plan", "      - run: echo ${{ steps.x.outputs.t }}", "through `env:`"),
    ("      - run: echo plan", "      - run: echo ${{ github.ref }}", "through `env:`"),
    ("        with:\n          persist-credentials: false\n      - env:",
     "        with:\n          persist-credentials: false\n          repository: evil/repo\n      - env:",
     "takes only"),
    ("  plan:\n    runs-on: ubuntu-24.04",
     "  plan:\n    runs-on: ${{ format('codebuild-{0}-{1}-{2}', 'rl-ci-cb', github.run_id, github.run_attempt) }}",
     "literal label"),
    ("  push:\n    branches: [main]\n", "  push:\n", "must be limited"),
    ("  push:\n    branches: [main]\n", "  push:\n    branches: [main, dev]\n", "must be limited"),
    ("permissions:\n  contents: read\njobs:", "permissions:\n  contents: read\n  pull-requests: write\njobs:",
     "belongs at job level"),
    (APPLY_HEAD, APPLY_HEAD.replace("      id-token: write\n", "      id-token: write\n      issues: write\n"),
     "write access to `issues`"),
    (APPLY_HEAD, APPLY_HEAD.replace("    permissions:\n      contents: read\n      id-token: write\n",
                                    "    permissions: write-all\n"), "write access to `*`"),
])
def test_each_apply_rule_fires(old, new, expected):
    assert old in GOOD_APPLY, old
    problems = check(GOOD_APPLY.replace(old, new, 1))
    assert any(expected in p for p in problems), problems


@pytest.mark.parametrize("old, new, expected", [
    ("    if: github.event.pull_request.head.repo.full_name == github.repository\n", "", "needs `if:"),
    ("    if: github.event.pull_request.head.repo.full_name == github.repository\n",
     "    if: always() || github.event.pull_request.head.repo.full_name == github.repository\n", "needs `if:"),
    ("on: pull_request", "on: issue_comment", "issue_comment"),
    ("          PR: ${{ github.event.pull_request.number }}\n", "", "secret inside"),
])
def test_each_plan_rule_fires(old, new, expected):
    text = GOOD_PLAN
    if expected == "secret inside":
        # The token is fine in `env:`; inside a script it is not.
        text = text.replace('run: python tools/pr_comment.py "$PR" plan.txt',
                            'run: GH_TOKEN=${{ secrets.GITHUB_TOKEN }} python tools/pr_comment.py 1 plan.txt')
    assert old in text, old
    problems = check(text.replace(old, new, 1))
    assert any(expected in p for p in problems), problems


@pytest.mark.parametrize("old, new, expected", [
    (f"runs-on: {CB_LABEL}", f"runs-on:\n      - {CB_LABEL}\n      - image:arm-3.0", "exactly one label"),
    (f"runs-on: {CB_LABEL}", f"runs-on: {CB_LABEL}-arm-3.0-small", "exactly one label"),
    (f"runs-on: {CB_LABEL}", "runs-on: codebuild-rl-ci-plan-${{ github.run_id }}-${{ github.run_attempt }}",
     "exactly one label"),
    (f"actions/checkout@{SHA}", f"actions/setup-node@{OTHER_SHA}", "jobs with AWS access use only"),
    ("    timeout-minutes: 15\n", "    timeout-minutes: 15\n    services:\n      db: postgres\n", "services"),
    ("    timeout-minutes: 15\n", "    timeout-minutes: 15\n    permissions:\n      id-token: write\n",
     "may not assume an OIDC role"),
    ("on: workflow_dispatch", "on: pull_request", "needs `if:"),
])
def test_each_codebuild_rule_fires(old, new, expected):
    assert old in GOOD_EXPERIMENT, old
    problems = check(GOOD_EXPERIMENT.replace(old, new, 1))
    assert any(expected in p for p in problems), problems


def test_sensible_plan_steps_pass():
    for script in (
        "terraform -chdir=infra/lab show -no-color tfplan |\n  python tools/mask.py > plan.txt",
        "terraform -chdir=infra/lab show -json tfplan | python tools/plan_stats.py",
        "terraform fmt -check -recursive",
        "terraform -chdir=infra/lab init -lockfile=readonly -backend-config=\"bucket=b\" > init.log 2>&1",
        "set +e\nterraform -chdir=infra/lab plan -detailed-exitcode -out=tfplan > raw.txt 2>&1\necho \"code=$?\" "
        ">> \"$GITHUB_OUTPUT\"",
        "echo \"run ${{ github.run_id }}-${{ github.run_attempt }}\"",
    ):
        text = GOOD_PLAN.replace("          set -euo pipefail\n",
                                 "          set -euo pipefail\n" + textwrap.indent(script, " " * 10) + "\n")
        assert text != GOOD_PLAN
        assert check(text) == [], script


EXPERIMENT_BOTH = GOOD_EXPERIMENT.replace("on: workflow_dispatch", "on: [workflow_dispatch, pull_request]")


def test_dispatch_and_pull_request_guard_passes():
    for guard in (
        "github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository",
        "${{ github.event_name != 'pull_request' ||\n      github.event.pull_request.head.repo.full_name"
        " == github.repository }}",
    ):
        text = EXPERIMENT_BOTH.replace("  plan:\n", f"  plan:\n    if: {guard}\n")
        assert text != EXPERIMENT_BOTH
        assert check(text) == [], guard


@pytest.mark.parametrize("guard", [
    "github.event_name != 'pull_request' || always()",
    "github.event_name != 'pull_request' || always() || github.event.pull_request.head.repo.full_name == "
    "github.repository",
    "(github.event_name != 'pull_request' || always()) && github.event.pull_request.head.repo.full_name == "
    "github.repository",
    "github.event_name == 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository",
])
def test_weak_guards_are_refused(guard):
    text = EXPERIMENT_BOTH.replace("  plan:\n", f"  plan:\n    if: {guard}\n")
    assert any("needs `if:" in p for p in check(text))


@pytest.mark.parametrize("script, ok", [
    ("cat plan.txt", False),
    ("tail -n 20 raw.txt", False),
    ("cat raw.txt >> \"$GITHUB_STEP_SUMMARY\"", False),
    ("terraform show -no-color tfplan 2>&1 | tee plan.txt", False),
    ("cat raw.txt | python tools/mask.py > plan.txt", True),
    ("head -c 60000 raw.txt > short.txt", True),
])
def test_showing_files_in_aws_jobs(script, ok):
    text = GOOD_PLAN.replace("          set -euo pipefail\n", f"          set -euo pipefail\n          {script}\n")
    assert text != GOOD_PLAN
    assert (check(text) == []) is ok, check(text)


PR_COMMENT_STEP = ('          GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}\n'
                   '        run: python tools/pr_comment.py "$PR" plan.txt\n')


@pytest.mark.parametrize("new, ok", [
    (PR_COMMENT_STEP, True),
    (PR_COMMENT_STEP.replace("python tools/pr_comment.py", "python3 tools/drift_issue.py"), True),
    (PR_COMMENT_STEP.replace("secrets.GITHUB_TOKEN", "github.token"), True),
    (PR_COMMENT_STEP.replace("python tools/pr_comment.py", "python tools/mask.py"), False),
    (PR_COMMENT_STEP.replace('plan.txt\n', 'plan.txt; echo done\n'), False),
    (PR_COMMENT_STEP.replace('plan.txt\n', 'plan.txt | python tools/mask.py\n'), False),
    (PR_COMMENT_STEP.replace("run: python", "run: |\n          echo hi\n          python"), False),
    (PR_COMMENT_STEP.replace("secrets.GITHUB_TOKEN", "github.token").replace(
        "python tools/pr_comment.py", "terraform -chdir=infra/lab plan > p.log 2>&1 #"), False),
])
def test_github_token_only_for_the_comment_step_in_aws_jobs(new, ok):
    assert PR_COMMENT_STEP in GOOD_PLAN
    problems = check(GOOD_PLAN.replace(PR_COMMENT_STEP, new))
    assert (problems == []) is ok, problems
    if not ok:
        assert any("the GitHub token goes only to" in p for p in problems), problems


@pytest.mark.parametrize("job_env", [
    "    env:\n      ACCOUNT_ID: ${{ secrets.ACCOUNT_ID }}\n",
    "    env:\n      T: ${{ github.token }}\n",
])
def test_no_secrets_in_the_env_of_an_aws_job(job_env):
    text = GOOD_PLAN.replace("    timeout-minutes: 15\n", "    timeout-minutes: 15\n" + job_env, 1)
    assert text != GOOD_PLAN
    assert any("not into the job's `env:`" in p for p in check(text))


def test_secrets_in_the_env_of_a_job_without_aws_stay_allowed():
    text = GOOD_CI.replace("    timeout-minutes: 10\n", "    timeout-minutes: 10\n    env:\n      T: ${{ github.token }}\n")
    assert check(text) == []


def test_runs_on_from_a_matrix_is_refused():
    text = GOOD_EXPERIMENT.replace(f"runs-on: {CB_LABEL}",
                                   "strategy:\n      matrix:\n        r: [x]\n    runs-on: ${{ matrix.r }}")
    assert text != GOOD_EXPERIMENT
    assert any("literal label" in p for p in check(text))


def test_yaml_extension_and_duplicate_keys_are_refused():
    assert any("`.yml` extension" in p for p in check(GOOD_CI, file="ci.yaml"))
    text = GOOD_CI.replace("    timeout-minutes: 10\n", "    timeout-minutes: 10\n    timeout-minutes: 99\n")
    assert any("duplicate key" in p for p in check(text))


def test_name_must_match_file_and_be_known():
    assert any("must match the file name" in p for p in check(GOOD_APPLY, file="deploy.yml"))
    assert any("unknown workflow" in p for p in check(GOOD_CI.replace("name: ci", "name: release")))
    problems = check(GOOD_APPLY.replace("name: terraform-apply", "name: terraform-plan"), file="terraform-plan.yml")
    assert any("may not assume rl-ci-apply" in p for p in problems), problems


def test_environment_as_mapping_is_accepted():
    text = GOOD_APPLY.replace("    environment: lab\n", "    environment:\n      name: lab\n")
    assert check(text) == []


def test_jobs_without_aws_may_download_but_use_only_reviewed_actions():
    assert check(GOOD_CI) == []
    problems = check(GOOD_CI.replace(f"actions/setup-python@{PY_SHA}", f"some-org/some-action@{OTHER_SHA}"))
    assert any("not a reviewed action version" in p for p in problems), problems


def test_account_id_only_in_jobs_with_aws_access():
    text = GOOD_CI + "        env:\n          ACCOUNT_ID: ${{ secrets.ACCOUNT_ID }}\n"
    assert any("only in jobs with AWS access" in p for p in check(text))


def test_no_secrets_in_workflow_env():
    text = GOOD_CI.replace("permissions:\n", "env:\n  T: ${{ secrets.GITHUB_TOKEN }}\npermissions:\n", 1)
    assert any("workflow-level `env:`" in p for p in check(text))


def test_codebuild_label_in_a_workflow_without_a_matching_name():
    text = GOOD_CI.replace("runs-on: ubuntu-24.04", f"runs-on: {CB_LABEL}")
    assert any("not accepted by any CodeBuild webhook" in p for p in check(text))


def test_oidc_env_in_a_workflow_without_roles():
    text = GOOD_CI.replace("    timeout-minutes: 10\n",
                           "    timeout-minutes: 10\n    permissions:\n      id-token: write\n").replace(
        "      - run: curl -fsSLo x.zip https://x.test/x.zip", "      - run: bash tools/oidc_env.sh rl-ci-plan")
    assert any("may not assume an OIDC role" in p for p in check(text))
