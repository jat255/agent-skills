# Running the Project's Own Checks

Shared by `create-pr`, `review-pr`, and `tend-pr`. Reading a diff is not the same as running the
code. Where a project defines its own gate, run it — the review passes cannot tell you that a type
annotation is wrong or that a test three modules away now fails.

## Finding the command

Work down this ladder and stop at the first hit. Earlier entries beat later ones, because a command
the maintainers wrote down is better than one you inferred from the file listing.

1. **The repo's own instructions.** Search `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`,
   `.github/copilot-instructions.md`, and any `.agents/` or `.claude/` reference files for the
   command they tell contributors to run. If one is named, use it verbatim, whatever the rest of
   this ladder would suggest.
2. **`Makefile`** with a `check` target → `make check`. Read the target first to see what it fans
   out to; some projects put slow end-to-end suites behind the same name.
3. **`justfile`** → `just check`, else `just test`.
4. **`package.json`** → the `check` script if present, otherwise `lint` and `test` together. Use
   the lockfile to pick the runner: `pnpm-lock.yaml` → `pnpm`, `yarn.lock` → `yarn`, otherwise
   `npm run`.
5. **R package** (a `DESCRIPTION` file at the root) → `R CMD check` on a built tarball, or
   `devtools::check()`. For a fast pass, `devtools::test()` plus the repo's formatter and linter.
6. **Python project** (`pyproject.toml`) → the configured test runner, usually `uv run pytest`,
   plus whichever of `ruff`, `black`, `isort`, `pyright`, `mypy`, or `pyrefly` the config
   declares. Prefer `uv run` over invoking a system interpreter.
7. **`.pre-commit-config.yaml`** → `pre-commit run --files <changed files>` for a scoped run, or
   `--all-files` when the change is broad.

If nothing matches, say so and continue without running checks. Do not invent a command, and do not
run a bare `pytest` or `npm test` in a repo that has neither configured. A wrong command produces
failures that are about your invocation rather than about the change, which wastes more time than
skipping the step.

## Before you run it

**Ask first when the run will be slow.** Anything involving browser automation, a full `R CMD
check`, a matrix build, or a suite the repo describes as long-running gets a confirmation, with the
scoped alternative offered alongside it: the unit subset, or the tests covering the changed paths.
Anything that fetches from the network, mutates a database, deploys, or writes outside the repo
needs confirmation regardless of duration.

Run from the correct directory. Use the worktree path when reviewing someone else's pull request in
a worktree, and the repo root otherwise. Never `cd` as part of a compound command; pass the
directory to the tool, or run the command with the working directory set.

## Reading the result

Report the command you ran, its exit status, and a short summary. Do not paste the whole log; quote
the failing assertion or the first few errors and point at the rest.

- **Passes** → note it and continue.
- **Fails, caused by this change** → CRITICAL. This blocks. It is the clearest possible signal and
  needs no severity judgment.
- **Fails, pre-existing on the base branch** → verify by checking out the base branch, or by
  reading the failure, and report it as INFO. Do not block a change for a fault it did not cause,
  and do not quietly repair unrelated breakage inside an unrelated pull request.
- **Cannot run**: missing dependency, absent toolchain, no network → report what was missing and
  carry on. A skipped check is a stated gap, not a failure.

When checks were skipped, scoped down, or unavailable, say so wherever the results are summarised,
including in the pull request description. An unqualified "checks pass" that rests on a subset is
the one outcome to avoid.
