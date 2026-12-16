#!/usr/bin/env bash
# Install tflint and its AWS ruleset on a Linux runner. Versions and SHA-256 come from tools/tflint.sha256.
# The ruleset is placed where `tflint --init` would put it, so `tflint --init` (a download at run time,
# checked by signature only) is not needed. The ruleset version must equal the one in .tflint.hcl.
set -euo pipefail

cd "$(dirname "$0")/.."
version="$(awk '/^# version / { print $3 }' tools/tflint.sha256)"
ruleset="$(awk '/^# ruleset-aws / { print $3 }' tools/tflint.sha256)"
configured="$(awk '/source *= *"github.com\/terraform-linters\/tflint-ruleset-aws"/ { found = 1 }
  /^ *version *= *"/ { gsub(/[^0-9.]/, "", $3); last = $3 } /^}/ { if (found) { print last; exit } }' .tflint.hcl)"
if [ -z "$version" ] || [ -z "$ruleset" ]; then
  echo "install_tflint: no pinned versions in tools/tflint.sha256" >&2
  exit 1
fi
if [ "$ruleset" != "$configured" ]; then
  echo "install_tflint: .tflint.hcl wants ruleset-aws '${configured}', tools/tflint.sha256 pins '${ruleset}'" >&2
  exit 1
fi
case "$(uname -m)" in
  x86_64) arch=amd64 ;;
  aarch64 | arm64) arch=arm64 ;;
  *) echo "install_tflint: unsupported machine $(uname -m)" >&2; exit 1 ;;
esac

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
fetch() { # fetch <file> <url>: download and check against the pinned SHA-256
  local expected
  expected="$(awk -v f="$1" '$2 == f { print $1 }' tools/tflint.sha256)"
  if [ -z "$expected" ]; then
    echo "install_tflint: no pinned SHA-256 for $1 in tools/tflint.sha256" >&2
    exit 1
  fi
  curl -fsSL --proto '=https' --tlsv1.2 --retry 3 -o "$work/$1" "$2"
  echo "$expected  $work/$1" | sha256sum -c --quiet -
}
fetch "tflint_linux_${arch}.zip" \
  "https://github.com/terraform-linters/tflint/releases/download/v${version}/tflint_linux_${arch}.zip"
fetch "tflint-ruleset-aws_linux_${arch}.zip" \
  "https://github.com/terraform-linters/tflint-ruleset-aws/releases/download/v${ruleset}/tflint-ruleset-aws_linux_${arch}.zip"

bin="${RUNNER_TEMP:-$HOME}/tflint-bin"
plugins="${HOME}/.tflint.d/plugins/github.com/terraform-linters/tflint-ruleset-aws/${ruleset}"
mkdir -p "$bin" "$plugins"
unzip -q -o "$work/tflint_linux_${arch}.zip" tflint -d "$bin"
unzip -q -o "$work/tflint-ruleset-aws_linux_${arch}.zip" tflint-ruleset-aws -d "$plugins"
chmod 0755 "$bin/tflint" "$plugins/tflint-ruleset-aws"
if [ -n "${GITHUB_PATH:-}" ]; then
  echo "$bin" >> "$GITHUB_PATH"
fi
"$bin/tflint" --version
