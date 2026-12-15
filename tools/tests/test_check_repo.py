import pytest

import check_repo
from check_repo import forbidden_path, scan_text

# Built at run time so that check_repo.py does not flag this file itself.
FAKE_ID = "9" * 6 + "8" * 6
FAKE_KEY = "AKIA" + "Q" * 16
FAKE_GH = "ghp_" + "a" * 36
FAKE_MAIL = "someone" + "@" + "mail.cz"
FAKE_PATH = "C:" + "\\Users\\" + "Someone\\project"


@pytest.mark.parametrize("line, rule", [
    (f"arn:aws:iam::{FAKE_ID}:role/x", "AWS account ID"),
    (f'bucket = "tfstate-{FAKE_ID}-eu-north-1"', "AWS account ID"),
    (f"key = {FAKE_KEY}", "AWS access key ID"),
    (f"token {FAKE_GH}", "GitHub token"),
    ("-----BEGIN RSA " + "PRIVATE KEY-----", "private key"),
    (f"contact {FAKE_MAIL}", "e-mail address"),
    (f"cd {FAKE_PATH}", "Windows user path"),
])
def test_findings(line, rule):
    assert scan_text("f.txt", line) == [f"f.txt:1: {rule}"]


@pytest.mark.parametrize("line", [
    "arn:aws:iam::123456789012:role/example and 111122223333",
    "AKIAIOSFODNN7EXAMPLE",
    "354404008+pdobesh" + "@users.noreply.github.com and noreply" + "@anthropic.com and a" + "@example.com",
    "--hash=sha256:c647aa4a12dfbad9333ca4e71fe62ddc36f4e63b2d260a37a8b83d2f043ac309",
    "uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1",
    "C:" + "\\Users\\<name>\\.aws\\config",
    "GitHub user 354404008, date 2026-12-14",
])
def test_allowed(line):
    assert scan_text("f.txt", line) == []


def test_findings_do_not_contain_the_value():
    (finding,) = scan_text("f.txt", f"x {FAKE_ID} y")
    assert FAKE_ID not in finding


@pytest.mark.parametrize("path", [
    "terraform.tfstate", "infra/lab/terraform.tfstate.backup", "x.tfplan", "tfplan",
    "bootstrap/ci/terraform.tfvars", "bootstrap/ci/backend.hcl", "bootstrap/ci/.terraform/x",
    ".venv/lib/x.py", ".probe-tmp/trust.json", ".claude/settings.local.json", "id_rsa", ".env",
])
def test_forbidden_paths(path):
    assert forbidden_path(path)


@pytest.mark.parametrize("path", [
    "bootstrap/ci/terraform.tfvars.example", "bootstrap/ci/backend.hcl.example",
    "bootstrap/ci/.terraform.lock.hcl", ".env.example", "tools/terraform.sha256",
])
def test_allowed_paths(path):
    assert forbidden_path(path) is None


def test_repository_is_clean():
    assert check_repo.main() == 0
