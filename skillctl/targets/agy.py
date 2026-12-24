"""Antigravity (`agy`) committed target tree generator.

Generates a self-contained, GitHub-installable Antigravity plugin at
`targets/agy/<plugin-name>/` containing:
  - `plugin.json`
  - `assets/<logo>` (when configured in `jjstack.json`)
  - `skills/<skill-name>/SKILL.md` (+ supporting directories)
  - `agents/<agent-name>.md`
  - `rules/<rule-file>.md`
  - `hooks.json` (at plugin root) + `hooks/<scripts>`
"""

from __future__ import annotations

import json
import shlex
import shutil
from pathlib import Path
from typing import Any

from ..frontmatter import render_skill_markdown
from ..loader import _extract_hook_script_refs
from ..model import (
    AGY_AGENT_FRONTMATTER_KEYS,
    AGY_RULE_FRONTMATTER_KEYS,
    AGY_SKILL_FRONTMATTER_KEYS,
    KNOWN_TARGETS,
    AgentDef,
    CanonicalPlugin,
    GenerateResult,
    HooksBundle,
    PluginConfig,
    RuleFile,
    Skill,
    merge_target_frontmatter,
)
from .base import TargetGenerator, copy_skill_assets


def _collect_referenced_hook_paths(cfg: Any, hooks_dir: Path) -> set[Path]:
    """Walk a hook config JSON object and return all referenced script paths under `hooks_dir`."""
    found: set[Path] = set()

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            cmd = node.get("command")
            if isinstance(cmd, str):
                try:
                    tokens = shlex.split(cmd)
                except ValueError:
                    tokens = cmd.split()
                for ref in _extract_hook_script_refs(tokens):
                    rel = ref[len("./hooks/") :] if ref.startswith("./hooks/") else ref[len("hooks/") :]
                    found.add((hooks_dir / rel).resolve())
            for val in node.values():
                _walk(val)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(cfg)
    return found


def _select_hook_scripts_for_agy(hooks: HooksBundle, agy_cfg: dict[str, Any]) -> list[Path]:
    """Select hook scripts to copy for `agy`, excluding scripts used solely by other targets."""
    agy_refs = _collect_referenced_hook_paths(agy_cfg, hooks.hooks_dir)
    other_target_names = {t for t in KNOWN_TARGETS if t != "agy"}
    other_only_refs: set[Path] = set()
    for target_name, (_, other_cfg) in hooks.target_configs.items():
        if target_name != "agy":
            other_only_refs |= _collect_referenced_hook_paths(other_cfg, hooks.hooks_dir)
    other_only_refs -= agy_refs

    selected: list[Path] = []
    for script_src in hooks.script_files:
        rel_parts = script_src.relative_to(hooks.hooks_dir).parts
        if rel_parts and rel_parts[0] in other_target_names:
            continue
        if script_src in other_only_refs:
            continue
        selected.append(script_src)
    return selected


