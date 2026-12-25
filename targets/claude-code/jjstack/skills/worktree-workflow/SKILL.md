---
name: worktree-workflow
description: >-
  Use this skill whenever implementing a feature, bug fix, or milestone
  (including tasks tracked under .agents/implementation/) so all edits, tests,
  and commits happen inside an isolated git worktree at <repo-
  root>/worktrees/<name> on branch <name>.
---

# Git Worktree Workflow

Isolate every implementation task (feature, bug fix, or milestone) inside its
own git worktree under `<repo-root>/worktrees/<name>` so the main checkout stays
clean and multiple tasks can progress in parallel.

## 1. Choose the Worktree and Branch Name

Use a short, lowercase, hyphenated identifier for both the worktree directory
(`worktrees/<name>`) and its git branch (`<name>`):

- **Bug fix**: `b<N>-<short-slug>` (e.g., `b3-read-leak` for bug 3, read leak)
- **Milestone**: `m<N>-<short-slug>` (e.g., `m6-homebrew`, matching `M0`–`M6` in
  `.agents/implementation/MILESTONES.md` when present)
- **Feature**: `f<N>-<short-slug>` (e.g., `f2-session-resume`), or
  `feat-<short-slug>` if unnumbered

## 2. Create or Attach the Worktree

Run the helper script [create-worktree.sh](./scripts/create-worktree.sh) from
anywhere inside the target git repository:

```bash
<path-to-skill>/scripts/create-worktree.sh <name> [base-ref]
```

What the helper does (or do manually if running git commands directly):

1. Resolves the **primary** repository root (never nests `worktrees/` inside
   another worktree).
2. Ensures `worktrees/` is ignored by git (adds `worktrees/` to `.gitignore` if
   not already ignored).
3. Creates `<repo-root>/worktrees/<name>` on a new branch `<name>` from
   `base-ref` (default `HEAD`), or reuses it cleanly if the worktree/branch
   already exists:
   ```bash
   git worktree add -b <name> "<repo-root>/worktrees/<name>" HEAD
   ```

## 3. Do All Work Inside the Worktree

- **File tools**: Always read, edit, and write absolute paths under
  `<repo-root>/worktrees/<name>/...`. Never modify implementation files in the
  main checkout.
- **Shell commands**: Because shell sessions reset `cwd` between tool calls,
  explicitly `cd "<repo-root>/worktrees/<name>"` before running builds, tests,
  linters, or git commands.

## 4. Verify and Commit Against the Worktree Branch

1. Run the project's test, lint, and build checks inside
   `<repo-root>/worktrees/<name>`.
2. Review `git status` and `git diff` inside `<repo-root>/worktrees/<name>` to
   confirm only scoped changes are included.
3. Commit your changes to the worktree branch:
   ```bash
   cd "<repo-root>/worktrees/<name>" && git add -A && git commit -m "<type>: <summary>"
   ```
4. Verify the worktree is clean (`git status`) and the primary checkout was not
   modified.

## 5. Report Back

Summarize the worktree path (`worktrees/<name>`), branch name (`<name>`),
commit SHA, and verification results. Do not delete the worktree or merge into
`main` unless the user asks.
