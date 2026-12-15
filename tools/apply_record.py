#!/usr/bin/env python3
"""Write the job summaries of terraform-apply (PLAN.md, Phase 4).

Job `plan` writes the plan record: what the owner approves in environment `lab`.

    python tools/apply_record.py plan --init-code 0 --plan-code 2 --log "$RUNNER_TEMP/tf.log" \\
        --stats "$RUNNER_TEMP/stats.json" --key "$PLAN_KEY" --sha256 "$PLAN_SHA256" >> "$GITHUB_STEP_SUMMARY"

Job `apply` writes the apply record: UTC time, commit, run, plan file and its SHA-256 check, the
changed resources and the masked output.

    python tools/apply_record.py apply --init-code 0 --download-code 0 --hash-check success \\
        --apply-code 0 --delete-code 0 --log "$RUNNER_TEMP/tf.log" --stats "$RUNNER_TEMP/stats.json" \\
        --key "$PLAN_KEY" --sha256 "$PLAN_SHA256" >> "$GITHUB_STEP_SUMMARY"

Job summaries of this repository are public. The whole text goes through tools/mask.py
(MASK_ACCOUNT_ID, set by tools/oidc_env.sh) before it is printed, even though the log was masked
already. The record never holds plan values: `--stats` is the output of tools/plan_stats.py.

Environment: GITHUB_SHA, GITHUB_RUN_ID, GITHUB_RUN_ATTEMPT, GITHUB_REPOSITORY, GITHUB_SERVER_URL,
GITHUB_EVENT_NAME, MASK_ACCOUNT_ID. Standard library only: a job with AWS access installs nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mask import mask  # noqa: E402
from pr_comment import fenced, shorten  # noqa: E402

PLAN_KEY = re.compile(r"project45b/plans/[0-9a-f]{40}-[0-9]+-[0-9]+\.tfplan")
SHA256 = re.compile(r"[0-9a-f]{64}")
CODE = re.compile(r"[0-9]{0,3}")
STEP_OUTCOMES = {"", "success", "failure", "cancelled", "skipped"}


def run_link(env: dict) -> str:
    run_id, attempt = env.get("GITHUB_RUN_ID", ""), env.get("GITHUB_RUN_ATTEMPT", "")
    server, repo = env.get("GITHUB_SERVER_URL", "https://github.com"), env.get("GITHUB_REPOSITORY", "")
    if not (run_id.isdigit() and attempt.isdigit()):
        return "unknown"
    return f"[{run_id}, attempt {attempt}]({server}/{repo}/actions/runs/{run_id}/attempts/{attempt})"


def commit(env: dict) -> str:
    sha = env.get("GITHUB_SHA", "")
    return f"`{sha}`" if re.fullmatch(r"[0-9a-f]{40}", sha) else "unknown"


def changes_list(stats: dict | None) -> list[str]:
    changes = (stats or {}).get("changes") or []
    if not changes:
        return []
    lines = ["", "**Changed resources:**", ""]
    lines += [f"- {c.get('action', '?')} `{c.get('address', '?')}`" for c in changes]
    return lines


def output_block(title: str, log: str, open_: bool) -> list[str]:
    return [
        "",
        f"<details{' open' if open_ else ''}><summary>{title} (account IDs masked)</summary>",
        "",
        fenced(shorten(log.replace("\r", ""))) if log.strip() else "_No output was captured._",
        "",
        "</details>",
    ]


def plan_result(init_code: str, plan_code: str, stats: dict | None) -> tuple[str, bool]:
    """Result line of the plan record and whether it is a failure."""
    if plan_code == "0":
        return "No changes. The apply job is skipped and no approval is asked.", False
    if plan_code == "2":
        summary = stats["summary"] if stats else "changes (summary missing)"
        return f"Plan: {summary}. The apply job waits for approval in environment `lab`.", False
    if plan_code:
        return f"`terraform plan` failed (exit code {plan_code}).", True
    if init_code and init_code != "0":
        return f"`terraform init` failed (exit code {init_code}).", True
    return "The job stopped before `terraform init`: see the job log.", True


def build_plan_record(args: argparse.Namespace, log: str, stats: dict | None, env: dict) -> str:
    result, failed = plan_result(args.init_code, args.plan_code, stats)
    lines = ["### terraform-apply: plan of `infra/lab`", "", f"**Result:** {result}"]
    if stats and args.plan_code in ("0", "2"):
        lines += ["", f"**Cost:** {stats['cost']}"]
    lines += [
        "",
        "| | |",
        "|---|---|",
        f"| Commit | {commit(env)} |",
        f"| Workflow run | {run_link(env)} |",
        f"| Event | `{env.get('GITHUB_EVENT_NAME', 'unknown')}` |",
    ]
    if args.plan_code == "2":
        if args.key and args.sha256:
            lines += [f"| Plan file | `{args.key}` in the state bucket |", f"| SHA-256 | `{args.sha256}` |"]
        else:
            lines.append("| Plan file | not uploaded: the apply job does not run |")
    lines += changes_list(stats)
    if args.plan_code == "2" and args.key and args.sha256:
        lines += [
            "",
            "Approve only the change shown here. The apply job downloads exactly this file, checks its "
            "SHA-256 and applies it. It never plans again.",
        ]
    lines += output_block("Output of init and plan", log, failed)
    return "\n".join(lines) + "\n"


def apply_result(args: argparse.Namespace) -> tuple[str, bool]:
    if args.apply_code == "0":
        return "Applied.", False
    if args.apply_code:
        return f"`terraform apply` failed (exit code {args.apply_code}). The lab may be partly changed.", True
    if args.hash_check == "failure":
        return "Not applied: the plan file does not match the SHA-256 of the plan job.", True
    if args.download_code and args.download_code != "0":
        return f"Not applied: the plan file could not be downloaded (exit code {args.download_code}).", True
    if args.init_code and args.init_code != "0":
        return f"Not applied: `terraform init` failed (exit code {args.init_code}).", True
    return "Not applied: the job stopped before `terraform apply`. See the job log.", True


def hash_line(args: argparse.Namespace) -> str:
    if args.hash_check == "success":
        return f"`{args.sha256}`, checked before the apply"
    if args.hash_check == "failure":
        return f"expected `{args.sha256}`: **mismatch**, nothing applied"
    return f"`{args.sha256}`, not checked" if args.sha256 else "unknown"


def delete_line(args: argparse.Namespace) -> str:
    if args.delete_code == "0":
        return "deleted after the apply"
    if args.delete_code:
        return f"**not deleted** (exit code {args.delete_code}): delete it by hand"
    return "kept: the apply did not succeed"


def build_apply_record(args: argparse.Namespace, log: str, stats: dict | None, env: dict, now: datetime) -> str:
    result, failed = apply_result(args)
    lines = [
        "### terraform-apply: apply record of `infra/lab`",
        "",
        f"**Result:** {result}",
        "",
        "| | |",
        "|---|---|",
        f"| Time (UTC) | {now.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')} |",
        f"| Commit | {commit(env)} |",
        f"| Workflow run | {run_link(env)} |",
        f"| Event | `{env.get('GITHUB_EVENT_NAME', 'unknown')}` |",
        "| Environment | `lab` (approved, or the job would not run) |",
        f"| Plan file | `{args.key}`, {delete_line(args)} |" if args.key else "| Plan file | unknown |",
        f"| SHA-256 | {hash_line(args)} |",
    ]
    if stats:
        lines.append(f"| Changes | {stats.get('summary', 'unknown')} |")
    lines += changes_list(stats)
    lines += output_block("Output of init and apply", log, failed)
    return "\n".join(lines) + "\n"


def parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="record", required=True)
    for name in ("plan", "apply"):
        p = sub.add_parser(name)
        p.add_argument("--init-code", default="", help="exit code of terraform init, empty if it did not run")
        p.add_argument("--log", required=True, help="file with the Terraform output of the job")
        p.add_argument("--stats", help="output of tools/plan_stats.py")
        p.add_argument("--key", default="", help="S3 key of the plan file")
        p.add_argument("--sha256", default="", help="SHA-256 of the plan file")
        if name == "plan":
            p.add_argument("--plan-code", default="", help="exit code of terraform plan -detailed-exitcode")
        else:
            p.add_argument("--download-code", default="", help="exit code of the plan file download")
            p.add_argument("--hash-check", default="", help="outcome of the SHA-256 check step")
            p.add_argument("--apply-code", default="", help="exit code of terraform apply")
            p.add_argument("--delete-code", default="", help="exit code of the plan file deletion")
    return parser.parse_args(argv)


def invalid(args: argparse.Namespace) -> str | None:
    if args.key and not PLAN_KEY.fullmatch(args.key):
        return "--key is not a plan file key of this project"
    if args.sha256 and not SHA256.fullmatch(args.sha256):
        return "--sha256 must be 64 lowercase hex digits"
    codes = ["init_code", "plan_code"] if args.record == "plan" else ["init_code", "download_code", "apply_code", "delete_code"]
    for name in codes:
        if not CODE.fullmatch(getattr(args, name)):
            return f"--{name.replace('_', '-')} must be an exit code"
    if args.record == "apply" and args.hash_check not in STEP_OUTCOMES:
        return "--hash-check must be a step outcome"
    return None


def main(argv: list[str], env: dict | None = None, now: datetime | None = None) -> int:
    env = dict(os.environ if env is None else env)
    args = parse(argv)
    problem = invalid(args)
    account_id = env.get("MASK_ACCOUNT_ID") or None
    if account_id and not re.fullmatch(r"\d{12}", account_id):
        problem = "MASK_ACCOUNT_ID must be exactly 12 digits"
    if problem:
        print(f"apply_record: {problem}", file=sys.stderr)
        return 2

    log_path = Path(args.log)
    log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
    stats = None
    if args.stats and Path(args.stats).is_file():
        try:
            stats = json.loads(Path(args.stats).read_text(encoding="utf-8"))
        except ValueError:
            stats = None
    if args.record == "plan":
        text = build_plan_record(args, log, stats, env)
    else:
        text = build_apply_record(args, log, stats, env, now or datetime.now(timezone.utc))
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sys.stdout.write(mask(text, account_id))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
