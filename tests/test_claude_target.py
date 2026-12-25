"""Unit tests for the Claude Code committed target tree and marketplace generator."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from skillctl.frontmatter import parse_frontmatter
from skillctl.loader import load_canonical_plugin
from skillctl.targets import get_target


class ClaudeCodeGeneratorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        (self.repo / "jjstack.json").write_text(
            json.dumps(
                {
                    "name": "demo-stack",
                    "version": "0.3.0",
                    "description": "Demo plugin for Claude Code.",
                    "author": {"name": "DrCesar"},
                    "default_targets": ["agy", "claude-code"],
                }
            ),
            encoding="utf-8",
        )

        # Skill with Claude-specific frontmatter + agy-only skill
        s1 = self.repo / "skills" / "unslop"
        s1.mkdir(parents=True)
        (s1 / "SKILL.md").write_text(
            "---\n"
            "name: unslop\n"
            "description: Cut AI tells from any writing.\n"
            "disable-model-invocation: true\n"
            "agy:\n"
            "  description: Agy only desc\n"
            "---\n\n"
            "# Unslop\n",
            encoding="utf-8",
        )
        s2 = self.repo / "skills" / "agy-only"
        s2.mkdir(parents=True)
        (s2 / "SKILL.md").write_text(
            "---\nname: agy-only\ndescription: Only for Antigravity.\ntargets: [agy]\n---\n\n# Agy\n",
            encoding="utf-8",
        )

        # Agent with Antigravity model `pro` + claude-code tools override
        agents_dir = self.repo / "agents"
        agents_dir.mkdir()
        (agents_dir / "reviewer.md").write_text(
            "---\n"
            "name: reviewer\n"
            "description: Reviews code diffs.\n"
            "model: pro\n"
            "tools:\n"
            "  - read_file\n"
            "claude-code:\n"
            "  tools:\n"
            "    - Read\n"
            "    - Grep\n"
            "---\n\n"
            "# Reviewer\n",
            encoding="utf-8",
        )

        # Rules
        rules_dir = self.repo / "rules"
        rules_dir.mkdir()
        (rules_dir / "AGENTS.md").write_text("# Rules\n\nAlways isolate in worktrees.\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_generate_claude_code_plugin_and_marketplace_and_drift(self) -> None:
        plugin, issues = load_canonical_plugin(self.repo)
        self.assertEqual(issues, [])

        target = get_target("claude-code")
        self.assertTrue(target.implemented)
        targets_root = self.repo / "targets"

        # Before generating, --check reports drift including marketplace.json
        _, pre_diff = target.generate(plugin, targets_root, check=True)
        self.assertFalse(pre_diff.is_clean)
        self.assertIn(".claude-plugin/marketplace.json", pre_diff.added)

        # Generate
        result, _ = target.generate(plugin, targets_root, check=False)
        self.assertEqual(result.exported_skills, ["unslop"])
        self.assertEqual(result.skipped_skills, ["agy-only"])
        self.assertEqual(result.exported_agents, ["reviewer"])
        self.assertEqual(result.exported_rules, ["AGENTS.md"])
        self.assertEqual(result.hooks_exported, 1)

        out = targets_root / "claude-code" / "demo-stack"
        manifest = json.loads((out / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "demo-stack")
        self.assertEqual(manifest["author"], {"name": "DrCesar"})

        # Marketplace manifest at repo root
        marketplace = json.loads((self.repo / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(marketplace["name"], "demo-stack")
        self.assertEqual(marketplace["plugins"][0]["source"], "./targets/claude-code/demo-stack")

        # Skill preserves disable-model-invocation and strips agy block
        s_fm, _ = parse_frontmatter((out / "skills" / "unslop" / "SKILL.md").read_text(encoding="utf-8"))
        self.assertTrue(s_fm["disable-model-invocation"])
        self.assertNotIn("agy", s_fm)
        self.assertFalse((out / "skills" / "agy-only").exists())

        # Agent uses Claude tools and maps `pro` -> `inherit`
        a_fm, _ = parse_frontmatter((out / "agents" / "reviewer.md").read_text(encoding="utf-8"))
        self.assertEqual(a_fm["tools"], ["Read", "Grep"])
        self.assertEqual(a_fm["model"], "inherit")

        # SessionStart hook injects rules/AGENTS.md cleanly
        hooks_json = json.loads((out / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        cmd = hooks_json["hooks"]["SessionStart"][0]["hooks"][0]["command"]
        self.assertEqual(cmd, '"${CLAUDE_PLUGIN_ROOT}/hooks/inject-rules.sh"')
        inject_script = out / "hooks" / "inject-rules.sh"
        self.assertTrue(bool(inject_script.stat().st_mode & stat.S_IXUSR))

        proc = subprocess.run(
            [str(inject_script)],
            env={**os.environ, "CLAUDE_PLUGIN_ROOT": str(out)},
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Always isolate in worktrees.", proc.stdout)

        # Immediately clean on --check
        _, clean_diff = target.generate(plugin, targets_root, check=True)
        self.assertTrue(clean_diff.is_clean)

        # Mutate marketplace.json -> --check catches drift
        (self.repo / ".claude-plugin" / "marketplace.json").write_text("{}\n", encoding="utf-8")
        _, mp_diff = target.generate(plugin, targets_root, check=True)
        self.assertFalse(mp_diff.is_clean)
        self.assertIn(".claude-plugin/marketplace.json", mp_diff.modified)


if __name__ == "__main__":
    unittest.main()
