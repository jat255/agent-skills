---
name: finish-task
description: |
  Clean up after a pull request is merged: close the tracked issue (kata and/or GitHub) with
  evidence, remove the worktree, delete the local and remote branch, then update the main
  checkout to the base branch and pull. Use when a PR has just merged, or when asked to finish,
  close out, or clean up a task, branch, or worktree.
compatibility: claude-code cursor codex gemini-cli opencode
allowed-tools:
  - Bash(git:*)
  - Bash(gh:*)
  - Bash(kata:*)
  - Read
  - Glob
  - Grep
---

# Finish Task

Tear down everything a merged pull request leaves behind: the tracked issue, the worktree, the
branch (local and remote), and the stale main checkout.

**Core principle:** confirm the merge before deleting anything. Every destructive step in this
skill is safe only because the PR merged; run them against an open or closed-unmerged PR and you
have thrown away unmerged work.

## Arguments

None required. Operates on the pull request for the current branch. The user may pass a PR
number, a PR URL, or a branch name when cleaning up work other than the current checkout.

## Quick Reference

| Step | Command shape |
|---|---|
| Find the PR for a branch | `gh pr view <branch> --json number,url,state,mergeCommit,body` |
| Main checkout | `git worktree list` (first entry is the main one) |
| Remove a worktree | `git worktree remove <path>` |
| Delete local branch | `git branch -D <branch>` (safe only after merge is confirmed) |
| Delete remote branch | `git push origin --delete <branch>` |
| Close a kata issue | `kata close <ref> --done --message "..." --commit <sha>` |

## Procedure

### 1. Confirm the PR merged

Resolve the PR (current branch, or the argument) and check its state:

```bash
gh pr view <branch-or-number> --json number,url,title,state,mergeCommit,headRefName,body
```

- `MERGED` → continue. Record the merge commit SHA; it is the evidence for closing the issue.
- `OPEN` → stop. Say so and point at `tend-pr`; merging is the user's call.
- `CLOSED` without merge → stop and ask. Deleting this branch destroys work nobody merged.
- No PR found → ask the user rather than guessing which branch they meant.

If the base branch is not obvious, read it from the PR (`baseRefName`) rather than assuming
`main`.

### 2. Close the tracked issue

**kata** (skip entirely if `kata --version` fails): find the refs that belong to this branch.
Sources, in order:

1. Refs stamped on the branch: search for issues whose `work.branch` metadata matches the branch
   name (`kata search <branch-slug>` and confirm with `kata show <ref> --agent`).
2. Refs in the PR body.
3. Refs the user passed as an argument.

For each open ref, close it with substantive prose and the merge commit as typed evidence:

```bash
kata close <ref> --done --message "Merged in <pr-url>; <what changed, one sentence>" --commit <merge-sha>
```

An already-closed ref needs nothing. A ref you cannot find needs a question to the user, not a
guess.

**GitHub**: an issue linked with `Closes #123` closes itself when the PR merges. Verify rather
than assume: `gh issue view <n> --json state`. If a linked issue is still open (the PR body used
a non-closing keyword, or the link was only in a comment), ask the user before closing it, since
the omission may have been deliberate.

### 3. Move to the main checkout

```bash
git worktree list          # first line is the main working tree
```

Every git step from here runs in the main checkout (`cd` there, or use `git -C <main>`). Never
delete the worktree you are standing in. If the current session's working directory is the
worktree about to be removed, say so plainly: the session itself should be restarted or
redirected after cleanup, because its cwd is about to stop existing.

### 4. Update the main checkout

```bash
git -C <main> checkout <base>
git -C <main> pull
```

Do this before deleting branches so the merge commit is local and the later `git branch` checks
see it.

### 5. Remove the worktree

Find the worktree whose branch is the merged one (`git worktree list --porcelain`) and remove
it:

```bash
git worktree remove <path>
```

If git refuses because the worktree has uncommitted changes or untracked files, **stop and show
the user** `git -C <path> status --short`. Uncommitted work in a worktree for a merged PR is a
surprise worth a conversation: either it belongs in a follow-up or it is safe to discard, and
that is the user's call. Use `--force` only when the user says so.

Symlinks into the main checkout (the ones `start-task` created: `.vscode/`, `CLAUDE.local.md`,
`.env`, and friends) disappear with the worktree; nothing extra to do for them.

### 6. Delete the branches

Local:

```bash
git branch -D <branch>
```

`-D` rather than `-d`: with a squash or rebase merge, git's ancestry check does not recognize
the branch as merged, so `-d` refuses even though the work is on the base branch. The merge was
confirmed in step 1, which is what makes `-D` safe here. Delete by name, one branch, never a
pattern.

Remote:

```bash
git ls-remote --exit-code origin refs/heads/<branch> && git push origin --delete <branch>
```

Many repositories delete the head branch automatically on merge; the `ls-remote` check makes
that case a no-op instead of an error. Finish with `git fetch --prune` so the remote-tracking
ref goes away too.

### 7. Report

One short list: issue closed (with ref), worktree removed, branches deleted, main checkout now
at `<base>` and up to date. If anything was skipped or needs the user (uncommitted changes, an
issue left open on purpose, a session sitting in a deleted directory), say it plainly.

## Common Mistakes

| Mistake | Consequence |
|---|---|
| Cleaning up before confirming the merge | Unmerged work deleted with no PR to recover it from |
| `git branch -d` on a squash-merged branch | Refusal misread as "not merged"; merge was already confirmed, use `-D` |
| Deleting the worktree you are standing in | The session's cwd vanishes mid-task |
| `--force` on a dirty worktree without asking | Uncommitted changes discarded silently |
| Closing a kata issue with a bare "done" | The ledger loses the evidence trail; close with prose and `--commit` |
| Assuming `Closes #` worked | A non-closing keyword leaves the issue open forever |
| Skipping the main-checkout pull | The next task branches from a stale base |

## Red Flags

- "The PR will probably be merged soon, I will clean up now" — step 1 exists because this
  ordering deletes unmerged work
- "`-d` failed, so the branch must not be merged" — squash merges fail the ancestry check; the
  PR state is the authority
- "I will force-remove the dirty worktree and mention it after" — stop and ask first
