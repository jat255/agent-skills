# agent-skills

Personal agent skills. Each folder is one skill.

## Install

Symlink each skill folder into the agent skills directory:

```sh
for s in */; do ln -s "$PWD/${s%/}" ~/.agents/skills/"${s%/}"; done
```

`~/.claude/skills/<name>` links to `~/.agents/skills/<name>`.

`create-pr` and `tend-pr` read files in `review-pr/references/`, so install all three together.
