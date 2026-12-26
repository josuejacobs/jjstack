# jjstack Engineering Rules

- **Verify before claiming done**: Run the relevant tests, linters, or build commands and check their real output before reporting completion.
- **Root causes over symptom patches**: Investigate why a failure happens rather than papering over it with retries, silent catches, or special cases.
- **Keep diffs scoped**: Avoid unrelated refactors or formatting churn outside the task boundary.
- **Isolate implementation work in a git worktree**: Before editing files for any feature, bug fix, or milestone (including tasks in `.agents/implementation/`), activate and follow the `worktree-workflow` skill to create `<repo-root>/worktrees/<name>`, make all edits and tests there, and commit changes to that worktree branch (unless the user explicitly asks to edit in place).
- **Prefer progressive disclosure**: Keep skills and rules concise; put deep reference material in `references/` or `playbooks/` loaded on demand.
