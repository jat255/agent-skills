---
name: explain-and-review-pr
description: |
  Walk through a pull request step by step, design first, then review it: a map of the change, its
  design decisions, the code in chunks, and the findings, with a pause after each. Use when asked to
  explain and review a PR, to be walked through or guided through a PR, or to understand or get up to
  speed on a large or unfamiliar PR before judging it, given a number, a GitHub URL, or nothing when
  the current branch has one. For a review in one report, use review-pr.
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

When the harness has a question tool (`AskUserQuestion` in Claude Code), end stops 1 to 3 and each
opened chunk with it:

1. Send the stop's text, without its last line (the one that offers "next"). In T3 Code, send it with
   `send_to_user`, because text before a tool call can be cut to one line. That tool takes 4,000
   characters a message, so split a longer stop at a heading.
2. Ask one question with the options below. The question names the pull request and the stop, because
   the reader may see only the question.

| After | Question | Options, in this order |
| --- | --- | --- |
| Stop 1 | What next for PR #<number>? | "Decisions"; "Findings" (skip the walkthrough); "Full report" |
| Stop 2 | How do D1 to D<n> look? | "Agree with all" (mark each one agree, go to stop 3); "Next" (leave them not marked, go to stop 3); "Findings" |
| Stop 3 menu, and each chunk | Which chunk next? | Up to three unopened chunks, the ones to read first; "Findings" |

The reader can type an answer in place of an option, such as "question D3, reject D5" or a question about
the code. Treat it as a normal reply: mark, park, or answer it, then ask again with the options that
still apply. Background results that arrive while the question is open wait for the answer, and go in
the notes file then.

Without a question tool, keep the last line of the stop's template and end your turn. Stop 4 asks for
the reader's concern in plain text in every harness, because options would suggest an answer.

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
   - parked questions with their chunk, and the chunks opened;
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
- **dig in:** open the chunk that contains it now, and end that message with the chunk menu.

After you discuss a questioned decision, end with `"next" for the chunks.` When the marks leave
nothing to discuss, go straight to stop 3.

---

## Stop 3: Chunks

First the menu. List the subsystems from the map in dependency order, so that each one relies only on
those above it:

```
**Stop 3 of 4: Chunks** · <n> parked

**C1. <Subsystem>** (read): <why, in one line> · 2 parked
**C2. <Subsystem>** (skim): <why, in one line>

I would read <C1 and C3>. Which one first? (or "next" for the findings)
```

Recommend **read** for a chunk that contains a questioned or costly decision, or that existing users
reach. Recommend **skim** for the rest.

Then open one chunk per turn, only those the reader picks:

1. **Its role,** in one or two sentences that connect it to the map and its decisions.
2. **A flow or sequence diagram,** when three or more parts interact.
3. **One path traced end to end:** a real input, followed through the functions it reaches to the
   result, with a line reference at each step.
4. **The rest of its files,** using the "File-by-file breakdown" rules in `review-pr` Phase 4: one
   line for each change that the path did not already show.
5. **Its parked questions,** answered in full and quoted by ID.

A chunk can take two screens (roughly 600 words). End with the chunks that remain:
`Next: C3, or "next" for the findings.`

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
rest keep the Phase 9 shape. List the chunks that were not opened under "Not covered". When the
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

When a question's chunk was never opened, answer it in one line under "Decisions" in the stop 4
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
the chunks that were not opened, under "Not covered" when there is a report. After a report or the
findings, continue with Phase 10 and then Phase 11.

## When the head moves

A walkthrough can last long enough for the author to push. Compare the pull request's current
`headRefOid` with its head SHA from Phase 1 in the notes file. The SHA under review can differ from
both, because of unpushed commits or a Phase 2 rebase, and that difference is expected.

When the head moved, fetch `pull/<number>/head`, list the new commits in one line each, and say which
decisions or chunks they touch. Ask whether to include them or to finish on the reviewed commit.

To include them, update a worktree that you created to the new head. In an existing checkout, offer
`git pull --ff-only`. Then record the new SHAs, correct any decision they affect, and rerun the checks
and passes on the files that changed. Say in the report which commit the findings describe.
