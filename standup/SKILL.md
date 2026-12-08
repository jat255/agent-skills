---
name: standup
description: |
  Standup dashboards from GitHub across several orgs at once. Daily: unread activity, PRs
  awaiting your review, issues assigned to or authored by you, your open PRs. Weekly
  (--weekly), for a Monday team standup: what you landed during the previous week.
allowed-tools:
  - Bash(uv run **/scripts/standup.py)
  - Bash(uv run **/scripts/standup.py *)
---

# Standup Dashboard

Two modes over the same orgs and repos:

| Mode | Command | Answers |
| ---- | ------- | ------- |
| Daily (default) | `uv run scripts/standup.py` | What needs my attention right now? |
| Weekly | `uv run scripts/standup.py --weekly` | What did I land last week? |

## Daily Dashboard

Combines four GitHub data sources into a morning dashboard:

1. **Unread activity** — issues and PRs with notifications you have not read, so nothing moves
   without you noticing
2. **PRs awaiting your review** — sorted by age (oldest first = needs attention most)
3. **Issues assigned to or authored by you** — sorted by age (oldest first)
4. **Your authored PRs** — sorted by age (oldest first)

Every list is sorted oldest-first, including unread activity: an item that has sat unread for a
week is likelier to have been missed than one from an hour ago.

## Weekly Summary

`--weekly` reports landed work instead of open work, for a Monday team standup. It reports the
previous **complete** Monday-to-Sunday week, so running it Monday morning and running it again
Wednesday give the same answer. Use `--week-of YYYY-MM-DD` to report the week containing some
other date.

| Section | Source |
| ------- | ------ |
| Merged PRs | PRs you authored, merged in the window |
| Issues Closed | Issues assigned to you, closed in the window, plus issues your merged PRs closed |
| PRs Reviewed | PRs by other people that you reviewed in the window |
| Closed Without Merging | Your PRs closed unmerged, for work dropped or superseded |

Entries are ordered chronologically and show the absolute event date, not a relative age, since
the window is fixed.

Reviewed PRs are resolved in two steps, and this is deliberate. GitHub search has no "reviewed on
this date" qualifier, and its `reviewed-by:` also matches review-type comments you leave on your
own PRs. Filtering on `updated:` within the window is wrong in both directions: it misses reviews
on PRs that were touched again later, and admits PRs you reviewed months ago. So the search
narrows to PRs you have ever reviewed and did not author, bounded by `updated:>=` the window
start (safe, because submitting a review bumps `updated_at`), and each candidate's reviews are
then fetched to pin the real submission date. That costs one extra API call per candidate.

Issues Closed comes from two sources, because a PR that says "Fixes #123" closes the issue
without touching its assignee, so the assignee search reports the merge but never the closure.
The assignee search is unioned with a walk of the week's merged PRs, whose closing links are only
exposed through GraphQL's `closingIssuesReferences` (one query per merged PR, run in parallel). An
issue found that way counts when it is actually closed and was not already closed before the
window started; there is no upper bound on the close date, so a Sunday-night merge still counts
the close it triggers after midnight. Entries closed by a PR are annotated `via PR #<n>`, and an
issue reached both ways is listed once.

## Orgs

Two tiers, so side projects never crowd out day-job work:

| Tier | Orgs | Treatment |
| ---- | ---- | --------- |
| Primary | `posit-dev`, `rstudio` | Top-level sections |
| Side project | `hyperspy` | Omitted unless `--side-projects`; then one `## Side Projects` section at the bottom |

Side projects are off by default and their sections are absent from both markdown and JSON. Pass
`--side-projects` only when the user asks about side projects. Override the primary tier with
repeatable `--org`.

Unread activity from any *other* org is hidden by default and appears under
`## New Activity - Other Orgs` with `--all-notifications`.

## Prerequisites

- **uv** — runs the script and provisions its own interpreter, so no system Python is needed.
- **gh**, authenticated. Check with `gh auth status`. The token needs the `repo` or
  `notifications` scope; without it every section still works except unread activity.

## Usage

Paths below are relative to this skill's own directory, which your agent harness reports when it
loads the skill. Run from that directory, or prefix the path accordingly.

```bash
# Full dashboard
uv run scripts/standup.py

# Include unread activity from orgs outside the scanned set
uv run scripts/standup.py --all-notifications

# Add side-project orgs (only when asked for)
uv run scripts/standup.py --side-projects

# Only PRs awaiting review
uv run scripts/standup.py --skip-authored --skip-issues --skip-notifications

# Scan a different org
uv run scripts/standup.py --org my-org

# Filter to a repo ("name" searches every scanned org; "org/name" pins one)
uv run scripts/standup.py --repo py-shiny
uv run scripts/standup.py --repo hyperspy/exspy

# JSON output
uv run scripts/standup.py --format json

# Monday standup: what landed last week
uv run scripts/standup.py --weekly

# A specific week, for catching up
uv run scripts/standup.py --weekly --week-of 2026-08-10

# Landed work without the review section
uv run scripts/standup.py --weekly --skip-reviews
```

In weekly mode `--org`, `--repo`, `--side-projects`, `--format` and `--limit` behave as they
do daily; `--skip-issues` and `--skip-reviews` drop their matching sections; the notification
flags do not apply.

### Options

