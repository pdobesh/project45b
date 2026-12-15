#!/usr/bin/env python3
"""Enforce the workflow rules of this repository (CLAUDE.md, "CI rules"). Run by `ci`.

    python tools/check_workflows.py            # all files in .github/workflows/
    python tools/check_workflows.py FILE ...   # selected files

Exit code 1 if any rule is broken. The rules that matter most:
- every workflow is a `.yml` file listed in WORKFLOWS: its `name:` equals its file name, and it uses
  only the triggers listed there;
- every action is one of the reviewed actions in PINNED_ACTIONS, pinned by commit SHA;
- `runs-on` is a literal label, never an expression;
- a job assumes an OIDC role only through `tools/oidc_env.sh <role>`, with `id-token: write` at job
  level, on `ubuntu-24.04`, and only roles that its workflow may use; `rl-ci-apply` needs
  `environment: lab`;
- `runs-on` of a CodeBuild job is exactly one label, `codebuild-<project>-${{ github.run_id }}-${{ github.run_attempt }}`,
  for a project the workflow may use (the webhook filter accepts only that name);
- a job with AWS access (OIDC or CodeBuild) runs only `actions/checkout` and `actions/setup-python`
  with plain options, no container or services; it downloads and installs nothing, runs no inline
  interpreters, never traces the shell or dumps its environment, and sends the output of `terraform`
  and `aws` either through a reviewed `tools/*.py` script or, with stderr, to a file that is not a
  public sink (job summary, outputs, stdout);
- scripts expand only a few fixed `${{ }}` values; everything else goes through `env:`;
- besides `GITHUB_TOKEN`, the only secret is `ACCOUNT_ID`, passed through `env:` of a job with AWS access;
- in a job with AWS access, secrets go into a step's `env:`, never the job's, and the GitHub token only
  into a step whose one command is `python tools/pr_comment.py` or `python tools/drift_issue.py`.

This is a text check that guards against mistakes, not a sandbox: deliberate obfuscation gets
through, and a pull request can change this file too (on pull requests `ci` therefore also runs the
version of the base branch). The real controls are the role trust policies, environment `lab`, the
webhook actor filter, the GitHub settings and the owner's review. Not checked here: a shell variable
that holds captured output and is printed later (files are checked: `cat` and the like only through
`tools/mask.py`), the scripts in `tools/`, and that the apply job applies the reviewed plan file and
checks its hash (PLAN.md decision S3; code review and the evidence of Phases 4-5).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
WORKFLOW_DIR = REPO / ".github" / "workflows"

# Workflow name (= file name without .yml) -> triggers it may use.
WORKFLOWS = {
    "ci": {"pull_request", "push"},
    "terraform-plan": {"pull_request"},
    "terraform-apply": {"push", "workflow_dispatch"},
    "drift": {"schedule", "workflow_dispatch"},
    "codebuild-experiment": {"workflow_dispatch", "pull_request"},
}
# Workflows whose `push` trigger must be limited to exactly these branches.
PUSH_BRANCHES = {"ci": ["main"], "terraform-apply": ["main"]}
# Reviewed actions and the commit SHAs that may be used. A new action or a new version is added here
# first, in its own pull request (the base branch's checker must accept it).
PINNED_ACTIONS = {
    "actions/checkout": {"3d3c42e5aac5ba805825da76410c181273ba90b1"},  # v7.0.1
    "actions/setup-python": {"6d4fd22b20465ccc0f7354476588e8df7c9ca0e0"},  # v7.1.0
}
# Actions a job with AWS access may use, and the options they may get there.
AWS_JOB_ACTIONS = {
    "actions/checkout": {"persist-credentials", "fetch-depth"},
    "actions/setup-python": {"python-version", "python-version-file"},
}

# Workflow name -> OIDC roles its jobs may assume. Keep in step with the trust policies in bootstrap/ci.
ALLOWED_ROLES = {
    "terraform-plan": {"rl-ci-plan"},
    "terraform-apply": {"rl-ci-plan", "rl-ci-apply"},
    "drift": {"rl-ci-plan"},
}
APPLY_ROLE = "rl-ci-apply"
APPLY_ENVIRONMENT = "lab"
OIDC_RUNNER = "ubuntu-24.04"
OIDC_ENV = re.compile(r"tools/oidc_env\.sh\b(?:[ \t]+([A-Za-z0-9_-]+)(?=\s|$))?")
FORK_GUARD = "github.event.pull_request.head.repo.full_name == github.repository"
# The one `||` a guard may have: it lets a workflow that also has `workflow_dispatch` run its job there.
NOT_A_PULL_REQUEST = "github.event_name != 'pull_request' ||"

RUNNER_LABEL = "codebuild-{project}-${{{{ github.run_id }}}}-${{{{ github.run_attempt }}}}"
# Workflow name -> CodeBuild projects it may use. Keep in step with the webhook filter in bootstrap/ci.
ALLOWED_PROJECTS = {"codebuild-experiment": {"rl-ci-cb"}}

# Workflow name -> permission scopes its jobs may write. Workflow-level permissions are read-only.
# `id-token: write` has its own rules (OIDC jobs only).
WRITE_SCOPES = {"terraform-plan": {"pull-requests"}, "drift": {"issues"}}

USES = re.compile(r"^([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)(/[^@\s]+)?@([0-9a-f]{40})$")
# GitHub holds no AWS credential; AWS access exists only through the OIDC roles and the CodeBuild runner.
AWS_CREDENTIAL = re.compile(
    r"aws-actions/|secrets\.AWS_|vars\.AWS_|AWS_ACCESS_KEY_ID|AWS_SECRET_ACCESS_KEY|AWS_SESSION_TOKEN"
)
ALLOWED_SECRETS = {"GITHUB_TOKEN", "ACCOUNT_ID"}
EXPRESSION = re.compile(r"\$\{\{(.*?)\}\}", re.DOTALL)
SECRET_NAME = re.compile(r"\bsecrets\s*\.\s*([A-Za-z0-9_]+)")
SECRET_WHOLE = re.compile(r"\bsecrets\b(?!\s*\.)")
# The only expressions a script may expand: values that nobody outside the owner can set.
SAFE_IN_SCRIPT = re.compile(
    r"^\s*(github\.(sha|run_id|run_attempt|run_number|repository|repository_id|event_name|workflow|job)"
    r"|runner\.(temp|os|arch))\s*$"
)
PIP_INSTALL = re.compile(r"\bpip3?\s+install\b")
PIPE_TO_SHELL = re.compile(r"\b(curl|wget)\b[^\n|]*\|\s*(sudo\s+)?(ba|z|da)?sh\b|<\(\s*(curl|wget)\b")
DESTRUCTIVE = re.compile(r"\bterraform\b[^\n]*(\bdestroy\b|-auto-approve\b)|\bterraform\s+state\s+(rm|mv|push)\b")
# Only in jobs with AWS access:
FORBIDDEN_IN_AWS_JOB = re.compile(
    r"\b(curl|wget|npm|npx|yarn|pnpm|pip|pip3|pipx|uv|conda|apt|apt-get|dpkg|snap|brew|docker|podman"
    r"|ssh|scp|nc|eval|gh|urllib)\b|\bgo\s+install\b|\bgit\s+(clone|fetch|pull|submodule|remote)\b"
    r"|/dev/tcp|\b(ba)?sh\s+-c\b|\bpython3?\s+-c\b"
)
TOKEN_LEAK = re.compile(
    r"ACTIONS_ID_TOKEN_REQUEST|getIDToken|AWS_WEB_IDENTITY_TOKEN_FILE|GITHUB_ENV|/proc/|\benviron\b"
    r"|\bprintenv\b|\bcompgen\b|\bbase64\b|\bxxd\b|\b(export|declare)\s+-p\b|^\s*(env|set|export)\s*($|[|>;])",
    re.MULTILINE,
)
TRACE = re.compile(r"\b(set|bash|sh)\b[^\n;|&]*\s-[A-Za-z]*x|xtrace|SHELLOPTS|BASH_ENV|BASH_XTRACEFD|\bPS4\b|TF_LOG")
TRACE_SHELL = re.compile(r"(^|\s)-[A-Za-z]*x|xtrace")
TOOL_CALL = re.compile(r"(^|[\s;&|(`'\"/])(terraform|aws)['\"]?(\s|$)")
HARMLESS_TOOL_CALL = re.compile(r"\bterraform\s+(fmt|version)\b")
INIT = re.compile(r"\bterraform\b[^\n]*\binit\b")
TO_FILE = re.compile(r"(?<![0-9&>])>{1,2}\s*\"?([^&\s\"]+)|&>\s*\"?([^\s\"]+)")
STDERR_CAPTURED = re.compile(r"2>&1|&>")
PUBLIC_SINK = re.compile(r"GITHUB_STEP_SUMMARY|GITHUB_OUTPUT|GITHUB_ENV|GITHUB_STATE|/dev/(std|tty|fd)")
TO_REVIEWED_SCRIPT = re.compile(r"\|\s*python3?\s+tools/[A-Za-z0-9_]+\.py\b")
CAPTURED = re.compile(r"=\$\(\s*(terraform|aws)\b")
SHOW_FILE = re.compile(r"(^|[\s|;&(])(cat|head|tail|tee|less|more)\b")
# In a job with AWS access the GitHub token goes only to the one command that posts masked text.
GITHUB_TOKEN_REF = re.compile(r"\bsecrets\s*\.\s*GITHUB_TOKEN\b|\bgithub\s*\.\s*token\b")
TOKEN_STEP = re.compile(r"^\s*python3?\s+tools/(pr_comment|drift_issue)\.py(\s|$)")


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that refuses duplicate keys (PyYAML would silently keep the last one)."""


