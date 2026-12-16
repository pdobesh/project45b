#!/usr/bin/env bash
# Install trivy on a Linux runner. Version and SHA-256 come from tools/trivy.sha256.
# `ci` runs `trivy config` with --skip-check-update: the checks built into this pinned binary are used,
# and the checks bundle that trivy would otherwise pull from a registry at run time is not.
set -euo pipefail

cd "$(dirname "$0")/.."
version="$(awk '/^# version / { print $3 }' tools/trivy.sha256)"
case "$(uname -m)" in
  x86_64) arch=64bit ;;
  aarch64 | arm64) arch=ARM64 ;;
  *) echo "install_trivy: unsupported machine $(uname -m)" >&2; exit 1 ;;
esac
archive="trivy_${version}_Linux-${arch}.tar.gz"
expected="$(awk -v f="$archive" '$2 == f { print $1 }' tools/trivy.sha256)"
if [ -z "$version" ] || [ -z "$expected" ]; then
  echo "install_trivy: no pinned version or SHA-256 for $archive in tools/trivy.sha256" >&2
  exit 1
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
curl -fsSL --proto '=https' --tlsv1.2 --retry 3 -o "$work/$archive" \
  "https://github.com/aquasecurity/trivy/releases/download/v${version}/${archive}"
echo "$expected  $work/$archive" | sha256sum -c --quiet -

bin="${RUNNER_TEMP:-$HOME}/trivy-bin"
mkdir -p "$bin"
tar -xzf "$work/$archive" -C "$bin" trivy
chmod 0755 "$bin/trivy"
if [ -n "${GITHUB_PATH:-}" ]; then
  echo "$bin" >> "$GITHUB_PATH"
fi
"$bin/trivy" --version | head -n 1
