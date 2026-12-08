---
name: start-task
description: |
  Use when the user asks to start, pick up, or work on a tracked task given a kata issue ref
  (abc4, proj#abc4, a full ULID) or a GitHub issue (123, #123, an issue URL), and the work
  should happen away from the current checkout. Sets up an isolated git worktree that carries
  over the git-ignored files a dev environment needs, does the work, and leaves a draft PR.
compatibility: claude-code cursor codex gemini-cli opencode
allowed-tools:
  - Bash(git:*)
  - Bash(gh:*)
  - Bash(kata:*)
  - Read
  - Write
  - Edit
  - Glob
  - Grep
---

# Start Task

## Overview

Turn a tracked issue into a running piece of work: resolve the issue, claim it, build an
isolated worktree that behaves like the main checkout, do the work, and stop at a draft PR.

**Core principle:** a fresh worktree is not a working environment. Git gives you tracked files
only; everything a dev environment needs beyond that (editor settings, local agent instructions,
env files, installed dependencies) has to be linked in or rebuilt on purpose.

**The skill stops at a draft PR.** It never merges, never marks a PR ready, and never closes the
issue. Those are the user's calls.

## When to Use

- "start work on abc4", "pick up kata#abc4", "work on issue #123", "/start-task <ref>"
- Any tracked task that should not disturb the current checkout

**Do not use when:** the user wants a quick edit in the checkout they are already in, the task has
no issue behind it, or you are already inside a worktree created for that same issue.

## Quick Reference

| Step | Command shape |
|---|---|
| Read a kata issue | `kata show <ref> --agent` |
| Read a GitHub issue | `gh issue view <n> --json number,title,body,labels,url` |
| Claim | `kata claim <ref>` / `gh issue edit <n> --add-assignee @me` |
| Main checkout | `git worktree list` (first entry is the main one) |
| Create worktree | `git worktree add --no-track -b <branch> ~/git_repos/worktrees/<repo>/<branch-with-dashes> origin/<default>` |
| Create worktree (T3 Code) | `t3_worktree_handoff` with `branch`, `baseRef`, `continuationPrompt` |
| List ignored files | `git status --ignored --porcelain` |
| Repo labels | `gh label list --limit 100` |

## Procedure

### 1. Resolve the ref

| Argument looks like | Treat as |
|---|---|
| `123`, `#123`, `https://github.com/o/r/issues/123` | GitHub issue |
| `abc4`, `proj#abc4`, a 26-character ULID | kata issue |
| nothing | ask; offer `kata next --unowned --agent` as a starting point |

Bare digits are GitHub. kata short_ids are ULID-derived and contain letters. If a ref is genuinely
ambiguous or resolves in neither tracker, ask rather than guess: starting the wrong task wastes the
whole setup.

Read the issue in full, including comments, before anything else. Summarize it back in two or three
sentences so the user can correct a misread before a worktree exists.

### 2. Find the main checkout

```bash
git worktree list          # first line is the main working tree
```

Run `git worktree add` from the main checkout. If the current
directory is already a linked worktree, move to the main one first. Never nest a worktree inside
another worktree.

Note whether `.roborev.toml` is present: it decides whether step 8 applies.

### 3. Claim the issue

- kata: `kata claim <ref>`
- GitHub: `gh issue edit <n> --add-assignee @me`

Claiming before the work starts is what stops two agents from taking the same issue.

### 4. Create the worktree

Name the branch `<ref-or-number>-<slug>`, where the slug is a short semantic phrase from the
issue title (`246-fix-jest-harness`, not `246-issue`). Prefix it `jat255/` when the repo is shared
rather than personal. Check the remote owner (`gh repo view --json owner,nameWithOwner`); a repo
owned by an organization or another user is shared.

The worktree goes in `/Users/josh/git_repos/worktrees/<repo>/<branch>`, with each `/` in the
branch name replaced by `-`. This is the path T3 Code uses, so worktrees made either way end up in
one place. Keep that folder name to 40 characters or fewer: T3 replaces a longer one with a
23-character prefix and a hash.

Branch from the remote's default branch, fetched first, so the work starts from the latest base
rather than from whatever the main checkout happens to have out:

```bash
git fetch origin main
git worktree add --no-track -b jat255/246-fix-jest-harness \
  /Users/josh/git_repos/worktrees/shinylive/jat255-246-fix-jest-harness origin/main
```

If the work depends on an open PR that has not merged yet, branch from that PR's branch instead
(`origin/<parent-branch>`, or `baseRef` in the T3 handoff below). Ask the user when the issue
does not make the dependency clear. create-pr finds the parent from the branch's history and
stacks the new PR on it. Otherwise, use the repo's default branch in place of `main`. Keep
`--no-track`. Without it, the new branch
tracks `origin/main`, and an editor's "Sync Changes" button then pushes the feature commits
straight to the default branch. The branch gets its own upstream on its first push
(`git push -u origin <branch>`). The GitHub Pull Requests extension finds the PR through that
upstream.

The worktree folder is outside the repository, so nothing needs adding to `.git/info/exclude`.

#### In T3 Code: hand off instead

If the `t3_worktree_handoff` tool is available (it is a deferred T3 MCP tool, so load it with
ToolSearch first), the session is running in T3 Code. Create the worktree with that tool, not with
`git worktree add`. T3 does not know about a worktree made in the shell, so the thread's details
panel keeps showing the main checkout's branch and diff while the agent works somewhere else.

```
t3_worktree_handoff(
  branch: "jat255/246-fix-jest-harness",
  baseRef: "main",              # the repo's default branch
  startFromOrigin: true,        # fetch and start from origin/<default>
  continuationPrompt: "Continue /start-task for <ref> from step 5 (link the git-ignored dev files). Issue summary: <two or three sentences>."
)
```

- Use the same branch name as above. T3 creates the worktree at the path described above.
- If the handoff fails with "must be an absolute folder", T3's worktree location setting is a
  relative path. Ask the user to set it to `/Users/josh/git_repos/worktrees` in Settings →
  Worktrees, or create the worktree in the shell at the same path.
- Make the handoff the **last call in the turn**. The move ends the live session, and the
  `continuationPrompt` starts the next turn in the new worktree. Without it, the thread stops and
  waits. Put the issue summary in the prompt, because the resumed session needs it to continue.
- If the call fails because the thread already has a worktree, skip it and continue from step 5 in
  that worktree.
- After the session resumes, confirm the location with `git worktree list` and the upstream with
  `git branch -vv`. If the branch tracks the default branch, run `git branch --unset-upstream`, for
  the same reason as `--no-track` above.
- The handoff runs the project's setup script by default. Still do step 6, because the setup
  script may not install every dependency.

### 5. Link the git-ignored dev files

Symlink these from the main checkout when they exist and git actually ignores them:

```
.posit/
CLAUDE.local.md              AGENTS.local.md
.claude/settings.local.json  .mcp.json  .mcp.local.json
.env  .env.*                 .envrc
.roborev.toml
```

Symlink rather than copy, so a change to local agent instructions applies to
both checkouts and secrets stay in one place on disk. Point at the main checkout with an absolute
path, and link the directory itself rather than its contents:

```bash
MAIN=$(git worktree list --porcelain | head -1 | cut -d' ' -f2)
ln -s "$MAIN/.posit" .posit
```

**Copy `.vscode/` rather than linking it.** Each worktree sets its own `window.title` so several
editor windows are easy to tell apart, and a symlinked `settings.json` would apply the worktree's
title to the main checkout as well:

```bash
[ -d "$MAIN/.vscode" ] && cp -R "$MAIN/.vscode" .vscode
```

Then set `window.title` in the worktree's `.vscode/settings.json`, creating the directory and file
if the main checkout has neither. The draft PR does not exist yet, so title the window with the
repo and branch names; step 9 inserts the PR number once one exists:

```json
{
  "window.title": "repo-name - branch-name"
}
```

If `settings.json` already exists, merge the key into it. The file is JSONC and may contain
comments, so edit it in place rather than regenerating it. If `.vscode` is tracked in git rather
than ignored, skip the title entirely: editing a tracked settings file would put the worktree's
title into the branch's diff.

Two things to check before each link, and before the `.vscode` copy:

- **The path is ignored** (`git check-ignore -q <path>`). A tracked file is already in the
  worktree, and replacing it with a symlink creates a spurious diff.
- **Nothing is there already.** Use `ln -s` without `-f`, so an existing file stops you instead of
  disappearing.

Then look for anything else the project keeps out of git:

```bash
git status --ignored --porcelain | grep '^!!'
```

Skip build and dependency artifacts: `node_modules`, `.venv`, `venv`, `target`, `dist`, `build`,
`.next`, `__pycache__`, `.pytest_cache`, `.ruff_cache`, `.turbo`, `coverage`. **Never link these
either.** A virtualenv bakes in absolute paths, and sharing installed dependencies across
branches means a dependency change on one branch silently breaks the other. They get rebuilt in step 6.

**List whatever remains and ask before linking it.** Project-specific local config is common and
unguessable.

### 6. Rebuild the environment

The worktree has no dependencies installed. Find the project's setup command and run it in the
worktree:

| Signal | Command |
|---|---|
| `uv.lock` | `uv sync` |
| `package-lock.json` / `pnpm-lock.yaml` | `npm ci` / `pnpm install --frozen-lockfile` |
| a `setup` or `deps` target in the Makefile | `make setup` |
| `Cargo.toml`, `go.mod` | built on first `cargo`/`go` command; nothing to do |

If the project documents a different setup step, follow that instead. Skipping this leaves a
worktree where every test run fails for reasons unrelated to the task.

### 7. Do the work

Work in the worktree from here on. Follow the normal development workflow: the brainstorming skill
for the design gate, then test-driven development. The issue body is the requirement, not the
design; if the issue is ambiguous, resolve it with the user before writing code.

### 8. Commit, and clear roborev before pushing

Commit in logical units with real messages.

Where `.roborev.toml` exists, do not push until the review of the commit clears: `roborev show HEAD`,
fix or consciously dismiss each finding, `roborev comment --job <id> "..."` to record what you did,
then `roborev close <id>`. Pushing ahead of the review ships a commit that is already known to be
defective.

### 9. Open a draft PR

**Use the create-pr skill.** It already runs the project's checks, gates on what the review finds,
and drafts the description. Do not re-implement any of that here.

This skill adds four things on top:

1. **Draft.** The PR opens as a draft (`gh pr create --draft`, or `gh pr ready --undo` if create-pr
   opened it ready).
2. **Labels that exist.** Read `gh label list --limit 100` and apply the matching ones, preferring a
   manual-review label (`needs-manual-review` or the repo's equivalent) when the repo defines one.
   Never invent a label; `gh` fails on unknown labels and takes the PR creation down with it.
3. **A link back to the issue.**
   - GitHub: `Closes #123` in the PR body.
   - kata: the ref in the PR body, plus `kata comment <ref> --body "PR: <url>"`.
4. **The PR number in the window title.** Once the draft PR exists, update `window.title` in the
   worktree's `.vscode/settings.json` from `repo-name - branch-name` to
   `repo-name (#123) - branch-name`.

### 10. Report

Give the user the worktree path, the branch name, and the PR URL, and say plainly what is left:
the PR is a draft, and the issue is still open.

## Common Mistakes

| Mistake | Consequence |
|---|---|
| Creating the worktree before reading the issue | Branch name describes the wrong work and has to be redone |
| Linking dependency dirs (`node_modules`, `.venv`) | Branches share installed packages; a virtualenv's absolute paths point at the wrong tree |
| Skipping the dependency install | Every test fails; time is lost debugging the environment |
| Branching from `origin/main` without `--no-track` | The branch tracks main; "Sync Changes" pushes unreviewed commits to it, and the PR extension never finds the PR |
| Running `git worktree add` in T3 Code | T3 does not track the worktree; the thread panel shows the main checkout's branch and changes |
| Pushing before roborev clears | Ships a commit with known findings; the next review reports them again |
| Closing the issue after opening the PR | Asserts the work is complete when nothing has been reviewed |
| Marking the PR ready | The manual review this workflow exists to get never happens |

## Red Flags

- "The worktree is basically the same as the main checkout" — it has no ignored files and no
  dependencies until you put them there
- "I will install dependencies once a test fails" — install them in step 6
- "The findings are minor, I will push and fix after" — the branch is then blocked on a re-review
- "The work is done, so I will close the issue" — closing asserts completed and verified work;
  a draft PR is neither
