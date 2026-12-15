#!/usr/bin/env python3
"""Owner-only Terraform apply: the only way bootstrap/ci changes, and the break-glass path for infra/lab.

    $env:AWS_PROFILE = "<admin profile>"
    python tools/apply.py bootstrap/ci
    python tools/apply.py infra/lab --break-glass "pipeline down: <why>"
    python tools/apply.py bootstrap/ci --destroy

Steps: refuse to run inside CI or with a pipeline role; show the caller; `terraform init` with the
root's gitignored backend.hcl; plan to a file; ask the owner to type the root's name; apply exactly
that file; delete it; append a masked record to docs/evidence/apply-log.md.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mask import mask  # noqa: E402
from plan_stats import count_changes, summary  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
APPLY_LOG = REPO / "docs" / "evidence" / "apply-log.md"
# Root -> needs --break-glass. The pipeline applies infra/lab; the owner does so only when it is down.
ROOTS = {"bootstrap/ci": False, "infra/lab": True}
CI_VARIABLES = ("CI", "GITHUB_ACTIONS", "CODEBUILD_BUILD_ID")
PIPELINE_ROLE_MARKERS = (":assumed-role/rl-ci-", ":role/rl/ci/")
LOG_HEADER = (
    "# Apply log\n\n"
    "Written by `tools/apply.py` (owner's machine). The pipeline writes its apply records to the job summary.\n\n"
    "| UTC | Root | Commit | Caller | Changes | Break-glass reason |\n"
    "|---|---|---|---|---|---|\n"
)


class Refused(Exception):
    """A precondition failed; nothing was changed."""


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", help="Terraform root, relative to the repository: " + ", ".join(ROOTS))
    parser.add_argument("--break-glass", metavar="REASON", help="required for roots the pipeline applies")
    parser.add_argument("--destroy", action="store_true", help="plan and apply a destroy")
    return parser.parse_args(argv)


def check_args(args: argparse.Namespace, env: dict[str, str]) -> str:
    """Validate the request; return the normalised root or raise Refused."""
    running_in = [name for name in CI_VARIABLES if env.get(name)]
    if running_in:
        raise Refused(f"apply.py runs on the owner's machine only (found {', '.join(running_in)}).")
    root = args.root.replace("\\", "/").strip("/")
    if root not in ROOTS:
        raise Refused(f"Unknown root {root!r}. Allowed: {', '.join(ROOTS)}.")
    if ROOTS[root]:
        reason = (args.break_glass or "").strip()
        if len(reason) < 10:
            raise Refused(f"{root} is applied by the pipeline. Use --break-glass \"<reason, 10+ characters>\" "
                          "only when the pipeline cannot do it.")
    elif args.break_glass:
        raise Refused(f"--break-glass is only for roots the pipeline applies, not {root}.")
    return root


def check_caller(arn: str) -> None:
    if any(marker in arn for marker in PIPELINE_ROLE_MARKERS):
        raise Refused("The caller is a pipeline role. apply.py needs the owner's admin credentials.")


def run(cmd: list[str], cwd: Path, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, text=True, capture_output=capture, encoding="utf-8")


def git_state() -> str:
    head = run(["git", "rev-parse", "--short=12", "HEAD"], REPO, capture=True)
    commit = head.stdout.strip() if head.returncode == 0 else "no-commit"
    dirty = run(["git", "status", "--porcelain"], REPO, capture=True).stdout.strip()
    return commit + (" (uncommitted changes)" if dirty else "")


def append_log(root: str, commit: str, caller: str, changes: str, reason: str | None) -> None:
    APPLY_LOG.parent.mkdir(parents=True, exist_ok=True)
    if not APPLY_LOG.exists():
        APPLY_LOG.write_text(LOG_HEADER, encoding="utf-8", newline="\n")
    when = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    cells = [when, root, commit, caller, changes, (reason or "").replace("|", "/")]
    with APPLY_LOG.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(mask("| " + " | ".join(cells) + " |\n"))


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    try:
        root = check_args(args, dict(os.environ))
        root_dir = REPO / root
        if not (root_dir / "backend.hcl").is_file():
            raise Refused(f"{root}/backend.hcl is missing: copy backend.hcl.example and fill it in.")
        for tool in ("terraform", "aws", "git"):
            if not shutil.which(tool):
                raise Refused(f"{tool} is not on PATH.")

        ident = run(["aws", "sts", "get-caller-identity", "--output", "json"], REPO, capture=True)
        if ident.returncode != 0:
            raise Refused("No AWS identity: " + mask(ident.stderr.strip()))
        identity = json.loads(ident.stdout)
        account_id = identity["Account"]
        caller = mask(identity["Arn"], account_id)
        check_caller(identity["Arn"])
    except Refused as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 2

    commit = git_state()
    print(f"Root:   {root}{' (DESTROY)' if args.destroy else ''}")
    print(f"Caller: {caller}")
    print(f"Commit: {commit}")
    if args.break_glass:
        print(f"Break-glass reason: {args.break_glass.strip()}")

    if run(["terraform", "init", "-input=false", "-reconfigure", "-backend-config=backend.hcl"], root_dir).returncode:
        return 1

    with tempfile.TemporaryDirectory(prefix="apply-") as tmp:
        plan_file = str(Path(tmp) / "tfplan")
        plan_cmd = ["terraform", "plan", "-input=false", "-detailed-exitcode", f"-out={plan_file}"]
        if args.destroy:
            plan_cmd.append("-destroy")
        code = run(plan_cmd, root_dir).returncode
        if code == 0:
            print("No changes. Nothing to apply.")
            return 0
        if code != 2:
            return 1

        shown = run(["terraform", "show", "-json", plan_file], root_dir, capture=True)
        if shown.returncode != 0:
            print(shown.stderr, file=sys.stderr)
            return 1
        changes = summary(count_changes(json.loads(shown.stdout)))

        print(f"\nPlan: {changes}.")
        answer = input(f"Type {root!r} to apply exactly this plan, anything else to stop: ").strip()
        if answer != root:
            print("Stopped. Nothing was applied.")
            return 1

        if run(["terraform", "apply", "-input=false", plan_file], root_dir).returncode != 0:
            append_log(root, commit, caller, f"FAILED after plan: {changes}", args.break_glass)
            print(f"Apply failed. Recorded in {APPLY_LOG.relative_to(REPO)}.", file=sys.stderr)
            return 1

    append_log(root, commit, caller, ("destroy: " if args.destroy else "") + changes, args.break_glass)
    print(f"Applied. Recorded in {APPLY_LOG.relative_to(REPO)}; commit that file.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
