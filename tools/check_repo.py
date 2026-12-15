#!/usr/bin/env python3
"""Fail if the repository holds something that must not be public. Run by `ci`.

    python tools/check_repo.py

Scans every tracked file and every untracked file that is not ignored. Reports file, line and rule,
never the matched text: the `ci` log of this repository is public, and printing the value would
publish it a second time.
"""

from __future__ import annotations

import fnmatch
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# AWS documentation example account IDs; allowed in tests and placeholders.
EXAMPLE_ACCOUNT_IDS = {"123456789012", "111122223333"}
ALLOWED_EMAIL = re.compile(
    r"(@users\.noreply\.github\.com|@example\.(com|org|net)|^noreply@anthropic\.com)$", re.IGNORECASE
)

RULES: list[tuple[str, re.Pattern[str]]] = [
    ("AWS account ID", re.compile(r"(?<![0-9A-Za-z])\d{12}(?![0-9A-Za-z])")),
    ("AWS access key ID", re.compile(r"(?:AKIA|ASIA)[0-9A-Z]{16}")),
    ("AWS secret with a value", re.compile(r"(?i)(aws_secret_access_key|aws_session_token)\s*[=:]\s*\S{20,}")),
    ("GitHub token", re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{20,}")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    # A placeholder (`C:\Users\<name>`) or a regex character class is not a user name.
    ("Windows user path", re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+(?![<\[])[^\\/\s\"'`]+")),
    ("e-mail address", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
]

FORBIDDEN_FILES = [
    "*.tfstate", "*.tfstate.*", "*.tfplan", "tfplan", "*.tfvars", "backend.hcl", ".env", ".env.*",
    "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*", "credentials*", "crash.log",
]
FORBIDDEN_FILE_EXCEPTIONS = ["*.tfvars.example", ".env.example"]
FORBIDDEN_DIRS = {".terraform", ".venv", ".probe-tmp"}
FORBIDDEN_PATHS = {".claude/settings.local.json"}

# Provider and module code runs with the pipeline role during `terraform plan`, so only reviewed
# code may be loaded: the AWS provider (pinned with hashes in the lock files, which `ci` uses with
# -lockfile=readonly) and modules from this repository.
ALLOWED_PROVIDERS = {"registry.terraform.io/hashicorp/aws"}
LOCK_PROVIDER = re.compile(r'^\s*provider\s+"([^"]+)"', re.MULTILINE)
MODULE_BLOCK = re.compile(r'(?m)^\s*module\b[^{\n]*\{')
SOURCE = re.compile(r'(?m)^\s*source\s*=\s*"([^"]*)"')


def _block(text: str, start: int) -> str:
    """The text of the block whose `{` is at or after `start`, up to its matching `}`."""
    depth, i = 0, text.index("{", start)
    for j in range(i, len(text)):
        depth += {"{": 1, "}": -1}.get(text[j], 0)
        if depth == 0:
            return text[i:j + 1]
    return text[i:]


def terraform_findings(path: str, text: str) -> list[str]:
    """Providers other than hashicorp/aws in a lock file; module sources that are not local paths."""
    findings = []
    name = path.rsplit("/", 1)[-1]
    if name == ".terraform.lock.hcl":
        for provider in LOCK_PROVIDER.findall(text):
            if provider not in ALLOWED_PROVIDERS:
                findings.append(f"{path}: provider {provider} is not allowed (only hashicorp/aws)")
    elif name.endswith((".tf", ".tftest.hcl")):
        for match in MODULE_BLOCK.finditer(text):
            for source in SOURCE.findall(_block(text, match.start())):
                if not source.startswith(("./", "../")):
                    line = text.count("\n", 0, match.start()) + 1
                    findings.append(f"{path}:{line}: module source must be a local path (./ or ../)")
    return findings


def forbidden_path(path: str) -> str | None:
    """Return why a repository path must not be tracked, or None."""
    parts = path.split("/")
    if FORBIDDEN_DIRS.intersection(parts[:-1]):
        return "generated or local-only directory"
    if path in FORBIDDEN_PATHS:
        return "local-only file"
    name = parts[-1]
    if any(fnmatch.fnmatch(name, p) for p in FORBIDDEN_FILE_EXCEPTIONS):
        return None
    if any(fnmatch.fnmatch(name, p) for p in FORBIDDEN_FILES):
        return "state, plan, inputs or key material"
    return None


def _allowed(rule: str, match: re.Match[str]) -> bool:
    value = match.group(0)
    if rule == "AWS account ID":
        return value in EXAMPLE_ACCOUNT_IDS
    if rule == "AWS access key ID":
        return value.endswith("EXAMPLE")
    if rule == "e-mail address":
        return bool(ALLOWED_EMAIL.search(value))
    return False


def scan_text(path: str, text: str) -> list[str]:
    """Return findings as `path:line: rule`, without the matched value."""
    findings = []
    for number, line in enumerate(text.splitlines(), start=1):
        for rule, pattern in RULES:
            if any(not _allowed(rule, m) for m in pattern.finditer(line)):
                findings.append(f"{path}:{number}: {rule}")
    return findings


def repository_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=REPO, check=True, capture_output=True,
    ).stdout
    return sorted({p for p in out.decode("utf-8").split("\0") if p})


def main() -> int:
    findings: list[str] = []
    files = repository_files()
    for rel in files:
        reason = forbidden_path(rel)
        if reason:
            findings.append(f"{rel}: must not be tracked ({reason})")
            continue
        full = REPO / rel
        if not full.is_file():
            continue  # deleted in the working tree
        data = full.read_bytes()
        if b"\0" in data[:8192]:
            continue  # binary
        text = data.decode("utf-8", errors="replace")
        findings += scan_text(rel, text)
        findings += terraform_findings(rel, text)
    for finding in findings:
        print(finding)
    if findings:
        print(f"check_repo: {len(findings)} finding(s). Values are not printed; open the file to see them.")
        return 1
    print(f"check_repo: {len(files)} file(s) OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