def _construct_mapping(loader, node, deep=False):
    keys = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in keys:
            raise yaml.constructor.ConstructorError(None, None, f"duplicate key {key!r}", key_node.start_mark)
        keys.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep)


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def _triggers(workflow: dict):
    # YAML 1.1 reads the key `on` as the boolean True.
    return workflow.get("on", workflow.get(True))


def _trigger_names(on) -> set[str]:
    if isinstance(on, str):
        return {on}
    if isinstance(on, (list, dict)):
        return {str(t) for t in on}
    return set()


def _labels(runs_on) -> list[str]:
    if isinstance(runs_on, str):
        return [runs_on]
    if isinstance(runs_on, list):
        return [str(x) for x in runs_on]
    if isinstance(runs_on, dict):
        labels = runs_on.get("labels", [])
        labels = [labels] if isinstance(labels, str) else list(labels)
        return [str(x) for x in labels] + ([str(runs_on["group"])] if "group" in runs_on else [])
    return []


def _has_id_token_write(permissions) -> bool:
    if permissions == "write-all":
        return True
    return isinstance(permissions, dict) and permissions.get("id-token") == "write"


def _write_scopes(permissions) -> set[str]:
    if permissions == "write-all":
        return {"*"}
    if isinstance(permissions, dict):
        return {str(k) for k, v in permissions.items() if v == "write"}
    return set()


