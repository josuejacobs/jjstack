# jjstack

An engineering agent plugin repository (**skills**, **subagents**, **rules**, and
**lifecycle hooks**) for **Google Antigravity (`agy`)** and **Claude Code**.

Author canonical primitives once at the repository root (`skills/`, `agents/`,
`rules/`, `hooks/`) and run the generator to emit **committed, self-contained
target plugin trees** under `targets/`—so the plugin can be installed straight
from GitHub with zero build steps on the consumer's machine.

> **Current focus:** Full **Antigravity (`agy`)** support at
> `targets/agy/jjstack/`. The generator architecture (`skillctl/targets/`)
> reserves `claude-code` (`targets/claude-code/jjstack/`) for the next phase.

---

## Install from GitHub (`agy`)

```bash
# Install directly from GitHub
agy plugin install https://github.com/josuejacobs/jjstack/tree/main/targets/agy/jjstack

# Or validate directly against the remote GitHub tree
agy plugin validate --strict https://github.com/josuejacobs/jjstack/tree/main/targets/agy/jjstack
```

Or from a local clone:

```bash
# Generate and install default targets (from jjstack.json) via their native CLI
make install
# Or target a specific harness:
make install TARGET=agy

# Preview the native install command without running it
./bin/skillctl install --dry-run
```

When opening this repository itself in Antigravity, `.agents/plugins.json`
automatically mounts `targets/agy/jjstack` so you dogfood the exact generated
plugin.

---

## Repository Layout

```text
jjstack/
├── jjstack.json                  # Canonical plugin metadata (name, version, description, logo, default_targets)
├── assets/
│   └── logo.svg                  # Plugin icon copied into generated target trees
├── skills/                       # Canonical flat skills: skills/<skill-name>/SKILL.md
│   └── create-skill/
│       ├── SKILL.md
│       ├── references/
│       └── scripts/
├── agents/                       # Canonical subagents: agents/<agent-name>.md
│   └── code-reviewer.md
├── rules/                        # Canonical rules: rules/AGENTS.md (or rules/*.md)
│   └── AGENTS.md
├── hooks/                        # Canonical lifecycle hooks + executable scripts
│   ├── hooks.json                # Default/agy hook config (optional hooks/agy.json or hooks/claude-code.json)
│   └── session-context.sh
├── targets/                      # COMMITTED generated plugin trees
│   └── agy/
│       └── jjstack/              # Self-contained Antigravity plugin (passes `agy plugin validate --strict`)
│           ├── plugin.json
│           ├── assets/logo.svg
│           ├── skills/
│           ├── agents/
│           ├── rules/
│           ├── hooks.json
│           └── hooks/
├── .agents/
│   └── plugins.json              # Mounts `targets/agy` inside this repo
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

Whenever you edit `jjstack.json`, `skills/`, `agents/`, `rules/`, `hooks/`, or
`assets/`:

```bash
./bin/skillctl generate --target agy --strict
# or: make generate
```

### 3. Check Drift & Validate with `agy`

```bash
# Verify committed targets/agy/jjstack matches canonical source byte-for-byte
./bin/skillctl generate --target agy --check --strict
# or: make check

# Run canonical validation + real `agy plugin validate --strict`
./bin/skillctl validate --strict --agy-cli
# or: make validate-agy
```

Commit both your canonical changes and the updated `targets/agy/jjstack/` tree.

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
claude-code:                  # Stripped automatically when generating `agy`
  tools:
    - Read
    - Grep
    - Glob
    - Bash
---
```

For lifecycle hooks, place the default Antigravity config at `hooks/hooks.json`
(or target-specific `hooks/agy.json` / `hooks/claude-code.json`). The generator
places `hooks.json` directly at the `agy` plugin root (`targets/agy/jjstack/hooks.json`)
and copies executable scripts into `targets/agy/jjstack/hooks/` so relative
commands like `./hooks/session-context.sh` resolve cleanly.

---

## Tests

```bash
make test
# or: python3 -m unittest discover -s tests -v
```