| Flag | Effect |
| ---- | ------ |
| `--weekly` | Report last week's landed work instead of today's dashboard |
| `--week-of DATE` | With `--weekly`, report the week containing `YYYY-MM-DD` |
| `--org ORG` | Primary org to scan; repeatable, overrides the default list |
| `--repo REPO` | Filter to `name` or `org/name` |
| `--include-drafts` | Include draft PRs |
| `--all-notifications` | Include unread activity from orgs outside the scanned set |
| `--skip-notifications` | Skip the new-activity sections |
| `--skip-issues` | Skip the issues section |
| `--skip-reviews` | Skip the review-requested section |
| `--skip-authored` | Skip the authored PRs section |
| `--side-projects` | Add a section for side-project orgs (off by default) |
| `--format` | `markdown` (default) or `json` |
| `--limit N` | Max items per query (default 100, the API cap) |

## Output Format

### Markdown (default)

Items already listed in a section are annotated in place with `* new (<reason>)` rather than
repeated under New Activity, so each item appears exactly once. Section counts report the items
actually listed.

<!-- preserve indentation: each entry is exactly 3 lines -->

```
# Standup Dashboard
Generated: 2026-08-18 22:16 UTC

## New Activity (1)

1. https://github.com/posit-dev/py-shiny/issues/2431
   Discussion on error handling in reactive contexts
   Issue | Reason: mention | Updated: 2d


## PRs Awaiting Your Review (0)

_No PRs awaiting your review._

## Your Open Issues (2)

1. https://github.com/posit-dev/py-shiny/issues/2425
   [Bug]: `shiny.module` re-exports are stripped from generated type stubs
   Assigned, authored | Age: 11d | Updated: 11d


2. https://github.com/posit-dev/positron/issues/15451
   Notebook: matplotlib inline widgets from HyperSpy show drawing artifacts
   Authored | Age: 8d | Updated: 6d


## Your Open PRs (1)

1. https://github.com/posit-dev/py-shiny/pull/2420
   fix: Coerce non-string `selected` in checkbox/radio update functions
   Age: 12d | Updated: 4h


## Side Projects - hyperspy (2)

### Issues (1)

1. https://github.com/hyperspy/exspy/issues/167
   ToF-SIMS data format?
   Assigned, authored | Age: 164d | Updated: 161d


### Your Open PRs (1)

1. https://github.com/hyperspy/exspy/pull/169
   Add SIMSSpectrum and FIBSIMSSpectrum signal classes
   * new (mention) | Age: 161d | Updated: 6h
```

The `## Side Projects` block above only appears with `--side-projects`.

The metadata line varies by section: review PRs show `Author:`, issues show `Assigned` /
`Authored` / `Assigned, authored`, and unread activity shows the subject type and notification
reason.

### Weekly markdown

```
# Weekly Standup Summary
Week of 2026-08-10 to 2026-08-16

## Merged PRs (2)

1. https://github.com/posit-dev/shinylive/pull/246
   test: Fix the jest harness and add a baseline unit suite
   Merged: 2026-08-12


2. https://github.com/posit-dev/shinylive/pull/240
   feat: Add explanatory loader text during first load
   Merged: 2026-08-14


## Issues Closed (1)

1. https://github.com/posit-dev/shinylive/issues/242
   Fix/add jest harness and unit tests
   Closed: 2026-08-12 | via PR #246


## PRs Reviewed (1)

1. https://github.com/posit-dev/py-shiny/pull/2457
   refactor(data frame): Address columns by position on the Python side
   Author: Barret Schloerke | Reviewed: 2026-08-14


## Closed Without Merging (0)

_Nothing closed unmerged this week._
```

### JSON

Use `--format json` for programmatic consumption. Returns `generated_at`, a `truncated` list
naming any query that hit the API cap, and a `sections` object keyed `review`, `issues`,
`authored`, `new_primary`, `new_other`, and, with `--side-projects`, `side_review`, `side_issues`,
`side_authored` and `new_side`. Each section holds `total` and `items`; skipped sections are
omitted. Annotated
items carry a `new_activity` field with the notification reason.

With `--weekly` the output also carries `week_start` and `week_end`, and the sections are keyed
`merged`, `closed_issues`, `reviewed`, `unmerged` and their `side_` counterparts. Reviewed items
carry a `reviewed_at` timestamp; closed issues found through a merged PR carry `via_pr`.

## Exit Codes

| Code | Meaning            |
| ---- | ------------------ |
| 0    | Success            |
| 1    | General error      |
| 2    | GitHub auth error  |
| 3    | Rate limited       |
| 4    | All sections empty |

A notifications failure is a warning on stderr, not an error: the remaining sections still print.

## Response Instructions

For the weekly summary, print every section in full rather than truncating: the whole point is
to read the week's work out at standup. Keep the exact format, and do not summarize or editorialize.

Run with `--side-projects` only when the user asks for side-project work; the default run is
day-job orgs alone.

For the daily dashboard:

1. **Run without limits**: Execute the tool with no `--limit` flag so the full list is captured in
   tool output
2. **Truncate display**: In your response, only display the first 5 items from each section
   (preserving exact format)
3. **No summarization**: Do NOT summarize, reformat, or add your own recommendations
4. **Footer**: After the truncated output, add:
   > Showing top 5 per section. The full dashboard is in the command output above.

## Tests

```bash
uv run --with pytest pytest scripts/test_standup.py
```
