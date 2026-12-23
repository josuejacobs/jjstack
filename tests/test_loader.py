"""Unit tests for canonical plugin discovery and validation (skills, agents, rules, hooks)."""

from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from skillctl.loader import load_canonical_plugin, validate_plugin


class LoaderValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        (self.repo / "assets").mkdir()
        (self.repo / "assets" / "logo.svg").write_text("<svg></svg>\n", encoding="utf-8")
        (self.repo / "jjstack.json").write_text(
            json.dumps(
                {
                    "name": "test-stack",
                    "version": "1.0.0",
                    "description": "Test plugin",
                    "logo": "assets/logo.svg",
                }
            ),
            encoding="utf-8",
        )
        (self.repo / "skills").mkdir()
        (self.repo / "agents").mkdir()
        (self.repo / "rules").mkdir()
        (self.repo / "hooks").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_valid_full_plugin_passes_strictly(self) -> None:
        sdir = self.repo / "skills" / "good-skill"
        sdir.mkdir()
        (sdir / "SKILL.md").write_text(
            "---\nname: good-skill\ndescription: Use this skill when running integration checks.\n---\n\n"
            "# Good Skill\n\nSee [guide](./references/guide.md), [run](./scripts/run.sh), "
            "and protocol-relative [docs](//example.com/docs).\n",
            encoding="utf-8",
        )
        (sdir / "references").mkdir()
        (sdir / "references" / "guide.md").write_text("# Guide\n\nBack to [skill](../SKILL.md).\n", encoding="utf-8")
        (sdir / "scripts").mkdir()
        s_script = sdir / "scripts" / "run.sh"
        s_script.write_text("#!/usr/bin/env bash\necho ok\n", encoding="utf-8")
        os.chmod(s_script, 0o755)

        (self.repo / "agents" / "auditor.md").write_text(
            "---\nname: auditor\ndescription: Audits code for security issues.\n"
            "subagent: true\nmodel: pro\ntools:\n  - read_file\ncommandExecutionPolicy: sandbox\n---\n\n"
            "# Auditor\n",
            encoding="utf-8",
        )
        (self.repo / "rules" / "AGENTS.md").write_text("# Rules\n\nStay focused.\n", encoding="utf-8")
        (self.repo / "rules" / "python.md").write_text(
            "---\ntrigger: glob\nglobs: \"**/*.py\"\n---\n\n# Python Rules\n\nUse type hints.\n",
            encoding="utf-8",
        )

        h_script = self.repo / "hooks" / "guard.sh"
        h_script.write_text("#!/usr/bin/env bash\nprintf '{}'\n", encoding="utf-8")
        os.chmod(h_script, 0o755)
        (self.repo / "hooks" / "hooks.json").write_text(
            json.dumps(
                {
                    "guard": {
                        "PreToolUse": [
                            {
                                "matcher": "run_command",
                                "hooks": [{"type": "command", "command": "./hooks/guard.sh", "timeout": 10}],
                            }
                        ]
                    }
                }
            ),
            encoding="utf-8",
        )

        plugin, issues = load_canonical_plugin(self.repo)
        issues.extend(validate_plugin(plugin))
        self.assertEqual(issues, [])
        self.assertEqual(len(plugin.skills), 1)
        self.assertEqual(len(plugin.agents), 1)
        self.assertEqual(len(plugin.rules), 2)
        self.assertIsNotNone(plugin.hooks)

    def test_detects_skill_agent_rule_and_hook_errors(self) -> None:
        sdir = self.repo / "skills" / "my-skill"
        sdir.mkdir()
        (sdir / "SKILL.md").write_text(
            "---\nname: wrong-name\ndescription: Short\n---\n\n"
            "# Skill\n\nBroken [ref](./references/missing.md) and [escape](../../etc/passwd).\n",
            encoding="utf-8",
        )
        (sdir / "references").mkdir()
        (sdir / "references" / "doc.md").write_text("Broken nested [link](./nope.md).\n", encoding="utf-8")

        (self.repo / "agents" / "reviewer.md").write_text(
            "---\nname: other-agent\ndescription: Reviews code.\nmodel: invalid-tier\n---\n\n# Reviewer\n",
            encoding="utf-8",
        )

        (self.repo / "rules" / "AGENTS.md").write_text("# Big\n" + ("x" * 25_000), encoding="utf-8")
        (self.repo / "rules" / "missing-trigger.md").write_text("# No trigger\n", encoding="utf-8")
        (self.repo / "rules" / "subdir").mkdir()

        (self.repo / "hooks" / "hooks.json").write_text(
            json.dumps(
                {
                    "bad-hook": {
                        "UnknownEvent": [],
                        "PreToolUse": [
                            {"matcher": "[invalid-regex", "hooks": []},
                            {"matcher": "run_command", "hooks": [{"command": 'bash "./hooks/unterminated'}]},
                        ],
                        "SessionStart": [
                            {"type": "command", "command": "bash ./hooks/missing.sh"},
                        ],
                    }
                }
            ),
            encoding="utf-8",
        )
        (self.repo / "hooks" / "agyy.json").write_text("{}\n", encoding="utf-8")

        plugin, issues = load_canonical_plugin(self.repo)
        issues.extend(validate_plugin(plugin))
        messages = [i.message for i in issues]

        self.assertTrue(any("must match directory name" in m for m in messages))
        self.assertTrue(any("Broken relative link './references/missing.md'" in m for m in messages))
        self.assertTrue(any("Broken relative link './nope.md'" in m for m in messages))
        self.assertTrue(any("escapes the skill directory" in m for m in messages))
        self.assertTrue(any("must match filename" in m for m in messages))
        self.assertTrue(any("Invalid agy agent model" in m for m in messages))
        self.assertTrue(any("24000-byte per-file limit" in m for m in messages))
        self.assertTrue(any("requires valid 'trigger' frontmatter" in m for m in messages))
        self.assertTrue(any("directly under rules/*.md" in m for m in messages))
        self.assertTrue(any("Unknown Antigravity hook event" in m for m in messages))
        self.assertTrue(any("invalid regex matcher" in m for m in messages))
        self.assertTrue(any("empty 'hooks' array" in m for m in messages))
        self.assertTrue(any("invalid shell quoting" in m for m in messages))
        self.assertTrue(any("does not exist under hooks/" in m for m in messages))
        self.assertTrue(any("Unexpected top-level JSON file" in m for m in messages))

    def test_validates_target_overrides_and_none_unsetting(self) -> None:
        # Invalid skill agy override
        sdir = self.repo / "skills" / "my-skill"
        sdir.mkdir()
        (sdir / "SKILL.md").write_text(
            "---\nname: my-skill\ndescription: Valid top-level description for skill.\n"
            "agy:\n  name: INVALID_NAME\n  description: \"\"\n---\n\n# Body\n",
            encoding="utf-8",
        )
        # Agent with bogus top-level model unset by `agy: { model: null }` IS valid because generator also unsets it
        (self.repo / "agents" / "unset-model.md").write_text(
            "---\nname: unset-model\ndescription: Uses claude model, unsets for agy.\n"
            "model: bogus-claude-model\nagy:\n  model: null\n---\n\n# Agent\n",
            encoding="utf-8",
        )
        # Agent with invalid agy name override is rejected
        (self.repo / "agents" / "bad-override.md").write_text(
            "---\nname: bad-override\ndescription: Valid desc.\nagy:\n  name: WRONG\n---\n\n# Agent\n",
            encoding="utf-8",
        )

        plugin, issues = load_canonical_plugin(self.repo)
        issues.extend(validate_plugin(plugin))
        skill_msgs = [i.message for i in issues if i.component == "skill:my-skill"]
        unset_msgs = [i.message for i in issues if i.component == "agent:unset-model"]
        bad_agent_msgs = [i.message for i in issues if i.component == "agent:bad-override"]

        self.assertTrue(any("[agy override]" in m and "lowercase and hyphenated" in m for m in skill_msgs))
        self.assertTrue(any("[agy override]" in m and "missing required string field 'description'" in m for m in skill_msgs))
        self.assertEqual(unset_msgs, [])
        self.assertTrue(any("[agy override]" in m and "must match filename" in m for m in bad_agent_msgs))

    def test_malformed_jjstack_json_and_escaping_dirs_reported_not_raised(self) -> None:
        # 1. Invalid JSON
        (self.repo / "jjstack.json").write_text("{broken json", encoding="utf-8")
        _, issues = load_canonical_plugin(self.repo)
        self.assertTrue(any("Failed to parse jjstack.json" in i.message for i in issues))

        # 2. Non-string logo, escaping targets_dir, invalid URL types
        (self.repo / "jjstack.json").write_text(
            json.dumps(
                {
                    "name": "",
                    "logo": 123,
                    "targets_dir": "../outside",
                    "default_targets": "agy",
                    "homepage": "",
                    "repository": 42,
                }
            ),
            encoding="utf-8",
        )
        plugin, issues = load_canonical_plugin(self.repo)
        issues.extend(validate_plugin(plugin))
        messages = [i.message for i in issues]
        self.assertTrue(any("'name' must be a non-empty string" in m for m in messages))
        self.assertTrue(any("'logo' must be a non-empty relative path string" in m for m in messages))
        self.assertTrue(any("'targets_dir'" in m and "inside the repository" in m for m in messages))
        self.assertTrue(any("'default_targets' must be an array" in m for m in messages))
        self.assertTrue(any("'homepage' must be a non-empty https:// URL" in m for m in messages))
        self.assertTrue(any("'repository' must be an https:// URL" in m for m in messages))

    def test_validates_both_hooks_json_and_agy_json_and_rejects_skill_symlinks(self) -> None:
        h_script = self.repo / "hooks" / "nonexec.sh"
        h_script.write_text("#!/usr/bin/env bash\nprintf '{}'\n", encoding="utf-8")
        os.chmod(h_script, stat.S_IRUSR | stat.S_IWUSR)
        # Valid agy.json + broken fallback hooks.json -> both checked
        (self.repo / "hooks" / "agy.json").write_text(
            json.dumps({"ok": {"SessionStart": [{"command": "./hooks/nonexec.sh"}]}}),
            encoding="utf-8",
        )
        (self.repo / "hooks" / "hooks.json").write_text(
            json.dumps({"broken": {"BadEvent": []}}),
            encoding="utf-8",
        )

        # Symlink inside skill directory
        outside = self.repo / "secret.txt"
        outside.write_text("secret", encoding="utf-8")
        sdir = self.repo / "skills" / "sym-skill"
        sdir.mkdir()
        (sdir / "SKILL.md").write_text(
            "---\nname: sym-skill\ndescription: Skill containing an illegal symlink.\n---\n\n# Sym\n",
            encoding="utf-8",
        )
        os.symlink(outside, sdir / "leak.txt")

        plugin, issues = load_canonical_plugin(self.repo)
        issues.extend(validate_plugin(plugin))
        messages = [i.message for i in issues]
        self.assertTrue(any("not executable" in m for m in messages))
        self.assertTrue(any("Unknown Antigravity hook event 'BadEvent'" in m for m in messages))
        self.assertTrue(any("Symlink 'leak.txt' is not allowed" in m for m in messages))


if __name__ == "__main__":
    unittest.main()
