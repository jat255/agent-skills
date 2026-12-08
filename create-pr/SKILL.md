---
name: create-pr
description: |
  Review the commits on the current branch locally, run the project's own checks, gate on what
  the review finds, draft a title and description, and open a pull request with the GitHub CLI.
  Use when the user asks to create, open, or submit a PR, or says a branch is ready for review.
  Built for teams with no automated PR review bot, so the local pass is the only review the
  change gets before a human opens it.
compatibility: claude-code cursor codex gemini-cli opencode
allowed-tools:
  - Bash(git:*)
  - Bash(gh:*)
  - Bash(make:*)
  - Read
  - Glob
  - Grep
---

# Create PR

Take a branch that is ready, review it properly, and open the pull request.

The review step is not decoration. On a team with no bot posting an automated review when the
branch is pushed, this pass is the only thing standing between the change and a human reviewer's
time. Treat it as the review that would otherwise have happened remotely.

## Arguments

None required. The user may pass free text describing the change, an issue number to link, or an
instruction to skip a phase. Honour those; otherwise infer everything from the branch.

## Shared references

Two files, installed as siblings of this skill under `review-pr/references/`, define behaviour
shared across `create-pr`, `review-pr`, and `tend-pr`:

- `review-dimensions.md` — what the review looks for, how to dispatch the passes, and the severity
  rubric. Read it before Phase 3.
- `project-checks.md` — how to find and run the project's own check command. Read it before
  Phase 2.

They live in one place so the three skills cannot drift apart. If they are missing because only
this skill was installed, say so and fall back to the condensed summaries in Phases 2 and 3.

---

## Phase 1: Pre-flight

Run these in order and stop at the first failure. Every one of them is cheap, and each protects
against wasting the expensive phases that follow. Report the failure plainly and do not continue.

1. **Base branch.** `gh repo view --json defaultBranchRef --jq '.defaultBranchRef.name'`. Call the
   result `DEFAULT`, and start with `BASE` set to it. Use `origin/BASE` in every command below.

   Then check whether the branch is **stacked** on another open PR. List the open PRs' head
   branches (`gh pr list --state open --json number,headRefName,url`), fetch them, and keep each
   head where `git merge-base --is-ancestor origin/<head> HEAD` succeeds and
   `git merge-base --is-ancestor origin/<head> origin/DEFAULT` fails. Several heads can match when
   the branch sits on a chain of PRs. The parent is the match with the fewest commits between it
   and `HEAD` (`git rev-list --count origin/<head>..HEAD`). If one exists, set `BASE` to the
   parent's branch and note its PR number as `PARENT_PR`. Then every later phase reviews and
   describes only this branch's own commits, and the PR targets the parent. Tell the user which
   PR you found and that the new PR will be stacked on it.
2. **Not on the base branch.** `git branch --show-current`. If it equals `BASE`, stop: the user
   needs a feature branch first.
3. **Authenticated.** `gh auth status`. On failure, stop and tell them to run `gh auth login`.
4. **No open PR already.** `gh pr list --head <branch> --state open --json url,title`. If one
   exists, give the URL and stop, pointing at `tend-pr` for addressing feedback.

   Use `gh pr list`, not `gh pr view`. `gh pr view` returns the branch's most recent pull request
   even when it is merged or closed, and branch names get reused, so it will stop you on a branch
   that is perfectly fine to work with.
5. **Clean working tree.** `git status --porcelain`. Anything uncommitted would be silently left
   out of the pull request. Show the user what is outstanding, offer a commit message generated
   from the diff, and stage the paths by name. Never `git add -A` or `git add .`; a sweep picks up
   scratch files, local configuration, and anything else that happens to be sitting there.

   If the user declines to commit, stop. A pull request that omits part of the change under review
   is worse than no pull request.
6. **Rebased.** `git fetch origin BASE --quiet`, then
   `git merge-base --is-ancestor origin/BASE HEAD`. If `origin/BASE` is not an ancestor, the branch
   is behind. Offer `git rebase origin/BASE`. Reviewing against a stale base produces findings
   about code that has already changed.