class AgyTarget(TargetGenerator):
    """Generator for Google Antigravity (`agy`) native plugins."""

    name = "agy"
    description = "Google Antigravity (agy) plugin tree (skills, agents, rules, hooks)"
    implemented = True

    def render_skill_frontmatter(self, skill: Skill) -> dict[str, Any]:
        return merge_target_frontmatter(
            skill.frontmatter,
            skill.target_overrides(self.name),
            AGY_SKILL_FRONTMATTER_KEYS,
        )

    def render_agent_frontmatter(self, agent: AgentDef) -> dict[str, Any]:
        merged = merge_target_frontmatter(
            agent.frontmatter,
            agent.target_overrides(self.name),
            AGY_AGENT_FRONTMATTER_KEYS,
        )
        if "subagent" not in merged and "mainAgent" not in merged:
            merged["subagent"] = True
        return merged

    def render_rule_content(self, rule: RuleFile) -> str:
        if rule.frontmatter is None:
            return rule.raw_content if rule.raw_content.endswith("\n") else rule.raw_content + "\n"

        kept = merge_target_frontmatter(
            rule.frontmatter,
            rule.target_overrides(self.name),
            AGY_RULE_FRONTMATTER_KEYS,
        )
        if not kept:
            trimmed = rule.body.strip("\n")
            return f"{trimmed}\n" if trimmed else ""
        return render_skill_markdown(kept, rule.body)

    def build_plugin_manifest(self, config: PluginConfig) -> dict[str, Any]:
        manifest: dict[str, Any] = {
            "name": config.name,
        }
        if config.display_name:
            manifest["displayName"] = config.display_name
        if config.version:
            manifest["version"] = config.version
        if config.description:
            manifest["description"] = config.description
        if config.logo:
            manifest["logo"] = config.logo
        if config.author is not None:
            manifest["author"] = config.author
        if config.homepage:
            manifest["homepage"] = config.homepage
        if config.repository is not None:
            manifest["repository"] = config.repository
        if config.suggested_prompts:
            manifest["suggestedPrompts"] = list(config.suggested_prompts)
        return manifest

    def generate_into(self, plugin: CanonicalPlugin, plugin_root: Path) -> GenerateResult:
        plugin_root.mkdir(parents=True, exist_ok=True)
        result = GenerateResult(target=self.name, plugin_root=plugin_root)

        # 1. plugin.json
        manifest = self.build_plugin_manifest(plugin.config)
        (plugin_root / "plugin.json").write_text(
            json.dumps(manifest, indent=2) + "\n",
            encoding="utf-8",
        )

        # 2. Optional plugin logo asset
        if plugin.config.logo:
            src_logo = (plugin.repo_root / plugin.config.logo).resolve()
            dst_logo = plugin_root / plugin.config.logo
            dst_logo.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_logo, dst_logo)

        # 3. Flat skills/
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

        # 4. Subagents (`agents/<name>.md`)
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

        # 5. Rules (`rules/*.md`)
        eligible_rules: list[RuleFile] = []
        for rule in plugin.rules:
            if rule.supports_target(self.name):
                eligible_rules.append(rule)
                result.exported_rules.append(rule.filename)
            else:
                result.skipped_rules.append(rule.filename)

        if eligible_rules:
            rules_out = plugin_root / "rules"
            rules_out.mkdir(parents=True, exist_ok=True)
            for rule in eligible_rules:
                (rules_out / rule.filename).write_text(
                    self.render_rule_content(rule),
                    encoding="utf-8",
                )

        # 6. Lifecycle hooks (`hooks.json` at plugin root + active `hooks/<scripts>`)
        if plugin.hooks is not None:
            hooks_entry = plugin.hooks.config_for_target(self.name)
            if hooks_entry is not None:
                _, hooks_cfg = hooks_entry
                if hooks_cfg:
                    (plugin_root / "hooks.json").write_text(
                        json.dumps(hooks_cfg, indent=2) + "\n",
                        encoding="utf-8",
                    )
                    result.hooks_exported = len(hooks_cfg)

                    for script_src in _select_hook_scripts_for_agy(plugin.hooks, hooks_cfg):
                        rel = script_src.relative_to(plugin.hooks.hooks_dir)
                        script_dst = plugin_root / "hooks" / rel
                        script_dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(script_src, script_dst)

        # 7. MCP servers (`mcp_config.json` at plugin root)
        if plugin.mcp is not None:
            mcp_entry = plugin.mcp.config_for_target(self.name)
            if mcp_entry is not None:
                _, mcp_cfg = mcp_entry
                servers = mcp_cfg.get("mcpServers")
                if isinstance(servers, dict) and servers:
                    (plugin_root / "mcp_config.json").write_text(
                        json.dumps(mcp_cfg, indent=2) + "\n",
                        encoding="utf-8",
                    )
                    result.mcp_servers_exported = len(servers)

        return result

    def install_command(self, plugin: CanonicalPlugin, targets_root: Path) -> list[str]:
        plugin_dir = self.plugin_output_dir(plugin, targets_root)
        return ["agy", "plugin", "install", str(plugin_dir)]
