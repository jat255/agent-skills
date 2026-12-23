# Guided Walkthrough

How `review-pr` presents a large pull request. The reader judges the design first and reads
implementation afterwards. The unit of the walkthrough is the **decision**, and code appears as
evidence for one.

There are four stops: Map, Decisions, Chunks, Findings. **Each stop is one message that ends your
turn.** Stops 1 and 2 each fit on about one screen (roughly 350 words plus a diagram). When one runs
longer, cut detail; the chunks at stop 3 have room for it.

Every question to the reader is optional. "next" always moves to the next stop, and an unanswered
question is never repeated.

Items have short IDs so that the reader can quote one and answer it alone: decisions are `D1`,
chunks `C1`, parked questions `P1`. Number them once and keep the numbers for the whole
walkthrough. Write each item so that it makes sense when quoted without its neighbours.

The "Tone" rules in `SKILL.md` Phase 4 apply to every stop.

---

## Before stop 1

1. **Settle the slow phases.** Phases 5 and 6 can each need an answer from the user (run the checks
   locally, run a costly demonstration). Ask everything in one message now, with the mode
   announcement. When nothing needs an answer, continue without a message.
2. **Start the review passes.** Where the harness has background subagents, start the Phase 5 checks,
   the Phase 6 demonstration, and the Phase 7 passes now, so that they run while the reader reads.
   Otherwise run them after the reader leaves stop 3, before stop 4.
3. **Read the change yourself,** far enough to draw the map and defend every decision. Read the
   functional code in full. The description is a claim to check against it.
4. **Create the notes file,** `review-pr-<number>-notes.md`, in the session scratch directory (use
   `mktemp -d` when the harness has none). Record the mode, the reviewed head SHA, the current stop,
   each decision with the reader's mark, parked questions with their chunk, chunks opened, and
   findings waiting for stop 4. Update it at every stop, and read it back when earlier turns are no
   longer in view.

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

<Only when something affects whether to review now (draft, conflicts, failing CI): one line.>

Before we go on: where do you expect the hard part to be? (or "next")
```

A subsystem is a part with its own responsibility. It can be several files, or one section of a
large file. Name it by what it does, and keep file paths and line numbers for later stops. Name any
subsystem that existing users reach even when they never use the new feature, because a mistake there
costs the most.

When the reader answers the question, open stop 2 with one or two sentences that compare their
expectation with what the code shows.

---

## Stop 2: Decisions

```
**Stop 2 of 4: Decisions** · <n> parked

**D1. <The choice, as a statement>**
- **Instead of:** <the main alternative>
- **Costs:** <what this choice makes harder, slower, or riskier>
- **Reason:** stated in <description | commit | comment | linked issue> — <the reason>
- **Evidence:** <one path:line>

**D2. ...**

Reply with agree, question, or dig in for any of these, or "next".
```

Use this form of the **Reason** line when no source gives one:

```
- **Reason:** inferred, none found — <the likely reason, as a guess>
```

**Which decisions.** Choose the ones that shape the change: where a boundary sits, what owns the
state, what runs in which process, what becomes public, what existing code now depends on. Order them
by how costly they are to reverse after merge. A choice that could be changed later inside one
function belongs in its chunk.

**How many.** Usually three to seven. A large mechanical change can have one or two: show those, and
say that the rest applies them. Do not raise implementation details to decisions to reach three.

**Reasons.** Look in the description, commit messages, code comments, and linked issues before you
write "inferred". On an agent-written change, an inferred reason often means that nobody weighed the
choice, so those are the decisions to question first. When a stated reason disagrees with the code,
keep "stated in" and add `Contradicted by the code: <how>` to that line.

**Marks.** Record agree, question, or dig in. A decision without a reply is recorded as "not
marked", which is different from agreement.

- **question:** discuss it at the design level now, and keep it for stop 4.
- **dig in:** open the chunk that contains it next.

---

## Stop 3: Chunks

First the menu. List the subsystems from the map in dependency order, so that each one relies only on
those above it:

```
**Stop 3 of 4: Chunks**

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
4. **The rest of its files,** using the "File-by-file breakdown" rules in `SKILL.md` Phase 4: one
   line for each change that the path did not already show.
5. **Its parked questions,** answered in full and quoted by ID.

A chunk can take two screens (roughly 600 words). End with the chunks that remain: `Next: C3, or "next" for the findings.`

---

## Stop 4: Findings

Finish Phase 8 first, and compare the pull request's current head SHA with the one in the notes file
(see "When the head moves").

Ask for the reader's view in a message of its own, so that the findings do not set it for them:

```
Before I show the findings, what is your main concern with this change? (or "next")
```

Skip this message when the reader has already said what is wrong with the design.

The next turn is the Phase 9 report in its guided form. Put design-level findings first, including
each decision that the reader questioned. When the reader named a concern, say whether the findings
support it.

---

## Parking

Readers ask about a specific function or edge case while the design is still open. At stops 1 and 2,
answer in one line and park the rest:

```
<One-line answer.> Parked as P2, for C3 (<name>).
```

End that message with `"next" for <the next stop>.` and leave out the stop's own question, which the
reader has already seen. Show the parked count in each later stop's heading.

Answer in full straight away in two cases:

- The answer could change how the reader judges a decision. Say which decision.
- The reader asks for the same detail a second time.

At the end of stop 3, answer any question whose chunk was never opened in one line each.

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
| "report" | Print the full Phase 9 report in its normal form, with everything known so far. |
| "findings", or that the design is wrong | Go to stop 4. |
| "done" | Say that the review is incomplete and what did not run, then give the findings confirmed so far in one line each. Go to Phase 11. |

A rejected design is itself a design-level finding, with the reader's reason. In every case, name
the chunks that were not opened, under "Not covered" when there is a report, and finish with Phase
11 cleanup.

## When the head moves

A walkthrough can last long enough for the author to push. If the head SHA differs from the one in
the notes file, list the new commits in one line each and say which decisions or chunks they touch.
Ask whether to include them or to finish on the reviewed commit. Say in the report which commit the
findings describe.
