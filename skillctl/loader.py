"""Discovery and validation for canonical skills, subagents, rules, hooks, and jjstack.json."""

from __future__ import annotations

import json
import os
import re
import shlex
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from .frontmatter import FrontmatterError, parse_frontmatter, parse_optional_frontmatter
from .model import (
    AGY_AGENT_FRONTMATTER_KEYS,
    AGY_RULE_FRONTMATTER_KEYS,
    AGY_SKILL_FRONTMATTER_KEYS,
    KNOWN_TARGETS,
    AgentDef,
    CanonicalPlugin,
    HooksBundle,
    McpBundle,
    PluginConfig,
    RuleFile,
    Skill,
    ValidationIssue,
    merge_target_frontmatter,
)

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MD_INLINE_LINK_RE = re.compile(r"!?\[[^\]]*\]\((?:<([^>]+)>|([^)\s]+))(?:\s+\"[^\"]*\")?\)")
MD_REF_LINK_RE = re.compile(r"^\s*\[[^\]]+\]:\s*(?:<([^>]+)>|(\S+))", re.MULTILINE)
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

IGNORED_DIRS = {"__pycache__", ".git", ".DS_Store"}
IGNORED_FILES = {".DS_Store"}

AGY_RULE_MAX_BYTES = 24_000
AGY_STANDALONE_RULE_NAMES = {"AGENTS.md", "GEMINI.md"}
AGY_RULE_TRIGGERS = {"always_on", "model_decision", "glob", "manual"}
AGY_AGENT_MODELS = {"inherit", "flash", "flash_lite", "pro"}
AGY_AGENT_EXEC_POLICIES = {"off", "auto", "eager", "sandbox"}
AGY_GROUPED_HOOK_EVENTS = {"PreToolUse", "PostToolUse"}
AGY_FLAT_HOOK_EVENTS = {"SessionStart", "PreInvocation", "PostInvocation", "Stop"}
AGY_ALL_HOOK_EVENTS = AGY_GROUPED_HOOK_EVENTS | AGY_FLAT_HOOK_EVENTS
LOGO_EXTENSIONS = {".png", ".svg", ".jpg", ".jpeg", ".webp"}
SCRIPT_INTERPRETERS = {"sh", "bash", "zsh", "dash", "env", "python", "python3", "node", "ruby", "perl"}


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def load_plugin_config_checked(repo_root: Path) -> tuple[PluginConfig, list[ValidationIssue]]:
    """Load `jjstack.json` safely, recording schema/JSON problems as ValidationIssues."""
    resolved_root = repo_root.resolve()
    config_path = resolved_root / "jjstack.json"
    issues: list[ValidationIssue] = []

    if not config_path.exists():
        return PluginConfig(name=resolved_root.name), issues

    try:
        raw_text = config_path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (OSError, json.JSONDecodeError) as exc:
        issues.append(
            ValidationIssue(
                severity="error",
                component="config",
                message=f"Failed to parse jjstack.json: {exc}",
                path=config_path,
            )
        )
        return PluginConfig(name=resolved_root.name), issues

    if not isinstance(data, dict):
        issues.append(
            ValidationIssue(
                severity="error",
                component="config",
                message="jjstack.json must contain a JSON object",
                path=config_path,
            )
        )
        return PluginConfig(name=resolved_root.name), issues

    # Validate name explicitly instead of silently falling back when provided as falsy/non-string
    if "name" in data:
        raw_name = data["name"]
        if not isinstance(raw_name, str) or not raw_name.strip():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component="config",
                    message="'name' must be a non-empty string",
                    path=config_path,
                )
            )
            name = resolved_root.name
        else:
            name = raw_name
    else:
        name = resolved_root.name

    # Validate displayName / version / description
    display_name = data.get("displayName")
    if display_name is not None and not isinstance(display_name, str):
        issues.append(
            ValidationIssue(
                severity="error",
                component="config",
                message="'displayName' must be a string",
                path=config_path,
            )
        )
        display_name = None

    raw_version = data.get("version", "0.1.0")
    if not isinstance(raw_version, str) or not raw_version.strip():
        issues.append(
            ValidationIssue(
                severity="error",
                component="config",
                message="'version' must be a non-empty string",
                path=config_path,
            )
        )
        version = "0.1.0"
    else:
        version = raw_version

    raw_desc = data.get("description", "")
    if not isinstance(raw_desc, str):
        issues.append(
            ValidationIssue(
                severity="error",
                component="config",
                message="'description' must be a string",
                path=config_path,
            )
        )
        description = ""
    else:
        description = raw_desc

    # Validate logo type
    raw_logo = data.get("logo")
    logo: str | None = None
    if raw_logo is not None:
        if not isinstance(raw_logo, str) or not raw_logo.strip():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component="config",
                    message="'logo' must be a non-empty relative path string",
                    path=config_path,
                )
            )
        else:
            logo = raw_logo

    # Validate default_targets
    if "default_targets" in data:
        raw_targets = data["default_targets"]
        if not isinstance(raw_targets, list) or not all(isinstance(t, str) for t in raw_targets):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component="config",
                    message="'default_targets' must be an array of target name strings",
                    path=config_path,
                )
            )
            default_targets: tuple[str, ...] = ("agy",)
        else:
            default_targets = tuple(raw_targets)
    else:
        default_targets = ("agy",)

    # Validate suggestedPrompts
    suggested_prompts: tuple[str, ...] = ()
    if "suggestedPrompts" in data:
        raw_prompts = data["suggestedPrompts"]
        if not isinstance(raw_prompts, list) or not all(isinstance(p, str) for p in raw_prompts):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component="config",
                    message="'suggestedPrompts' must be an array of strings",
                    path=config_path,
                )
            )
        else:
            suggested_prompts = tuple(raw_prompts)

    # Validate *_dir settings and confine every path to repo_root
    dir_defaults = {
        "skills_dir": "skills",
        "agents_dir": "agents",
        "rules_dir": "rules",
        "hooks_dir": "hooks",
        "mcp_dir": "mcp",
        "targets_dir": "targets",
    }
    resolved_dirs: dict[str, str] = {}
    for field_name, default_val in dir_defaults.items():
        if field_name not in data:
            resolved_dirs[field_name] = default_val
            continue
        raw_dir = data[field_name]
        if not isinstance(raw_dir, str) or not raw_dir.strip():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component="config",
                    message=f"'{field_name}' must be a non-empty relative path string",
                    path=config_path,
                )
            )
            resolved_dirs[field_name] = default_val
            continue
        candidate = Path(raw_dir)
        if candidate.is_absolute() or not _is_within(resolved_root / candidate, resolved_root):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component="config",
                    message=f"'{field_name}' ({raw_dir!r}) must be a relative path inside the repository",
                    path=config_path,
                )
            )
            resolved_dirs[field_name] = default_val
        else:
            resolved_dirs[field_name] = raw_dir

    config = PluginConfig(
        name=name,
        display_name=display_name,
        version=version,
        description=description,
        logo=logo,
        skills_dir=resolved_dirs["skills_dir"],
        agents_dir=resolved_dirs["agents_dir"],
        rules_dir=resolved_dirs["rules_dir"],
        hooks_dir=resolved_dirs["hooks_dir"],
        mcp_dir=resolved_dirs["mcp_dir"],
        targets_dir=resolved_dirs["targets_dir"],
        default_targets=default_targets,
        author=data.get("author"),
        homepage=data.get("homepage"),
        repository=data.get("repository"),
        suggested_prompts=suggested_prompts,
    )
    return config, issues


