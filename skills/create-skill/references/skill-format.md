# Canonical Skill Format Reference

Skills use a **flat** layout under `skills/<skill-name>/` and are compiled into
committed target plugin trees under `targets/<target>/jjstack/`.

## Directory Layout

```text
skills/<skill-name>/
├── SKILL.md          # Required: YAML frontmatter + concise procedural steps
├── references/       # Optional: Detailed manuals loaded only on demand
├── playbooks/        # Optional: Step-by-step workflow playbooks
├── scripts/          # Optional: Executable helper scripts (chmod +x)
├── examples/         # Optional: Reference implementations or snippets
└── resources/        # Optional: Static templates, schemas, or data files
```

## Frontmatter Fields

| Field | Required | Purpose |
| :--- | :--- | :--- |
| `name` | Yes | Unique lowercase-hyphenated slug matching the folder name. |
| `description` | Yes | Third-person trigger description explaining what the skill does and when to activate it. |
| `targets` | No | Restrict generation to specific targets, e.g. `[agy]` or `[agy, claude-code]`. Omit to include everywhere. |
| `agy` | No | Optional mapping of Antigravity-specific frontmatter overrides (e.g. `description`). |
| `claude-code` | No | Optional mapping reserved for Claude Code frontmatter overrides (stripped from `agy` output). |

## Generated Antigravity Tree

Running `./bin/skillctl generate --target agy` updates `targets/agy/jjstack/`:

- `targets/agy/jjstack/plugin.json`
- `targets/agy/jjstack/assets/logo.svg`
- `targets/agy/jjstack/skills/<skill-name>/`
- `targets/agy/jjstack/agents/<agent-name>.md`
- `targets/agy/jjstack/rules/*.md`
- `targets/agy/jjstack/hooks.json` + `targets/agy/jjstack/hooks/*`
