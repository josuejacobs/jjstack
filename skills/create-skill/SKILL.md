---
name: create-skill
description: >-
  Use this skill when the user wants to author, structure, validate, or
  regenerate a custom skill in jjstack for Antigravity (agy) or Claude Code.
---

# Create a Custom Skill

Follow this workflow to add a flat skill under `skills/` and update the
committed target plugin trees under `targets/`.

## Steps

1.  **Scaffold the skill directory** from the repository root:
    ```bash
    ./bin/skillctl new skill <skill-name> --description "<when to use this skill>"
    ```
    Add `--with-references` or `--with-scripts` if the workflow needs bulky
    documentation or executable helper scripts.
2.  **Edit `skills/<skill-name>/SKILL.md`**:
    *   Keep `name` lowercase and hyphenated, matching the folder name.
    *   Write `description` in third person stating **what** the skill does and
        **when** the agent should activate it.
    *   Keep the main body concise and link bulky manuals from `references/` or
        `playbooks/`. See [skill-format.md](./references/skill-format.md).
3.  **Regenerate committed target trees**:
    ```bash
    ./bin/skillctl generate --target agy --strict
    ```
4.  **Validate canonical source, drift, and Antigravity plugin loader**:
    Run [validate.sh](./scripts/validate.sh) (or `make check && make validate-agy`)
    to confirm zero drift and a clean `agy plugin validate --strict` pass.
5.  **Commit both canonical source and `targets/`** so `agy plugin install` from
    GitHub immediately picks up the new skill.