def load_plugin_config(repo_root: Path) -> PluginConfig:
    """Load `jjstack.json` (returning the parsed config; raises ValueError if invalid)."""
    config, issues = load_plugin_config_checked(repo_root)
    if issues:
        raise ValueError("; ".join(i.message for i in issues))
    return config


def discover_skills(skills_dir: Path) -> tuple[list[Skill], list[ValidationIssue]]:
    """Discover flat skills directly under `skills/<slug>/SKILL.md`."""
    skills: list[Skill] = []
    issues: list[ValidationIssue] = []

    if not skills_dir.exists():
        return skills, issues

    for entry in sorted(skills_dir.iterdir(), key=lambda p: p.name):
        if entry.name.startswith(".") or entry.name in IGNORED_DIRS:
            continue
        if entry.is_symlink():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=f"skill:{entry.name}",
                    message="Skill directory must not be a symlink",
                    path=entry,
                )
            )
            continue
        if not entry.is_dir():
            continue

        skill_md = entry / "SKILL.md"
        if not skill_md.is_file():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=f"skill:{entry.name}",
                    message="Missing required SKILL.md (skills must use flat layout skills/<name>/SKILL.md)",
                    path=entry,
                )
            )
            continue

        raw_content = skill_md.read_text(encoding="utf-8")
        try:
            frontmatter, body = parse_frontmatter(raw_content)
        except FrontmatterError as exc:
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=f"skill:{entry.name}",
                    message=f"Invalid frontmatter: {exc}",
                    path=skill_md,
                )
            )
            continue

        skills.append(
            Skill(
                slug=entry.name,
                path=entry.resolve(),
                skill_md_path=skill_md.resolve(),
                frontmatter=frontmatter,
                body=body,
                raw_content=raw_content,
            )
        )

    return skills, issues


def discover_agents(agents_dir: Path) -> tuple[list[AgentDef], list[ValidationIssue]]:
    """Discover canonical subagents under `agents/<slug>.md`."""
    agents: list[AgentDef] = []
    issues: list[ValidationIssue] = []

    if not agents_dir.exists():
        return agents, issues

    for entry in sorted(agents_dir.iterdir(), key=lambda p: p.name):
        if entry.name.startswith(".") or entry.name in IGNORED_DIRS or entry.name in IGNORED_FILES:
            continue
        if entry.is_dir():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=f"agent:{entry.name}",
                    message="Subagents should be flat markdown files at agents/<name>.md",
                    path=entry,
                )
            )
            continue
        if entry.suffix.lower() != ".md":
            continue

        raw_content = entry.read_text(encoding="utf-8")
        try:
            frontmatter, body = parse_frontmatter(raw_content)
        except FrontmatterError as exc:
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=f"agent:{entry.stem}",
                    message=f"Invalid frontmatter: {exc}",
                    path=entry,
                )
            )
            continue

        agents.append(
            AgentDef(
                slug=entry.stem,
                path=entry.resolve(),
                frontmatter=frontmatter,
                body=body,
                raw_content=raw_content,
            )
        )

    return agents, issues


def discover_rules(rules_dir: Path) -> tuple[list[RuleFile], list[ValidationIssue]]:
    """Discover flat rule markdown files under `rules/*.md`."""
    rules: list[RuleFile] = []
    issues: list[ValidationIssue] = []

    if not rules_dir.exists():
        return rules, issues

    for entry in sorted(rules_dir.iterdir(), key=lambda p: p.name):
        if entry.name.startswith(".") or entry.name in IGNORED_DIRS or entry.name in IGNORED_FILES:
            continue
        if entry.is_dir():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=f"rule:{entry.name}",
                    message="Rule files must be placed directly under rules/*.md (subdirectories are not loaded)",
                    path=entry,
                )
            )
            continue
        if not entry.is_file() or entry.suffix.lower() != ".md":
            continue

        raw_content = entry.read_text(encoding="utf-8")
        try:
            frontmatter, body = parse_optional_frontmatter(raw_content)
        except FrontmatterError as exc:
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=f"rule:{entry.name}",
                    message=f"Invalid frontmatter: {exc}",
                    path=entry,
                )
            )
            continue

        rules.append(
            RuleFile(
                filename=entry.name,
                path=entry.resolve(),
                frontmatter=frontmatter,
                body=body,
                raw_content=raw_content,
            )
        )

    return rules, issues


