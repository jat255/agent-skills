---
name: review-pr
description: |
  Review a pull request, yours or someone else's, and present structured findings to whoever is
  reviewing. Runs the project's own checks against the change and works through structured review
  passes. Reviews a branch you already have checked out in place, or checks the PR out in an
  isolated worktree when you do not have it. Use when asked to review a PR, look at a PR, give
  feedback on a PR, or check over your own PR before asking for review, given a number, a GitHub
  URL, or nothing when the current branch has one. Also explains what a pull request does in plain
  language, with its key implementation decisions and a file-by-file breakdown with line references,
  so use it when asked what a PR does, to explain a PR, to walk through a PR file by file, or to show
  what a PR changes in practice. Also use it to understand a large PR or get up to speed on one: large
  changes get a guided walkthrough of the design. Drafts comments but never posts unprompted.
compatibility: claude-code cursor codex gemini-cli opencode
allowed-tools:
  - Bash(git:*)
  - Bash(gh:*)
  - Bash(make:*)
  - Read
  - Glob
  - Grep
  - mcp__t3-code__t3_worktree_status
  - mcp__t3-code__t3_worktree_handoff
  - mcp__t3-code__link_pull_request
  - mcp__t3-code__html_preview
  - mcp__t3-code__html_render
---

# Review PR

Take a pull request, get it into a workspace, review it properly, and hand back a plain-language
account of what it does alongside a structured analysis of where to spend attention.

**This is the review.** No bot has looked at this pull request and none will. Nothing was posted
automatically, and no automated pass flagged the obvious problems before a human arrived. Whatever
this misses reaches the base branch unless someone catches it unaided.

That raises the bar, because there is no second net underneath. It also means the mechanical
problems are all still present, since nothing swept them up, so expect to spend effort on things an
automated reviewer elsewhere would have handled already.

**It informs the review; it does not replace it.** Findings go to the person running it, not to the
pull request. Nothing is posted without explicit confirmation.

## Two modes

The skill works the same way whether the pull request is yours or someone else's, but a few phases
differ, and it establishes which in Phase 1.

- **Reviewing someone else's** — the output helps you decide what to raise, and Phase 10 drafts
  comments to leave on their pull request.
- **Reviewing your own**, before asking for review or after pushing changes — the output is a list
  of things to fix while it is still cheap and private. Phase 10 offers to fix them or hand them to
  `tend-pr` instead of drafting comments to post on your own pull request. This is the pass a bot
  would have run for you on push, so run it before you put the request in front of a colleague.

`tend-pr` covers the neighboring case: an open pull request that already has feedback on it. Use
this skill to *find* problems, and `tend-pr` to *act on* what reviewers said.

## Arguments

A pull request number (`1234`) or a GitHub URL
(`https://github.com/posit-dev/py-shiny/pull/1234`).

If nothing is given, try `gh pr view --json number` for the current branch and use that, saying
which pull request you picked. If the branch has none, ask.

Validate before putting anything in a command. A bare number must match `^[0-9]+$`. A URL must
match `^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/pull/[0-9]+$`. Reject anything with
shell metacharacters and ask again.

## Shared references

`references/review-dimensions.md` and `references/project-checks.md`, alongside this skill, define
the review passes and the check-running procedure. They are shared with `create-pr` and `tend-pr`
so the three cannot drift apart. Read them at the phases that call for them.

`references/guided-walkthrough.md` defines how this skill presents a large change. Only this skill
uses it. Read it when Phase 3 chooses guided mode.

---

## Phase 1: Resolve the pull request

For a bare number, use the current repository. For a URL, extract `owner/repo` and pass
`-R owner/repo`.

```
gh pr view <number> [-R owner/repo] --json number,title,body,url,state,isDraft,baseRefName,headRefName,headRefOid,isCrossRepository,additions,deletions,changedFiles,author
```

Keep the number, title, body, URL, base branch, head branch, head SHA, and `owner/repo`. The body
matters: the author's stated intent is what you check the implementation against in Phase 8.

### Whose is it

Compare the author against `gh api user --jq .login`. This decides the framing in Phase 9 and the
behaviour of Phase 10. Say which mode you are in, so the user can correct you when they are
reviewing a colleague's work on a shared branch or looking at their own from a reviewer's seat.

### Summary