def _environment_name(job: dict):
    env = job.get("environment")
    if isinstance(env, dict):
        return env.get("name")
    return env


def _scripts(step: dict) -> list[str]:
    scripts = [str(step["run"])] if "run" in step else []
    if isinstance(step.get("with"), dict) and "script" in step["with"]:
        scripts.append(str(step["with"]["script"]))
    return scripts


def _shells(workflow: dict, job: dict, step: dict) -> list[str]:
    shells = [str(step.get("shell", ""))]
    for owner in (workflow, job):
        defaults = owner.get("defaults")
        if isinstance(defaults, dict) and isinstance(defaults.get("run"), dict):
            shells.append(str(defaults["run"].get("shell", "")))
    return shells


def _commands(script: str) -> list[str]:
    """Shell commands of a script: continuations (`\\` and a trailing `|`) joined, comments dropped,
    split at `;`, `&&` and `||`."""
    joined = re.sub(r"\\\n\s*", " ", script)
    joined = re.sub(r"\|[ \t]*\n\s*", "| ", joined)
    commands = []
    for line in joined.splitlines():
        line = re.sub(r"(^|\s)#.*$", "", line)
        commands += [c for c in re.split(r";|&&|\|\|", line) if c.strip()]
    return commands


def _fork_guarded(guard: str) -> bool:
    """True if a job `if:` keeps pull requests from forks out: the fork guard, optionally after
    `github.event_name != 'pull_request' ||`, and no other `||`."""
    guard = " ".join(guard.split())
    guard = re.sub(r"^\$\{\{\s*(.*?)\s*\}\}$", r"\1", guard)
    if guard.startswith(NOT_A_PULL_REQUEST):
        guard = guard[len(NOT_A_PULL_REQUEST):]
    return FORK_GUARD in guard and "||" not in guard and "(" not in guard


