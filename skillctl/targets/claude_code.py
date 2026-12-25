"""Claude Code committed target tree generator.

Generates a self-contained Claude Code plugin at `targets/claude-code/<plugin-name>/`
containing:
  - `.claude-plugin/plugin.json`
  - `skills/<skill-name>/SKILL.md` (+ supporting directories)
  - `agents/<agent-name>.md`
  - `rules/<rule-file>.md`
  - `hooks/hooks.json` + `hooks/inject-rules.sh` (SessionStart hook injecting rules/)
  - `.mcp.json` (when canonical `mcp/` has servers for Claude Code)

Also keeps the repository-root `.claude-plugin/marketplace.json` in sync so the
plugin can be installed directly via `claude plugin marketplace add` +
`claude plugin install <name>@<name>`.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

from ..frontmatter import render_skill_markdown
from ..model import (
    CLAUDE_AGENT_FRONTMATTER_KEYS,
    CLAUDE_SKILL_FRONTMATTER_KEYS,
    AgentDef,
    CanonicalPlugin,
    GenerateResult,
    PluginConfig,
    RuleFile,
    Skill,
    TreeDiff,
    merge_target_frontmatter,
)
from .base import TargetGenerator, copy_skill_assets

_AGY_ONLY_MODELS = frozenset({"pro", "flash", "flash_lite"})

_INJECT_RULES_SCRIPT = """#!/usr/bin/env bash
set -euo pipefail

RULES_DIR="${CLAUDE_PLUGIN_ROOT}/rules"
if [[ ! -d "${RULES_DIR}" ]]; then
  exit 0
fi