def discover_hooks(hooks_dir: Path) -> tuple[HooksBundle | None, list[ValidationIssue]]:
    """Discover hook JSON configs (`hooks/hooks.json`, `hooks/<target>.json`) and hook scripts."""
    issues: list[ValidationIssue] = []
    if not hooks_dir.exists():
        return None, issues

    default_path: Path | None = None
    default_cfg: dict[str, Any] | None = None
    target_cfgs: dict[str, tuple[Path, dict[str, Any]]] = {}
    scripts: list[Path] = []
    known_json_names = {"hooks.json", *(f"{t}.json" for t in KNOWN_TARGETS)}

    def _load_json_dict(path: Path) -> dict[str, Any] | None:
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=f"hooks:{path.name}",
                    message=f"Invalid JSON: {exc}",
                    path=path,
                )
            )
            return None
        if not isinstance(parsed, dict):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=f"hooks:{path.name}",
                    message="Hooks configuration must be a JSON object",
                    path=path,
                )
            )
            return None
        return parsed

    for entry in sorted(hooks_dir.iterdir(), key=lambda p: p.name):
        if entry.name.startswith(".") or entry.name in IGNORED_DIRS or entry.name in IGNORED_FILES:
            continue
        if entry.is_file() and entry.suffix.lower() == ".json":
            if entry.name not in known_json_names:
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        component=f"hooks:{entry.name}",
                        message=(
                            f"Unexpected top-level JSON file in hooks/ (expected one of: "
                            f"{', '.join(sorted(known_json_names))})"
                        ),
                        path=entry,
                    )
                )

    default_candidate = hooks_dir / "hooks.json"
    if default_candidate.is_file():
        loaded = _load_json_dict(default_candidate)
        if loaded is not None:
            default_path = default_candidate.resolve()
            default_cfg = loaded

    for target_name in KNOWN_TARGETS:
        candidate = hooks_dir / f"{target_name}.json"
        if candidate.is_file():
            loaded = _load_json_dict(candidate)
            if loaded is not None:
                target_cfgs[target_name] = (candidate.resolve(), loaded)

    for dirpath, dirnames, filenames in os.walk(hooks_dir, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in IGNORED_DIRS)
        cur_dir = Path(dirpath)
        for fname in sorted(filenames):
            if fname.startswith(".") or fname in IGNORED_FILES:
                continue
            entry = cur_dir / fname
            if entry.is_symlink():
                issues.append(
                    ValidationIssue(
                        severity="error",
                        component=f"hooks:{fname}",
                        message="Symlinks are not allowed under hooks/",
                        path=entry,
                    )
                )
                continue
            if entry.parent == hooks_dir and entry.suffix.lower() == ".json":
                continue
            scripts.append(entry.resolve())

    if default_path is None and not target_cfgs and not scripts:
        return None, issues

    return (
        HooksBundle(
            hooks_dir=hooks_dir.resolve(),
            default_config_path=default_path,
            default_config=default_cfg,
            target_configs=target_cfgs,
            script_files=tuple(scripts),
        ),
        issues,
    )


def discover_mcp(mcp_dir: Path) -> tuple[McpBundle | None, list[ValidationIssue]]:
    """Discover canonical MCP configs (`mcp/mcp_config.json`, `mcp/<target>.json`)."""
    issues: list[ValidationIssue] = []
    if not mcp_dir.exists():
        return None, issues

    default_path: Path | None = None
    default_cfg: dict[str, Any] | None = None
    target_cfgs: dict[str, tuple[Path, dict[str, Any]]] = {}
    known_json_names = {"mcp_config.json", *(f"{t}.json" for t in KNOWN_TARGETS)}

    def _load_json_dict(path: Path) -> dict[str, Any] | None:
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=f"mcp:{path.name}",
                    message=f"Invalid JSON: {exc}",
                    path=path,
                )
            )
            return None
        if not isinstance(parsed, dict):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=f"mcp:{path.name}",
                    message="MCP configuration must be a JSON object",
                    path=path,
                )
            )
            return None
        return parsed

    for entry in sorted(mcp_dir.iterdir(), key=lambda p: p.name):
        if entry.name.startswith(".") or entry.name in IGNORED_DIRS or entry.name in IGNORED_FILES:
            continue
        if entry.is_symlink():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=f"mcp:{entry.name}",
                    message="Symlinks are not allowed under mcp/",
                    path=entry,
                )
            )
            continue
        if entry.is_file() and entry.suffix.lower() == ".json":
            if entry.name not in known_json_names:
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        component=f"mcp:{entry.name}",
                        message=(
                            f"Unexpected JSON file in mcp/ (expected one of: "
                            f"{', '.join(sorted(known_json_names))})"
                        ),
                        path=entry,
                    )
                )

    default_candidate = mcp_dir / "mcp_config.json"
    if default_candidate.is_file() and not default_candidate.is_symlink():
        loaded = _load_json_dict(default_candidate)
        if loaded is not None:
            default_path = default_candidate.resolve()
            default_cfg = loaded

    for target_name in KNOWN_TARGETS:
        candidate = mcp_dir / f"{target_name}.json"
        if candidate.is_file() and not candidate.is_symlink():
            loaded = _load_json_dict(candidate)
            if loaded is not None:
                target_cfgs[target_name] = (candidate.resolve(), loaded)

    if default_path is None and not target_cfgs:
        return None, issues

    return (
        McpBundle(
            mcp_dir=mcp_dir.resolve(),
            default_config_path=default_path,
            default_config=default_cfg,
            target_configs=target_cfgs,
        ),
        issues,
    )


