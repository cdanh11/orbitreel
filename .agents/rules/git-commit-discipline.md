---
description: Mandatory atomic Git commit discipline: commit each completed file or small feature immediately instead of batching many files together.
---

# Git Commit Discipline

1. **Commit Immediately Per File / Small Feature**:
   - Whenever you finish creating or editing a single file, a single small feature, or one discrete logical unit, create a focused Git commit right away before moving on to the next unrelated file or feature.
   - Never accumulate or batch many modified/untracked files across different modules into one monolithic commit.

2. **Explicit Staging Only**:
   - Stage only the specific file(s) belonging to the completed unit (`git add <exact-path>`).
   - Avoid `git add .` or `git add -A` when unrelated changes exist in the working tree.

3. **Conventional Commit Naming**:
   - Follow the repository's commit prefix convention (`feature/<scope>: ...`, `fix/<scope>: ...`, `chore/<scope>: ...`, `docs/<scope>: ...`, `test/<scope>: ...`) with a clear, concise subject describing that exact file or logical unit.

4. **Exception for Tightly Coupled Pairs**:
   - Only group 2–3 files in one commit when they cannot build or pass syntax checks independently (e.g., adding a new route file and registering it in `router.py`, or a schema change plus its migration); even then, keep each commit strictly scoped to one small logical unit.

5. **Local Commits Only**:
   - Never run `git push` to remote unless the user explicitly asks.

6. **Commit Author Identity**:
   - Always use local Git author `cdanh <danhcong6205@gmail.com>` (`git config user.name "cdanh"` and `git config user.email "danhcong6205@gmail.com"`) so commits are attributed to GitHub account `cdanh11`.
