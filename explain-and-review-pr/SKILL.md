---
name: explain-and-review-pr
description: |
  Walk through a pull request step by step, design first, then review it: a map of the change, its
  design decisions, the code as an interactive map with diffs, and the findings, with a pause after
  each. Use when asked to explain and review a PR, to be walked through or guided through a PR, or to
  understand or get up to speed on a large or unfamiliar PR before judging it, given a number, a
  GitHub URL, or nothing when the current branch has one. For a review in one report, use review-pr.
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
  - mcp__t3-code__send_to_user
  - mcp__t3-code__preview_open
  - AskUserQuestion
---

# Explain and Review PR

Walk the reader through a pull request, then give them the review. The reader judges the design first
and reads implementation afterwards. The unit of the walkthrough is the **decision**, and code appears
as evidence for one.

## Built on review-pr

The review itself is the one in the `review-pr` skill, installed as a sibling of this one. Read
`review-pr/SKILL.md` in full now and follow its phases, arguments, and safety rules. Paths that it
gives as `references/...` are in `review-pr/references/`. This file changes how the result reaches the
reader, and it wins where the two differ.

### Changes to the phases

| `review-pr` phase | In this skill |
| --- | --- |
| 2, T3 handoff | Name `explain-and-review-pr` as the skill in the `continuationPrompt`. |
| 4, Explain the change | Stops 1 to 3 replace it. They use its "File-by-file breakdown" and "Tone" sections. |
| 5 and 6, Checks and demonstration | Ask every question from them before stop 1. Keep the results for stop 4. |
| 7, Review passes | Start them before stop 1. Keep the findings for stop 4. |
| 8, Read it yourself | Finish it before stop 4. |
| 9, Present findings | Use the form under "Stop 4: Findings". |
| 10, someone else's pull request | First draft a comment for each questioned or rejected decision, as a question about the choice and its alternative. |
| 10, your own pull request | First list each questioned or rejected decision, to settle before the line-level fixes. |

---

## The stops

There are four stops: Map, Decisions, Chunks, Findings. **Each stop is one message, then a wait for the
reader** (see "Asking for the next step"). Stop 1 fits on about one screen (roughly 350 words plus a diagram), and stop 2 takes at most
500 words. When one runs longer, cut detail; the chunks at stop 3 have room for it.

Every question to the reader is optional. "next" always moves to the next stop, and an unanswered
question is never repeated.

Items have short IDs so that the reader can quote one and answer it alone: decisions are `D1`,
chunks `C1`, parked questions `P1`. Number them once and keep the numbers for the whole
walkthrough. Write each item so that it makes sense when quoted without its neighbours.

The "Tone" rules in `review-pr` Phase 4 apply to every stop.

### Asking for the next step

When the harness has a question tool (`AskUserQuestion` in Claude Code), end stops 1 and 2 with it:

1. Send the stop's text, without its last line (the one that offers "next"). In T3 Code, send it with
   `send_to_user`, because text before a tool call can be cut to one line. That tool takes 4,000
   characters a message, so split a longer stop at a heading.
2. Ask one question with the options below. The question names the pull request and the stop, because
   the reader may see only the question.

| After | Question | Options, in this order |
| --- | --- | --- |
| Stop 1 | What next for PR #<number>? | "Decisions"; "Findings" (skip the walkthrough); "Full report" |
| Stop 2 | How do D1 to D<n> look? | "Agree with all" (mark each one agree, go to stop 3); "Next" (leave them not marked, go to stop 3); "Findings" |

The reader can type an answer in place of an option, such as "question D3, reject D5" or a question about
the code. Treat it as a normal reply: mark, park, or answer it, then ask again with the options that
still apply. Background results that arrive while the question is open wait for the answer, and go in
the notes file then.

Without a question tool, keep the last line of the stop's template and end your turn. Stop 3 ends in
plain text in every harness, because the reader explores the page at their own pace. So does stop 4's
question about the reader's concern, because options would suggest an answer.

---

## Before stop 1

1. **Settle the slow phases.** Phases 5 and 6 can each need an answer from the user (run the checks
   locally, run a costly demonstration). Ask everything in one message now. Here "next" means skip
   what you asked about, and list it under "Not covered". When nothing needs an answer, go straight
   to stop 1.
2. **Start the review passes.** Where the harness has background subagents, start the Phase 5 checks,
   the Phase 6 demonstration, and the Phase 7 passes now, so that they run while the reader reads.
   Otherwise run them before stop 4 or before a full report, whichever comes first. See
   "When background work finishes".