def load_canonical_plugin(repo_root: Path) -> tuple[CanonicalPlugin, list[ValidationIssue]]:
    """Load all canonical components (`jjstack.json`, `skills/`, `agents/`, `rules/`, `hooks/`, `mcp/`)."""
    resolved_root = repo_root.resolve()
    config, issues = load_plugin_config_checked(resolved_root)

    skills, s_issues = discover_skills(resolved_root / config.skills_dir)
    issues.extend(s_issues)

    agents, a_issues = discover_agents(resolved_root / config.agents_dir)
    issues.extend(a_issues)

    rules, r_issues = discover_rules(resolved_root / config.rules_dir)
    issues.extend(r_issues)

    hooks, h_issues = discover_hooks(resolved_root / config.hooks_dir)
    issues.extend(h_issues)

    mcp, m_issues = discover_mcp(resolved_root / config.mcp_dir)
    issues.extend(m_issues)

    return (
        CanonicalPlugin(
            repo_root=resolved_root,
            config=config,
            skills=tuple(skills),
            agents=tuple(agents),
            rules=tuple(rules),
            hooks=hooks,
            mcp=mcp,
        ),
        issues,
    )


def _strip_fenced_and_inline_code(markdown: str) -> str:
    out_lines: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0

    for line in markdown.splitlines():
        match = FENCE_RE.match(line)
        if match:
            token = match.group(1)
            if not in_fence:
                in_fence = True
                fence_char = token[0]
                fence_len = len(token)
                continue
            if token[0] == fence_char and len(token) >= fence_len:
                in_fence = False
                continue
        if not in_fence:
            out_lines.append(re.sub(r"`[^`]*`", "", line))
    return "\n".join(out_lines)


def _extract_relative_links(markdown: str) -> list[str]:
    cleaned = _strip_fenced_and_inline_code(markdown)
    raw_hrefs: list[str] = []
    for match in MD_INLINE_LINK_RE.finditer(cleaned):
        raw_hrefs.append((match.group(1) or match.group(2) or "").strip())
    for match in MD_REF_LINK_RE.finditer(cleaned):
        raw_hrefs.append((match.group(1) or match.group(2) or "").strip())

    links: list[str] = []
    for href in raw_hrefs:
        if not href or href.startswith("#") or href.startswith("//"):
            continue
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", href):
            continue
        href_path = href.split("#", 1)[0].split("?", 1)[0]
        if href_path:
            links.append(unquote(href_path))
    return links


def _is_script_candidate(path: Path) -> bool:
    if path.suffix.lower() in {".sh", ".bash", ".zsh", ".py", ".rb", ".pl", ".js", ".ts"}:
        return True
    try:
        with path.open("rb") as fh:
            return fh.read(2) == b"#!"
    except OSError:
        return False


def _validate_https_url(
    value: Any,
    field_name: str,
    issues: list[ValidationIssue],
    config_path: Path,
    *,
    allow_object: bool = False,
) -> None:
    if value is None:
        return
    if isinstance(value, str):
        if not value.startswith("https://"):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component="config",
                    message=f"'{field_name}' must be a non-empty https:// URL (got {value!r})",
                    path=config_path,
                )
            )
    elif allow_object and isinstance(value, dict):
        url = value.get("url")
        if url is not None and (not isinstance(url, str) or not url.startswith("https://")):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component="config",
                    message=f"'{field_name}.url' must be a non-empty https:// URL",
                    path=config_path,
                )
            )
    else:
        expected = "an https:// URL string or object" if allow_object else "an https:// URL string"
        issues.append(
            ValidationIssue(
                severity="error",
                component="config",
                message=f"'{field_name}' must be {expected}",
                path=config_path,
            )
        )


def _validate_targets_field(
    raw_targets: Any,
    component: str,
    path: Path,
    issues: list[ValidationIssue],
) -> None:
    if raw_targets is None:
        return
    if not isinstance(raw_targets, list) or not raw_targets:
        issues.append(
            ValidationIssue(
                severity="error",
                component=component,
                message="Frontmatter 'targets' must be a non-empty list of target names",
                path=path,
            )
        )
        return
    for t in raw_targets:
        if str(t) not in KNOWN_TARGETS:
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=component,
                    message=(
                        f"Unknown target {t!r} in frontmatter 'targets' "
                        f"(known: {', '.join(KNOWN_TARGETS)})"
                    ),
                    path=path,
                )
            )


def _validate_override_blocks(
    fm: dict[str, Any],
    component: str,
    path: Path,
    issues: list[ValidationIssue],
) -> None:
    for target_name in KNOWN_TARGETS:
        override = fm.get(target_name)
        if override is not None and not isinstance(override, dict):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=component,
                    message=f"Frontmatter '{target_name}' overrides must be a YAML mapping",
                    path=path,
                )
            )


