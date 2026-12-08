---
name: tend-pr
description: |
  Look after an open pull request: collect human reviews, CI failures, and comments, verify each
  piece of feedback before acting, plan the fixes, then implement, push, and reply. When no
  feedback has arrived yet, reviews the current head locally instead. Use when asked to address
  review comments, fix CI, respond to feedback, or check on an open PR.
compatibility: claude-code cursor codex gemini-cli opencode
allowed-tools:
  - Bash(git:*)
  - Bash(gh:*)
  - Bash(make:*)
  - Read
  - Edit
  - Write
  - Glob
  - Grep
---

# Tend PR

Collect everything said about an open pull request, work out what genuinely needs doing, do it, and
close the loop with the people who said it.

Feedback arrives from humans and from CI. No bot is going to review this pull request, which
changes the shape of the work in two ways. Reviewer comments are scarce and considered, so they
deserve more care than a queue of automated nits. And a quiet pull request means nobody has looked
yet, not that it passed something. Phase 1b covers that case.

## Arguments

None required. Operates on the open pull request for the current branch. The user may pass a
number, a specific comment to address, or an instruction to handle only CI failures.

## Shared references

`review-pr/references/project-checks.md` and `review-pr/references/review-dimensions.md`, installed
as siblings of this skill, define how to run the project's checks and how to review changes. Read
them at the phases that call for them.

---

## Phase 0: Prerequisites

1. `git branch --show-current`. Stop if this is the base branch.
2. `gh pr view --json number,url,title,state,isDraft,headRefOid,statusCheckRollup,reviewDecision`.
   - No pull request → point at `create-pr`.
   - Merged or closed → nothing to tend, say so and stop.
   - `gh` not authenticated → `gh auth login`.
3. Base branch: `gh repo view --json defaultBranchRef --jq '.defaultBranchRef.name'`.
4. Rebase status: `git fetch origin <base> --quiet`, then compare `git merge-base HEAD
   origin/<base>` against `git rev-parse origin/<base>`. If the branch is behind, warn. Let the
   user proceed if they want, but say that feedback may refer to code that has since moved, and
   that CI results predating the divergence are stale.
5. Confirm the working tree is clean, or that the user knows what is uncommitted. You will be
   committing later and should not sweep in unrelated work.

---

## Phase 1: Collect feedback

### Wait for checks

From `statusCheckRollup`, find anything `IN_PROGRESS`, `QUEUED`, or `PENDING`. If everything has
finished, continue. Otherwise show what is pending and ask:

- **Wait** — watch the runs (`gh run watch <id>`) while fetching reviews and comments in the
  meantime, then merge the results in.
- **Proceed** — carry on with what is available, and say in the output that CI was incomplete.
- **Later** — note the pull request number and branch and suggest re-running.

### Fetch

Extract `owner/repo` from the pull request URL, then fetch in parallel:

1. **Reviews** — `gh api repos/<owner>/<repo>/pulls/<number>/reviews --paginate`. Take the author,
   state (`APPROVED`, `CHANGES_REQUESTED`, `COMMENTED`), body, and timestamp.
2. **Inline comments** — `gh api repos/<owner>/<repo>/pulls/<number>/comments --paginate`. Take
   the id, author, body, path, line (may be null, fall back to `original_line`), `in_reply_to_id`,
   and timestamp.
3. **Issue comments** — `gh api repos/<owner>/<repo>/issues/<number>/comments --paginate`. General
   discussion lives here rather than on the diff.
4. **Failed check annotations** — `gh api repos/<owner>/<repo>/commits/<sha>/check-runs`, filtered
   to `conclusion == "failure"`, then the annotations for each failure.

Classify nothing by who wrote it. Read each comment and judge it on its content. Hardcoded rules
about which accounts are bots and which are people go stale, and on this team almost everything
here was written by a colleague anyway.

Note which comments predate the current head. A comment about code that has since been rewritten
may already be resolved, and replying "fixed" to something you did not fix is worse than not
replying.

---

## Phase 1b: When nothing has arrived

If there are no reviews, no comments, and no failing checks, do not stop at "nothing to do". On a
team with no automated reviewer, an untouched pull request means nobody has looked at it yet.

Offer to review the current head locally instead, which is the more useful thing to do with the
time:

- Run the project's checks per `review-pr/references/project-checks.md` against the current head.
  CI here may not cover everything, so this can find real failures on a green pull request.
- Run the review passes per `review-pr/references/review-dimensions.md` over
  `git diff origin/<base>...HEAD`, focusing on commits pushed since the last review if there has
  been one. Finding your own problems before a reviewer does is cheaper for everyone.
- Report what a reviewer is likely to raise, so it can be fixed or explained in advance.

Then continue at Phase 2 with those findings as the feedback, treating them exactly as you would a
reviewer's comments, including the verification step. Your own findings are not privileged.