7. **Has commits.** `git log origin/BASE..HEAD --oneline`. Zero commits, nothing to review, stop.
8. **Upstream set.** `git rev-parse --abbrev-ref --symbolic-full-name @{u}`. If there is none,
   push with `git push -u origin HEAD` when you reach Phase 5.
9. **Fork check.** `gh repo view --json parent --jq '.parent.owner.login // empty'`. If this is a
   fork, note the upstream owner; the pull request targets the parent repository.

---

## Phase 2: Run the project's checks

Read `review-pr/references/project-checks.md` and follow it: find the command the project defines,
confirm with the user before anything slow, run it, and classify the result.

Condensed fallback if that file is unavailable: prefer a command named in the repo's own
contributor or agent documentation; otherwise `make check`, `just check`, the `check` script in
`package.json`, `devtools::check()` for an R package, or the configured Python test and lint tools.
A failure caused by this change is CRITICAL and blocks. A failure that already exists on the base
branch is INFO. A check you could not run is a gap to state, not a pass.

Do this before the review passes, not after. A failing type check or test tells you where to look,
and it costs far less than a full review of a change that does not build.

---

## Phase 3: Local review

### Scope

`git diff origin/BASE...HEAD --name-only` for the file list, and
`git diff origin/BASE...HEAD` for the diff itself. Three dots, so you see the change against the
merge base rather than against unrelated movement on the base branch.

Filter out, and say that you did: lock files (`package-lock.json`, `yarn.lock`, `poetry.lock`,
`uv.lock`, `renv.lock`), generated and built output (`*.min.js`, `dist/`, `build/`, vendored
directories), binaries and LFS pointers, and bulk data (`*.csv`, `*.xlsx`, `*.db`, snapshot
fixtures). If everything filters out, tell the user the review would be empty and ask whether to go
straight to Phase 5.

### Run the passes

Read `review-pr/references/review-dimensions.md` and follow it. It decides which dimensions apply,
how to dispatch them given your harness, how to handle a large diff, and how to verify findings
before reporting them.

Condensed fallback if that file is unavailable: correctness and failure modes, public API and
compatibility, test adequacy, and docs and changelog on every change; security only when the diff
touches rendering, file paths, subprocess, deserialization, credentials, or dependencies;
accessibility only when it touches user-facing markup, styling, or scripts.

The verification step in that file is not optional. Confirm every finding against the code before
it reaches the gate, discard the ones that do not hold up, and say how many you discarded. Findings
you have not checked will cost the user more time than they save.

---

## Phase 4: Gate

Present the findings grouped by severity, then apply the gate. The point is a deliberate decision
on each finding, not a rubber stamp and not an obstacle course.

- **CRITICAL or HIGH** → blocks. The user fixes them, or overrides with a stated reason. Record any
  override; it goes in the pull request description so the reviewer sees the same reasoning.
- **MEDIUM** → needs an explicit answer, one finding at a time: fix it, or accept it. Accepted ones
  are noted in the description. This is where a missing changelog entry or an undocumented public
  function lands, and those are exactly the things that get forgotten and then found by a human.
- **LOW and INFO** → shown, never blocking. Continue.

If the user fixes anything, re-run the affected checks from Phase 2 before continuing. Do not carry
a stale pass forward.

---

## Phase 5: Draft the pull request

Write from the **net diff** (`git diff origin/BASE...HEAD`). That is the source of truth. Commit
messages describe the journey: intermediate refactors, false starts, and work that was later
reverted. The reviewer is approving the destination. Use commit messages as background only.

### Title

Conventional commit format: `type: Description`, with an optional scope as `type(scope):
Description`.

Get the allowed types from the repo rather than assuming. If
`.github/workflows/*conventional*` exists, read the `types` list out of it and use exactly those.
Otherwise use `build`, `chore`, `ci`, `docs`, `feat`, `fix`, `perf`, `refactor`, `style`, `test`.