Show number, title, URL, additions and deletions across changed files, `base ← head`, and the
author, before doing anything expensive.

### Link the pull request in T3 Code

If the `link_pull_request` tool is available (load it with ToolSearch if it is deferred), call it
now with the pull request's `url`. T3 shows the pull request pane only for a thread with a linked
pull request. Do this whether the review runs in place or in a worktree. The link stays with the
thread through a worktree handoff. If the call fails, say so and continue with the review.

### Is it ready to review

Check, and warn without blocking:

- **Draft status** from `isDraft`. Someone else's draft may still deserve early architectural
  feedback; your own draft is exactly when this skill is most useful.
- **CI status** via `gh pr checks <number>`. Failing checks mean work the author already knows
  about. Pending checks mean findings may be overtaken.
- **Movement since the last review.** Compare the latest review timestamp from
  `gh pr view <number> --json reviews` against the head commit date. If there are commits since the
  last review, say what changed; if nobody has reviewed it, say that.

Report and ask whether to continue. This is advice, not a gate.

---

## Phase 2: Choose a workspace

Work out where to review from before creating anything. Three cases, in order.

### A. The branch is already checked out

Check whether the head branch is here: compare `git branch --show-current`, and look through
`git worktree list --porcelain` for the branch in another worktree of this repository. This is the
normal case for your own pull request, and it needs no worktree at all.

Before using the checkout, reconcile it against the pull request:

- **Compare `git rev-parse HEAD` against the pull request's head SHA.** If they match, continue.
  - **Local is ahead** (commits not yet pushed) → say so and ask which to review. Default to the
    local HEAD, since that is what will be pushed, and note in the output that the review covers
    unpushed work the pull request does not yet show.
  - **Local is behind** → offer `git pull --ff-only`. If the user declines, review the local state
    and say clearly that the pull request contains commits the review did not cover.
  - **Diverged** → do not guess. Show both and ask.
- **Check `git status --porcelain`.** Uncommitted changes mean work in progress sitting on top of
  the change under review. Show them and ask whether to include them. Default to reviewing `HEAD`
  and stating which files were left out. Findings about a half-finished edit waste the user's time.

Set the workspace to the repository or the existing worktree path, and record that **you did not
create it**. Phase 11 depends on this.

### B. Isolation was requested, or the branch is not here

Create a worktree when the branch is not checked out, when the pull request belongs to another
repository, or when the user wants isolation so they can keep working while the review runs.

**Locate the repository.** For a bare number, the current one. For a URL, look for
`~/git_repos/<repo>`. If it is not there, stop and ask where the clone is rather than cloning one.

**Create the worktree.** Worktrees go in `/Users/josh/git_repos/worktrees/<repo>/`, one directory
per piece of work named `<number>-<slug>`, where the slug is a short semantic description from the
head branch or the title. For pull request 1234 on py-shiny about checkbox keys, that is
`~/git_repos/worktrees/py-shiny/1234-checkbox-int-keys`. Create the `<repo>` directory if it is
missing.

Pass the directory to git rather than changing into it. `git -C <repo> ...` keeps each command
independent, which matters because parallel calls can share a shell and a `cd` in one leaks into
another, sending a command at the wrong repository.

Check for leftovers from a previous review:

```
git -C <repo> worktree list
git -C <repo> branch --list pr-review-<number>
```

Match the worktree by its branch, `[pr-review-<number>]`, and use the path from that listing as
`<worktree>`. The folder name varies, because T3 can add a hash to it.

If either exists, run `git -C <worktree> status --porcelain` first. Uncommitted changes there may
be the user's own notes or experiments, so show them and ask before removing anything. Once it is
clear, or the user confirms:

```
git -C <repo> worktree remove <worktree> --force
git -C <repo> branch -D pr-review-<number>
```

Only ever remove a worktree that is under `/Users/josh/git_repos/worktrees/<repo>/` and has
`pr-review-<number>` checked out, and only ever delete a branch named `pr-review-<number>`. Never remove the worktree you are currently in, and never delete
a branch you did not create. If removal fails, show the error and stop; do not work around it by
choosing another name, because a stale worktree usually means something else is going on.

**In T3 Code, hand the thread off to the worktree.** Use this route when all of these are true:

