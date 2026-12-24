# agent-skills

Personal agent skills. Each folder is one skill.

## Install

Symlink each skill folder into the agent skills directory:

```sh
for s in */; do ln -s "$PWD/${s%/}" ~/.agents/skills/"${s%/}"; done
```

`~/.claude/skills/<name>` links to `~/.agents/skills/<name>`.

`create-pr` and `tend-pr` read files in `review-pr/references/`, and `explain-and-review-pr` follows
the phases in `review-pr/SKILL.md`, so install all four together. The map in `explain-and-review-pr` also
needs `python3` (3.10 or later) and a signed-in `gh`.
