"""Unit tests for the zero-dependency YAML frontmatter parser and serializer."""

from __future__ import annotations

import unittest

from skillctl.frontmatter import (
    FrontmatterError,
    dump_frontmatter,
    parse_frontmatter,
    parse_optional_frontmatter,
    render_skill_markdown,
)


class FrontmatterTests(unittest.TestCase):
    def test_parse_folded_block_scalar_and_body(self) -> None:
        doc = """---
name: my-skill
description: >-
  Use this skill when the user asks
  to run database migrations.
---

# My Skill

Step 1: run it.
"""
        fm, body = parse_frontmatter(doc)
        self.assertEqual(fm["name"], "my-skill")
        self.assertEqual(
            fm["description"],
            "Use this skill when the user asks to run database migrations.",
        )
        self.assertEqual(body, "# My Skill\n\nStep 1: run it.\n")

    def test_parse_literal_block_scalar_and_nested_mappings(self) -> None:
        doc = """---
name: deploy-app
description: |
  Line one
  Line two
targets: [agy, claude-code]
agy:
  description: "Antigravity specific: deploy"
claude-code:
  allowed-tools:
    - Bash
    - Read
---

# Deploy
"""
        fm, body = parse_frontmatter(doc)
        self.assertEqual(fm["name"], "deploy-app")
        self.assertEqual(fm["description"], "Line one\nLine two\n")
        self.assertEqual(fm["targets"], ["agy", "claude-code"])
        self.assertEqual(fm["agy"], {"description": "Antigravity specific: deploy"})
        self.assertEqual(fm["claude-code"], {"allowed-tools": ["Bash", "Read"]})
        self.assertEqual(body.strip(), "# Deploy")

    def test_double_quoted_escapes_and_trailing_garbage(self) -> None:
        fm, _ = parse_frontmatter('---\npath: "C:\\\\new\\\\tab"\n---\n\nBody\n')
        self.assertEqual(fm["path"], "C:\\new\\tab")

        with self.assertRaises(FrontmatterError):
            parse_frontmatter('---\nname: "unterminated\\"\n---\n\nBody\n')
        with self.assertRaises(FrontmatterError):
            parse_frontmatter('---\nname: "foo" "bar"\n---\n\nBody\n')
        with self.assertRaises(FrontmatterError):
            parse_frontmatter("---\nname: 'foo' 'bar'\n---\n\nBody\n")

    def test_indented_triple_dash_inside_block_scalar_does_not_terminate(self) -> None:
        doc = "---\nname: demo\ndescription: |\n  first\n\n  ---\n\n  second\n---\n\n# Body\n"
        fm, body = parse_frontmatter(doc)
        self.assertEqual(fm["description"], "first\n\n---\n\nsecond\n")
        self.assertEqual(body.strip(), "# Body")

    def test_empty_dict_and_yaml11_boolean_quoting_roundtrip(self) -> None:
        original = {
            "name": "agent",
            "commandExecutionPolicy": "off",
            "extra": {},
            "items": [{"name": "a", "enabled": True}, {"name": "b", "enabled": False}],
        }
        dumped = dump_frontmatter(original)
        self.assertIn('commandExecutionPolicy: "off"', dumped)
        self.assertIn("extra: {}", dumped)
        parsed, _ = parse_frontmatter(dumped)
        self.assertEqual(parsed, original)

    def test_multiline_string_roundtrip_preserves_newlines_and_paragraphs(self) -> None:
        original = {
            "name": "multi",
            "literal": "Line 1\nLine 2\n",
            "paragraphs": "Para 1.\n\nPara 2.",
        }
        rendered = render_skill_markdown(original, "# Body")
        parsed, body = parse_frontmatter(rendered)
        self.assertEqual(parsed, original)
        self.assertEqual(body.strip(), "# Body")

    def test_rejects_colon_without_space_and_duplicate_keys(self) -> None:
        with self.assertRaises(FrontmatterError):
            parse_frontmatter("---\nfoo:bar\n---\n\nBody\n")
        with self.assertRaises(FrontmatterError):
            parse_frontmatter("---\nname: a\nname: b\n---\n\nBody\n")

    def test_parse_optional_frontmatter(self) -> None:
        fm, body = parse_optional_frontmatter("# Plain rule\n\nNo frontmatter.\n")
        self.assertIsNone(fm)
        self.assertIn("# Plain rule", body)

        fm2, body2 = parse_optional_frontmatter("---\ntrigger: always_on\n---\n\n# Rule\n")
        self.assertEqual(fm2, {"trigger": "always_on"})
        self.assertEqual(body2.strip(), "# Rule")

    def test_missing_delimiters_raises(self) -> None:
        with self.assertRaises(FrontmatterError):
            parse_frontmatter("# No frontmatter here\n")
        with self.assertRaises(FrontmatterError):
            parse_frontmatter("---\nname: broken\n# missing end\n")

    def test_roundtrip_render_with_special_characters(self) -> None:
        original = {
            "name": "special-skill",
            "description": "Note: handles #comments and long descriptions " + ("word " * 18).strip(),
        }
        rendered = render_skill_markdown(original, "# Heading\n\nBody text.")
        parsed, body = parse_frontmatter(rendered)
        self.assertEqual(parsed["name"], original["name"])
        self.assertEqual(parsed["description"], original["description"])
        self.assertEqual(body.strip(), "# Heading\n\nBody text.")

    def test_dump_quotes_special_scalar(self) -> None:
        dumped = dump_frontmatter({"name": "demo", "description": "Use: carefully # always"})
        parsed, _ = parse_frontmatter(dumped)
        self.assertEqual(parsed["description"], "Use: carefully # always")


if __name__ == "__main__":
    unittest.main()
