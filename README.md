# ai-dev-worflow-skills

A [Claude Code plugin marketplace](https://docs.claude.com/en/docs/claude-code/plugin-marketplaces)
with three plugins:

- **session-continuity** — a toolkit for pausing a Claude Code session mid-task and resuming it
  later, in a fresh session, without losing context.
- **extract-to-marketplace** — carves a subset of a monorepo's Claude Code skills into an
  installable plugin and lands it in a marketplace like this one, with dependency vendoring, leak
  scanning, and surface polish built in.
- **build-vs-buy-github-repo-search** — after a design or plan exists, hunts GitHub for reusable
  prior art and returns a ranked, graded corpus of candidate repos, each annotated with which part
  to reuse instead of building.

## Quickstart

1. Add the marketplace:
   ```
   /plugin marketplace add markddavidoff/ai-dev-worflow-skills
   ```
2. Install whichever plugin(s) you want from the marketplace — `session-continuity`,
   `extract-to-marketplace`, `build-vs-buy-github-repo-search`, or any mix.
3. For `session-continuity`: run `/install-session-clis` to put the `claude-resume` and
   `paused-sessions` command-line tools on your `PATH` (symlinked into `~/.local/bin`). The
   `resume-guard` hook registers itself automatically — no settings edit needed.

## What's inside

### session-continuity

- **pause-project** (skill) — captures an in-flight project into `RESUME-PROMPT.md` and
  `docs/session-state.md` so a fresh session can resume cleanly.
- **compact-to-file** (skill) — splits a long, multi-topic session into per-topic files for
  lazy-loaded resume; extends `pause-project`.
- **claude-resume** (CLI) — resumes a paused project in a fresh Claude session by finding its
  `RESUME-PROMPT.md`, copying it, and launching `claude`.
- **paused-sessions** (CLI) — interactively discovers and resumes paused Claude sessions by
  scanning for `RESUME-PROMPT.md` files.
- **resume-guard** (hook) — a SessionStart hook that nudges you to resume in a fresh session
  instead of reloading a resume prompt into an already-warm one.

### extract-to-marketplace

- **extract-to-marketplace** (skill) — carves a named subset of a monorepo's skills into an
  installable plugin: builds the dependency graph, vendors approved out-of-subset dependencies,
  proposes plugin groupings, scaffolds each plugin plus its `marketplace.json`, and proves each
  bundle actually installs in isolation before recommending a destination.
- **oss-leak-guard** (skill) — scans a repo for material that shouldn't ship publicly: absolute
  paths, tracker references, internal URLs, risky symlinks, and operator-confirmed private
  vocabulary.
- **oss-surface-polish** (skill) — drafts or checks a repo's public-facing surface (README,
  LICENSE, CONTRIBUTING, SECURITY, ...) and reviews the first-five-minutes experience from a
  newcomer's seat.

### build-vs-buy-github-repo-search

- **build-vs-buy-github-repo-search** (skill) — takes a design doc or implementation plan,
  decomposes it into components, and searches GitHub broadly for prior art (scripts gather and
  never discard; the model judges). Returns a ranked, graded corpus of candidate repos, each with
  a concrete plan for which part to reuse. It stops at the graded list — pulling code in and wiring
  it to your project is a separate, later step.

## License

Source-available, not OSI open-source. See [LICENSE](LICENSE).
