# Review map for explain-and-review-pr

**Why.** Stop 3 gave each chunk as about 600 words of chat. The reader wants to explore the change
from a mind map, open the diff behind any reference, and tick files off as they go.

**What the reader gets**

- A page with the pull request at the root and boxes that open to the right, one branch at a time.
- Each box has a title, one line of explanation, and references to line ranges ("sections").
- A section opens its diff beside the map. The whole file is one click further.
- Where a line was rewritten, the diff shades the words that differ in the old and new versions.
- Selected lines in the diff can be copied as a reference for the agent, with their absolute path, box, code,
  and an optional note. Nothing is copied until the reader asks, so a selection leaves the clipboard alone.
- A search narrows the map to the boxes that match a file path, a section, or a box's own text. Clicking a
  matching box clears the search and shows the box in its place on the full map.
- Each section has its own tick. A file is marked viewed on GitHub when its last section is ticked,
  and unmarked when any of them is cleared.

**Rules**

- Diffs come from git. The agent writes only titles, lines of explanation, and line ranges.
- Every changed file is on the map. Changed lines that no box covers are added under "Other changes",
  so a file cannot be marked viewed while part of its diff has never been offered.
- GitHub is the source of truth for a whole file. When it says a file is viewed, all its sections are.
  When it does not, a file with every section ticked is cleared.
- A tick is tied to the text of its section, so changed code needs a new look.
- Nothing is marked after the pull request gets new commits, because the map shows the older ones.
- Only the reader's click changes GitHub.

**Approaches**

| Approach | Trade-off |
| --- | --- |
| Local server and page (chosen) | One process to stop at the end; `gh` keeps the login out of the page |
| Page inside the chat | No way to call GitHub from it |
| Static HTML file | Would need a GitHub token in the file |

**Out of scope:** comments from the page, findings on the map.