- The `t3_worktree_handoff` tool is available (load it with ToolSearch if it is deferred).
- `t3_worktree_status` reports that this thread has no worktree attached.
- The pull request belongs to the repository that is this thread's project root. The handoff
  always branches from the thread's own project, so a pull request against another clone takes
  the plain git route below.

Otherwise skip to the plain git route below.

Do the leftover check above first. T3 chooses the folder name: the branch name, sometimes followed
by a hash (`pr-review-<number>-<hash>`). Never build this path yourself. Then fetch the head
commit so it exists locally, without creating a branch (the handoff creates the branch itself and
fails when it already exists):

```
git -C <repo> fetch origin pull/<number>/head --quiet
git -C <repo> cat-file -e <headRefOid>^{commit}
```

Call `t3_worktree_handoff` with:

- `branch`: `pr-review-<number>`
- `baseRef`: the `headRefOid` from Phase 1, so the worktree starts at exactly the commit under
  review
- `startFromOrigin`: `false`, because the base is a commit SHA, not a remote branch
- `continuationPrompt`: everything the next turn needs, since the move ends this session. Include
  the skill name, the pull request URL, number, `owner/repo`, base and head branch names,
  `headRefOid`, `isCrossRepository`, whose pull request it is, any request for a guided walkthrough or
  a full report, anything else the user decided so far, and the instruction to resume at "After the T3 handoff" in Phase 2.

The handoff must be the last tool call of the turn. Before calling it, tell the user that the
thread is moving to the worktree and the review continues there.

**After the T3 handoff.** In the resumed turn, the thread runs inside the new worktree. Confirm
`git rev-parse HEAD` equals `headRefOid`; if it does not, stop and show both. Then run the
upstream and `github-pr-owner-number` commands below, with `<repo>` replaced by the worktree path
(they edit the shared repository config, so either path works). Record the worktree path from
`git rev-parse --show-toplevel` and that **you created this worktree through T3**, and continue with "Load the repo's conventions".

**Plain git route.** Fetch and create:

```
git -C <repo> fetch origin pull/<number>/head:pr-review-<number> --quiet
git -C <repo> worktree add <worktree> pr-review-<number>
```

Link the branch to the pull request, so the GitHub Pull Requests extension in VS Code or Positron
shows the PR view when the user opens the worktree. A `pull/<number>/head` fetch leaves the branch
with no upstream, and the extension finds a checkout's pull request from its upstream or from its
own config key. When `isCrossRepository` is false, track the head branch:

```
git -C <repo> fetch origin <headRefName> --quiet
git -C <repo> branch --set-upstream-to=origin/<headRefName> pr-review-<number>
```

In every case, including forks where there is no `origin` branch to track, set the extension's key,
where `<owner>/<repo>` is the base repository:

```
git -C <repo> config --replace-all branch.pr-review-<number>.github-pr-owner-number "<owner>#<repo>#<number>"
```

Record that **you created this worktree**.

### C. Neither works

If the branch is not checked out and there is no local clone, say so and stop. Do not clone
unprompted.

### Rebase a stale stack before reviewing

A pull request that was stacked on another one can keep that parent's commits after the parent
merges. This happens when the parent was rebased, amended, or squashed before it merged, so the
base branch has different copies of the same work. The diff then mixes the parent's old work into
this review, the line counts are wrong, and the pull request often conflicts with its base. Fix
this before Phase 3, so that every later phase reviews the tree that would merge.

Check for it:

```
git -C <workspace> fetch origin <base> --quiet
git -C <workspace> log --oneline origin/<base>..HEAD
git -C <workspace> cherry -v origin/<base> HEAD
```

The stack is stale when the oldest commits in that log belong to a parent pull request that has
merged. Signs: the description says "stacked on" a pull request whose state is `MERGED`; the
subjects of those commits match commits on the base branch; `mergeable` is `CONFLICTING`. Find the
last commit of the parent's work (`<last-stale>`). If the boundary is not clear, show the log and
ask.

Then:

- **In a worktree you created**, rebase only this pull request's own commits onto the base. Do it
  without asking, because the branch is a local review copy:

  ```
  git -C <workspace> rebase --onto origin/<base> <last-stale>
  ```

  If the rebase stops on a conflict, run `git -C <workspace> rebase --abort`. Then review the
  original head and report the stale stack as a HIGH finding, with the conflicting files.
