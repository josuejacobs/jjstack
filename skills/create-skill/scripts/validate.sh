#!/usr/bin/env bash
set -euo pipefail

find_repo_root() {
  local dir="$1"
  while [[ -n "${dir}" && "${dir}" != "/" ]]; do
    if [[ -f "${dir}/jjstack.json" && -x "${dir}/bin/skillctl" ]]; then
      printf '%s\n' "${dir}"
      return 0
    fi
    dir="$(dirname "${dir}")"
  done
  return 1
}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT=""

if REPO_ROOT="$(find_repo_root "${PWD}")"; then
  :
elif REPO_ROOT="$(find_repo_root "${SCRIPT_DIR}")"; then
  :
elif command -v git >/dev/null 2>&1 && GIT_ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" && [[ -f "${GIT_ROOT}/jjstack.json" && -x "${GIT_ROOT}/bin/skillctl" ]]; then
  REPO_ROOT="${GIT_ROOT}"
else
  echo "Error: could not locate jjstack repository root (jjstack.json + bin/skillctl). Run this script from inside a jjstack source checkout." >&2
  exit 1
fi

"${REPO_ROOT}/bin/skillctl" validate --strict
"${REPO_ROOT}/bin/skillctl" generate --target agy --check --strict
if command -v agy >/dev/null 2>&1; then
  agy plugin validate --strict "${REPO_ROOT}/targets/agy/jjstack"
fi
