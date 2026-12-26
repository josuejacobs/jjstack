# jjstack

An engineering agent plugin repository (**skills**, **subagents**, **rules**, and
**lifecycle hooks**) for **Google Antigravity (`agy`)** and **Claude Code**.

Author canonical primitives once at the repository root (`skills/`, `agents/`,
`rules/`, `hooks/`) and run the generator to emit **committed, self-contained
target plugin trees** under `targets/`—so the plugin can be installed straight
from GitHub with zero build steps on the consumer's machine.

> **Supported harnesses:**
> - **Antigravity (`agy`)** → `targets/agy/jjstack/`
> - **Claude Code (`claude-code`)** → `targets/claude-code/jjstack/` + `.claude-plugin/marketplace.json`

---

## Install & Configure for Antigravity (`agy`)

### From GitHub

```bash
# Install directly from GitHub
agy plugin install https://github.com/josuejacobs/jjstack/tree/main/targets/agy/jjstack

# Or validate directly against the remote GitHub tree
agy plugin validate --strict https://github.com/josuejacobs/jjstack/tree/main/targets/agy/jjstack
```

### From a Local Clone

```bash
make install TARGET=agy
# or directly:
agy plugin install ./targets/agy/jjstack
```

When opening this repository itself in Antigravity, `.agents/plugins.json`
automatically mounts `targets/agy/jjstack` so you dogfood the exact generated
plugin.

---

## Install & Configure for Claude Code (`claude`)

### From GitHub (Recommended)

From your terminal:

```bash
claude plugin marketplace add josuejacobs/jjstack
claude plugin install jjstack@jjstack
```

Or from inside an interactive Claude Code session:

```text
/plugin marketplace add josuejacobs/jjstack
/plugin install jjstack@jjstack
```

### From a Local Clone

```bash
# Generate and install via `claude plugin marketplace add` + `claude plugin install`
make install TARGET=claude-code

# Or run both targets configured in jjstack.json:
make install

# Preview native install commands without running them:
./bin/skillctl install --dry-run
```

### Test for a Single Session (No Install)

```bash
claude --plugin-dir ./targets/claude-code/jjstack
```

### Verify & Manage in Claude Code

```bash
claude plugin list                        # confirm jjstack@jjstack is installed and enabled
claude plugin details jjstack@jjstack     # inspect skills, agents, hooks, and token cost
claude plugin marketplace update jjstack  # refresh marketplace metadata
claude plugin update jjstack@jjstack      # update installed plugin (restart session to apply)
claude plugin disable jjstack@jjstack     # toggle off without uninstalling
claude plugin uninstall jjstack@jjstack   # remove plugin
```

### How `jjstack` Components Map to Claude Code

- **Skills (`skills/<name>/`)** → exposed as `jjstack:<name>`. Claude-specific
  frontmatter (such as `disable-model-invocation: true` on `unslop`,
  `allowed-tools`, `context`, `argument-hint`) is preserved.
- **Subagents (`agents/<name>.md`)** → exposed as `jjstack:<name>`. Applies
  `claude-code:` overrides (e.g., Claude tool names `Read`, `Grep`, `Glob`,
  `Bash`) and maps Antigravity-only model tiers (`pro`, `flash`, `flash_lite`)
  to `inherit`.
- **Rules (`rules/*.md`)** → Claude Code plugins do not auto-load `rules/`
  directly, so the generator bundles `rules/` plus a `SessionStart` hook
  (`hooks/inject-rules.sh`) that injects `rules/AGENTS.md` into every session's
  context automatically.
- **Hooks (`hooks/claude-code.json`)** → optional Claude-specific hooks are
  merged into `targets/claude-code/jjstack/hooks/hooks.json`.
- **MCP Servers (`mcp/`)** → emitted to `targets/claude-code/jjstack/.mcp.json`
  when configured.

---

## Repository Layout