The `review-pr` skill does the same analysis in more depth and works on your own pull requests,
reviewing your current checkout in place. Reach for it when you want the full pass with findings
laid out for reading; this phase is the quick version, aimed at feeding fixes straight into the
plan below.

If the pull request is approved and checks pass, say it is ready and stop. If the only thing
outstanding is that nobody has reviewed it, say that plainly and offer to nudge.

---

## Phase 2: Verify, then categorise

### Verify first

Do not act on feedback because someone wrote it down. Read the code the comment refers to and work
out whether it is right. Reviewers are wrong sometimes: they misread a function, apply a convention
the repo abandoned, suggest something that breaks a caller they did not look at, or flag a
deliberate choice.

A comment you believe is mistaken becomes **respond-only**, with a drafted reply that explains why
the code is as it is. That reply is more valuable than a change, because it either teaches the
reviewer something or gets you corrected. What is not acceptable is silently making the change to
avoid the conversation.

If a comment is unclear, ask the reviewer rather than guessing at what they meant.

### Categorise

- **Actionable** — needs a code change: a concrete bug, an unresolved thread, a
  `CHANGES_REQUESTED` review, a failing check.
- **Respond-only** — needs a reply but no change: a question, a design discussion, or a comment you
  have verified as mistaken.
- **Optional** — the reviewer marked it non-blocking. Bring it to the user with a recommendation.
- **Skip** — approvals, praise, and threads already resolved.

Merge comments from different reviewers on the same file and line into one item that names all of
them.

Where reviewers disagree, put it to the user. Do not average two opinions into a compromise neither
of them asked for.

---

## Phase 3: Check for late arrivals

Re-fetch comments before presenting the plan; reviews land while you work. If new feedback appeared,
fold it in and check once more.

---

## Phase 4: Plan, and have it challenged

Present:

- Counts by category.
- Proposed changes grouped by theme, each naming the files and the comments it addresses.
- Respond-only items with their drafted replies, including your reasoning on any you judged
  mistaken.
- Optional items with a recommendation either way.
- The wrap-up: checks to re-run, commit, push, summary comment, inline replies, re-requests.

Ask the user to push back on it: miscategorised items, context you are missing, things to leave
alone. Wait for approval before changing anything. Be specific about anything you are unsure of
rather than presenting the plan as settled.

---

## Phase 5: Execute

1. **Make the changes.** Read each file before editing it. Follow the repo's conventions, not your
   own defaults.
2. **Re-run the checks** per `review-pr/references/project-checks.md`. Before commit, not after
   push. A fix that addresses a comment and breaks a test is not a fix, and finding that out from
   CI wastes a cycle for everyone watching.
3. **Commit and push.** Stage by name, never `git add -A`. Write a conventional-commit message
   describing what changed, not "address review feedback", since the message outlives the review
   thread.
4. **Post a summary comment** with `gh pr comment <number> --body-file <path>`: what changed, which
   feedback it addresses, what was deferred and why. Keep it short. The detail belongs in the
   inline replies.
5. **Reply inline.** For each addressed comment:

   ```
   gh api repos/<owner>/<repo>/pulls/<number>/comments/<id>/replies -f body="..."
   ```

   Say what changed and where: "Fixed in `<short sha>` — <what changed>". For deferrals, give the
   reason. For ones you disagreed with, post the reasoning from Phase 2 and leave the thread open
   for the reviewer to respond.

   The replies endpoint is POST-only; a GET returns 404, so you cannot ask the API whether you
   already replied. See Idempotency below.
6. **Re-request review** from anyone who submitted `CHANGES_REQUESTED`:

   ```
   gh api repos/<owner>/<repo>/pulls/<number>/requested_reviewers -X POST -f 'reviewers[]=<login>'
   ```

   Do not re-request from someone whose comments you deferred without saying so in the reply
   first.
7. **Report** the current state: what is addressed, what is outstanding, whether checks pass, and
   what the pull request needs next.

---

## Idempotency

This skill gets re-run on the same pull request, and duplicate replies are noise on someone else's
thread.

Track every comment id you reply to during the session. Before posting, check the comments fetched
in Phase 1 for one whose `in_reply_to_id` matches the target and whose author is you. If a reply is
already there, skip it. When in doubt, show the user what you were about to post and ask.

---

## When things fail

- **No open pull request** → point at `create-pr`.
- **`gh` not authenticated** → `gh auth login`.
- **Rate limited** → say so, show the reset time from the response headers, and stop rather than
  retrying into the limit.
- **A fetch fails partway** → continue with what you have and state the gap in the output.
- **Push rejected** → the branch moved. Fetch, rebase, re-run the checks, then push.
- **A reply fails to post** → report which one, continue with the rest, and give the user the
  command to post it by hand.