def _validate_name_and_description(
    fm: dict[str, Any],
    *,
    expected_slug: str,
    slug_label: str,
    component: str,
    path: Path,
    issues: list[ValidationIssue],
    context_prefix: str = "",
    check_desc_length: bool = True,
) -> str | None:
    prefix = f"{context_prefix} " if context_prefix else ""

    raw_name = fm.get("name")
    valid_name: str | None = None
    if not isinstance(raw_name, str) or not raw_name.strip():
        issues.append(
            ValidationIssue(
                severity="error",
                component=component,
                message=f"{prefix}Frontmatter is missing required string field 'name'",
                path=path,
            )
        )
    else:
        if raw_name != raw_name.strip():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=component,
                    message=f"{prefix}Frontmatter 'name' ({raw_name!r}) must not have leading/trailing whitespace",
                    path=path,
                )
            )
        name = raw_name.strip()
        if not SLUG_RE.match(name):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=component,
                    message=f"{prefix}Frontmatter 'name' ({name!r}) must be lowercase and hyphenated",
                    path=path,
                )
            )
        if name != expected_slug:
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=component,
                    message=f"{prefix}Frontmatter 'name' ({name!r}) must match {slug_label} ({expected_slug!r})",
                    path=path,
                )
            )
        valid_name = name

    raw_desc = fm.get("description")
    if not isinstance(raw_desc, str) or not raw_desc.strip():
        issues.append(
            ValidationIssue(
                severity="error",
                component=component,
                message=f"{prefix}Frontmatter is missing required string field 'description'",
                path=path,
            )
        )
    elif check_desc_length:
        desc = raw_desc.strip()
        if len(desc) < 20:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    component=component,
                    message=f"{prefix}Frontmatter 'description' is very short (< 20 chars); explain what and when",
                    path=path,
                )
            )
        elif len(desc) > 1024:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    component=component,
                    message=f"{prefix}Frontmatter 'description' is long ({len(desc)} chars); keep concise",
                    path=path,
                )
            )

    return valid_name


def _validate_plugin_config(config: PluginConfig, repo_root: Path) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    config_path = repo_root / "jjstack.json"

    if not SLUG_RE.match(config.name):
        issues.append(
            ValidationIssue(
                severity="error",
                component="config",
                message=(
                    f"Plugin name {config.name!r} must be lowercase and hyphenated "
                    "(matching ^[a-z0-9]+(?:-[a-z0-9]+)*$)"
                ),
                path=config_path,
            )
        )

    for t in config.default_targets:
        if t not in KNOWN_TARGETS:
            issues.append(
                ValidationIssue(
                    severity="error",
                    component="config",
                    message=f"Unknown target {t!r} in default_targets (known: {', '.join(KNOWN_TARGETS)})",
                    path=config_path,
                )
            )

    if config.logo:
        logo_path = (repo_root / config.logo).resolve()
        if not _is_within(logo_path, repo_root):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component="config",
                    message=f"Logo path {config.logo!r} must stay within the repository",
                    path=config_path,
                )
            )
        elif not logo_path.is_file():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component="config",
                    message=f"Configured logo file not found: {config.logo}",
                    path=config_path,
                )
            )
        elif logo_path.suffix.lower() not in LOGO_EXTENSIONS:
            issues.append(
                ValidationIssue(
                    severity="error",
                    component="config",
                    message=(
                        f"Logo {config.logo!r} must have one of extensions: "
                        f"{', '.join(sorted(LOGO_EXTENSIONS))}"
                    ),
                    path=config_path,
                )
            )

    _validate_https_url(config.homepage, "homepage", issues, config_path, allow_object=False)
    _validate_https_url(config.repository, "repository", issues, config_path, allow_object=True)
    if config.author is not None:
        if isinstance(config.author, dict):
            _validate_https_url(config.author, "author", issues, config_path, allow_object=True)
        elif not isinstance(config.author, str) or not config.author.strip():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component="config",
                    message="'author' must be a non-empty string or object",
                    path=config_path,
                )
            )

    return issues


def _validate_markdown_links(
    markdown: str,
    *,
    source_file: Path,
    boundary_root: Path,
    component: str,
    issues: list[ValidationIssue],
) -> None:
    for link in _extract_relative_links(markdown):
        resolved = (source_file.parent / link).resolve()
        try:
            resolved.relative_to(boundary_root)
        except ValueError:
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=component,
                    message=f"Relative link {link!r} escapes the skill directory",
                    path=source_file,
                )
            )
            continue
        if not resolved.exists():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=component,
                    message=f"Broken relative link {link!r} (target does not exist)",
                    path=source_file,
                )
            )


