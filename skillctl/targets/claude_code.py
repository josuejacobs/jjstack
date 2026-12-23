"""Claude Code committed target tree generator (stub — planned next).

Reserves the `claude-code` target slot so canonical `skills/`, `agents/`,
`rules/`, and `hooks/` can already declare `targets:` and `claude-code:`
overrides without breaking validation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..model import AgentDef, CanonicalPlugin, GenerateResult, Skill
from .base import TargetGenerator


class ClaudeCodeTarget(TargetGenerator):
    """Placeholder generator for Claude Code (`.claude-plugin/plugin.json` tree)."""

    name = "claude-code"
    description = "Claude Code plugin tree (planned — not yet implemented)"
    implemented = False

    def render_skill_frontmatter(self, skill: Skill) -> dict[str, Any]:
        raise NotImplementedError(
            "Target 'claude-code' is not implemented yet. Focus is currently on 'agy'."
        )

    def render_agent_frontmatter(self, agent: AgentDef) -> dict[str, Any]:
        raise NotImplementedError(
            "Target 'claude-code' is not implemented yet. Focus is currently on 'agy'."
        )

    def generate_into(self, plugin: CanonicalPlugin, plugin_root: Path) -> GenerateResult:
        raise NotImplementedError(
            "Target 'claude-code' generation is not implemented yet. Use `--target agy` for now."
        )

    def install_command(self, plugin: CanonicalPlugin, targets_root: Path) -> list[str]:
        raise NotImplementedError(
            "Target 'claude-code' install is not implemented yet. Use `--target agy` for now."
        )
