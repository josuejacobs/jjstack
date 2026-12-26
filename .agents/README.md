# jjstack

`jjstack` is a multi-harness agent plugin stack bundling **skills**, **subagents**, **rules**, and **lifecycle hooks** from a single canonical source.

## How It Works

You author everything once at the repository root:

```text
jjstack.json   # Plugin metadata (name, version, description, logo, default targets)
skills/        # Flat on-demand workflows: skills/<name>/SKILL.md
agents/        # Specialist subagents: agents/<name>.md
rules/         # Always-on or trigger-scoped rules: rules/AGENTS.md, rules/*.md
hooks/         # Lifecycle hook configs (hooks.json) and executable scripts
```

A zero-dependency Python generator (`skillctl`) validates the canonical source, applies any per-harness frontmatter overrides (`agy:`, `claude-code:`), and writes **committed, self-contained plugin trees** under `targets/<harness>/jjstack/`:

```text
canonical source (skills/, agents/, rules/, hooks/)
        │
        ▼  make generate
targets/agy/jjstack/          # Ready for Antigravity (committed)
targets/claude-code/jjstack/  # Planned for Claude Code
```

Because target trees are committed to Git, any harness can install `jjstack` directly from GitHub—no local build step required.

## Installing Across Agent Harnesses

### Google Antigravity (`agy`) — Supported

Install directly from GitHub:

```bash
agy plugin install https://github.com/DrCesar/jjstack/tree/main/targets/agy/jjstack
```

Or from a local clone:

```bash
make install
# or directly:
agy plugin install ./targets/agy/jjstack
```

To share inside a single project repo instead of globally, commit `.agents/plugins.json` pointing at the plugin directory (this repo dogfoods itself via `.agents/plugins.json` → `targets/agy`).

### Claude Code (`claude-code`) — Planned

The `claude-code` target is reserved in `skillctl/targets/` and canonical files already support `targets:` and `claude-code:` frontmatter overrides. Once enabled, it will generate `targets/claude-code/jjstack/` (`.claude-plugin/plugin.json`) plus a root `.claude-plugin/marketplace.json` so you can run:

```bash
# Local testing
claude --plugin-dir ./targets/claude-code/jjstack

# Marketplace install from GitHub
/plugin marketplace add DrCesar/jjstack
/plugin install jjstack@jjstack
```

### Other Harnesses

Adding another harness only requires implementing a new `TargetGenerator` in `skillctl/targets/` that maps the same canonical `skills/`, `agents/`, `rules/`, and `hooks/` into a new committed `targets/<harness>/jjstack/` tree.

## Updating the Stack

```bash
make new-skill NAME=my-skill   # or: make new-agent NAME=my-agent
make generate                  # rebuild committed target trees
make check && make validate-agy
```
