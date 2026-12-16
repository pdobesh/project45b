"""The pinned tool downloads (tools/*.sha256) are complete and agree with the versions the repository uses.

Each installer in tools/ accepts a download only if its SHA-256 is listed here, for the runner's
architecture: GitHub-hosted runners are amd64, the CodeBuild runner of Phase 6 is arm64.
"""

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
LINE = re.compile(r"^([0-9a-f]{64})  (\S+)$")


def pins(name):
    entries, versions = {}, {}
    for line in (REPO / "tools" / name).read_text(encoding="utf-8").splitlines():
        if line.startswith("# version ") or line.startswith("# ruleset-aws "):
            key, value = line[2:].split()
            versions[key] = value
        elif line and not line.startswith("#"):
            match = LINE.match(line)
            assert match, f"{name}: not '<sha256>  <file>': {line!r}"
            assert match.group(2) not in entries, f"{name}: {match.group(2)} listed twice"
            entries[match.group(2)] = match.group(1)
    return entries, versions


def test_terraform_pins_match_terraform_version():
    entries, _ = pins("terraform.sha256")
    version = (REPO / ".terraform-version").read_text(encoding="utf-8").strip()
    assert set(entries) == {f"terraform_{version}_linux_amd64.zip", f"terraform_{version}_linux_arm64.zip"}


@pytest.mark.parametrize("name, files", [
    ("gitleaks.sha256", ["gitleaks_{version}_linux_x64.tar.gz", "gitleaks_{version}_linux_arm64.tar.gz"]),
    ("trivy.sha256", ["trivy_{version}_Linux-64bit.tar.gz", "trivy_{version}_Linux-ARM64.tar.gz"]),
])
def test_single_tool_pins_cover_both_architectures(name, files):
    entries, versions = pins(name)
    assert re.fullmatch(r"\d+\.\d+\.\d+", versions["version"])
    assert set(entries) == {f.format(version=versions["version"]) for f in files}


def test_tflint_pins_cover_both_architectures_and_the_configured_ruleset():
    entries, versions = pins("tflint.sha256")
    assert set(entries) == {
        "tflint_linux_amd64.zip", "tflint_linux_arm64.zip",
        "tflint-ruleset-aws_linux_amd64.zip", "tflint-ruleset-aws_linux_arm64.zip",
    }
    config = (REPO / ".tflint.hcl").read_text(encoding="utf-8")
    block = re.search(r'plugin "aws" \{(.*?)\n\}', config, re.DOTALL).group(1)
    assert re.search(r'source\s*=\s*"github.com/terraform-linters/tflint-ruleset-aws"', block)
    assert re.search(r'version\s*=\s*"([^"]+)"', block).group(1) == versions["ruleset-aws"]