```text
jjstack/
├── jjstack.json                  # Canonical plugin metadata (name, version, description, author, logo, default_targets)
├── assets/
│   └── logo.svg                  # Plugin icon copied into generated target trees
├── skills/                       # Canonical flat skills: skills/<skill-name>/SKILL.md
│   ├── create-skill/
│   ├── tailor-cv/
│   ├── unslop/
│   └── worktree-workflow/
├── agents/                       # Canonical subagents: agents/<agent-name>.md
│   └── code-reviewer.md
├── rules/                        # Canonical rules: rules/AGENTS.md (or rules/*.md)
│   └── AGENTS.md
├── hooks/                        # Canonical lifecycle hooks + executable scripts
│   ├── hooks.json                # Default/agy hook config (optional hooks/agy.json or hooks/claude-code.json)
│   └── session-context.sh
├── .claude-plugin/
│   └── marketplace.json          # Committed Claude Code marketplace catalog pointing at targets/claude-code/jjstack
├── targets/                      # COMMITTED generated plugin trees
│   ├── agy/
│   │   └── jjstack/              # Self-contained Antigravity plugin (passes `agy plugin validate --strict`)
│   └── claude-code/
│       └── jjstack/              # Self-contained Claude Code plugin (passes `claude plugin validate --strict`)
├── .agents/
│   ├── plugins.json              # Mounts `targets/agy` inside this repo
│   └── README.md                 # Short web-ready overview of the stack
├── skillctl/                     # Zero-dependency Python 3 generator & validator
├── bin/skillctl                  # Executable CLI wrapper
├── Makefile                      # Workflow shortcuts
└── tests/                        # Stdlib unittest suite
```

---

## Authoring & Generating

Zero external dependencies—only Python 3.

### 1. Scaffold a New Skill or Subagent

```bash
# Flat skill under skills/<name>/
./bin/skillctl new skill my-workflow \
  --description "Use this skill when the user asks to run my workflow." \
  --with-references \
  --with-scripts

# Subagent under agents/<name>.md
./bin/skillctl new agent bug-hunter \
  --description "Diagnoses root causes of failing tests and regressions." \
  --model pro
```

Or via `make`:

```bash
make new-skill NAME=my-workflow
make new-agent NAME=bug-hunter
```

### 2. Regenerate Committed Target Trees

Whenever you edit `jjstack.json`, `skills/`, `agents/`, `rules/`, `hooks/`,
`mcp/`, or `assets/`:

```bash
make generate
# or target one harness:
./bin/skillctl generate --target claude-code --strict
```

### 3. Check Drift & Validate with Native CLIs

```bash
# Verify committed targets/ and .claude-plugin/marketplace.json match canonical source byte-for-byte
make check

# Validate with Antigravity CLI (`agy plugin validate --strict`)
make validate-agy

# Validate with Claude Code CLI (`claude plugin validate --strict`)
make validate-claude
```

Commit both your canonical changes and the updated `targets/` (and
`.claude-plugin/marketplace.json`) files.

---

## Cross-Target Frontmatter & Overrides

Skills, agents, and rules apply to all targets by default. Use optional
`targets:` and per-target override blocks when harnesses diverge:

```yaml
---
name: code-reviewer
description: Reviews diffs for correctness bugs, edge cases, and regressions.
targets: [agy, claude-code]   # Optional: omit to include in all targets
subagent: true
model: pro
tools:
  - read_file
  - run_command
  - send_message
commandExecutionPolicy: sandbox
claude-code:                  # Applied for `claude-code`, stripped for `agy`
  model: inherit
  tools:
    - Read
    - Grep
    - Glob
    - Bash
---
```

For lifecycle hooks, place the default Antigravity config at `hooks/hooks.json`
(or target-specific `hooks/agy.json` / `hooks/claude-code.json`). For `agy`,
the generator places `hooks.json` at the plugin root
(`targets/agy/jjstack/hooks.json`) and copies scripts into `hooks/`. For
`claude-code`, the generator writes `targets/claude-code/jjstack/hooks/hooks.json`
with the `SessionStart` rule-injection hook plus any entries from
`hooks/claude-code.json`.

---

## Tests

```bash
make test
# or: python3 -m unittest discover -s tests -v
```
