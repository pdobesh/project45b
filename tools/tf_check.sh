#!/usr/bin/env bash
# Static Terraform checks of every root in the repository: fmt, init without backend, validate, test.
# No AWS access: init uses -backend=false and the tests use a mocked provider.
set -euo pipefail

cd "$(dirname "$0")/.."
terraform fmt -check -recursive -diff

mapfile -t roots < <(git ls-files '*.tf' | xargs -r -n1 dirname | sort -u)
if [ "${#roots[@]}" -eq 0 ]; then
  echo "tf_check: no Terraform roots yet"
  exit 0
fi

for root in "${roots[@]}"; do
  echo "::group::$root"
  terraform -chdir="$root" init -backend=false -input=false -lockfile=readonly -no-color
  terraform -chdir="$root" validate -no-color
  if [ -d "$root/tests" ]; then
    terraform -chdir="$root" test -no-color
  fi
  echo "::endgroup::"
done