def _unmasked_output(command: str) -> str | None:
    """Why the output of `terraform` or `aws` in this command, or a file shown by it, may reach a
    public place, or None."""
    if SHOW_FILE.search(command) and not TO_REVIEWED_SCRIPT.search(command):
        targets = [a or b for a, b in TO_FILE.findall(command)]
        if not targets or any(PUBLIC_SINK.search(t) for t in targets):
            return "a file shown in the log may hold raw Terraform or AWS output: pipe it through tools/mask.py"
    if not TOOL_CALL.search(command) or HARMLESS_TOOL_CALL.search(command) or CAPTURED.search(command):
        return None
    if TO_REVIEWED_SCRIPT.search(command):
        return None
    targets = [a or b for a, b in TO_FILE.findall(command)]
    if not targets:
        return "send the output of `terraform` and `aws` to a file or through tools/mask.py"
    if any(PUBLIC_SINK.search(t) for t in targets):
        return "the job summary, outputs and stdout are public: write to a file and publish only mask.py output"
    if not STDERR_CAPTURED.search(command):
        return "send stderr to the file too (`2>&1`)"
    return None


def check_workflow(name: str, text: str) -> list[str]:
    """Return the list of broken rules for one workflow file."""
    problems: list[str] = []

    def bad(where: str, what: str) -> None:
        problems.append(f"{name}: {where}: {what}")

    if Path(name).suffix != ".yml":
        bad("file", "workflow files use the `.yml` extension")
    try:
        workflow = yaml.load(text, Loader=_UniqueKeyLoader)  # noqa: S506 - a SafeLoader subclass
    except yaml.YAMLError as exc:
        return problems + [f"{name}: not valid YAML: {exc}"]
    if not isinstance(workflow, dict):
        return problems + [f"{name}: not a workflow"]

    wf_name = workflow.get("name")
    if wf_name not in WORKFLOWS:
        bad("name", f"unknown workflow {wf_name!r}: add it to WORKFLOWS in tools/check_workflows.py first")
    elif Path(name).stem != wf_name:
        bad("name", f"`name: {wf_name}` must match the file name ({wf_name}.yml)")
    on = _triggers(workflow)
    triggers = _trigger_names(on)
    for trigger in sorted(triggers - WORKFLOWS.get(wf_name, set())):
        bad("on", f"trigger `{trigger}` is not allowed in workflow {wf_name!r}")
    if "push" in triggers and wf_name in PUSH_BRANCHES:
        push = on.get("push") if isinstance(on, dict) else None
        branches = push.get("branches") if isinstance(push, dict) else None
        if branches != PUSH_BRANCHES[wf_name] or set(push) != {"branches"}:
            bad("on", f"`push` must be limited to `branches: {PUSH_BRANCHES[wf_name]}` and nothing else")

    if AWS_CREDENTIAL.search(text):
        bad("file", "AWS credentials or credential actions are not allowed: GitHub holds no AWS credential")
    expressions = EXPRESSION.findall(text)
    for secret in sorted({s for e in expressions for s in SECRET_NAME.findall(e)} - ALLOWED_SECRETS):
        bad("file", f"secret `{secret}`: the only secrets are {', '.join(sorted(ALLOWED_SECRETS))}")
    if any(SECRET_WHOLE.search(e) for e in expressions) or re.search(r"secrets:\s*inherit", text):
        bad("file", "secrets as a whole (`secrets[...]`, `toJSON(secrets)`, `inherit`) are not allowed")
    if "secrets" in str(workflow.get("env", "")):
        bad("env", "no secrets in workflow-level `env:`; pass them to the one step that needs them")

    permissions = workflow.get("permissions")
    if not isinstance(permissions, dict):
        bad("permissions", "top-level `permissions` must be a mapping (for example `contents: read`)")
    if _has_id_token_write(permissions):
        bad("permissions", "`id-token: write` belongs at job level, only in the jobs that assume a role")
    for scope in sorted(_write_scopes(permissions) - {"id-token"}):
        bad("permissions", f"write access to `{scope}` belongs at job level, in the job that needs it")

    jobs = workflow.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        bad("jobs", "no jobs")
        return problems

    allowed_writes = WRITE_SCOPES.get(wf_name, set())
    for job_id, job in jobs.items():
        where = f"job {job_id}"
        if not isinstance(job, dict):
            bad(where, "not a mapping")
            continue

        for scope in sorted(_write_scopes(job.get("permissions")) - allowed_writes - {"id-token"}):
            bad(where, f"write access to `{scope}` is not allowed in workflow {wf_name!r}")

        if "uses" in job:
            bad(where, "reusable workflows are not used in this repository")
            continue

        if "timeout-minutes" not in job:
            bad(where, "`timeout-minutes` is required")

        labels = _labels(job.get("runs-on"))
        if not labels:
            bad(where, "`runs-on` is missing or not a plain value")
        runs_on = job.get("runs-on")
        exact_codebuild = isinstance(runs_on, str) and any(
            runs_on == RUNNER_LABEL.format(project=p) for p in set().union(*ALLOWED_PROJECTS.values()))
        if "${{" in str(runs_on) and not exact_codebuild:
            bad(where, "`runs-on` must be a literal label, not an expression")
        if any(label == "self-hosted" for label in labels):
            bad(where, "`self-hosted` runners are not allowed")

        steps = [s for s in (job.get("steps") or []) if isinstance(s, dict)]

        # OIDC: which roles does this job assume?
        roles: set[str] = set()
        for step in steps:
            for script in _scripts(step):
                for match in OIDC_ENV.finditer(script):
                    if match.group(1):
                        roles.add(match.group(1))
                    else:
                        bad(where, "call `tools/oidc_env.sh` with a literal role name")
        id_token = _has_id_token_write(job.get("permissions"))
        if id_token or roles:
            if wf_name not in ALLOWED_ROLES:
                bad(where, f"workflow {wf_name!r} may not assume an OIDC role")
            for role in sorted(roles - ALLOWED_ROLES.get(wf_name, set())):
                if wf_name in ALLOWED_ROLES:
                    bad(where, f"workflow {wf_name!r} may not assume {role}")
            if id_token and not roles:
                bad(where, "`id-token: write` without `tools/oidc_env.sh`: give the token only to jobs that assume a role")
            if roles and not id_token:
                bad(where, "`tools/oidc_env.sh` needs `id-token: write` in the job's `permissions`")
            if labels != [OIDC_RUNNER]:
                bad(where, f"jobs that assume an OIDC role run on `{OIDC_RUNNER}` only")
            if APPLY_ROLE in roles and _environment_name(job) != APPLY_ENVIRONMENT:
                bad(where, f"a job that assumes {APPLY_ROLE} must declare `environment: {APPLY_ENVIRONMENT}`")

        on_codebuild = any("codebuild-" in label for label in labels)
        if on_codebuild:
            project = None
            if isinstance(runs_on, str):
                for candidate in sorted(set().union(*ALLOWED_PROJECTS.values())):
                    if runs_on == RUNNER_LABEL.format(project=candidate):
                        project = candidate
            if project is None:
                bad(where, "CodeBuild `runs-on` must be exactly one label "
                           "`codebuild-<project>-${{ github.run_id }}-${{ github.run_attempt }}` with no overrides")
            elif wf_name not in ALLOWED_PROJECTS:
                bad(where, f"workflow name {wf_name!r} is not accepted by any CodeBuild webhook")
            elif project not in ALLOWED_PROJECTS[wf_name]:
                bad(where, f"workflow {wf_name!r} may not use {project}")

        has_aws = on_codebuild or id_token or bool(roles)
        job_text = yaml.safe_dump(job)
        if has_aws:
            for key in ("container", "services"):
                if key in job:
                    bad(where, f"`{key}:` is not allowed in a job with AWS access")
            if "pull_request" in triggers and not _fork_guarded(str(job.get("if", ""))):
                bad(where, f"a job with AWS access on `pull_request` needs `if: {FORK_GUARD}`, optionally "
                           f"after `{NOT_A_PULL_REQUEST}` (no other `||`, no parentheses)")
            if TRACE.search(job_text) or TRACE.search(str(workflow.get("env", ""))):
                bad(where, "no shell tracing or Terraform debug logs (`set -x`, `xtrace`, `SHELLOPTS`, "
                           "`BASH_ENV`, `PS4`, `TF_LOG`) in a job with AWS access")
            job_env = str(job.get("env", ""))
            if SECRET_NAME.search(job_env) or GITHUB_TOKEN_REF.search(job_env):
                bad(where, "in a job with AWS access, a secret goes into the `env:` of the step that needs it, "
                           "not into the job's `env:`")
        elif re.search(r"secrets\s*\.\s*ACCOUNT_ID", job_text):
            bad(where, "`ACCOUNT_ID` belongs only in jobs with AWS access")

        for index, step in enumerate(steps):
            step_where = f"{where}, step {step.get('name') or index + 1}"
            if has_aws and any(TRACE_SHELL.search(s) for s in _shells(workflow, job, step)):
                bad(step_where, "no shell tracing (`-x`, `xtrace`) in a job with AWS access")
            if has_aws and GITHUB_TOKEN_REF.search(str(step.get("env", ""))):
                commands = _commands(str(step.get("run", "")))
                if len(commands) != 1 or "|" in commands[0] or not TOKEN_STEP.match(commands[0]):
                    bad(step_where, "in a job with AWS access, the GitHub token goes only to a step whose one "
                                    "command is `python tools/pr_comment.py` or `python tools/drift_issue.py`")
            for script in _scripts(step):
                for expression in EXPRESSION.findall(script):
                    if SECRET_NAME.search(expression):
                        bad(step_where, "a secret inside a script: pass it through `env:`")
                    elif not SAFE_IN_SCRIPT.match(expression):
                        bad(step_where, f"`${{{{{expression.strip()[:40]}}}}}` inside a script: pass it through `env:`")
                if PIP_INSTALL.search(script) and "--require-hashes" not in script:
                    bad(step_where, "`pip install` needs `--require-hashes`")
                if PIPE_TO_SHELL.search(script):
                    bad(step_where, "downloaded code run by a shell; download, check the hash, then run")
                if DESTRUCTIVE.search(script):
                    bad(step_where, "no `terraform destroy`, `-auto-approve` or state surgery in a workflow: "
                                    "apply the reviewed plan file")
                if not has_aws:
                    continue
                if FORBIDDEN_IN_AWS_JOB.search(script):
                    bad(step_where, "no downloads, installs, `gh`, `eval` or inline interpreters in a job with "
                                    "AWS access: use a reviewed script in tools/")
                if TOKEN_LEAK.search(script):
                    bad(step_where, "this reads or prints the ID token, the environment or an encoding of them: "
                                    "only tools/oidc_env.sh handles the token")
                for command in _commands(script):
                    if INIT.search(command) and "-lockfile=readonly" not in command:
                        bad(step_where, "`terraform init` needs `-lockfile=readonly`")
                    reason = _unmasked_output(command)
                    if reason:
                        bad(step_where, f"{reason}: {command.strip()[:60]}")
            if "uses" not in step:
                continue
            uses = str(step["uses"])
            match = USES.match(uses)
            if not match:
                bad(step_where, f"`{uses}` must be pinned to a full commit SHA (no local or docker actions)")
                continue
            action, _, sha = match.groups()
            if sha not in PINNED_ACTIONS.get(action, set()):
                bad(step_where, f"`{uses}` is not a reviewed action version: add it to PINNED_ACTIONS first")
            options = step.get("with") or {}
            if has_aws:
                if action not in AWS_JOB_ACTIONS:
                    bad(step_where, f"`{action}`: jobs with AWS access use only {', '.join(sorted(AWS_JOB_ACTIONS))}")
                elif not isinstance(options, dict) or set(options) - AWS_JOB_ACTIONS[action]:
                    bad(step_where, f"`{action}` in a job with AWS access takes only "
                                    f"{', '.join(sorted(AWS_JOB_ACTIONS[action]))}")
            if action == "actions/checkout":
                if not isinstance(options, dict) or options.get("persist-credentials") is not False:
                    bad(step_where, "`actions/checkout` needs `persist-credentials: false`")

    return problems


def main(argv: list[str]) -> int:
    paths = [Path(p) for p in argv] or sorted(p for p in WORKFLOW_DIR.glob("*") if p.is_file())
    problems: list[str] = []
    for path in paths:
        problems += check_workflow(path.name, path.read_text(encoding="utf-8"))
    for problem in problems:
        print(problem)
    if problems:
        print(f"check_workflows: {len(problems)} problem(s) in {len(paths)} workflow(s)")
        return 1
    print(f"check_workflows: {len(paths)} workflow(s) OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
