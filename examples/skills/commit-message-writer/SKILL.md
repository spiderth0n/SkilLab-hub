---
name: commit-message-writer
description: Write Conventional Commits messages from a staged git diff. Use when the user asks for a commit message or to describe their changes for git.
metadata:
  version: 1.0.0
  tags: git, commits, conventional-commits
---

# Commit message writer

1. Read the staged diff with `git diff --cached`.
2. Pick the type: feat, fix, docs, refactor, test, chore, perf or ci.
3. Write a subject of at most 72 characters in the imperative mood, e.g. `fix(api): handle empty query`.
4. Add a body only when the reason for the change is not obvious from the subject.
5. Add `BREAKING CHANGE:` in the footer when public behaviour changes.

Never invent changes that are not in the diff.