3. **Read the change yourself,** far enough to draw the map and defend every decision. Read the
   functional code in full. The description is a claim to check against it. Number the chunks now, in
   dependency order, so that parked questions can name them.
4. **Create the notes file,** `review-pr-<number>-notes.md`, in the session scratch directory (use
   `mktemp -d` when the harness has none), and give its path in the stop 1 message. Update it at
   every stop. When earlier turns are no longer in view, read it and this file again. Record:
   - the pull request's URL, whose it is, its head SHA from Phase 1, and the SHA under review;
   - the workspace path and who created it (you, T3, or already there), and any base worktree;
   - the current stop, and the user's answers about checks and demonstrations;
   - each decision with the reader's mark, and their concerns in their own words;
   - parked questions with their chunk, the map's path, and the boxes with sections left;
   - check and demonstration results, and findings waiting for stop 4.

### When background work finishes

A result can start a new turn while the reader is still on a stop. Verify its findings, add them to the notes
file, and make this line the whole message:

```
<Pass> pass done, findings saved for stop 4: <n>. Still running: <passes, or "none">.<when one is a correction: " One corrects the map (or D2); the next stop opens with it.">
```

The reader still has the last stop's message, so the next stop opens when they reply to that.

### Corrections

Findings wait for stop 4. One kind does not: a finding that proves the map or a decision wrong.
Open the next stop with it, as `Correction to D2:` or `Correction to the map:`, in one or two
sentences.

---

## Stop 1: Map

```
**Stop 1 of 4: Map** · PR #<number>, <title>, by <author>

<The problem, in two or three sentences: what a user or caller hit before this change.>

<Diagram: the parts involved before and after, with what is new, changed, or removed.>

**<Subsystem>** (<n>% of functional lines): <its role, in one line>
[three to six of these, in the order that data or control passes through them]

**Hardest part:** <the subsystem to read most carefully, and why, in one or two sentences>

<Only when something affects whether to review now (draft, conflicts, failing CI): one line.>

Notes: <path of the notes file>

"next" for the decisions<on the reader's own pull request: , or "findings" to skip the walkthrough>.
```

A subsystem is a part with its own responsibility. It can be several files, or one section of a
large file. Name it by what it does, and keep file paths and line numbers for later stops. Name any
subsystem that existing users reach even when they never use the new feature, because a mistake there
costs the most. A mechanical change can have one or two subsystems.

---

## Stop 2: Decisions

```
**Stop 2 of 4: Decisions** · <n> parked

<The whole design in one or two sentences: what owns what, and how the parts talk to each other.>

### Foundation

**D1. <The choice, as a statement>**
- **Instead of:** <the main alternative>
- **Costs:** <what this choice makes harder, slower, or riskier>
- **Reason:** stated in <description | commit | comment | linked issue> — <the reason>
- **Evidence:** <one path:line>

### Structure

**D2. <The choice, as a statement>**
- **Builds on:** <D1, or each one it needs> — <why this question only comes up because of them>
- <Instead of, Costs, Reason, and Evidence, as in D1>

### Details

**D3. ...**

Reply with agree, question, reject, or dig in for any of these, or "next".
```

Use this form of the **Reason** line when no source gives one:

```
- **Reason:** inferred, none found — <the likely reason, as a guess>
```

**Which decisions.** Choose the ones that shape the change: where a boundary sits, what owns the
state, what runs in which process, what becomes public, what existing code now depends on. A choice
that could be changed later inside one function belongs in its chunk.

**Order.** The decisions form a pyramid that the reader goes down from the top. Each one makes sense
from the decisions above it alone, and the numbers follow this order:

1. **Foundation:** the one or two choices that the rest of the change stands on, such as what owns the
   state or where the boundary between parts sits. To find them, ask what would have to be redesigned
   if the choice went the other way. Include them even when nobody would dispute them. When a
   foundation was set before this pull request, say so in its **Reason** line.
2. **Structure:** how the parts work within that foundation, such as how they communicate, what is
   shared, and what each one is responsible for.
3. **Details:** how the structure handles particular cases, such as failures, concurrency, and limits.

Inside a level, put the choice that is most costly to reverse first. Leave out a level that has no
decisions. A decision that builds on nothing above it is a foundation, or the one it builds on is
missing from the list.

**How many.** Usually three to seven. A large mechanical change can have one or two: show those, and
say that the rest applies them. Do not raise implementation details to decisions to reach three. When the
message is over 500 words, move the last decision under Details to its chunk, and keep the foundation.

