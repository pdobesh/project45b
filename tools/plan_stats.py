"""Count the resource changes in a Terraform plan (`terraform show -json <plan file>`).

Used by tools/apply.py for the apply log and by the apply job for the apply record.
Counts follow Terraform's own summary: a replacement counts once in `add` and once in `destroy`.
`resources` is the number of resources with any change.
"""

from __future__ import annotations

import json
from pathlib import Path

NO_CHANGE = {("no-op",), ("read",)}


def count_changes(plan: dict) -> dict[str, int]:
    counts = {"add": 0, "change": 0, "destroy": 0, "forget": 0, "resources": 0}
    for rc in plan.get("resource_changes") or []:
        actions = tuple(rc.get("change", {}).get("actions") or ())
        if not actions or actions in NO_CHANGE:
            continue
        counts["resources"] += 1
        if "create" in actions:
            counts["add"] += 1
        if "delete" in actions:
            counts["destroy"] += 1
        if "update" in actions:
            counts["change"] += 1
        if "forget" in actions:
            counts["forget"] += 1
    return counts


def summary(counts: dict[str, int]) -> str:
    text = f"{counts['add']} to add, {counts['change']} to change, {counts['destroy']} to destroy"
    if counts.get("forget"):
        text += f", {counts['forget']} to forget"
    return text


def load(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)
