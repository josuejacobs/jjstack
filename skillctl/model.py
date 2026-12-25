"""Data models for canonical plugin source, components, validation, and generated trees."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

KNOWN_TARGETS: tuple[str, ...] = ("agy", "claude-code")
STANDARD_SKILL_SUBDIRS: tuple[str, ...] = (
    "scripts",
    "references",
    "examples",
    "resources",
    "playbooks",
)

AGY_SKILL_FRONTMATTER_KEYS: tuple[str, ...] = ("name", "description")
AGY_AGENT_FRONTMATTER_KEYS: tuple[str, ...] = (
    "name",
    "description",
    "tools",
    "subagent",
    "mainAgent",
    "model",
    "commandExecutionPolicy",
    "mcpServers",
    "skills",
    "plugins",
    "rules",
)
AGY_RULE_FRONTMATTER_KEYS: tuple[str, ...] = ("trigger", "globs", "description", "summary")

CLAUDE_SKILL_FRONTMATTER_KEYS: tuple[str, ...] = (
    "name",
    "description",
    "argument-hint",
    "disable-model-invocation",
    "user-invocable",
    "allowed-tools",
    "model",
    "context",
    "agent",
)
CLAUDE_AGENT_FRONTMATTER_KEYS: tuple[str, ...] = (
    "name",
    "description",
    "tools",
    "disallowedTools",
    "model",
    "permissionMode",
    "skills",
    "mcpServers",
    "maxTurns",
)


def merge_target_frontmatter(
    base: dict[str, Any],
    overrides: dict[str, Any],
    allowed_keys: tuple[str, ...],
) -> dict[str, Any]:
    """Merge canonical frontmatter with target-specific overrides using identical rules everywhere.

    - Only keys in `allowed_keys` are retained.
    - Base values that are `None` are omitted.
    - An override value of `None` explicitly unsets/removes the key from the merged output.
    """
    merged: dict[str, Any] = {}
    for key in allowed_keys:
        if key in base and base[key] is not None:
            merged[key] = base[key]

    for key in allowed_keys:
        if key in overrides:
            if overrides[key] is None:
                merged.pop(key, None)
            else:
                merged[key] = overrides[key]

    return merged


@dataclass(frozen=True)
class PluginConfig:
    """Canonical plugin metadata loaded from `jjstack.json`."""

    name: str
    display_name: str | None = None
    version: str = "0.1.0"
    description: str = ""
    logo: str | None = None
    skills_dir: str = "skills"
    agents_dir: str = "agents"
    rules_dir: str = "rules"
    hooks_dir: str = "hooks"
    mcp_dir: str = "mcp"
    targets_dir: str = "targets"
    default_targets: tuple[str, ...] = ("agy",)
    author: str | dict[str, str] | None = None
    homepage: str | None = None
    repository: str | dict[str, str] | None = None
    suggested_prompts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Skill:
    """Canonical representation of a flat skill under `skills/<slug>/`."""

    slug: str
    path: Path
    skill_md_path: Path
    frontmatter: dict[str, Any]
    body: str
    raw_content: str

    @property
    def name(self) -> str | None:
        val = self.frontmatter.get("name")
        return val if isinstance(val, str) else None

    @property
    def description(self) -> str | None:
        val = self.frontmatter.get("description")
        return val if isinstance(val, str) else None

    @property
    def targets(self) -> list[str] | None:
        raw = self.frontmatter.get("targets")
        if raw is None:
            return None
        if isinstance(raw, list):
            return [str(item) for item in raw]
        return None

    def supports_target(self, target_name: str) -> bool:
        declared = self.targets
        if declared is None:
            return True
        return target_name in declared

    def target_overrides(self, target_name: str) -> dict[str, Any]:
        raw = self.frontmatter.get(target_name)
        if isinstance(raw, dict):
            return dict(raw)
        return {}

    def subdirs(self) -> list[str]:
        return sorted(
            child.name
            for child in self.path.iterdir()
            if child.is_dir() and not child.name.startswith(".") and child.name != "__pycache__"
        )


@dataclass(frozen=True)
class AgentDef:
    """Canonical representation of a subagent under `agents/<slug>.md`."""

    slug: str
    path: Path
    frontmatter: dict[str, Any]
    body: str
    raw_content: str

    @property
    def name(self) -> str | None:
        val = self.frontmatter.get("name")
        return val if isinstance(val, str) else None

    @property
    def description(self) -> str | None:
        val = self.frontmatter.get("description")
        return val if isinstance(val, str) else None

    @property
    def targets(self) -> list[str] | None:
        raw = self.frontmatter.get("targets")
        if raw is None:
            return None
        if isinstance(raw, list):
            return [str(item) for item in raw]
        return None

    def supports_target(self, target_name: str) -> bool:
        declared = self.targets
        if declared is None:
            return True
        return target_name in declared

    def target_overrides(self, target_name: str) -> dict[str, Any]:
        raw = self.frontmatter.get(target_name)
        if isinstance(raw, dict):
            return dict(raw)
        return {}


@dataclass(frozen=True)
class RuleFile:
    """Canonical representation of a rule markdown file under `rules/*.md`."""

    filename: str
    path: Path
    frontmatter: dict[str, Any] | None
    body: str
    raw_content: str

    @property
    def targets(self) -> list[str] | None:
        if not self.frontmatter:
            return None
        raw = self.frontmatter.get("targets")
        if raw is None:
            return None
        if isinstance(raw, list):
            return [str(item) for item in raw]
        return None

    def supports_target(self, target_name: str) -> bool:
        declared = self.targets
        if declared is None:
            return True
        return target_name in declared

    def target_overrides(self, target_name: str) -> dict[str, Any]:
        if not self.frontmatter:
            return {}
        raw = self.frontmatter.get(target_name)
        if isinstance(raw, dict):
            return dict(raw)
        return {}


@dataclass(frozen=True)
class HooksBundle:
    """Canonical representation of lifecycle hooks under `hooks/`."""

    hooks_dir: Path
    default_config_path: Path | None
    default_config: dict[str, Any] | None
    target_configs: dict[str, tuple[Path, dict[str, Any]]] = field(default_factory=dict)
    script_files: tuple[Path, ...] = ()

    def config_for_target(self, target_name: str) -> tuple[Path, dict[str, Any]] | None:
        if target_name in self.target_configs:
            return self.target_configs[target_name]
        if self.default_config_path is not None and self.default_config is not None:
            return self.default_config_path, self.default_config
        return None


@dataclass(frozen=True)
class McpBundle:
    """Canonical representation of MCP server configs under `mcp/`."""

    mcp_dir: Path
    default_config_path: Path | None
    default_config: dict[str, Any] | None
    target_configs: dict[str, tuple[Path, dict[str, Any]]] = field(default_factory=dict)

    def config_for_target(self, target_name: str) -> tuple[Path, dict[str, Any]] | None:
        if target_name in self.target_configs:
            return self.target_configs[target_name]
        if self.default_config_path is not None and self.default_config is not None:
            return self.default_config_path, self.default_config
        return None


@dataclass(frozen=True)
class CanonicalPlugin:
    """All canonical components discovered in the repository."""

    repo_root: Path
    config: PluginConfig
    skills: tuple[Skill, ...]
    agents: tuple[AgentDef, ...]
    rules: tuple[RuleFile, ...]
    hooks: HooksBundle | None
    mcp: McpBundle | None = None


@dataclass(frozen=True)
class ValidationIssue:
    """A single validation error or warning."""

    severity: Literal["error", "warning"]
    component: str
    message: str
    path: Path | None = None

    def format(self, repo_root: Path | None = None) -> str:
        loc = ""
        if self.path is not None:
            try:
                rel = self.path.relative_to(repo_root) if repo_root else self.path
            except ValueError:
                rel = self.path
            loc = f" ({rel})"
        tag = "ERROR" if self.severity == "error" else "WARN "
        return f"[{tag}] {self.component}{loc}: {self.message}"


@dataclass
class GenerateResult:
    """Summary of a generated target plugin tree."""

    target: str
    plugin_root: Path
    exported_skills: list[str] = field(default_factory=list)
    skipped_skills: list[str] = field(default_factory=list)
    exported_agents: list[str] = field(default_factory=list)
    skipped_agents: list[str] = field(default_factory=list)
    exported_rules: list[str] = field(default_factory=list)
    skipped_rules: list[str] = field(default_factory=list)
    hooks_exported: int = 0
    mcp_servers_exported: int = 0


@dataclass(frozen=True)
class TreeDiff:
    """File-level differences between a newly generated tree and a committed target tree."""

    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    modified: tuple[str, ...] = ()
    mode_changed: tuple[str, ...] = ()

    @property
    def is_clean(self) -> bool:
        return not (self.added or self.removed or self.modified or self.mode_changed)
