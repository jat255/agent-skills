# Review Dimensions

The shared review definition used by the `create-pr`, `review-pr`, and `tend-pr` skills. Edit this
file to change review behaviour everywhere; the three skills read it rather than defining their own
lists.

These dimensions assume the repo under review is a **library or framework** whose users are other
developers. That assumption drives the emphasis on public API surface and cross-implementation
parity, and the decision not to run a security pass on every change.

---

## How to run the passes

**If your harness supports parallel subagents** (a task, agent, or subagent tool), dispatch one per
active dimension and collect the results. Give each one: the list of changed files, the diff, the
repo context described below, and only that dimension's brief. Do not give an agent more than one
dimension — a single agent asked to check five things checks none of them well.

**If your harness has no subagent support**, work the dimensions yourself, sequentially, one at a
time, finishing and writing down the findings for each before starting the next. Sequential passes
are slower but not worse. What is worse is trying to hold all dimensions in mind at once.

### Diff size

Estimate the review size from additions plus deletions plus surrounding context.

- **Under roughly 80k tokens** — one pass per active dimension over the whole diff.
- **Over that** — switch to slicing. Split the diff into coherent subsystem slices (by top-level
  source directory, by language, or by feature area) and run a combined pass per slice that applies
  dimensions 1, 2, 5, and 6 to that slice only. Keep dimensions 3 and 4 as whole-diff passes, since
  test coverage and changelog completeness cannot be judged from a fragment. Tell the user how you
  sliced it. When dimension 7 is active, include it in the slices that contain UI files.

Slicing costs less than fan-out on large diffs, because dimension fan-out makes every agent read
every file. It also produces fewer duplicate findings, since two agents no longer examine the same
line from different angles.

### Verify before reporting

Every finding must be checked against the code before it reaches the user. Review passes produce
false positives: they misread intent, flag deliberate patterns as mistakes, inflate severity, or
miss the surrounding context that makes the code correct.

Before a finding is reported, open the file and confirm it. Check it against the **net diff**
against the base branch, not against intermediate commits, because a problem introduced in one
commit is often fixed in the next. Discard findings that do not survive this, and say how many you
discarded. Escalate genuinely ambiguous ones to the user instead of guessing at a severity.

### Repo context

Read whichever of these exist and let them inform every pass. They are listed in ascending order of
precedence, so a later file wins where they conflict:

1. `CONTRIBUTING.md`
2. `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `.cursor/rules/*.md` — whichever
   are present. These are usually the same content under different names; read them all, but do not
   report the same convention twice.
3. `.agents/review.md` or `.claude/review.md` — optional per-repo review overrides.

A repo can use the review override file to set focus areas, relax a dimension, or turn one off:

- "Cap missing-test findings at MEDIUM; this package has no test infrastructure yet."
- "Everything under `src/generated/` is generated. Skip it."
- "This repo is an application, not a library. Skip the API dimension."

Say which context files you loaded before reporting findings.

---

## Which dimensions run

| # | Dimension | Runs |
| - | --------- | ---- |
| 1 | Correctness and failure modes | Always |
| 2 | Public API and compatibility | Library and framework repos. Skipped for sites and applications |
| 3 | Test adequacy | Always |
| 4 | Docs and changelog | Always |
| 5 | Security | Only when the diff touches the risk surface (below) |
| 6 | Accessibility | Only when the diff touches user-facing markup, styling, or scripts |
| 7 | UI restraint | Only when the diff touches user-facing markup, styling, or UI copy |

Three or four passes on a typical change; five to seven on a change that reaches the conditional
surfaces. Decide the conditional ones from the file list before dispatching anything, and tell the
user which you activated and why.

---

## 1. Correctness and failure modes

Always runs. The core pass.

Look for logic that does not do what the surrounding code implies it should: off-by-one and
boundary errors, inverted conditions, unhandled `None`/`NULL`/`undefined`, mutation of shared or
default state, resource leaks, swallowed exceptions, and race conditions. In a reactive framework,
pay attention to invalidation and to effects that read state they also write.

Check error paths as carefully as success paths. An error branch that has never run is where bugs
accumulate. Ask what happens on the second call, on empty input, and on the largest realistic
input.

**Simplification is a lens inside this pass, not a separate pass.** While you have the change
loaded, ask whether it is more machinery than the problem needs: an abstraction with one
implementation, a configuration option nobody requested, a layer of indirection that only forwards,
a hand-rolled version of something the standard library provides. Judging this well needs the
understanding you have just built, which is why it is not farmed out separately.

Report what breaks and under what input. A finding that cannot name a triggering condition is an
observation, not a defect, and belongs at INFO.

## 2. Public API and compatibility

Runs for libraries and frameworks. Skipped for sites and applications.

This is the dimension whose misses hurt users most, because a downstream break does not show up in
this repo's tests.

- **Signature changes** on anything exported: removed or reordered parameters, narrowed types,
  changed defaults, changed return shapes. A new parameter must be optional unless the change is
  deliberately breaking.
- **Surface changes**: new names added to `__init__.py`, `NAMESPACE`, or an index/barrel file. Is
  the export intended, or did an internal helper leak into the public API? Once it is exported,
  removing it is a breaking change.
- **Deprecations**: a removal needs a deprecation path first, with a warning that names the
  replacement and the version. A deprecation added without a target version tends to live forever.
- **Type annotations and stubs** matching runtime behaviour, including overloads.
- **Behavioural compatibility**: same signature, different behaviour, is a break that no type
  checker catches. It is the most easily missed item in this dimension.

### Cross-implementation parity

Several of these projects exist in more than one language, and the implementations are expected to
track each other. When a change adds, renames, or alters the behaviour of something with a
counterpart elsewhere, check whether the counterpart needs a matching change.

**Flag it, do not fix it.** The counterpart lives in a different repo and belongs in a different
pull request. The finding is "this diverges from the other implementation, is that intentional?",
which is useful, rather than an attempt to resolve it, which is out of scope. Deliberate divergence
is common and legitimate; the point is to make it a decision rather than an accident. Report as
MEDIUM when the divergence is silent, INFO when the change already acknowledges it.

## 3. Test adequacy

Always runs.

The question is not whether tests exist. It is **whether these tests would fail if the change were
reverted.** A test that passes against both the old and new implementation documents nothing and
protects nothing. Where you can cheaply check this, check it.

- New behaviour has a test that exercises it, not merely a test that imports it.
- A bug fix has a regression test that fails without the fix. This is the highest-value item here.
- Boundaries and error paths are covered, not just the success path.
- Tests assert on outcomes rather than on implementation details that any refactor would break.
- Tests are deterministic: no dependence on wall-clock time, ordering, network, or leftover state.

Absent tests for new user-facing behaviour is a HIGH finding. Thin tests for internal refactoring
usually is not. Respect a repo override that lowers the ceiling here.

## 4. Docs and changelog

Always runs. Self-gates on relevance: a change with no user-visible effect needs neither, and
saying so is a valid result for this pass.

- **Changelog.** If the repo keeps a `CHANGELOG.md` and the change is user-facing, it needs an
  entry, in the file's existing format and section. Confirm the format by reading neighbouring
  entries rather than assuming a convention. Missing entry for a user-facing change is MEDIUM.
- **Docstrings** on new or changed public functions: parameters, return value, raised errors, and a
  usage example where the repo's other docstrings carry one.
- **Prose docs** that describe changed behaviour, including a documentation site elsewhere in the
  repo or in a sibling repo. Name the file that needs updating.
- **Links and references** that the change breaks: renamed anchors, moved pages, examples that
  reference a parameter that no longer exists.
- Documentation that contradicts the code is worse than absent documentation. Treat a stale
  statement more seriously than a missing one.

## 5. Security — conditional

Activate only when the diff touches one of these:

- Rendering user-controlled values into HTML, or building markup by string concatenation
- File paths from user input: uploads, downloads, static file serving, archive extraction
- Deserialization: `pickle`, `yaml.load`, `eval`, `exec`, unserializing untrusted JSON into objects
- Subprocess or shell invocation
- Authentication, sessions, tokens, or credentials
- New or upgraded third-party dependencies

If none apply, record the dimension as not applicable and move on. Do not run it speculatively.

When it does run, focus on the activating surface rather than sweeping the whole diff. The
recurring risks in a UI framework are **injection through unescaped rendering** and **path
traversal through user-supplied filenames**. Check that escaping is applied at the point of
rendering, and that any explicit escape bypass is deliberate, commented, and reachable only with
trusted input.

Judge severity by reachability. An unescaped value that a user of the library can drive is
CRITICAL. The same pattern in a test fixture is not.

## 6. Accessibility — conditional

Activate when the diff touches user-facing markup, styling, or client-side scripts: HTML
generation, component rendering, CSS, or JavaScript and TypeScript under a front-end source
directory.

Nothing else in this workflow catches accessibility regressions, and they are not visible in a
screenshot.

- **Semantics** first: a real `<button>`, `<label>`, `<nav>`, or heading level, rather than a
  `<div>` carrying a role attribute to imitate one.
- **Names**: every interactive element has an accessible name, from its text content, a `<label>`,
  or `aria-label`. Icon-only controls are the usual offender.
- **Keyboard**: everything reachable by mouse is reachable by keyboard, in a sensible tab order,
  with a visible focus indicator. Nothing traps focus. Modals and popovers move focus in on open
  and restore it on close.
- **ARIA**: used only where semantics cannot do the job, with valid role and property combinations.
  Incorrect ARIA is worse than none, because it overrides what the browser would otherwise report.
- **Dynamic updates** that a sighted user notices passively are announced, through a live region or
  a focus move.
- **Contrast and motion**: text contrast holds in both colour themes, and animation respects
  `prefers-reduced-motion`.

A regression that makes an existing control unusable by keyboard or screen reader is HIGH. A new
control shipping without an accessible name is HIGH. Cosmetic contrast shortfalls are MEDIUM.

## 7. UI restraint — conditional

Activate under the same file conditions as dimension 6. Also activate when the diff changes strings
that a person reads in the UI: labels, headings, empty states, help text, or error messages.

Read the `ui-restraint` skill (`~/.agents/skills/ui-restraint/SKILL.md`) and apply its
`references/checklist.md` to the changed UI only. Use the severities that the checklist defines.
Report no finding for an element that the repository's brand file or design system requires.

---

## Severity

| Level | Meaning |
| ----- | ------- |
| **CRITICAL** | Data loss, a reachable security vulnerability, or a breaking public API change with no deprecation path. Code that cannot work as written. |
| **HIGH** | A bug reachable with realistic input. Missing error handling on a path that will be taken. No test for new user-facing behaviour. An accessibility regression that blocks keyboard or screen-reader use. |
| **MEDIUM** | Over-engineering. Missing changelog entry for a user-facing change. Missing docstring or example on new public API. Silent divergence from a counterpart implementation. Thin coverage of error paths. |
| **LOW** | Style, naming inside private code, minor optimizations, non-blocking suggestions. |
| **INFO** | Observations, context, and anything you could not confirm. |

Severity describes consequence and reachability, not confidence. A finding you are unsure about is
either verified into a real severity or reported at INFO with the uncertainty stated. Never inflate
severity to draw attention.

## Reporting

Each finding carries: file and line, what is wrong, why it matters, and what to do instead. Group
by severity, keep findings in the same file together within a level, and merge duplicates across
passes into one finding that names each pass that raised it.

State which dimensions ran, which were skipped and why, and how many candidate findings you
discarded during verification. A review that reports only what it found, and never what it chose
not to look at, cannot be judged by the person reading it.
