"""Unit tests for the Antigravity (agy) committed target tree generator and drift checker."""

from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from skillctl.frontmatter import parse_frontmatter
from skillctl.loader import load_canonical_plugin
from skillctl.targets import get_target


class AgyGeneratorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        (self.repo / "assets").mkdir()
        (self.repo / "assets" / "logo.svg").write_text("<svg></svg>\n", encoding="utf-8")
        (self.repo / "jjstack.json").write_text(
            json.dumps(
                {
                    "name": "demo-stack",
                    "displayName": "Demo Stack",
                    "version": "0.2.0",
                    "description": "Demo harness plugin for Antigravity.",
                    "logo": "assets/logo.svg",
                    "homepage": "https://example.com/demo-stack",
                }
            ),
            encoding="utf-8",
        )

        # Skills: one cross-target with agy override, one claude-only
        s1 = self.repo / "skills" / "shared-skill"
        s1.mkdir(parents=True)
        (s1 / "SKILL.md").write_text(
            "---\n"
            "name: shared-skill\n"
            "description: Default description for shared skill.\n"
            "targets: [agy, claude-code]\n"
            "allowed-tools:\n"
            "  - Bash\n"
            "agy:\n"
            "  description: Antigravity-tailored description for shared skill.\n"
            "claude-code:\n"
            "  context: fork\n"
            "---\n\n"
            "# Shared Skill\n\nRun [check.sh](./scripts/check.sh).\n",
            encoding="utf-8",
        )
        (s1 / "scripts").mkdir()
        s_script = s1 / "scripts" / "check.sh"
        s_script.write_text("#!/usr/bin/env bash\necho ok\n", encoding="utf-8")
        os.chmod(s_script, 0o755)
        (s1 / ".DS_Store").write_text("junk", encoding="utf-8")

        s2 = self.repo / "skills" / "claude-only"
        s2.mkdir(parents=True)
        (s2 / "SKILL.md").write_text(
            "---\nname: claude-only\ndescription: Claude Code only skill.\ntargets: [claude-code]\n---\n\n# Only CC\n",
            encoding="utf-8",
        )

        # Agents: one shared with per-target overrides + null unset, one claude-only
        agents_dir = self.repo / "agents"
        agents_dir.mkdir()
        (agents_dir / "reviewer.md").write_text(
            "---\n"
            "name: reviewer\n"
            "description: Reviews code diffs carefully.\n"
            "model: bogus-other\n"
            "tools:\n"
            "  - read_file\n"
            "agy:\n"
            "  model: null\n"
            "claude-code:\n"
            "  tools:\n"
            "    - Read\n"
            "---\n\n"
            "# Reviewer\n",
            encoding="utf-8",
        )
        (agents_dir / "cc-agent.md").write_text(
            "---\nname: cc-agent\ndescription: CC only.\ntargets: [claude-code]\n---\n\n# CC\n",
            encoding="utf-8",
        )

        # Rules: AGENTS.md + glob rule with agy override + claude-only rule
        rules_dir = self.repo / "rules"
        rules_dir.mkdir()
        (rules_dir / "AGENTS.md").write_text("# Rules\n\nBe thorough.\n", encoding="utf-8")
        (rules_dir / "python.md").write_text(
            "---\n"
            "trigger: glob\n"
            "globs: \"**/*.py\"\n"
            "description: Python coding conventions.\n"
            "agy:\n"
            "  globs: \"src/**/*.py\"\n"
            "---\n\n"
            "# Python Rules\n",
            encoding="utf-8",
        )
        (rules_dir / "cc-only.md").write_text(
            "---\ntargets: [claude-code]\n---\n\n# CC Rule\n",
            encoding="utf-8",
        )

        # Hooks: agy hook + claude-code-only hook script (should NOT leak into agy)
        hooks_dir = self.repo / "hooks"
        hooks_dir.mkdir()
        h_script = hooks_dir / "session.sh"
        h_script.write_text("#!/usr/bin/env bash\nprintf '{}'\n", encoding="utf-8")
        os.chmod(h_script, 0o755)
        cc_script = hooks_dir / "cc-only.sh"
        cc_script.write_text("#!/usr/bin/env bash\necho cc\n", encoding="utf-8")
        os.chmod(cc_script, 0o755)
        (hooks_dir / "hooks.json").write_text(
            json.dumps(
                {
                    "session-hook": {
                        "enabled": False,
                        "SessionStart": [{"type": "command", "command": "./hooks/session.sh", "timeout": 10}],
                    }
                }
            ),
            encoding="utf-8",
        )
        (hooks_dir / "claude-code.json").write_text(
            json.dumps({"hooks": {"PreToolUse": [{"command": "./hooks/cc-only.sh"}]}}),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_generate_full_plugin_tree_and_check_drift(self) -> None:
        plugin, issues = load_canonical_plugin(self.repo)
        self.assertEqual(issues, [])

        target = get_target("agy")
        targets_root = self.repo / "targets"

        # Before generating, --check reports drift and does not create targets/
        _, pre_diff = target.generate(plugin, targets_root, check=True)
        self.assertFalse(pre_diff.is_clean)
        self.assertIn("plugin.json", pre_diff.added)
        self.assertFalse(targets_root.exists())

        # Generate committed tree
        result, gen_diff = target.generate(plugin, targets_root, check=False)
        self.assertFalse(gen_diff.is_clean)
        self.assertEqual(result.exported_skills, ["shared-skill"])
        self.assertEqual(result.skipped_skills, ["claude-only"])
        self.assertEqual(result.exported_agents, ["reviewer"])
        self.assertEqual(result.skipped_agents, ["cc-agent"])
        self.assertEqual(result.exported_rules, ["AGENTS.md", "python.md"])
        self.assertEqual(result.skipped_rules, ["cc-only.md"])
        self.assertEqual(result.hooks_exported, 1)

        out = targets_root / "agy" / "demo-stack"
        manifest = json.loads((out / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "demo-stack")
        self.assertEqual(manifest["logo"], "assets/logo.svg")

        # Skill sanitized
        s_fm, _ = parse_frontmatter((out / "skills" / "shared-skill" / "SKILL.md").read_text(encoding="utf-8"))
        self.assertEqual(set(s_fm.keys()), {"name", "description"})
        self.assertEqual(s_fm["description"], "Antigravity-tailored description for shared skill.")
        self.assertFalse((out / "skills" / "shared-skill" / ".DS_Store").exists())
        self.assertFalse((out / "skills" / "claude-only").exists())

        # Agent sanitized + null override removed `model`
        a_fm, _ = parse_frontmatter((out / "agents" / "reviewer.md").read_text(encoding="utf-8"))
        self.assertNotIn("claude-code", a_fm)
        self.assertNotIn("model", a_fm)
        self.assertTrue(a_fm["subagent"])
        self.assertEqual(a_fm["tools"], ["read_file"])

        # Rules retain trigger/globs and apply agy override
        r_fm, _ = parse_frontmatter((out / "rules" / "python.md").read_text(encoding="utf-8"))
        self.assertEqual(r_fm["trigger"], "glob")
        self.assertEqual(r_fm["globs"], "src/**/*.py")
        self.assertFalse((out / "rules" / "cc-only.md").exists())

        # Hooks at plugin root; claude-code-only script excluded
        self.assertTrue((out / "hooks.json").is_file())
        self.assertTrue((out / "hooks" / "session.sh").is_file())
        self.assertFalse((out / "hooks" / "cc-only.sh").exists())

        # Clean check
        _, clean_diff = target.generate(plugin, targets_root, check=True)
        self.assertTrue(clean_diff.is_clean)

        # Mode change + broken symlink in committed dir handled cleanly without crashing
        os.chmod(out / "hooks" / "session.sh", 0o644)
        os.symlink(self.repo / "nonexistent-target", out / "dangling-link")
        _, drift = target.generate(plugin, targets_root, check=True)
        self.assertFalse(drift.is_clean)
        self.assertEqual(drift.mode_changed, ("hooks/session.sh",))
        self.assertEqual(drift.removed, ("dangling-link",))

        # Regenerating atomically restores clean tree and removes dangling symlink
        target.generate(plugin, targets_root, check=False)
        self.assertFalse((out / "dangling-link").exists())
        self.assertTrue(bool((out / "hooks" / "session.sh").stat().st_mode & stat.S_IXUSR))

    def test_empty_hooks_json_emits_no_hooks_artifacts(self) -> None:
        (self.repo / "hooks" / "hooks.json").write_text("{}\n", encoding="utf-8")
        plugin, _ = load_canonical_plugin(self.repo)
        target = get_target("agy")
        target.generate(plugin, self.repo / "targets", check=False)
        out = self.repo / "targets" / "agy" / "demo-stack"
        self.assertFalse((out / "hooks.json").exists())
        self.assertFalse((out / "hooks").exists())

    def test_mcp_config_generation_and_validation(self) -> None:
        from skillctl.loader import validate_plugin

        mcp_dir = self.repo / "mcp"
        mcp_dir.mkdir()
        (mcp_dir / "mcp_config.json").write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "vercel": {"url": "https://mcp.vercel.com"},
                    }
                }
            ),
            encoding="utf-8",
        )
        plugin, load_issues = load_canonical_plugin(self.repo)
        self.assertEqual(load_issues, [])
        self.assertEqual(validate_plugin(plugin), [])

        target = get_target("agy")
        result, _ = target.generate(plugin, self.repo / "targets", check=False)
        self.assertEqual(result.mcp_servers_exported, 1)

        out_mcp = self.repo / "targets" / "agy" / "demo-stack" / "mcp_config.json"
        self.assertTrue(out_mcp.is_file())
        parsed = json.loads(out_mcp.read_text(encoding="utf-8"))
        self.assertEqual(parsed["mcpServers"]["vercel"]["url"], "https://mcp.vercel.com")

        # Empty mcpServers omits mcp_config.json
        (mcp_dir / "mcp_config.json").write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
        plugin2, _ = load_canonical_plugin(self.repo)
        result2, _ = target.generate(plugin2, self.repo / "targets", check=False)
        self.assertEqual(result2.mcp_servers_exported, 0)
        self.assertFalse(out_mcp.exists())

    def test_claude_code_stub_raises_not_implemented(self) -> None:
        plugin, _ = load_canonical_plugin(self.repo)
        cc_target = get_target("claude-code")
        self.assertFalse(cc_target.implemented)
        with self.assertRaises(NotImplementedError):
            cc_target.generate(plugin, self.repo / "targets")


if __name__ == "__main__":
    unittest.main()