**Reasons.** Look in the description, commit messages, code comments, and linked issues before you
write "inferred". On an agent-written change, an inferred reason often means that nobody weighed the
choice, so those are the decisions to question first. When a stated reason disagrees with the code,
keep "stated in" and add `Contradicted by the code: <how>` to that line.

**Marks.** Record agree, question, reject, or dig in. A decision without a reply is recorded as "not
marked", which is different from agreement.

- **question:** discuss it at the design level now, and keep it for stop 4.
- **reject:** keep it for stop 4 as a design-level finding, with the reader's reason.
- **dig in:** go to stop 3 now, and name the box that shows it as the one to start with.

After you discuss a questioned decision, end with `"next" for the chunks.` When the marks leave
nothing to discuss, go straight to stop 3.

---

## Stop 3: Chunks

The chunks are a page that the reader explores: a map with a box for each chunk, smaller boxes inside
it, and the diff behind every line reference. The reader ticks off sections there. When the last
section of a file is ticked, the page marks the file as viewed on GitHub, from the reader's account.
Never tick a section, or mark a file, for them.

### Write the map

Write `review-pr-<number>-map.json` next to the notes file. The top of
`scripts/review_map.py` (in this skill's folder) describes its format. Set `base` and `head` to the pull request's own
commits on GitHub, and take line numbers from that `head`, even when you review unpushed or rebased
code.

- **Top boxes** are the chunks, in dependency order, so the page numbers them as you did (`C1`, `C2`).
  Put docs and other leftovers in a last box.
- **Boxes inside a chunk** are the behaviors in it, usually three to seven, with the most important
  first. Name a behavior ("A failed rewrite gives the view back"), and keep file and function
  names for the refs. Group tests and synced or generated copies in boxes of their own.
- **Note:** one or two short sentences with what the diff alone does not tell: the consequence, the
  rule, or the risk. The reader opens the diff for the rest. The script limits titles and notes, so
  that the page does not turn back into a wall of text.
- **Refs:** the line that best shows the behavior first. Give each one a `name` when it is
  about one function or part (`_settle()`, at most 32 characters), and an `about` with what changes
  there or why ("Reports only the version on view", at most 60 characters). Say what is particular to
  these lines, and do not repeat the box's title. Keep a ref to what fits on one screen where
  you can. Use a whole file for tests, docs, and copies.
- **Decisions:** put each one on the box that shows it.
- **skim:** set it on boxes that need no careful reading.

Then check it, and fix what it reports:

```
uv run --script <this skill's folder>/scripts/review_map.py check <map> --repo <workspace path>
```

(`python3` runs it too, without syntax colors when Pygments is not installed.) It fails when a changed file is not on the map or a ref has no changes. It also lists changed lines
that no box covers. Widen a ref or add a box for the ones that matter; the page shows the
rest under "Other changes".

### Open the page

Run the same command with `serve` in place of `check`. It starts in the background and prints a URL.
In T3 Code, open the URL with `preview_open`, which shows it beside the chat. Elsewhere, add `--open` to
use the reader's browser. Then send this and end your turn, without a question tool, because the
reader may be on the page for a long time:

```
**Stop 3 of 4: Chunks**

[The map of PR #<number>](<URL>) is open. I would start with <C1.1 and C2.1>, because <why, in one line>.

<Each parked question, quoted by ID, with its answer in one to three sentences and the box that shows it.>

Ticking a file's last section marks the file as viewed on GitHub. To ask about code, select it in the diff, copy the reference, and paste it here. You can also ask me about any box by its ID, or say "findings" when you are done.
```

When the reader asks about a box, answer in about 150 words or fewer, and give its line references. Do not
retell the whole chunk. Add a diagram only when the question is about how parts interact.

The reader can select lines in the diff, add a note, and paste the result here: a path with line
numbers, the box and section, the code, and the note. Answer the note. When there is none and the message asks
nothing else, explain what those lines do and why they are there. The line numbers are those of the map's
`head`, and `old:` marks removed lines, numbered as before the change. Trust the quoted code when the file on disk differs.

To correct the map, edit the file, run `check`, and ask the reader to reload the page. Ticks stay on
sections whose lines did not change. If the page has stopped, run `serve` again; its
link stays the same.

When the reader leaves this stop, run `status` and record in the notes which boxes have sections left.
Run `stop` in Phase 11, or when the reader says that they are done.

### Without the page

When you cannot run the script, or the reader is not on this machine, send the chunks in chat. Send
the top boxes as a list with one line each, and mark each one read or skim. Then open one chunk per
turn, the one the reader picks: its behaviors, one line each with a line reference, in at most 200
words.

---

## Stop 4: Findings

Finish Phases 5 to 8 first, including any pass that is still running. Then check whether the head
moved (see "When the head moves").

Ask for the reader's view in a message of its own, so that the findings do not set it for them:

```
Before I show the findings, what is your main concern with this change? (or "next")
```

Skip this message when the reader has already said what is wrong with the design, or asked for the
findings before stop 2.

The next turn is the Phase 9 report. The reader has already seen the explanation, so replace "What
this PR does" and "File by file" with one section:

```
### Decisions

| ID | Decision | Reason | Your mark |
|----|----------|--------|-----------|
| D1 | <the choice> | stated / stated, contradicted by the code / inferred | agree / question / reject / not marked |

[Parked questions still open, one line each. Offer the full file-by-file breakdown on request.]
```

Leave this section out when the reader never saw stop 2.

Under "Findings", put a **Design** group before CRITICAL: each decision the reader questioned or
rejected, and each finding about structure, ownership, or public surface, with its severity. The
rest keep the Phase 9 shape. List the boxes with sections left under "Not covered" (from the map's `status`). When the
reader named a concern, open the report with it and say whether the findings support it.

---

## Parking

Readers ask about a specific function or edge case while the design is still open. At stops 1 and 2,
answer in one line and park the rest:

```
<One-line answer.> Parked as P2, for C3 (<name>).
```

End that message with `"next" for <the next stop>.` and leave out the rest of the stop, which the
reader has already seen. The headings of stops 2 and 3 show the parked count.

Answer in full straight away in two cases:

- The answer could change how the reader judges a decision. Say which decision.
- The reader asks for the same detail a second time.

Stop 3 answers the parked questions. When the reader skipped it, answer each one in one line under "Decisions" in the stop 4
report.

---

## Diagrams

Use the first of these that the harness supports:

1. **`html_render`** (T3 Code; load it and `html_preview` with ToolSearch if they are deferred).
   Load the `ui-restraint` skill first if it is available. Draw inline SVG or plain HTML boxes, with
   the theme variables that the tool describes and no fixed colors. Check it with `html_preview`
   before you render it. It must be readable from 360 to 728 px wide. A vertical stack of boxes, with
   a labeled `↓` between rows and two boxes side by side at most, fits both widths. T3 shows the
   diagram above your message, so leave the diagram out of the message text and refer to it as "the
   diagram above".
2. **Mermaid,** where the chat renders it.
3. **A text diagram** in a code block.

Rules for all three:

- About nine boxes at most. Group parts until it fits.
- Use the names in the code. Label each arrow with what passes along it, or with the call it makes.
- Mark parts as `new`, `changed`, or `removed` in words. Color can repeat the mark.
- When nothing existed before, draw only the after state, and show where it attaches to existing
  parts.
- Check every box and arrow against the code before you show it. Remove an arrow that you cannot
  point to a line for.
- State the main point of the diagram in the text as well.

---

## Leaving early

The reader can leave from any stop:

| They say | Do this |
| --- | --- |
| "report" | Finish Phases 5 to 8 and check whether the head moved. Then print the full Phase 9 report in its normal form, with the "Decisions" table when the reader has marked any. |
| "findings", or that the design is wrong | Go to stop 4. |
| "done" | Stop any background work that you started. Say that the review is incomplete and what did not run, then give the findings confirmed so far in one line each. Go to Phase 11. |

A rejected design is itself a design-level finding, with the reader's reason. In every case, name
the boxes with sections left, or every chunk when the map was never opened, under "Not covered" when there is a report. After a report or the
findings, continue with Phase 10 and then Phase 11.

## When the head moves

A walkthrough can last long enough for the author to push. Compare the pull request's current
`headRefOid` with its head SHA from Phase 1 in the notes file. The SHA under review can differ from
both, because of unpushed commits or a Phase 2 rebase, and that difference is expected.

When the head moved, fetch `pull/<number>/head`, list the new commits in one line each, and say which
decisions or chunks they touch. Ask whether to include them or to finish on the reviewed commit.

To include them, update a worktree that you created to the new head. In an existing checkout, offer
`git pull --ff-only`. Then record the new SHAs, update the map's `head` and line numbers (the page marks
no files as viewed until its `head` matches GitHub), correct any decision they affect, and rerun the checks
and passes on the files that changed. Say in the report which commit the findings describe.
