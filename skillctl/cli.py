"""Command-line interface for validating, scaffolding, generating, and installing target trees."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Sequence

from .frontmatter import render_skill_markdown
from .loader import SLUG_RE, load_canonical_plugin, load_plugin_config_checked, validate_plugin
from .model import KNOWN_TARGETS, TreeDiff, ValidationIssue
from .targets import TARGETS, TargetGenerator, get_target


def default_repo_root() -> Path:
    package_parent = Path(__file__).resolve().parent.parent
    if (package_parent / "jjstack.json").exists() or (package_parent / "skills").is_dir():
        return package_parent
    return Path.cwd().resolve()


def _parse_csv(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [part.strip() for part in raw.split(",") if part.strip()]


def _print_issues(issues: list[ValidationIssue], repo_root: Path) -> None:
    for issue in issues:
        stream = sys.stderr if issue.severity == "error" else sys.stdout
        print(issue.format(repo_root), file=stream)


def _has_failures(issues: list[ValidationIssue], *, strict: bool) -> bool:
    if strict:
        return len(issues) > 0
    return any(i.severity == "error" for i in issues)


def _print_diff(target_name: str, plugin_root: Path, diff: TreeDiff, repo_root: Path) -> None:
    try:
        rel_root = plugin_root.relative_to(repo_root)
    except ValueError:
        rel_root = plugin_root
    print(f"Target '{target_name}' ({rel_root}) is out of date:", file=sys.stderr)
    for rel in diff.added:
        print(f"  + {rel}", file=sys.stderr)
    for rel in diff.removed:
        print(f"  - {rel}", file=sys.stderr)
    for rel in diff.modified:
        print(f"  ~ {rel}", file=sys.stderr)
    for rel in diff.mode_changed:
        print(f"  m {rel} (executable bit changed)", file=sys.stderr)


def _resolve_generators(
    raw_target: str | None,
    default_targets: tuple[str, ...],
    *,
    action: str,
) -> tuple[list[TargetGenerator], int]:
    """Resolve and pre-validate all requested targets before running any mutation."""
    if raw_target is not None:
        target_names = _parse_csv(raw_target)
        if not target_names:
            print("Error: --target must specify at least one target name.", file=sys.stderr)
            return [], 2
    else:
        target_names = list(default_targets)
        if not target_names:
            print("Error: no targets specified and jjstack.json default_targets is empty.", file=sys.stderr)
            return [], 1

    generators: list[TargetGenerator] = []
    seen: set[str] = set()
    for target_name in target_names:
        if target_name in seen:
            continue
        seen.add(target_name)
        try:
            gen = get_target(target_name)
        except KeyError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return [], 2
        if not gen.implemented:
            print(
                f"Error [{target_name}]: Target '{target_name}' {action} is not implemented yet. "
                "Use `--target agy` for now.",
                file=sys.stderr,
            )
            return [], 1
        generators.append(gen)

    return generators, 0


def cmd_list(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).expanduser().resolve()
    plugin, issues = load_canonical_plugin(repo_root)

    if args.target and args.target not in TARGETS:
        print(f"Error: unknown target {args.target!r}", file=sys.stderr)
        return 2

    skills = [s for s in plugin.skills if not args.target or s.supports_target(args.target)]
    agents = [a for a in plugin.agents if not args.target or a.supports_target(args.target)]
    rules = [r for r in plugin.rules if not args.target or r.supports_target(args.target)]
    hooks_entry = (
        plugin.hooks.config_for_target(args.target or "agy") if plugin.hooks is not None else None
    )
    hook_names = sorted(hooks_entry[1].keys()) if hooks_entry else []
    mcp_entry = (
        plugin.mcp.config_for_target(args.target or "agy") if plugin.mcp is not None else None
    )
    mcp_servers = (
        mcp_entry[1].get("mcpServers", {})
        if mcp_entry and isinstance(mcp_entry[1].get("mcpServers"), dict)
        else {}
    )
    mcp_names = sorted(mcp_servers.keys())

    if args.json:
        payload: dict[str, object] = {
            "name": plugin.config.name,
            "version": plugin.config.version,
            "skills": [
                {
                    "slug": s.slug,
                    "description": s.description or "",
                    "targets": s.targets or list(KNOWN_TARGETS),
                    "subdirs": s.subdirs(),
                }
                for s in skills
            ],
            "agents": [
                {
                    "slug": a.slug,
                    "description": a.description or "",
                    "targets": a.targets or list(KNOWN_TARGETS),
                }
                for a in agents
            ],
            "rules": [
                {
                    "filename": r.filename,
                    "targets": r.targets or list(KNOWN_TARGETS),
                }
                for r in rules
            ],
            "hooks": hook_names,
            "mcpServers": mcp_names,
        }
        if issues:
            payload["issues"] = [i.format(repo_root) for i in issues]
        print(json.dumps(payload, indent=2))
        return 1 if issues else 0

    print(
        f"Plugin: {plugin.config.name} v{plugin.config.version} "
        f"(skills: {len(skills)}, agents: {len(agents)}, rules: {len(rules)}, "
        f"hooks: {len(hook_names)}, mcp: {len(mcp_names)})"
    )
    if skills:
        print("\nSkills:")
        for skill in skills:
            targets_str = ", ".join(skill.targets) if skill.targets else "all"
            subdirs = skill.subdirs()
            extras = f" [{', '.join(subdirs)}]" if subdirs else ""
            print(f"  - {skill.slug} (targets: {targets_str}){extras}")
    if agents:
        print("\nSubagents:")
        for agent in agents:
            targets_str = ", ".join(agent.targets) if agent.targets else "all"
            print(f"  - {agent.slug} (targets: {targets_str})")
    if rules:
        print("\nRules:")
        for rule in rules:
            targets_str = ", ".join(rule.targets) if rule.targets else "all"
            print(f"  - {rule.filename} (targets: {targets_str})")
    if hook_names:
        print("\nHooks:")
        for hname in hook_names:
            hook_val = hooks_entry[1].get(hname) if hooks_entry else None
            if isinstance(hook_val, dict):
                enabled = hook_val.get("enabled", True)
                state = "enabled" if enabled else "disabled"
            else:
                state = "invalid"
            print(f"  - {hname} ({state})")
    if mcp_names:
        print("\nMCP Servers:")
        for mname in mcp_names:
            mval = mcp_servers.get(mname)
            detail = ""
            if isinstance(mval, dict):
                if "url" in mval or "serverUrl" in mval:
                    detail = f" ({mval.get('url') or mval.get('serverUrl')})"
                elif "command" in mval:
                    detail = f" (stdio: {mval['command']})"
            print(f"  - {mname}{detail}")

    if issues:
        print("")
        _print_issues(issues, repo_root)
        return 1
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).expanduser().resolve()
    plugin, issues = load_canonical_plugin(repo_root)
    issues.extend(validate_plugin(plugin))

    if issues:
        _print_issues(issues, repo_root)

    errors = sum(1 for i in issues if i.severity == "error")
    warnings = sum(1 for i in issues if i.severity == "warning")

    if _has_failures(issues, strict=args.strict):
        print(
            f"Validation failed: {errors} error(s), {warnings} warning(s).",
            file=sys.stderr,
        )
        return 1

    print(
        f"Canonical validation passed: {len(plugin.skills)} skill(s), "
        f"{len(plugin.agents)} agent(s), {len(plugin.rules)} rule(s) ({warnings} warning(s))."
    )

    if args.agy_cli:
        targets_root = (repo_root / plugin.config.targets_dir).resolve()
        agy_gen = get_target("agy")
        agy_dir = agy_gen.plugin_output_dir(plugin, targets_root)
        if not agy_dir.is_dir():
            print(
                f"Error: generated agy plugin tree not found at {agy_dir}. Run `./bin/skillctl generate` first.",
                file=sys.stderr,
            )
            return 1

        # Ensure committed tree is not stale before running agy plugin validate
        _, diff = agy_gen.generate(plugin, targets_root, check=True)
        if not diff.is_clean:
            _print_diff("agy", agy_dir, diff, repo_root)
            print("Run `./bin/skillctl generate` before validating with `agy`.", file=sys.stderr)
            return 1

        agy_bin = shutil.which("agy")
        if not agy_bin:
            print("Error: --agy-cli requested, but 'agy' was not found on PATH.", file=sys.stderr)
            return 1
        cmd = [agy_bin, "plugin", "validate"]
        if args.strict:
            cmd.append("--strict")
        cmd.append(str(agy_dir))
        proc = subprocess.run(cmd, check=False)
        if proc.returncode != 0:
            return proc.returncode

    if args.claude_cli:
        targets_root = (repo_root / plugin.config.targets_dir).resolve()
        cc_gen = get_target("claude-code")
        cc_dir = cc_gen.plugin_output_dir(plugin, targets_root)
        if not cc_dir.is_dir():
            print(
                f"Error: generated claude-code plugin tree not found at {cc_dir}. "
                "Run `./bin/skillctl generate --target claude-code` first.",
                file=sys.stderr,
            )
            return 1

        _, diff = cc_gen.generate(plugin, targets_root, check=True)
        if not diff.is_clean:
            _print_diff("claude-code", cc_dir, diff, repo_root)
            print("Run `./bin/skillctl generate --target claude-code` before validating with `claude`.", file=sys.stderr)
            return 1

        claude_bin = shutil.which("claude")
        if not claude_bin:
            print("Error: --claude-cli requested, but 'claude' was not found on PATH.", file=sys.stderr)
            return 1

        marketplace_file = repo_root / ".claude-plugin" / "marketplace.json"
        for validate_target in (cc_dir, marketplace_file):
            cmd = [claude_bin, "plugin", "validate"]
            if args.strict:
                cmd.append("--strict")
            cmd.append(str(validate_target))
            proc = subprocess.run(cmd, check=False)
            if proc.returncode != 0:
                return proc.returncode

    return 0


def cmd_generate(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).expanduser().resolve()
    plugin, issues = load_canonical_plugin(repo_root)
    issues.extend(validate_plugin(plugin))

    if issues:
        _print_issues(issues, repo_root)
    if _has_failures(issues, strict=args.strict):
        print("Generation aborted due to validation errors.", file=sys.stderr)
        return 1

    generators, err_code = _resolve_generators(
        args.target,
        plugin.config.default_targets,
        action="generation",
    )
    if err_code:
        return err_code

    targets_root = (
        Path(args.out).expanduser().resolve()
        if args.out
        else (repo_root / plugin.config.targets_dir).resolve()
    )

    any_drift = False
    for generator in generators:
        try:
            result, diff = generator.generate(plugin, targets_root, check=args.check)
        except (NotImplementedError, ValueError) as exc:
            print(f"Error [{generator.name}]: {exc}", file=sys.stderr)
            return 1

        if args.check:
            if diff.is_clean:
                print(f"OK [{result.target}]: {result.plugin_root} is up to date.")
            else:
                any_drift = True
                _print_diff(result.target, result.plugin_root, diff, repo_root)
        else:
            status = "unchanged" if diff.is_clean else "updated"
            print(
                f"Generated [{result.target}] ({status}) -> {result.plugin_root} "
                f"(skills: {len(result.exported_skills)}, agents: {len(result.exported_agents)}, "
                f"rules: {len(result.exported_rules)}, hooks: {result.hooks_exported}, "
                f"mcp: {result.mcp_servers_exported})"
            )

    if args.check and any_drift:
        print("Run `./bin/skillctl generate` and commit the updated target trees.", file=sys.stderr)
        return 1
    return 0


def cmd_install(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).expanduser().resolve()
    plugin, issues = load_canonical_plugin(repo_root)
    issues.extend(validate_plugin(plugin))

    if issues:
        _print_issues(issues, repo_root)
    if _has_failures(issues, strict=args.strict):
        print("Install aborted due to validation errors.", file=sys.stderr)
        return 1

    generators, err_code = _resolve_generators(
        args.target,
        plugin.config.default_targets,
        action="install",
    )
    if err_code:
        return err_code

    targets_root = (
        Path(args.out).expanduser().resolve()
        if args.out
        else (repo_root / plugin.config.targets_dir).resolve()
    )

    for generator in generators:
        try:
            if not args.dry_run and not args.no_generate:
                generator.generate(plugin, targets_root, check=False)
            cmds = generator.install_commands(plugin, targets_root)
        except (NotImplementedError, ValueError) as exc:
            print(f"Error [{generator.name}]: {exc}", file=sys.stderr)
            return 1

        for cmd in cmds:
            if args.dry_run:
                print(f"[dry-run] [{generator.name}] {shlex.join(cmd)}")
                continue

            binary = shutil.which(cmd[0])
            if not binary:
                print(
                    f"Error [{generator.name}]: required CLI {cmd[0]!r} was not found on PATH.",
                    file=sys.stderr,
                )
                return 1

            resolved_cmd = [binary, *cmd[1:]]
            print(f"Installing [{generator.name}]: {shlex.join(cmd)}")
            proc = subprocess.run(resolved_cmd, check=False)
            if proc.returncode != 0:
                return proc.returncode

    return 0


def cmd_new_skill(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).expanduser().resolve()
    config, cfg_issues = load_plugin_config_checked(repo_root)
    if cfg_issues:
        _print_issues(cfg_issues, repo_root)
        return 1

    name = args.name.strip()
    if not SLUG_RE.match(name):
        print(
            f"Error: skill name {name!r} must be lowercase and hyphenated "
            "(matching ^[a-z0-9]+(?:-[a-z0-9]+)*$)",
            file=sys.stderr,
        )
        return 2

    skills_dir = (repo_root / config.skills_dir).resolve()
    skill_dir = skills_dir / name
    if skill_dir.exists():
        print(f"Error: skill directory already exists: {skill_dir}", file=sys.stderr)
        return 1

    targets = _parse_csv(args.targets)
    for t in targets:
        if t not in KNOWN_TARGETS:
            print(f"Error: unknown target {t!r} (known: {', '.join(KNOWN_TARGETS)})", file=sys.stderr)
            return 2

    title = " ".join(part.capitalize() for part in name.split("-"))
    description = (
        args.description.strip()
        if args.description
        else f"Use this skill when the user asks to perform the {name} workflow."
    )

    frontmatter: dict[str, object] = {
        "name": name,
        "description": description,
    }
    if targets:
        frontmatter["targets"] = targets

    body_sections = [
        f"# {title}",
        "",
        "Describe the goal and prerequisites for this workflow.",
        "",
        "## Steps",
        "",
        "1. Gather the required context and verify preconditions.",
        "2. Perform the workflow steps.",
        "3. Validate the final output before finishing.",
    ]

    skill_dir.mkdir(parents=True, exist_ok=False)

    if args.with_references:
        ref_dir = skill_dir / "references"
        ref_dir.mkdir(parents=True, exist_ok=True)
        (ref_dir / "guide.md").write_text(
            f"# {title} Reference\n\nAdd bulky reference documentation here to keep SKILL.md concise.\n",
            encoding="utf-8",
        )
        body_sections.extend(
            [
                "",
                "## References",
                "",
                "- Detailed guide: [guide.md](./references/guide.md)",
            ]
        )

    if args.with_scripts:
        scripts_dir = skill_dir / "scripts"
        scripts_dir.mkdir(parents=True, exist_ok=True)
        script_path = scripts_dir / "run.sh"
        script_path.write_text(
            f'#!/usr/bin/env bash\nset -euo pipefail\n\necho "Running {name} helper"\n',
            encoding="utf-8",
        )
        mode = script_path.stat().st_mode
        os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        body_sections.extend(
            [
                "",
                "## Helper Scripts",
                "",
                "- Run helper script: [run.sh](./scripts/run.sh)",
            ]
        )

    (skill_dir / "SKILL.md").write_text(
        render_skill_markdown(frontmatter, "\n".join(body_sections)),
        encoding="utf-8",
    )
    print(f"Created skill '{name}' at {skill_dir}")
    print("Next: edit SKILL.md, then run `./bin/skillctl generate`.")
    return 0


def cmd_new_agent(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo).expanduser().resolve()
    config, cfg_issues = load_plugin_config_checked(repo_root)
    if cfg_issues:
        _print_issues(cfg_issues, repo_root)
        return 1

    name = args.name.strip()
    if not SLUG_RE.match(name):
        print(
            f"Error: agent name {name!r} must be lowercase and hyphenated "
            "(matching ^[a-z0-9]+(?:-[a-z0-9]+)*$)",
            file=sys.stderr,
        )
        return 2

    agents_dir = (repo_root / config.agents_dir).resolve()
    agents_dir.mkdir(parents=True, exist_ok=True)
    agent_path = agents_dir / f"{name}.md"
    if agent_path.exists():
        print(f"Error: agent file already exists: {agent_path}", file=sys.stderr)
        return 1

    targets = _parse_csv(args.targets)
    for t in targets:
        if t not in KNOWN_TARGETS:
            print(f"Error: unknown target {t!r} (known: {', '.join(KNOWN_TARGETS)})", file=sys.stderr)
            return 2

    title = " ".join(part.capitalize() for part in name.split("-"))
    description = (
        args.description.strip()
        if args.description
        else f"Specialized subagent for {name.replace('-', ' ')} tasks."
    )

    frontmatter: dict[str, object] = {
        "name": name,
        "description": description,
        "subagent": True,
        "model": args.model,
        "tools": ["read_file", "run_command", "send_message"],
        "commandExecutionPolicy": "sandbox",
    }
    if targets:
        frontmatter["targets"] = targets

    body = "\n".join(
        [
            f"# {title}",
            "",
            "You are a focused specialist subagent.",
            "",
            "## Responsibilities",
            "",
            "- Inspect relevant files and gather concrete evidence.",
            "- Report concise, actionable findings back to the parent agent.",
        ]
    )

    agent_path.write_text(render_skill_markdown(frontmatter, body), encoding="utf-8")
    print(f"Created subagent '{name}' at {agent_path}")
    print("Next: customize the prompt/tools, then run `./bin/skillctl generate`.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skillctl",
        description="Validate, scaffold, and generate committed Antigravity (agy) and Claude Code plugin trees.",
    )
    parser.add_argument(
        "--repo",
        default=str(default_repo_root()),
        help="Path to the jjstack repository root (default: auto-detected).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # list
    p_list = sub.add_parser("list", help="List canonical skills, subagents, rules, and hooks.")
    p_list.add_argument("--target", choices=sorted(TARGETS), help="Filter components for target.")
    p_list.add_argument("--json", action="store_true", help="Output machine-readable JSON.")
    p_list.set_defaults(func=cmd_list)

    # validate
    p_val = sub.add_parser("validate", help="Validate canonical plugin components (and optionally agy CLI).")
    p_val.add_argument("--strict", action="store_true", help="Treat warnings as errors.")
    p_val.add_argument(
        "--agy-cli",
        action="store_true",
        help="Check drift and run `agy plugin validate` against the committed targets/agy/<plugin> tree.",
    )
    p_val.add_argument(
        "--claude-cli",
        action="store_true",
        help="Check drift and run `claude plugin validate` against targets/claude-code/<plugin> and marketplace.",
    )
    p_val.set_defaults(func=cmd_validate)

    # generate
    p_gen = sub.add_parser("generate", help="Generate committed target plugin trees under targets/.")
    p_gen.add_argument(
        "--target",
        help="Target(s) to generate (comma-separated, e.g. 'agy'). Defaults to jjstack.json default_targets.",
    )
    p_gen.add_argument("--out", help="Override targets output root (default: <repo>/targets).")
    p_gen.add_argument(
        "--check",
        action="store_true",
        help="Fail with non-zero exit if committed target trees are out of date.",
    )
    p_gen.add_argument("--strict", action="store_true", help="Fail generation on validation warnings.")
    p_gen.set_defaults(func=cmd_generate)

    # install
    p_inst = sub.add_parser("install", help="Generate and install target plugin(s) via their native CLI.")
    p_inst.add_argument(
        "--target",
        help="Target(s) to install (comma-separated, e.g. 'agy'). Defaults to jjstack.json default_targets.",
    )
    p_inst.add_argument("--out", help="Override targets output root (default: <repo>/targets).")
    p_inst.add_argument("--no-generate", action="store_true", help="Skip regenerating before installing.")
    p_inst.add_argument("--dry-run", action="store_true", help="Print native install command(s) without running.")
    p_inst.add_argument("--strict", action="store_true", help="Fail on validation warnings.")
    p_inst.set_defaults(func=cmd_install)

    # new
    p_new = sub.add_parser("new", help="Scaffold a new canonical skill or subagent.")
    new_sub = p_new.add_subparsers(dest="kind", required=True)

    p_new_skill = new_sub.add_parser("skill", help="Scaffold a flat skill under skills/<name>/.")
    p_new_skill.add_argument("name", help="Skill slug (lowercase and hyphenated).")
    p_new_skill.add_argument("--description", help="Third-person description of when to use the skill.")
    p_new_skill.add_argument("--targets", help="Optional comma-separated targets (e.g. 'agy,claude-code').")
    p_new_skill.add_argument("--with-scripts", action="store_true", help="Create executable scripts/run.sh.")
    p_new_skill.add_argument("--with-references", action="store_true", help="Create references/guide.md.")
    p_new_skill.set_defaults(func=cmd_new_skill)

    p_new_agent = new_sub.add_parser("agent", help="Scaffold a subagent under agents/<name>.md.")
    p_new_agent.add_argument("name", help="Agent slug (lowercase and hyphenated).")
    p_new_agent.add_argument("--description", help="Description explaining when to delegate to this subagent.")
    p_new_agent.add_argument("--targets", help="Optional comma-separated targets (e.g. 'agy,claude-code').")
    p_new_agent.add_argument(
        "--model",
        default="inherit",
        choices=("inherit", "flash", "flash_lite", "pro"),
        help="Antigravity model tier (default: inherit).",
    )
    p_new_agent.set_defaults(func=cmd_new_agent)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
