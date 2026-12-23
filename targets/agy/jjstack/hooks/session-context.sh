#!/usr/bin/env bash
set -euo pipefail

# Starter Antigravity SessionStart hook script (disabled by default in hooks/hooks.json).
# Reads the hook JSON payload from stdin and returns an empty valid JSON object.
cat >/dev/null
printf '{}\n'