def _validate_skills(skills: tuple[Skill, ...]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    seen_names: dict[str, Path] = {}

    for skill in skills:
        comp = f"skill:{skill.slug}"
        fm = skill.frontmatter

        if not SLUG_RE.match(skill.slug):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=comp,
                    message=f"Directory name {skill.slug!r} must be lowercase and hyphenated",
                    path=skill.path,
                )
            )

        valid_name = _validate_name_and_description(
            fm,
            expected_slug=skill.slug,
            slug_label="directory name",
            component=comp,
            path=skill.skill_md_path,
            issues=issues,
        )
        if valid_name:
            if valid_name in seen_names:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        component=comp,
                        message=f"Duplicate skill name {valid_name!r} (also defined at {seen_names[valid_name]})",
                        path=skill.skill_md_path,
                    )
                )
            else:
                seen_names[valid_name] = skill.skill_md_path

        _validate_targets_field(fm.get("targets"), comp, skill.skill_md_path, issues)
        _validate_override_blocks(fm, comp, skill.skill_md_path, issues)

        # Validate effective `agy` frontmatter when overrides are present
        if skill.supports_target("agy") and skill.target_overrides("agy"):
            eff = merge_target_frontmatter(fm, skill.target_overrides("agy"), AGY_SKILL_FRONTMATTER_KEYS)
            _validate_name_and_description(
                eff,
                expected_slug=skill.slug,
                slug_label="directory name",
                component=comp,
                path=skill.skill_md_path,
                issues=issues,
                context_prefix="[agy override]",
            )

        if not skill.body.strip():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=comp,
                    message="SKILL.md must include instruction content after the frontmatter",
                    path=skill.skill_md_path,
                )
            )

        # Reject symlinks inside skill directory and check links in SKILL.md + nested markdown docs
        _validate_markdown_links(
            skill.body,
            source_file=skill.skill_md_path,
            boundary_root=skill.path,
            component=comp,
            issues=issues,
        )

        for dirpath, dirnames, filenames in os.walk(skill.path, followlinks=False):
            cur = Path(dirpath)
            kept_dirs: list[str] = []
            for dname in sorted(dirnames):
                if dname.startswith(".") or dname in IGNORED_DIRS:
                    continue
                dpath = cur / dname
                if dpath.is_symlink():
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            component=comp,
                            message=f"Symlink '{dpath.relative_to(skill.path)}' is not allowed inside a skill",
                            path=dpath,
                        )
                    )
                else:
                    kept_dirs.append(dname)
            dirnames[:] = kept_dirs

            for fname in sorted(filenames):
                if fname in IGNORED_FILES:
                    continue
                fpath = cur / fname
                if fpath.is_symlink():
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            component=comp,
                            message=f"Symlink '{fpath.relative_to(skill.path)}' is not allowed inside a skill",
                            path=fpath,
                        )
                    )
                    continue
                if fpath != skill.skill_md_path and fpath.suffix.lower() == ".md":
                    _validate_markdown_links(
                        fpath.read_text(encoding="utf-8"),
                        source_file=fpath,
                        boundary_root=skill.path,
                        component=comp,
                        issues=issues,
                    )

        scripts_dir = skill.path / "scripts"
        if scripts_dir.is_dir() and not scripts_dir.is_symlink():
            for script_file in sorted(scripts_dir.rglob("*")):
                if script_file.is_symlink() or not script_file.is_file() or script_file.name in IGNORED_FILES:
                    continue
                if "__pycache__" in script_file.parts:
                    continue
                if _is_script_candidate(script_file) and not os.access(script_file, os.X_OK):
                    issues.append(
                        ValidationIssue(
                            severity="warning",
                            component=comp,
                            message=(
                                f"Script '{script_file.relative_to(skill.path)}' is not executable "
                                "(run `chmod +x`)"
                            ),
                            path=script_file,
                        )
                    )

    return issues


def _validate_agents(agents: tuple[AgentDef, ...]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    seen_names: dict[str, Path] = {}

    for agent in agents:
        comp = f"agent:{agent.slug}"
        fm = agent.frontmatter

        if not SLUG_RE.match(agent.slug):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=comp,
                    message=f"Filename stem {agent.slug!r} must be lowercase and hyphenated",
                    path=agent.path,
                )
            )

        valid_name = _validate_name_and_description(
            fm,
            expected_slug=agent.slug,
            slug_label="filename",
            component=comp,
            path=agent.path,
            issues=issues,
            check_desc_length=False,
        )
        if valid_name:
            if valid_name in seen_names:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        component=comp,
                        message=f"Duplicate agent name {valid_name!r}",
                        path=agent.path,
                    )
                )
            else:
                seen_names[valid_name] = agent.path

        _validate_targets_field(fm.get("targets"), comp, agent.path, issues)
        _validate_override_blocks(fm, comp, agent.path, issues)

        if agent.supports_target("agy"):
            eff = merge_target_frontmatter(fm, agent.target_overrides("agy"), AGY_AGENT_FRONTMATTER_KEYS)
            if agent.target_overrides("agy"):
                _validate_name_and_description(
                    eff,
                    expected_slug=agent.slug,
                    slug_label="filename",
                    component=comp,
                    path=agent.path,
                    issues=issues,
                    context_prefix="[agy override]",
                    check_desc_length=False,
                )
            model = eff.get("model")
            if model is not None and str(model) not in AGY_AGENT_MODELS:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        component=comp,
                        message=(
                            f"Invalid agy agent model {model!r} "
                            f"(allowed: {', '.join(sorted(AGY_AGENT_MODELS))})"
                        ),
                        path=agent.path,
                    )
                )
            policy = eff.get("commandExecutionPolicy")
            if policy is not None and str(policy) not in AGY_AGENT_EXEC_POLICIES:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        component=comp,
                        message=(
                            f"Invalid commandExecutionPolicy {policy!r} "
                            f"(allowed: {', '.join(sorted(AGY_AGENT_EXEC_POLICIES))})"
                        ),
                        path=agent.path,
                    )
                )
            tools = eff.get("tools")
            if tools is not None and (not isinstance(tools, list) or not all(isinstance(t, str) for t in tools)):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        component=comp,
                        message="Frontmatter 'tools' must be a list of tool name strings",
                        path=agent.path,
                    )
                )
            for bool_key in ("subagent", "mainAgent"):
                if bool_key in eff and not isinstance(eff[bool_key], bool):
                    issues.append(
                        ValidationIssue(
                            severity="error",
                            component=comp,
                            message=f"Frontmatter '{bool_key}' must be a boolean",
                            path=agent.path,
                        )
                    )

        if not agent.body.strip():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=comp,
                    message="Agent file must include system prompt instructions after the frontmatter",
                    path=agent.path,
                )
            )

    return issues


