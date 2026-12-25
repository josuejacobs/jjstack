"""End-to-end CLI tests for skillctl (new, list, validate, generate, install)."""

from __future__ import annotations

import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from skillctl.cli import main


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        (self.repo / "jjstack.json").write_text(
            json.dumps({"name": "cli-stack", "version": "0.1.0", "description": "CLI test plugin"}),
            encoding="utf-8",
        )
        (self.repo / "skills").mkdir()
        (self.repo / "agents").mkdir()
        (self.repo / "rules").mkdir()
        (self.repo / "rules" / "AGENTS.md").write_text("# Rules\n\nVerify everything.\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--repo", str(self.repo), *args])
        return code, out.getvalue(), err.getvalue()

    def test_scaffold_validate_generate_install_and_drift_flow(self) -> None:
        code, out, err = self._run(
            "new",
            "skill",
            "release-notes",
            "--description",
            "Use this skill when generating structured release notes from git commits.",
            "--with-references",
            "--with-scripts",
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Created skill 'release-notes'", out)

        code, out, err = self._run(
            "new",
            "agent",
            "bug-hunter",
            "--description",
            "Diagnoses root causes of failing tests and regressions.",
            "--model",
            "pro",
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Created subagent 'bug-hunter'", out)

        code, out, err = self._run("validate", "--strict")
        self.assertEqual(code, 0, err)
        self.assertIn("Canonical validation passed", out)

        code, out, err = self._run("list", "--target", "agy", "--json")
        self.assertEqual(code, 0, err)
        listed = json.loads(out)
        self.assertEqual([s["slug"] for s in listed["skills"]], ["release-notes"])
        self.assertEqual([a["slug"] for a in listed["agents"]], ["bug-hunter"])
        self.assertEqual([r["filename"] for r in listed["rules"]], ["AGENTS.md"])

        # Unknown target in multi-target list fails atomically without creating targets/agy
        code, out, err = self._run("generate", "--target", "agy,unknown-harness", "--strict")
        self.assertEqual(code, 2)
        self.assertIn("Unknown target", err)
        self.assertFalse((self.repo / "targets").exists())

        # Empty explicit --target fails with exit code 2
        code, out, err = self._run("generate", "--target", " , ")
        self.assertEqual(code, 2)
        self.assertIn("must specify at least one target", err)

        # Before generating, --check must fail
        code, out, err = self._run("generate", "--target", "agy,claude-code", "--check", "--strict")
        self.assertEqual(code, 1)
        self.assertIn("out of date", err)

        # Generate both committed trees
        code, out, err = self._run("generate", "--target", "agy,claude-code", "--strict")
        self.assertEqual(code, 0, err)
        plugin_dir = self.repo / "targets" / "agy" / "cli-stack"
        self.assertTrue((plugin_dir / "plugin.json").is_file())
        self.assertTrue((plugin_dir / "skills" / "release-notes" / "SKILL.md").is_file())
        self.assertTrue((plugin_dir / "agents" / "bug-hunter.md").is_file())
        self.assertTrue((plugin_dir / "rules" / "AGENTS.md").is_file())

        cc_dir = self.repo / "targets" / "claude-code" / "cli-stack"
        self.assertTrue((cc_dir / ".claude-plugin" / "plugin.json").is_file())
        self.assertTrue((cc_dir / "skills" / "release-notes" / "SKILL.md").is_file())
        self.assertTrue((cc_dir / "agents" / "bug-hunter.md").is_file())
        self.assertTrue((cc_dir / "hooks" / "hooks.json").is_file())
        self.assertTrue((self.repo / ".claude-plugin" / "marketplace.json").is_file())

        # Now --check passes for both
        code, out, err = self._run("generate", "--target", "agy,claude-code", "--check", "--strict")
        self.assertEqual(code, 0, err)
        self.assertIn("up to date", out)

        # Install dry-run prints shell-quoted commands for agy and claude-code
        code, out, err = self._run("install", "--target", "agy", "--dry-run", "--strict")
        self.assertEqual(code, 0, err)
        self.assertIn("[dry-run] [agy] agy plugin install", out)

        code, out, err = self._run("install", "--target", "claude-code", "--dry-run", "--strict")
        self.assertEqual(code, 0, err)
        self.assertIn("[dry-run] [claude-code] claude plugin marketplace add", out)
        self.assertIn("[dry-run] [claude-code] claude plugin install cli-stack@cli-stack", out)

    def test_list_handles_non_dict_hook_and_json_returns_nonzero_on_errors(self) -> None:
        (self.repo / "hooks").mkdir()
        (self.repo / "hooks" / "hooks.json").write_text('{"bad": "not-a-dict"}\n', encoding="utf-8")
        # Text mode does not crash
        code, out, err = self._run("list")
        self.assertEqual(code, 0, err)
        self.assertIn("bad (invalid)", out)

        # Add broken skill to trigger discovery issue in --json mode
        bad_skill = self.repo / "skills" / "broken"
        bad_skill.mkdir()
        code, out, err = self._run("list", "--json")
        self.assertEqual(code, 1)
        payload = json.loads(out)
        self.assertIn("issues", payload)

    def test_validate_agy_cli_rejects_stale_tree(self) -> None:
        code, _, err = self._run("generate", "--target", "agy", "--strict")
        self.assertEqual(code, 0, err)

        # Mutate canonical rule without regenerating
        (self.repo / "rules" / "AGENTS.md").write_text("# Updated rule\n", encoding="utf-8")
        code, _, err = self._run("validate", "--strict", "--agy-cli")
        self.assertEqual(code, 1)
        self.assertIn("out of date", err)

    def test_generated_validate_sh_runs_from_mounted_plugin_tree(self) -> None:
        real_repo = Path(__file__).resolve().parent.parent
        mounted_script = real_repo / "targets" / "agy" / "jjstack" / "skills" / "create-skill" / "scripts" / "validate.sh"
        self.assertTrue(mounted_script.is_file())
        # Run from inside targets/agy/jjstack/skills/create-skill/scripts so neither $PWD nor $SCRIPT_DIR is repo root
        proc = subprocess.run(
            [str(mounted_script)],
            cwd=str(mounted_script.parent),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Canonical validation passed", proc.stdout)

    def test_generated_create_worktree_sh_creates_isolated_worktrees(self) -> None:
        real_repo = Path(__file__).resolve().parent.parent
        script = (
            real_repo
            / "targets"
            / "agy"
            / "jjstack"
            / "skills"
            / "worktree-workflow"
            / "scripts"
            / "create-worktree.sh"
        )
        self.assertTrue(script.is_file())

        with tempfile.TemporaryDirectory() as tmp:
            sample_repo = Path(tmp).resolve() / "sample"
            sample_repo.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=sample_repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=sample_repo, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=sample_repo, check=True)
            (sample_repo / "README.md").write_text("# Sample\n", encoding="utf-8")
            subprocess.run(["git", "add", "README.md"], cwd=sample_repo, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=sample_repo, check=True, capture_output=True)

            # 1. Create worktree b3-read-leak from main checkout
            proc = subprocess.run(
                [str(script), "b3-read-leak"],
                cwd=sample_repo,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            wt1 = sample_repo / "worktrees" / "b3-read-leak"
            self.assertTrue(wt1.is_dir())
            self.assertIn("worktrees/", (sample_repo / ".gitignore").read_text(encoding="utf-8"))
            branch1 = subprocess.run(
                ["git", "-C", str(wt1), "rev-parse", "--abbrev-ref", "HEAD"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
            self.assertEqual(branch1, "b3-read-leak")

            # 2. Idempotent re-run succeeds
            proc2 = subprocess.run(
                [str(script), "b3-read-leak"],
                cwd=sample_repo,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            self.assertIn("Worktree already exists", proc2.stdout)

            # 3. Invoking from inside wt1 still creates sibling under main_root/worktrees/ (not nested!)
            proc3 = subprocess.run(
                [str(script), "m6-homebrew"],
                cwd=wt1,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc3.returncode, 0, proc3.stderr)
            self.assertTrue((sample_repo / "worktrees" / "m6-homebrew").is_dir())
            self.assertFalse((wt1 / "worktrees").exists())

            # 4. Invalid name rejected
            bad = subprocess.run(
                [str(script), "../escape"],
                cwd=sample_repo,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bad.returncode, 2)


if __name__ == "__main__":
    unittest.main()