- **In an existing checkout**, the branch belongs to the user. Ask before you rebase it.

Never push the rebased branch during the review. In the report, give the SHAs of the rebased head and
the original head. Record the stale stack as a HIGH finding, so the author knows to push the
rebase and update a "stacked on" line in the description. CI results describe the original head and
not the rebased tree, so on a stale stack run the Phase 5 checks locally.

### Load the repo's conventions

Read the context files listed in `references/review-dimensions.md`, from the workspace you settled
on, not from wherever this skill was invoked. A pull request against another repository is judged by
that repository's conventions. Say which files you loaded.

---

## Phase 3: The diff

Run everything below with `git -C <workspace>`, whether that is a worktree or an existing checkout.

```
git -C <workspace> fetch origin <base> --quiet
git -C <workspace> diff origin/<base>...HEAD --stat
git -C <workspace> diff origin/<base>...HEAD --name-only
```

Confirm the merge base with `git -C <workspace> merge-base origin/<base> HEAD`. If there is no
common ancestor, warn and fall back to a two-dot diff, noting that it will include unrelated
movement on the base branch.

Filter and say what you filtered: lock files, generated and built output, vendored directories,
binaries and LFS pointers, bulk data and snapshot fixtures. If everything filters out, say so and
skip to Phase 10.

### Count changed lines by kind

The headline additions and deletions treat a one-line fix with three hundred lines of tests the same
as three hundred lines of new behaviour. Split the count so the reader knows how much code under
review changes what the software does.

Get per-file counts across every changed file, including the ones filtered above:

```
git -C <workspace> diff origin/<base>...HEAD --numstat
```

Put each file in exactly one bucket, by its role in this repository:

- **Functional** — code that ships and runs: library and application source, and scripts or
  templates the package installs or executes at runtime.
- **Tests** — test files, test helpers, fixtures, and snapshots. Use the repository's own layout
  (`tests/`, `tests/testthat/`, `__tests__/`, `test_*.py`, `*_test.go`, `*.test.ts`, `*.spec.ts`,
  and similar) rather than guessing from the file name alone.
- **Other** — everything else: CI and workflow files (`.github/`, and similar), documentation,
  changelogs, examples, build and packaging configuration, dependency manifests, lock files, and
  generated output.

When a file fits more than one bucket (an example app the docs build executes, a helper used by
both the library and its tests), choose the bucket that matches what a change to it affects, and
list it as a judgment call in the report.

Then sum each bucket with git rather than by hand, passing that bucket's file list as pathspecs:

```
git -C <workspace> diff origin/<base>...HEAD --shortstat -- <functional files>
git -C <workspace> diff origin/<base>...HEAD --shortstat -- <test files>
git -C <workspace> diff origin/<base>...HEAD --shortstat -- <other files>
```

The three buckets must add up to the total from `--shortstat` with no pathspec. If they do not, a
file is missing or counted twice; fix the classification before reporting. Binary files have no
line counts (`-` in `--numstat`), so report them as a file count in their bucket.

Report how much of **Other** is filtered or generated content, since a lock file update can be
thousands of lines that need no reading. If the total differs from the Phase 1 additions and
deletions, say why: unpushed commits, excluded uncommitted work, or a base branch that moved.

Estimate the size. Past roughly 80k tokens, switch to the slicing strategy in
`references/review-dimensions.md` and say how you split it.

### Choose guided or report mode

A large change needs its design understood before its details are worth reading. Choose one mode:

- **Guided** when the functional lines changed are more than about 500, or more than about 250
  across three or more subsystems.
- **Report** otherwise.

Count added plus deleted lines in the functional bucket only, without pure renames and moves: run
the functional `--shortstat` with `-M`, and pass both the old and the new path of each renamed file.
A subsystem is a part of the change with its own responsibility.

Say which mode you chose and why in one line, such as "Guided walkthrough: 3,035 functional lines
across five subsystems. Say 'report' for the full report instead." The user's choice wins at any
size, including one made in the original request.

In guided mode, read `references/guided-walkthrough.md` now. It sets the order from here: when
Phases 5 to 8 run, and what the user sees at each stop.

---

## Phase 4: Explain the change

In guided mode, stops 1 to 3 of `references/guided-walkthrough.md` replace this phase. Those stops
use the "File-by-file breakdown" and "Tone" sections below; the rest describes report mode.