for rule_file in "${RULES_DIR}"/*.md; do
  [[ -f "${rule_file}" ]] || continue
  cat "${rule_file}"
  printf '\\n'
done
"""


def _normalize_author(author: str | dict[str, str] | None, fallback_name: str) -> dict[str, str]:
    if isinstance(author, dict) and author.get("name"):
        out = {"name": str(author["name"])}
        if author.get("email"):
            out["email"] = str(author["email"])
        if author.get("url"):
            out["url"] = str(author["url"])
        return out
    if isinstance(author, str) and author.strip():
        return {"name": author.strip()}
    return {"name": fallback_name}


class ClaudeCodeTarget(TargetGenerator):
    """Generator for Claude Code native plugins and marketplace manifest."""

    name = "claude-code"
    description = "Claude Code plugin tree (.claude-plugin/plugin.json, skills, agents, hooks, marketplace)"
    implemented = True

    def render_skill_frontmatter(self, skill: Skill) -> dict[str, Any]:
        return merge_target_frontmatter(
            skill.frontmatter,
            skill.target_overrides(self.name),
            CLAUDE_SKILL_FRONTMATTER_KEYS,
        )

    def render_agent_frontmatter(self, agent: AgentDef) -> dict[str, Any]:
        merged = merge_target_frontmatter(
            agent.frontmatter,
            agent.target_overrides(self.name),
            CLAUDE_AGENT_FRONTMATTER_KEYS,
        )
        # Map Antigravity-only model tiers to `inherit` unless overridden for Claude Code
        if isinstance(merged.get("model"), str) and merged["model"] in _AGY_ONLY_MODELS:
            merged["model"] = "inherit"
        return merged

    def render_rule_content(self, rule: RuleFile) -> str:
        trimmed = rule.body.strip("\n")
        return f"{trimmed}\n" if trimmed else ""

    def build_plugin_manifest(self, config: PluginConfig) -> dict[str, Any]:
        manifest: dict[str, Any] = {
            "name": config.name,
            "version": config.version or "0.1.0",
            "description": config.description or f"{config.name} Claude Code plugin",
            "author": _normalize_author(config.author, config.name),
        }
        if config.homepage:
            manifest["homepage"] = config.homepage
        if isinstance(config.repository, str) and config.repository:
            manifest["repository"] = config.repository
        elif isinstance(config.repository, dict) and config.repository.get("url"):
            manifest["repository"] = config.repository["url"]
        return manifest

    def build_marketplace_manifest(
        self,
        config: PluginConfig,
        *,
        plugin_source: str,
    ) -> dict[str, Any]:
        owner = _normalize_author(config.author, config.name)
        return {
            "name": config.name,
            "description": config.description or f"{config.name} Claude Code plugin marketplace",
            "owner": {"name": owner["name"]},
            "plugins": [
                {
                    "name": config.name,
                    "source": plugin_source,
                    "description": config.description or f"{config.name} Claude Code plugin",
                    "version": config.version or "0.1.0",
                }
            ],
        }

    def generate_into(self, plugin: CanonicalPlugin, plugin_root: Path) -> GenerateResult:
        plugin_root.mkdir(parents=True, exist_ok=True)
        result = GenerateResult(target=self.name, plugin_root=plugin_root)

        # 1. .claude-plugin/plugin.json
        manifest_dir = plugin_root / ".claude-plugin"
        manifest_dir.mkdir(parents=True, exist_ok=True)
        manifest = self.build_plugin_manifest(plugin.config)
        (manifest_dir / "plugin.json").write_text(
            json.dumps(manifest, indent=2) + "\n",
            encoding="utf-8",
        )

        # 2. Flat skills/
        eligible_skills: list[Skill] = []
        for skill in plugin.skills:
            if skill.supports_target(self.name):
                eligible_skills.append(skill)
                result.exported_skills.append(skill.slug)
            else:
                result.skipped_skills.append(skill.slug)

        if eligible_skills:
            skills_out = plugin_root / "skills"
            skills_out.mkdir(parents=True, exist_ok=True)
            for skill in eligible_skills:
                rendered = render_skill_markdown(self.render_skill_frontmatter(skill), skill.body)
                copy_skill_assets(skill, skills_out / skill.slug, rendered)

        # 3. Subagents (`agents/<name>.md`)
        eligible_agents: list[AgentDef] = []
        for agent in plugin.agents:
            if agent.supports_target(self.name):
                eligible_agents.append(agent)
                result.exported_agents.append(agent.slug)
            else:
                result.skipped_agents.append(agent.slug)

        if eligible_agents:
            agents_out = plugin_root / "agents"
            agents_out.mkdir(parents=True, exist_ok=True)
            for agent in eligible_agents:
                rendered = render_skill_markdown(self.render_agent_frontmatter(agent), agent.body)
                (agents_out / f"{agent.slug}.md").write_text(rendered, encoding="utf-8")

        # 4. Rules (`rules/*.md`) + SessionStart hook to inject standing rules into Claude Code
        eligible_rules: list[RuleFile] = []
        for rule in plugin.rules:
            if rule.supports_target(self.name):
                eligible_rules.append(rule)
                result.exported_rules.append(rule.filename)
            else:
                result.skipped_rules.append(rule.filename)

        hooks_events: dict[str, list[dict[str, Any]]] = {}

        if eligible_rules:
            rules_out = plugin_root / "rules"
            rules_out.mkdir(parents=True, exist_ok=True)
            for rule in eligible_rules:
                (rules_out / rule.filename).write_text(
                    self.render_rule_content(rule),
                    encoding="utf-8",
                )

            hooks_dir = plugin_root / "hooks"
            hooks_dir.mkdir(parents=True, exist_ok=True)
            inject_script = hooks_dir / "inject-rules.sh"
            inject_script.write_text(_INJECT_RULES_SCRIPT, encoding="utf-8")
            os.chmod(inject_script, 0o755)
            hooks_events.setdefault("SessionStart", []).append(
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": '"${CLAUDE_PLUGIN_ROOT}/hooks/inject-rules.sh"',
                        }
                    ]
                }
            )

        # Merge optional explicit `hooks/claude-code.json` when present
        if plugin.hooks is not None and self.name in plugin.hooks.target_configs:
            _, cc_hooks_cfg = plugin.hooks.target_configs[self.name]
            extra_hooks = cc_hooks_cfg.get("hooks") if isinstance(cc_hooks_cfg, dict) else None
            if isinstance(extra_hooks, dict):
                for event_name, entries in extra_hooks.items():
                    if isinstance(entries, list):
                        hooks_events.setdefault(event_name, []).extend(entries)

        if hooks_events:
            hooks_dir = plugin_root / "hooks"
            hooks_dir.mkdir(parents=True, exist_ok=True)
            (hooks_dir / "hooks.json").write_text(
                json.dumps({"hooks": hooks_events}, indent=2) + "\n",
                encoding="utf-8",
            )
            result.hooks_exported = sum(len(v) for v in hooks_events.values())

        # 5. MCP servers (`.mcp.json` at plugin root)
        if plugin.mcp is not None:
            mcp_entry = plugin.mcp.config_for_target(self.name)
            if mcp_entry is not None:
                _, mcp_cfg = mcp_entry
                servers = mcp_cfg.get("mcpServers")
                if isinstance(servers, dict) and servers:
                    (plugin_root / ".mcp.json").write_text(
                        json.dumps(mcp_cfg, indent=2) + "\n",
                        encoding="utf-8",
                    )
                    result.mcp_servers_exported = len(servers)

        return result

    def generate(
        self,
        plugin: CanonicalPlugin,
        targets_root: Path,
        *,
        check: bool = False,
    ) -> tuple[GenerateResult, TreeDiff]:
        result, diff = super().generate(plugin, targets_root, check=check)

        # Keep repo-root `.claude-plugin/marketplace.json` in sync when generating into default targets_dir
        default_targets_root = (plugin.repo_root / plugin.config.targets_dir).resolve()
        if targets_root.resolve() == default_targets_root:
            rel_source = f"./{plugin.config.targets_dir}/{self.name}/{plugin.config.name}"
            expected_marketplace = (
                json.dumps(
                    self.build_marketplace_manifest(plugin.config, plugin_source=rel_source),
                    indent=2,
                )
                + "\n"
            )
            marketplace_path = plugin.repo_root / ".claude-plugin" / "marketplace.json"
            existing_bytes = marketplace_path.read_bytes() if marketplace_path.is_file() else None
            expected_bytes = expected_marketplace.encode("utf-8")

            if existing_bytes != expected_bytes:
                if check:
                    rel_label = ".claude-plugin/marketplace.json"
                    if existing_bytes is None:
                        diff = TreeDiff(
                            added=(*diff.added, rel_label),
                            removed=diff.removed,
                            modified=diff.modified,
                            mode_changed=diff.mode_changed,
                        )
                    else:
                        diff = TreeDiff(
                            added=diff.added,
                            removed=diff.removed,
                            modified=(*diff.modified, rel_label),
                            mode_changed=diff.mode_changed,
                        )
                else:
                    marketplace_path.parent.mkdir(parents=True, exist_ok=True)
                    marketplace_path.write_bytes(expected_bytes)

        return result, diff

    def install_command(self, plugin: CanonicalPlugin, targets_root: Path) -> list[str]:
        return ["claude", "plugin", "install", f"{plugin.config.name}@{plugin.config.name}"]

    def install_commands(self, plugin: CanonicalPlugin, targets_root: Path) -> list[list[str]]:
        return [
            ["claude", "plugin", "marketplace", "add", str(plugin.repo_root)],
            ["claude", "plugin", "install", f"{plugin.config.name}@{plugin.config.name}"],
        ]