def _validate_rules(rules: tuple[RuleFile, ...]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    for rule in rules:
        comp = f"rule:{rule.filename}"
        fm = rule.frontmatter or {}

        if rule.frontmatter is not None:
            _validate_targets_field(fm.get("targets"), comp, rule.path, issues)
            _validate_override_blocks(fm, comp, rule.path, issues)

        if not rule.body.strip():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=comp,
                    message="Rule file must not be empty",
                    path=rule.path,
                )
            )

        size_bytes = len(rule.raw_content.encode("utf-8"))
        if size_bytes > AGY_RULE_MAX_BYTES:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    component=comp,
                    message=(
                        f"Rule file is {size_bytes} bytes, exceeding Antigravity's "
                        f"{AGY_RULE_MAX_BYTES}-byte per-file limit"
                    ),
                    path=rule.path,
                )
            )

        if rule.supports_target("agy") and rule.filename not in AGY_STANDALONE_RULE_NAMES:
            eff = merge_target_frontmatter(fm, rule.target_overrides("agy"), AGY_RULE_FRONTMATTER_KEYS)
            trigger = eff.get("trigger")
            if not isinstance(trigger, str) or trigger not in AGY_RULE_TRIGGERS:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        component=comp,
                        message=(
                            f"Non-AGENTS.md Antigravity rule requires valid 'trigger' frontmatter "
                            f"(allowed: {', '.join(sorted(AGY_RULE_TRIGGERS))})"
                        ),
                        path=rule.path,
                    )
                )
            elif trigger == "glob":
                globs = eff.get("globs")
                valid_globs = (isinstance(globs, str) and bool(globs.strip())) or (
                    isinstance(globs, list)
                    and len(globs) > 0
                    and all(isinstance(g, str) and g.strip() for g in globs)
                )
                if not valid_globs:
                    issues.append(
                        ValidationIssue(
                            severity="warning",
                            component=comp,
                            message="Rule with trigger 'glob' should define a non-empty 'globs' pattern or list",
                            path=rule.path,
                        )
                    )
            elif trigger == "model_decision":
                desc = eff.get("description")
                if not isinstance(desc, str) or not desc.strip():
                    issues.append(
                        ValidationIssue(
                            severity="warning",
                            component=comp,
                            message="Rule with trigger 'model_decision' should define a non-empty 'description'",
                            path=rule.path,
                        )
                    )

    return issues


def _extract_hook_script_refs(tokens: list[str]) -> list[str]:
    """Extract `./hooks/...` or `hooks/...` script path tokens from a parsed command."""
    refs: list[str] = []
    idx = 0
    # Skip leading KEY=VALUE env assignments
    while idx < len(tokens) and ENV_ASSIGN_RE.match(tokens[idx]):
        idx += 1

    for pos, tok in enumerate(tokens[idx:]):
        if tok.startswith("./hooks/") or tok.startswith("hooks/"):
            refs.append(tok)
            continue
        # Only inspect subsequent tokens if command starts with an interpreter or mentions hooks/
        if pos == 0 and Path(tok).name not in SCRIPT_INTERPRETERS:
            # Still check remaining tokens in case a wrapper passes `./hooks/...` as an argument
            continue
    return refs


def _validate_hook_handler(
    handler: Any,
    comp: str,
    cfg_path: Path,
    hooks_dir: Path,
    issues: list[ValidationIssue],
) -> None:
    if not isinstance(handler, dict):
        issues.append(
            ValidationIssue(
                severity="error",
                component=comp,
                message="Hook handler must be a JSON object",
                path=cfg_path,
            )
        )
        return

    h_type = handler.get("type", "command")
    if h_type != "command":
        issues.append(
            ValidationIssue(
                severity="error",
                component=comp,
                message=f"Unsupported hook handler type {h_type!r} (only 'command' is supported)",
                path=cfg_path,
            )
        )

    command = handler.get("command")
    if not isinstance(command, str) or not command.strip():
        issues.append(
            ValidationIssue(
                severity="error",
                component=comp,
                message="Hook handler is missing required non-empty 'command' string",
                path=cfg_path,
            )
        )
        return

    timeout = handler.get("timeout")
    if timeout is not None and (not isinstance(timeout, int) or isinstance(timeout, bool) or timeout <= 0):
        issues.append(
            ValidationIssue(
                severity="error",
                component=comp,
                message="Hook handler 'timeout' must be a positive integer",
                path=cfg_path,
            )
        )

    try:
        tokens = shlex.split(command)
    except ValueError as exc:
        issues.append(
            ValidationIssue(
                severity="error",
                component=comp,
                message=f"Hook command has invalid shell quoting ({exc}): {command!r}",
                path=cfg_path,
            )
        )
        return

    for ref in _extract_hook_script_refs(tokens):
        rel = ref[len("./hooks/") :] if ref.startswith("./hooks/") else ref[len("hooks/") :]
        script_path = (hooks_dir / rel).resolve()
        try:
            script_path.relative_to(hooks_dir)
        except ValueError:
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=comp,
                    message=f"Hook command script {ref!r} escapes hooks/",
                    path=cfg_path,
                )
            )
            continue
        if not script_path.is_file():
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=comp,
                    message=f"Hook command script {ref!r} does not exist under hooks/",
                    path=cfg_path,
                )
            )
        elif not os.access(script_path, os.X_OK):
            issues.append(
                ValidationIssue(
                    severity="warning",
                    component=comp,
                    message=f"Hook script {ref!r} is not executable (run `chmod +x`)",
                    path=script_path,
                )
            )


