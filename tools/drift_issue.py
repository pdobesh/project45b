#!/usr/bin/env python3
"""Open or comment the one drift issue of `infra/lab` (PLAN.md, Phase 8).

    python tools/drift_issue.py --init-code 0 --plan-code 2 --stats "$RUNNER_TEMP/stats.json"

`drift.yml` plans `main` every week with the plan role (`plan -detailed-exitcode`). The exit code
decides what happens:
- 0, no changes: if the drift issue is open, a comment says that the lab matches again. The issue
  stays open: the owner closes it once the cause is understood. Without an open issue, nothing is sent.
- 2, changes: the lab differs from the configuration on `main`. The open drift issue gets a comment;
  if there is none, a new issue is opened.
- anything else: the check itself failed. It is reported the same way, so a broken check does not go
  unnoticed for weeks.

There is one drift issue. The search asks GitHub only for open issues created by github-actions[bot],
so issues filed by others cannot push it out of reach. It is the one whose body starts with a marker;
anybody could write the marker into an issue of their own, and such an issue is never used.

Issues of this repository are public, and drift usually means a value was changed by hand. The issue
therefore holds no plan output and no values: only the result, the addresses and actions from
tools/plan_stats.py, and a link to the run. The masked plan output is in that run's job log, which
expires with the log retention. The whole text still goes through tools/mask.py (MASK_ACCOUNT_ID, set
by tools/oidc_env.sh) right before it is sent.

Environment: GITHUB_TOKEN (issues: write), GITHUB_REPOSITORY, GITHUB_API_URL, GITHUB_SERVER_URL,
GITHUB_RUN_ID, GITHUB_RUN_ATTEMPT, GITHUB_SHA, MASK_ACCOUNT_ID.
Standard library only: a job with AWS access installs nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mask import mask  # noqa: E402
from pr_comment import BOT, Failure, api, outcome  # noqa: E402

MARKER = "<!-- project45b:drift:infra/lab -->"
TITLE = "Drift check of infra/lab"
CODE = re.compile(r"[0-9]{0,3}")
MAX_PAGES = 10
BOT_QUERY = "github-actions%5Bbot%5D"


def state(init_code: str, plan_code: str) -> str:
    """clean, drift or failed."""
    if plan_code == "0":
        return "clean"
    if plan_code == "2":
        return "drift"
    return "failed"


def build_report(init_code: str, plan_code: str, stats: dict | None, env: dict) -> str:
    """Text of one check, used as the issue body (after the marker) or as a comment."""
    kind = state(init_code, plan_code)
    if kind == "clean":
        result = "No drift. The lab matches the configuration on `main` again."
    elif kind == "drift":
        result = f"Drift. Restoring the configuration would be: {stats['summary'] if stats else 'changes (summary missing)'}."
    else:
        result = "The check failed, so drift is unknown: " + outcome(init_code, plan_code, None)[0]

    sha = env.get("GITHUB_SHA", "")
    run_id, attempt = env.get("GITHUB_RUN_ID", ""), env.get("GITHUB_RUN_ATTEMPT", "")
    server, repo = env.get("GITHUB_SERVER_URL", "https://github.com"), env.get("GITHUB_REPOSITORY", "")
    where = []
    if re.fullmatch(r"[0-9a-f]{40}", sha):
        where.append(f"commit `{sha[:12]}` of `main`")
    if run_id.isdigit() and attempt.isdigit():
        where.append(f"[run {run_id}, attempt {attempt}]({server}/{repo}/actions/runs/{run_id}/attempts/{attempt})")

    lines = ["### Drift check of `infra/lab`", "", f"**Result:** {result}"]
    if where:
        lines.append("Checked " + ", ".join(where) + ".")
    changes = (stats or {}).get("changes") or []
    if kind == "drift" and changes:
        lines += ["", "| Action that would restore it | Resource |", "|---|---|"]
        lines += [f"| {c.get('action', '?')} | `{c.get('address', '?')}` |" for c in changes]
    if kind == "drift":
        lines += [
            "",
            "The real lab differs from `infra/lab` on `main`: something was changed outside Terraform, or a "
            "merged change was not applied. Find the cause first (CloudTrail shows console and CLI changes).",
            "- To restore the configuration: run `terraform-apply` on `main` (*Run workflow*). The apply waits "
            "for approval in environment `lab`.",
            "- To keep the change: change `infra/lab` in a pull request.",
        ]
    elif kind == "clean":
        lines += ["", "Close this issue once the cause of the earlier drift is understood."]
    if kind != "clean":
        lines += ["", "The masked output of init and plan is in the job log of the run linked above."]
    return "\n".join(lines) + "\n"


def issue_body(report: str) -> str:
    return (
        f"{MARKER}\n{report}\n"
        "_Opened by `drift.yml`. While this issue is open, later checks add comments here instead of opening "
        "a new issue._\n"
    )


def find_issue(base: str, token: str) -> dict | None:
    """The open drift issue opened by github-actions[bot], or None."""
    for page in range(1, MAX_PAGES + 1):
        issues = api("GET", f"{base}/issues?state=open&creator={BOT_QUERY}&per_page=100&page={page}", token)
        for issue in issues:
            if "pull_request" in issue:
                continue
            if (issue.get("user") or {}).get("login") == BOT and (issue.get("body") or "").startswith(MARKER):
                return issue
        if len(issues) < 100:
            return None
    return None


def send(kind: str, report: str, env: dict, account_id: str | None) -> str:
    token = env.get("GITHUB_TOKEN", "")
    repo = env.get("GITHUB_REPOSITORY", "")
    api_url = env.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    if not token:
        raise Failure("GITHUB_TOKEN is not set")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise Failure("GITHUB_REPOSITORY is missing or malformed")
    if not api_url.startswith("https://"):
        raise Failure("GITHUB_API_URL must use https")
    base = f"{api_url}/repos/{repo}"
    existing = find_issue(base, token)
    if existing:
        number = int(existing["number"])
        comment = api("POST", f"{base}/issues/{number}/comments", token, {"body": mask(report, account_id)})
        return f"Commented on drift issue #{number}: {comment.get('html_url', '')}"
    if kind == "clean":
        return "No drift and no open drift issue: nothing sent."
    issue = api("POST", f"{base}/issues", token, {"title": TITLE, "body": mask(issue_body(report), account_id)})
    return f"Opened drift issue #{issue.get('number', '?')}: {issue.get('html_url', '')}"


def main(argv: list[str], env: dict | None = None) -> int:
    env = dict(os.environ if env is None else env)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--init-code", default="", help="exit code of terraform init, empty if it did not run")
    parser.add_argument("--plan-code", default="", help="exit code of terraform plan -detailed-exitcode")
    parser.add_argument("--stats", help="output of tools/plan_stats.py")
    args = parser.parse_args(argv)

    if not (CODE.fullmatch(args.init_code) and CODE.fullmatch(args.plan_code)):
        print("drift_issue: --init-code and --plan-code must be exit codes", file=sys.stderr)
        return 2
    account_id = env.get("MASK_ACCOUNT_ID") or None
    if account_id and not re.fullmatch(r"\d{12}", account_id):
        print("drift_issue: MASK_ACCOUNT_ID must be exactly 12 digits", file=sys.stderr)
        return 2

    stats = None
    if args.stats and Path(args.stats).is_file():
        try:
            stats = json.loads(Path(args.stats).read_text(encoding="utf-8"))
        except ValueError:
            stats = None
    kind = state(args.init_code, args.plan_code)
    report = mask(build_report(args.init_code, args.plan_code, stats, env), account_id)
    try:
        print(send(kind, report, env, account_id))
    except Failure as exc:
        print(f"drift_issue: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
