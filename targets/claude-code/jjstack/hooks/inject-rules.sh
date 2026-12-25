#!/usr/bin/env bash
set -euo pipefail

RULES_DIR="${CLAUDE_PLUGIN_ROOT}/rules"
if [[ ! -d "${RULES_DIR}" ]]; then
  exit 0
fi

for rule_file in "${RULES_DIR}"/*.md; do
  [[ -f "${rule_file}" ]] || continue
  cat "${rule_file}"
  printf '\n'
done