Before the slow phases, work out what the change actually does and say it in plain language. This
is the part of the output that gets read first, and on unfamiliar code it is what makes the findings
legible at all. Print it as soon as you have it, then continue; do not hold it until the end.

Build it from the diff and the changed files, not from the pull request description. The description
is a claim about the change, and reading it back as explanation launders the author's intent into
apparent fact. Read the code, say what it does, and then say where the description and the code
disagree.

Cover, in this order:

- **The problem.** What was wrong or missing before, stated as what a user or a caller hit, not as
  an abstraction. "Passing an integer key raised `KeyError` on the second render" beats "improves
  key handling".
- **What it does.** The mechanism, in plain language: what now happens instead, and where the
  behaviour changes.
- **Key decisions.** The choices a reader would otherwise have to reverse-engineer, each with the
  alternative that was available and what it would have cost. If the reason is not in the diff or
  the description, say the reason is not stated rather than supplying a plausible one.
- **File by file.** Each changed file and what changes in it, with line references. See "File-by-file
  breakdown" below.
- **Start reading at.** Two or three `file:line` anchors, in the order that makes the rest of the
  change make sense.

### File-by-file breakdown

Walk through every changed file, so a reader can review the change one file at a time without
opening the diff first.

**Order.** Arrange files in the order the change builds up, not alphabetically. Start with the code
the rest depends on, such as a protocol, a data model, or a shared helper. Then cover the feature
that uses it, the other consumers (another language's implementation, a UI), shared fixtures,
tests, and packaging. Group files under a short heading for each layer, with one sentence on what
the layer is.

**Each file.** Give a heading with the repo-relative path and its line counts, such as
`src/pkg/_driver.py` (+109 −22), and mark a new file "new". Under it, write one bullet for each
distinct change. Each bullet names the function, class, or constant it touches, says what it now
does and what it did before, and gives the reason when the code or the description states one.

**Line references.** Every bullet that describes code has at least one `path:line` reference to the
head side of the diff, the line where the named function, class, or block starts. For a range,
write `path:120-184`. Take the numbers from the reviewed tree (`grep -n` in the workspace, or
`git -C <workspace> show HEAD:<path> | grep -n`), never from memory or from hunk headers, and check
each one before printing. When the harness renders links, write each reference as a Markdown link
to the absolute path in the workspace, such as
[`_driver.py:323`](/abs/workspace/src/pkg/_driver.py:323). In text bound for GitHub, link to the
pull request's diff instead.

**A large new file.** Split it into its sections, give each its line range and a sentence or two,
and name the main functions in each with their lines.

**Changes that reach past the feature.** When a change in a shared file also alters behaviour that
existing callers see, mark that in bold. Reviewers need to know which parts of the diff are already
in use and which are not yet called.

**Short entries.** Summarise these in one line each:

- Generated or synced copies and lock files: say what generates them and that CI checks them, if it
  does.
- Tests: describe the behaviours they cover, grouped, rather than listing every test name. Give the
  line of the first test in each group.
- Fixtures: say what the cases pin and how each suite reads them.

**Close** with one or two sentences that name where the risk is concentrated, with line references.
Past roughly forty files, cover the functional files in full and group the rest by directory, and
say which files you grouped.

### Tone

Write for a competent engineer who has not read this code. That is the whole brief.

- **No analogies.** Name the real mechanism. Reach for a comparison only when the mechanism has no
  name a reader could look up, and then keep it to one clause.
- **Keep the domain vocabulary.** Say "merge base", "reactive context", "connection pool". Define a
  term on first use when it is specific to this repository; do not replace it with a vaguer word.
- **No talking down.** No "imagine you have a box of…", no "basically", no exclamation, no
  reassurance about how simple it is.
- **Concrete over general.** Actual names, actual values, actual error text.

Plainness comes from short sentences and real nouns, not from simplified concepts.

---

## Phase 5: Run the checks

Follow `references/project-checks.md`, running in the workspace.

In guided mode, ask any question from this phase or Phase 6 before stop 1, and keep the results for
stop 4.

Unless a user explicitly specifies, if the remote PR's CI checks are green, rely on the CI findings
and skip running the checks locally. The exception is a branch you rebased in Phase 2, because CI
did not test that tree.

If you do want to run the checks locally, ask before running, and offer the scoped alternative:
the tests covering the changed paths, or the fast subset. On someone else's change the suite
may be long and the user may only want a reading. On your own you have probably run it already,
so ask rather than repeating it.

This is worth the time here more than anywhere else in the workflow. CI on these repositories may
be thin or absent, so a green pull request page is not evidence that the change works.

Distinguish failures the change caused from failures already on the base branch. Check out the base
branch and re-run if that is quick; otherwise read the failure, say which you believe it is, and
how confident you are. When reviewing in an existing checkout, do not switch branches underneath
the user to find out. Ask first, or leave it as a stated uncertainty.

---

## Phase 6: Demonstrate the change

Run the same thing against the base and against the head, and put the two results side by side. An
observed difference shows the reader what the change does faster than any description. A
demonstration that shows no difference, or the wrong one, is a finding.

In guided mode, keep the result for stop 4.

### Does a demonstration apply

- **No observable behaviour changes** (documentation, CI, formatting, a dependency bump with no
  API change): skip the phase and say why in one line.
- **A refactor that claims to preserve behaviour:** demonstrate only when an existing test or
  command already exercises the changed code. Identical output on both sides is the result.
- **Anything else:** continue.

### Pick the smallest demonstration

Take the first one that fits:

1. **A test the pull request adds or changes.** Run it on both sides. It should fail on the base
   and pass on the head. Copy the test file into the base tree; never edit the head. A new test
   that also passes on the base is a finding: it does not test the change.
2. **A short script or command.** A few lines that call the changed function, API, or CLI with the
   input from the Phase 4 "problem", and print the result. Write it to a temporary directory
   outside both trees (the session scratchpad if the harness has one, otherwise `mktemp -d`), so
   no checkout gains files. Run the identical script on both sides.
3. **A rendered result.** For a visual change (UI, plot, generated document), a pair of screenshots
   or rendered files, saved to the same temporary directory.

### Cost gate

Run the demonstration without asking when all of these are true:

- The workspace already has a working environment (the one Phase 5 used, or an existing virtualenv,
  R library, or `node_modules`), or one standard setup command (`uv sync`, `npm ci`) creates it.
- Each side finishes in about a minute.
- It needs no network access beyond package installs, no credentials, no external services, and no
  long-running process such as an app server.
- The pull request does not change dependencies, so both sides can use the same environment.

Otherwise, say what demonstration you would run and what it costs (a build step, a server,
credentials, a second environment, an estimate in minutes), and ask. A visual change that needs a
running app for its screenshots always goes to this question.

The demonstration executes the pull request's code. On someone else's pull request, if the code
path it exercises writes outside the workspace, makes network calls, or reads credentials, ask
before running it, even when the cost gate passes.

### Set up the base side

Do not switch branches in the workspace to get the base. Create a detached worktree at the merge
base from Phase 3:

```
git -C <repo> worktree add --detach /Users/josh/git_repos/worktrees/<repo>/pr-review-<number>-base <merge-base>
```

Do the Phase 2 leftover check against this path first. Record that **you created the base
worktree**; Phase 11 removes it.

Point one environment at each tree in turn, rather than building a second environment:

- **Python:** `PYTHONPATH=<tree>/<package root>`. An editable install can shadow that path, so
  print `<module>.__file__` on each side and confirm each run imported its own tree.
- **R:** `pkgload::load_all("<tree>")` at the top of the script.
- **JavaScript and TypeScript:** run from each tree. A required build step counts toward the cost
  gate.
- **Anything else:** use the project's own run command from each tree, and confirm which tree each
  run used.

### Record the result

Keep:

- the command or script, summarised in one line when it is longer than about fifteen lines;
- the base output and the head output, trimmed to the lines that show the difference, and say when
  you trimmed;
- one sentence that says what the difference shows.

Compare the result against the pull request's description. When the head does not do what the
description promises, or the base already behaves correctly, record a finding marked `[demo]`; it
goes through Phase 9 with the others. When the demonstration fails for a reason unrelated to the
change (a missing system library, a broken environment), report it under "Not covered" and do not
record a finding.

In report mode, print the before and after as soon as you have it, as with the Phase 4 explanation.

---

## Phase 7: Review passes

Follow `references/review-dimensions.md`: choose the applicable dimensions, dispatch them the way
your harness allows, and verify every finding against the code before it goes further.

In guided mode, keep the findings for stop 4. A finding that proves the map or a decision wrong goes
to the reader at the next stop, as a correction.

Give each pass the changed files, the diff, the repo context from Phase 2, paths relative to the
workspace, and the pull request's stated intent from its description.

If a pass fails or times out, say which dimension was lost and ask whether to continue. Do not
present a partial review as a complete one.

Reviewing your own work does not lower the bar. The temptation is to read the diff as you intended
it rather than as it is, so lean harder on the description as the contract: does the code do what
the pull request claims, for someone who was not there when you wrote it.

---

## Phase 8: Read it yourself

Put the pass results aside and read the important changed files the way a reviewer would. In guided
mode, finish this before stop 4.

The passes work at the level of patterns. This phase is for what only appears when someone holds
the whole change at once: components that each work but do not fit together, assumptions one side
makes that the other does not honour, contracts changed at one end only, failures that will be
silent in production, and the gap between what the description says and what the code does. Ask
what a user of this library will hit that the tests do not.

Mark anything found here as `[holistic]`. These are usually the findings worth the most, and the
ones no automated pass produces.

---

## Phase 9: Present findings

Merge duplicates across passes into one finding naming each source, resolve severity conflicts in
favour of the highest, and group by file with severity ordering inside each file.

The report opens with the Phase 4 explanation. Regenerate it rather than pasting it back: the review
passes and your own reading will have corrected some of what you believed about the change, and the
explanation is worth more than the findings to a reader who has not seen the code. Where the passes
contradicted the account you printed in Phase 4, say what you had wrong.

```
## PR #<number>: <title>

<url>
<additions>+ / <deletions>- across <changedFiles> files
<base> ← <head> · by <author>
Reviewed from: <workspace path, and whether it is your checkout or a created worktree>

| Kind       | Files | Added | Deleted |
|------------|------:|------:|--------:|
| Functional |   <n> |  +<n> |    -<n> |
| Tests      |   <n> |  +<n> |    -<n> |
| Other      |   <n> |  +<n> |    -<n> |
| **Total**  |   <n> |  +<n> |    -<n> |

[One line under the table: what Other consists of (CI, docs, config, lock files) and how many of
its lines are generated or filtered; binary files by bucket; and any files classified by judgment
call.]

### What this PR does

[The Phase 4 explanation, corrected by what the later phases found: the problem, what the change
does, the key decisions with their alternatives, and where to start reading. Same tone rules; no
analogies.]

### File by file

[The Phase 4 file-by-file breakdown, with its line references checked again against the reviewed
head. Correct any entry the later phases proved wrong.]

### Before and after

[The Phase 6 demonstration: the command, script, or test; the base output; the head output; and one
sentence on what the difference shows. Screenshots and rendered files by path. When the phase was
skipped, one line saying why; when the reason was cost, also what the demonstration would take.]

### Verdict

[Two or three sentences. Is this broadly sound, and what is the one thing to look at first.]

[Counts by severity. Checks run and their result. Dimensions skipped and why.]

### Findings

#### CRITICAL (<n>)
<file>:<line> — <what is wrong>
  → <why it matters, and what to do instead>

[Then HIGH, MEDIUM, LOW, INFO in the same shape. Omit any level with no findings.]

### Worth saying

[Only when something is genuinely well done. Omit the section rather than padding it; generic
praise makes the findings above read as generic too. Skip this entirely on your own pull
request.]

### Not covered

[Filtered files, skipped dimensions, checks that could not run, a demonstration that was skipped
or failed for environment reasons, uncommitted or unpushed work excluded in Phase 2, and how many
candidate findings were discarded in verification.]
```

### In guided mode

The reader has already seen the explanation, so replace "What this PR does" and "File by file" with
one section:

```
### Decisions

| ID | Decision | Reason | Your mark |
|----|----------|--------|-----------|
| D1 | <the choice> | stated / stated, contradicted by the code / inferred | agree / question / reject / not marked |

[Parked questions still open, one line each. Offer the full file-by-file breakdown on request.]
```

Under "Findings", put a **Design** group before CRITICAL: each decision the reader questioned or
rejected, and each finding about structure, ownership, or public surface, with its severity. The
rest keep the shape above. List the chunks that were not opened under "Not covered". Open the
report with the reader's main concern when they gave one, and say whether the findings support it.

### On your own pull request

Drop the diplomatic framing. "This will break for empty input" is more
useful to you than "consider whether empty input is handled".

---

## Phase 10: What to do with the findings

### Someone else's pull request

Offer to turn the findings into comments they can actually leave. Optional; the user may prefer to
write their own.

Draft each one as a reviewer would say it: anchored to a file and line, specific about the problem,
and phrased as a question where you are not certain. Skip anything not worth an author's time. A
review of twenty comments gets skimmed; five good ones get acted on.

After a guided walkthrough, draft a comment for each questioned or rejected decision first, as a
question about the choice and its alternative.

Show the drafts, let the user edit, cut, or reorder, then ask:

- **Copy them out** — the default. Print them ready to paste into GitHub.
- **Post them** — only on explicit confirmation, and only after the user has seen the exact text.
  Use `gh pr review <number> --comment --body-file <path>` for a summary, or the review comments
  API for line-anchored ones. Never approve or request changes on their behalf; that judgment
  carries their name.

### Your own pull request

Do not draft comments to post. After a guided walkthrough, list each questioned or rejected
decision as an item to settle before the line-level fixes. Offer instead:

- **Fix them now** — work through the findings in the current checkout. Sensible when they are
  small and the pull request has no reviews yet. Re-run the Phase 5 checks afterwards, and do not
  amend or force-push a branch someone has already reviewed without saying so.
- **Hand off to `tend-pr`** — the better route when the pull request already has feedback, so the
  fixes land alongside the reviewers' points in one pass with proper replies.
- **Just the list** — print the findings to work through by hand.

If the review was clean, say so plainly and say the pull request is ready to put in front of
someone. That is a useful result, not an empty one.

---

## Phase 11: Cleanup

**Only clean up what you created.**

If Phase 6 created a base worktree, remove it in every case below. It is detached, so it has no
branch, and nothing in it is the user's work:

```
git -C <repo> worktree remove /Users/josh/git_repos/worktrees/<repo>/pr-review-<number>-base --force
```

Keep it only when the user asks to, and then give them that command. Leave the Phase 6 scripts and
screenshots in the temporary directory, and give its path in the report.

If Phase 2 used an existing checkout, there is nothing else to clean up: say that the checkout was
left as it was found, and stop. Do not remove a worktree, delete a
branch, switch branches, or discard anything in a workspace that existed before this skill ran.

If Phase 2 created a worktree, ask whether to keep it:

- **Discard** (default): `git -C <repo> worktree remove <worktree> --force`, then
  `git -C <repo> branch -D pr-review-<number>`. If cleanup fails, warn but do not treat it as
  fatal.
- **Keep**: give the path and both cleanup commands for later. Useful when the user wants to keep
  poking at the change or test it against something else.

If the worktree came from the T3 handoff, this thread is running inside it, and a thread must
never remove its own worktree. Do not offer to discard it. Find the path with
`git -C <repo> worktree list`, on the line for `[pr-review-<number>]`. Give that path and the two
cleanup commands with it filled in, run from the main checkout once the user is done with the
thread:

```
git -C <repo> worktree remove <worktree> --force
git -C <repo> branch -D pr-review-<number>
```

Deleting the thread in T3 leaves the worktree on disk, so these commands are still needed.

If Phase 5 changed the workspace at all, by switching branches to compare against the base or by
generating build output, restore it and say what you restored.

---

## When things fail

- **`gh` not authenticated** → `gh auth login`.
- **Pull request not found** → check the number and the repository; a URL for a repo you cannot
  access fails the same way.
- **No local clone and the branch is not checked out** → ask where it is. Do not clone unprompted.
- **Worktree creation fails** → clean up the stale worktree and branch, retry once, then stop and
  show the error.
- **Local checkout diverged from the pull request head** → show both and ask. Never reconcile it
  yourself; the user's unpushed commits are not yours to rebase away.
- **The base worktree cannot be created, or the demonstration will not run on either side** →
  skip Phase 6, say why under "Not covered", and continue. The review does not depend on it.
- **Every pass fails** → present the Phase 4 explanation, the diff summary, the Phase 5 check
  results, and your own reading from Phase 8, and say plainly that the structured passes were
  unavailable. The explanation does not depend on the passes and is still worth having.
