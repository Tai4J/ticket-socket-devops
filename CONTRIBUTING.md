# Contributing

`main` is protected. All changes go through a pull request.

## Workflow

1. Pick or create an issue and assign yourself.
2. Create a branch from the latest `main`:
   ```
   git checkout main
   git pull
   git checkout -b feat/<issue-number>-short-name
   ```
3. Make your change and run the tests locally:
   ```
   python -m unittest -v
   ```
4. Stage only the files you changed, then commit and push:
   ```
   git status
   git add <files-you-changed>
   git commit -m "Short summary (#<issue-number>)"
   git push -u origin feat/<issue-number>-short-name
   ```
   Avoid `git add .`: it can pick up generated files such as `__pycache__/`. The repo's `.gitignore` already excludes them, but check `git status` before committing.
5. Open a pull request. Fill in every section of the template and write `Closes #<issue-number>`.
6. Request a review from your assigned reviewer.
7. Reply to every review comment, push fixes to the same branch, and merge only after 1 approval and a green `test` check.
8. Use **Squash and merge**, then delete the branch.

## Branch names

| Type | Pattern | Example |
|---|---|---|
| Feature | `feat/<issue>-<name>` | `feat/14-rate-limit` |
| Bug fix | `fix/<issue>-<name>` | `fix/20-empty-queue` |
| Docs | `docs/<issue>-<name>` | `docs/12-readme` |

Note: PR #17 (`feat/12-docs`) was opened before these naming rules were written. New docs branches should use the `docs/` prefix.

## Review rules

- Respond to a review request within one working day.
- Start each comment with its level:

| Level | Meaning | Example |
|---|---|---|
| **Blocking** | Must be fixed before merge | This endpoint does not check the user's role, so anyone can delete posts. |
| **Suggestion** | Worth changing, not required | This check appears in three places; could it be one function? |
| **Question** | Asking to understand | What happens if the list is empty? |
| **nit** | Minor style or typo | Typo in the variable name. |

- Not helpful: "LGTM" on a large PR, or "this is wrong" with no reason.
- AI review (e.g. GitHub Copilot) can do a first pass, but a teammate must approve.
- Approve when there is nothing blocking; otherwise choose **Request changes**.
