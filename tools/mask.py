#!/usr/bin/env python3
"""Mask AWS account IDs in text before it becomes public.

Job logs, pull request comments, job summaries and issues of this repository are public. Every text a
job with AWS access publishes goes through this filter first:

    terraform show -no-color plan.tfplan > plan.txt
    python tools/mask.py plan.txt > plan.masked.txt

Rules, in this order:
1. If MASK_ACCOUNT_ID is set (OIDC jobs take it from the secret `ACCOUNT_ID`, which GitHub masks in the
   log; the CodeBuild job reads it from `aws sts get-caller-identity` and registers it with
   `::add-mask::` first), every occurrence of it is replaced, also inside longer runs of digits.
2. Every run of exactly 12 digits becomes `<account-id>`.
3. Every run of 13 or more digits becomes `<number>`: it could contain an account ID.

`::add-mask::` alone is not enough: it hides values in the job log only, not in text sent through the
GitHub API.
"""

from __future__ import annotations

import os
import re
import sys

ACCOUNT_ID = re.compile(r"(?<!\d)\d{12}(?!\d)")
LONG_NUMBER = re.compile(r"\d{13,}")
ACCOUNT_PLACEHOLDER = "<account-id>"
NUMBER_PLACEHOLDER = "<number>"


def mask(text: str, account_id: str | None = None) -> str:
    """Return text with account IDs and long digit runs replaced."""
    if account_id:
        if not re.fullmatch(r"\d{12}", account_id):
            raise ValueError("MASK_ACCOUNT_ID must be exactly 12 digits")
        text = text.replace(account_id, ACCOUNT_PLACEHOLDER)
    text = ACCOUNT_ID.sub(ACCOUNT_PLACEHOLDER, text)
    return LONG_NUMBER.sub(NUMBER_PLACEHOLDER, text)


def main(argv: list[str]) -> int:
    account_id = os.environ.get("MASK_ACCOUNT_ID") or None
    if account_id and not re.fullmatch(r"\d{12}", account_id):
        print("mask.py: MASK_ACCOUNT_ID must be exactly 12 digits", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    if not argv:
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
        sys.stdout.write(mask(sys.stdin.read(), account_id))
        return 0
    for path in argv:
        with open(path, encoding="utf-8", errors="replace") as handle:
            sys.stdout.write(mask(handle.read(), account_id))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
