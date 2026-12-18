"""Billed minutes of CodeBuild builds (PLAN.md Phase 6, step 6).

    aws codebuild batch-get-builds --ids <id> ... --query builds | python tools/build_minutes.py

Reads the `builds` list of `batch-get-builds` (a JSON array) from stdin. CodeBuild bills every build
by the started minute, so a build of 36 s counts as 1 minute. Prints one line per build (the project
and the first 8 characters of the build ID, the seconds, the billed minutes) and the total.

No price is printed: the Price List API returns no CodeBuild products and the pricing page has no
figure for arm1.small, so the price is left to the cost report. The free tier is 100 build minutes a
month for general1.small or arm1.small on-demand EC2 (the AWS pricing page, read on 2026-12-18).
"""

from __future__ import annotations

import json
import math
import sys
from datetime import datetime

FREE_TIER_MINUTES = 100


def seconds(build: dict) -> float:
    start, end = build.get("startTime"), build.get("endTime")
    if not start or not end:
        raise ValueError(f"build {build.get('id', '?')} has no start or end time (still running?)")
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()


def billed_minutes(build: dict) -> int:
    return max(1, math.ceil(seconds(build) / 60))


def report(builds: list) -> str:
    lines, total = [], 0
    for build in builds:
        project, _, build_id = build["id"].partition(":")
        minutes = billed_minutes(build)
        total += minutes
        lines.append(f"{project} {build_id[:8]} {seconds(build):.0f} s -> {minutes} min")
    lines.append(f"total: {len(builds)} build(s), {total} billed minute(s); the free tier is "
                 f"{FREE_TIER_MINUTES} minutes a month")
    return "\n".join(lines)


def main() -> int:
    builds = json.load(sys.stdin)
    if not isinstance(builds, list):
        print("expected a JSON array (the `builds` list of batch-get-builds)", file=sys.stderr)
        return 2
    print(report(builds))
    return 0


if __name__ == "__main__":
    sys.exit(main())