def _validate_agy_hooks_config(
    cfg_path: Path,
    cfg: dict[str, Any],
    hooks_dir: Path,
    issues: list[ValidationIssue],
) -> None:
    for hook_name, hook_def in cfg.items():
        comp = f"hook:{hook_name}"
        if not isinstance(hook_def, dict):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=comp,
                    message="Hook definition must be a JSON object",
                    path=cfg_path,
                )
            )
            continue

        if "enabled" in hook_def and not isinstance(hook_def["enabled"], bool):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=comp,
                    message="'enabled' must be a boolean",
                    path=cfg_path,
                )
            )

        found_event = False
        for key, value in hook_def.items():
            if key == "enabled":
                continue
            if key not in AGY_ALL_HOOK_EVENTS:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        component=comp,
                        message=(
                            f"Unknown Antigravity hook event {key!r} "
                            f"(allowed: {', '.join(sorted(AGY_ALL_HOOK_EVENTS))})"
                        ),
                        path=cfg_path,
                    )
                )
                continue
            found_event = True
            if not isinstance(value, list):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        component=comp,
                        message=f"Event '{key}' must be a JSON array",
                        path=cfg_path,
                    )
                )
                continue

            if key in AGY_GROUPED_HOOK_EVENTS:
                for group in value:
                    if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                        issues.append(
                            ValidationIssue(
                                severity="error",
                                component=comp,
                                message=f"Event '{key}' entries must be objects with 'matcher' and 'hooks' array",
                                path=cfg_path,
                            )
                        )
                        continue
                    matcher = group.get("matcher")
                    if matcher is not None:
                        if not isinstance(matcher, str):
                            issues.append(
                                ValidationIssue(
                                    severity="error",
                                    component=comp,
                                    message=f"Event '{key}' matcher must be a string",
                                    path=cfg_path,
                                )
                            )
                        elif matcher not in ("", "*"):
                            try:
                                re.compile(matcher)
                            except re.error as exc:
                                issues.append(
                                    ValidationIssue(
                                        severity="error",
                                        component=comp,
                                        message=f"Event '{key}' has invalid regex matcher {matcher!r}: {exc}",
                                        path=cfg_path,
                                    )
                                )
                    if len(group["hooks"]) == 0:
                        issues.append(
                            ValidationIssue(
                                severity="warning",
                                component=comp,
                                message=f"Event '{key}' group has an empty 'hooks' array",
                                path=cfg_path,
                            )
                        )
                    for handler in group["hooks"]:
                        _validate_hook_handler(handler, comp, cfg_path, hooks_dir, issues)
            else:
                for handler in value:
                    _validate_hook_handler(handler, comp, cfg_path, hooks_dir, issues)

        if not found_event:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    component=comp,
                    message="Hook defines no lifecycle event handlers",
                    path=cfg_path,
                )
            )


def _validate_hooks(hooks: HooksBundle | None) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if hooks is None:
        return issues

    # Validate both default hooks.json (when present) and agy.json (when present)
    validated_paths: set[Path] = set()
    if hooks.default_config_path is not None and hooks.default_config is not None:
        validated_paths.add(hooks.default_config_path)
        _validate_agy_hooks_config(hooks.default_config_path, hooks.default_config, hooks.hooks_dir, issues)

    if "agy" in hooks.target_configs:
        agy_path, agy_cfg = hooks.target_configs["agy"]
        if agy_path not in validated_paths:
            _validate_agy_hooks_config(agy_path, agy_cfg, hooks.hooks_dir, issues)

    return issues


def _validate_mcp_config(
    cfg_path: Path,
    cfg: dict[str, Any],
    issues: list[ValidationIssue],
) -> None:
    servers = cfg.get("mcpServers")
    if not isinstance(servers, dict):
        issues.append(
            ValidationIssue(
                severity="error",
                component=f"mcp:{cfg_path.name}",
                message="MCP config must contain an 'mcpServers' object",
                path=cfg_path,
            )
        )
        return

    for server_name, server_def in servers.items():
        comp = f"mcp:{server_name}"
        if not isinstance(server_def, dict):
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=comp,
                    message="MCP server definition must be a JSON object",
                    path=cfg_path,
                )
            )
            continue

        command = server_def.get("command")
        url = server_def.get("url") or server_def.get("serverUrl")
        if command is None and url is None:
            issues.append(
                ValidationIssue(
                    severity="error",
                    component=comp,
                    message="MCP server must define either 'command' (stdio) or 'url' (Streamable HTTP)",
                    path=cfg_path,
                )
            )
            continue

        if command is not None:
            if not isinstance(command, str) or not command.strip():
                issues.append(
                    ValidationIssue(
                        severity="error",
                        component=comp,
                        message="MCP server 'command' must be a non-empty string",
                        path=cfg_path,
                    )
                )
            args = server_def.get("args")
            if args is not None and (not isinstance(args, list) or not all(isinstance(a, str) for a in args)):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        component=comp,
                        message="MCP server 'args' must be an array of strings",
                        path=cfg_path,
                    )
                )
            env = server_def.get("env")
            if env is not None and (
                not isinstance(env, dict)
                or not all(isinstance(k, str) and isinstance(v, str) for k, v in env.items())
            ):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        component=comp,
                        message="MCP server 'env' must be an object of string values",
                        path=cfg_path,
                    )
                )

        if url is not None:
            if not isinstance(url, str) or not (url.startswith("https://") or url.startswith("http://")):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        component=comp,
                        message=f"MCP server 'url' must be an http(s):// URL (got {url!r})",
                        path=cfg_path,
                    )
                )


def _validate_mcp(mcp: McpBundle | None) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if mcp is None:
        return issues

    validated_paths: set[Path] = set()
    if mcp.default_config_path is not None and mcp.default_config is not None:
        validated_paths.add(mcp.default_config_path)
        _validate_mcp_config(mcp.default_config_path, mcp.default_config, issues)

    for target_path, target_cfg in mcp.target_configs.values():
        if target_path not in validated_paths:
            validated_paths.add(target_path)
            _validate_mcp_config(target_path, target_cfg, issues)

    return issues


def validate_plugin(plugin: CanonicalPlugin) -> list[ValidationIssue]:
    """Validate canonical plugin config, skills, subagents, rules, hooks, and MCP servers."""
    issues: list[ValidationIssue] = []
    issues.extend(_validate_plugin_config(plugin.config, plugin.repo_root))
    issues.extend(_validate_skills(plugin.skills))
    issues.extend(_validate_agents(plugin.agents))
    issues.extend(_validate_rules(plugin.rules))
    issues.extend(_validate_hooks(plugin.hooks))
    issues.extend(_validate_mcp(plugin.mcp))
    return issues
