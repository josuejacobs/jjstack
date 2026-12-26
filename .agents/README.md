# jjstack

`jjstack` is a multi-harness agent plugin stack bundling **skills**, **subagents**, **rules**, and **lifecycle hooks** from a single canonical source.

## How It Works

You author everything once at the repository root:

```text
jjstack.json   # Plugin metadata (name, version, description, author, logo, default targets)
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
targets/claude-code/jjstack/  # Ready for Claude Code (committed)
.claude-plugin/marketplace.json
```

Because target trees are committed to Git, any harness can install `jjstack` directly from GitHub—no local build step required.

## Installing Across Agent Harnesses

### Google Antigravity (`agy`) — Supported

Install directly from GitHub:

```bash
agy plugin install https://github.com/josuejacobs/jjstack/tree/main/targets/agy/jjstack
```

Or from a local clone:

```bash
make install TARGET=agy
# or directly:
agy plugin install ./targets/agy/jjstack
```

To share inside a single project repo instead of globally, commit `.agents/plugins.json` pointing at the plugin directory (this repo dogfoods itself via `.agents/plugins.json` → `targets/agy`).

### Claude Code (`claude-code`) — Supported

Install directly from GitHub via the committed marketplace manifest:

```bash
claude plugin marketplace add josuejacobs/jjstack
claude plugin install jjstack@jjstack
```

Or inside an interactive Claude Code session:

```text
/plugin marketplace add josuejacobs/jjstack
/plugin install jjstack@jjstack
```

Or from a local clone:

```bash
# Install locally via marketplace
make install TARGET=claude-code

# Or test for a single session without installing
claude --plugin-dir ./targets/claude-code/jjstack
```

Verify installation with `claude plugin list` or `claude plugin details jjstack@jjstack`. Canonical `rules/AGENTS.md` is injected into every session automatically via a bundled `SessionStart` hook.

### Other Harnesses

Adding another harness only requires implementing a new `TargetGenerator` in `skillctl/targets/` that maps the same canonical `skills/`, `agents/`, `rules/`, and `hooks/` into a new committed `targets/<harness>/jjstack/` tree.

## Updating the Stack

```bash
make new-skill NAME=my-skill   # or: make new-agent NAME=my-agent
make generate                  # rebuild committed target trees
make check && make validate-agy && make validate-claude
```