Follow the repo's own conventions for the description. Where the repo does not say, default to
sentence case, present tense, no trailing period, and under 72 characters. Where these projects
squash merge, the title becomes the commit message on the base branch, so it should read as a
description of the change, not as a description of the pull request.

### Description

If `.github/PULL_REQUEST_TEMPLATE.md` exists, fill in its sections and keep its headings. If not,
write:

- At the very top of the PR description, write a very human-friendly, 10,000 ft. summary of the change
  and its motivation. It should be no longer than two sentences.
- **Summary** — what changed and why, describing the final state against the base branch.
- **Review Notes** — anything a revewer they could not infer from the diff: decisions taken and
  alternatives rejected, deliberate departures from the issue's scope, and what is knowingly left
  out. Put these up front rather than burying them.
- **Testing** — what you ran and what it showed, including checks that were skipped or scoped down
  in Phase 2. Add brief detail about any tests added as part of the PR. Any accepted MEDIUM findings
  and any overrides from Phase 4, with their reasons.
- **Issue link** — `Closes #N` when the change closes an issue, or `Refs #N` when it is related.
  Ask if there is an issue and you cannot infer the number from the branch name or commits.

Write it for someone deciding whether to approve, not for someone who wants the whole story. Cover
what bears on that decision and nothing else. Specifically:

- Link to the diff instead of pasting code, configuration, or command output.
- Rationale about why a particular line is the way it is belongs in a comment next to that line.
  The description points there. Explaining it in both places means it goes stale in one.
- Say that verification happened and what it showed. Do not paste the log.
- No hard line breaks in the body. Let lines run long; hard wrapping breaks GitHub's rendering.
- No em-dashes for parentheses. Use brackets, or restructure the sentence.
- Cut command transcripts, prose that restates the diff, and detail that only mattered while
  writing the code.

Do not add a generated-by signature or attribution trailer.

### Confirm

Show the user the title and description and get approval before creating anything. Offer edits.

---

## Phase 6: Create

1. `git push`, with `-u origin HEAD` if Phase 1 found no upstream.
2. `gh pr create --title "<title>" --body-file <path>`.

   Write the body to a temporary file and pass `--body-file`. Do not use `--body` with a heredoc:
   a line consisting of `EOF` terminates it early, backticks and `$` need escaping, and a long body
   can exceed the argument limit. `--body-file` has none of these failure modes.

   Add `--base <BASE>`, and target the parent repository if Phase 1 found a fork.
3. **Stack it.** If Phase 1 found `PARENT_PR`, link the two PRs with
   `gh stack link <PARENT_PR> <new PR number>`. This creates a stack on GitHub, or adds the new PR
   to the parent's stack if the parent already has one. `link` reads nothing from local stack
   tracking, so it also works from a separate worktree. Setting `--base` alone gives a PR that
   targets the parent without belonging to a stack, and GitHub's stack view and `gh stack merge`
   then ignore it.

   Before linking, check that the parent is the top of its stack (`gh stack view --json` from the
   parent's checkout, or the stack panel on the parent PR). A stack is a single chain, so if
   another PR is already stacked on the parent, stop and ask the user where the new PR belongs.
   If `gh stack` is not installed, say so and leave the PR with only `--base` set.
4. Show the URL.
5. Tell the user to run `tend-pr` once reviews come in, and mention that since no bot will review
   this, the findings from Phase 3 are the review it got.

---

## When things fail

- **Pre-flight failure** → stop and say which check failed. Nothing expensive has run yet.
- **A review pass fails or times out** → tell the user which dimension was lost and ask whether to
  continue without it. Never quietly present a partial review as a complete one.
- **`gh` not authenticated** → `gh auth login`.
- **Push rejected** → usually the branch moved. Show the error and offer to fetch and rebase.
- **`gh pr create` fails** → show the error, keep the drafted title and body, and give the user the
  command to run by hand. Do not discard the draft.
