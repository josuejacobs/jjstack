#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "Usage: $(basename "$0") <name> [base-ref] [repo-dir]" >&2
  echo "  <name>      Lowercase hyphenated worktree/branch name (e.g. b3-read-leak, m6-homebrew)" >&2
  echo "  [base-ref]  Optional git ref to branch from (default: HEAD)" >&2
  echo "  [repo-dir]  Optional path inside target git repository (default: current directory)" >&2
}

if [[ $# -lt 1 || $# -gt 3 ]]; then
  usage
  exit 2
fi

NAME="$1"
BASE_REF="${2:-HEAD}"
REPO_HINT="${3:-${PWD}}"

if [[ ! "${NAME}" =~ ^[a-z0-9]+([a-z0-9-]*[a-z0-9])?$ ]]; then
  echo "Error: worktree name '${NAME}' must be lowercase alphanumeric with single/internal hyphens (e.g. b3-read-leak)." >&2
  exit 2
fi

if [[ ! -d "${REPO_HINT}" ]]; then
  echo "Error: repository directory does not exist: ${REPO_HINT}" >&2
  exit 1
fi

# Resolve the primary repository root even when invoked from inside an existing worktree
COMMON_GIT_DIR="$(git -C "${REPO_HINT}" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
if [[ -z "${COMMON_GIT_DIR}" ]]; then
  echo "Error: not inside a git repository: ${REPO_HINT}" >&2
  exit 1
fi

MAIN_ROOT="$(dirname "${COMMON_GIT_DIR}")"
WORKTREES_DIR="${MAIN_ROOT}/worktrees"
WT_PATH="${WORKTREES_DIR}/${NAME}"

# Ensure `worktrees/` is ignored by git in the primary repository
if ! git -C "${MAIN_ROOT}" check-ignore -q "worktrees/" 2>/dev/null; then
  GITIGNORE="${MAIN_ROOT}/.gitignore"
  if [[ -f "${GITIGNORE}" ]]; then
    # Ensure trailing newline before appending
    if [[ -s "${GITIGNORE}" && "$(tail -c 1 "${GITIGNORE}" | wc -l)" -eq 0 ]]; then
      printf '\n' >> "${GITIGNORE}"
    fi
    printf 'worktrees/\n' >> "${GITIGNORE}"
  else
    printf 'worktrees/\n' > "${GITIGNORE}"
  fi
  echo "Added 'worktrees/' to ${GITIGNORE}"
fi

mkdir -p "${WORKTREES_DIR}"

# Reuse existing worktree if already registered at WT_PATH
if [[ -e "${WT_PATH}" ]]; then
  if git -C "${MAIN_ROOT}" worktree list --porcelain | grep -Fqx "worktree ${WT_PATH}"; then
    CURRENT_BRANCH="$(git -C "${WT_PATH}" rev-parse --abbrev-ref HEAD)"
    echo "Worktree already exists: ${WT_PATH} (branch: ${CURRENT_BRANCH})"
    exit 0
  fi
  echo "Error: path already exists and is not a registered git worktree: ${WT_PATH}" >&2
  exit 1
fi

if git -C "${MAIN_ROOT}" show-ref --verify --quiet "refs/heads/${NAME}"; then
  git -C "${MAIN_ROOT}" worktree add "${WT_PATH}" "${NAME}"
else
  git -C "${MAIN_ROOT}" worktree add -b "${NAME}" "${WT_PATH}" "${BASE_REF}"
fi

echo "Worktree ready: ${WT_PATH} (branch: ${NAME})"
