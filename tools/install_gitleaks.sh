#!/usr/bin/env bash
# Install gitleaks on a Linux runner. Version and SHA-256 come from tools/gitleaks.sha256.
# A second secret scanner next to tools/check_repo.py, with gitleaks' own rule set.
set -euo pipefail

cd "$(dirname "$0")/.."
version="$(awk '/^# version / { print $3 }' tools/gitleaks.sha256)"
case "$(uname -m)" in
  x86_64) arch=x64 ;;
  aarch64 | arm64) arch=arm64 ;;
  *) echo "install_gitleaks: unsupported machine $(uname -m)" >&2; exit 1 ;;
esac
archive="gitleaks_${version}_linux_${arch}.tar.gz"
expected="$(awk -v f="$archive" '$2 == f { print $1 }' tools/gitleaks.sha256)"
if [ -z "$version" ] || [ -z "$expected" ]; then
  echo "install_gitleaks: no pinned version or SHA-256 for $archive in tools/gitleaks.sha256" >&2
  exit 1
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
curl -fsSL --proto '=https' --tlsv1.2 --retry 3 -o "$work/$archive" \
  "https://github.com/gitleaks/gitleaks/releases/download/v${version}/${archive}"
echo "$expected  $work/$archive" | sha256sum -c --quiet -

bin="${RUNNER_TEMP:-$HOME}/gitleaks-bin"
mkdir -p "$bin"
tar -xzf "$work/$archive" -C "$bin" gitleaks
chmod 0755 "$bin/gitleaks"
if [ -n "${GITHUB_PATH:-}" ]; then
  echo "$bin" >> "$GITHUB_PATH"
fi
"$bin/gitleaks" version
