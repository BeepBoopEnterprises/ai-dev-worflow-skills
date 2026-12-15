# build-vs-buy-github-repo-search

A Claude Code skill that takes a design doc or implementation plan and returns a graded list of GitHub repositories, with a concrete plan for which part of each worthwhile repo to reuse instead of building. It stops at the graded list. Pulling code in and wiring it to your project is a separate, later step.

## The build-vs-buy question

Teams usually decide to build before anyone has searched thoroughly. One or two GitHub searches ranked by stars miss repos that exist: a new project with five stars, a library that buries the piece you need inside something larger, a project that words the same idea differently.

For each component of your design, this skill asks which part of which repo you can lift. A repo that solves one component well is worth finding even if you would never adopt the whole project.

## When to use it

Run it after a design or plan exists and before you build. Trigger phrases:

- "build vs buy"
- "should we build this or is there something on GitHub"
- "has anyone already built this"
- "evaluate this design for reusable repos"
- "source parts of this from GitHub"
- "find prior art on GitHub for this plan"
- "is there an open-source version of this"

For a single quick lookup, run `gh search repos` directly instead.

## What it reads

- **Primary input:** the design doc or implementation plan. The skill breaks it into candidate components (for "sync SAP invoices to QuickBooks": SAP connector, QuickBooks connector, field-mapping engine, scheduler, auth handling).
- **Secondary input:** the target project's source, for its stack and conventions.

It never edits either. It writes only to the artifact directory, `docs/scratch/repo-hunt-<slug>-<date>/` in the target project, and asks first if the project has no `docs/scratch/`. Candidate repos are cloned into a throwaway directory under the session scratchpad, never into the target project.

## How a run goes

| Phase | Who does the work | Result |
|---|---|---|
| 0. Decompose | Model | Component list and a one-sentence goal |
| 1. Plan queries | Model | `queries.json`: narrow, broad and per-component queries, each in several wordings |
| 2. Gather | Scripts (no agent tokens) | `raw_hits.json`, `corpus.json`, `corpus.md` |
| 3. Qualify | Model, at most about 5 subagents at once | Each repo read is marked `qualified` |
| 4. Grade | Model, static reading of clones | `graded.json`, `graded.md` |

Three rules hold throughout:

- **Scripts gather, the model judges.** The scripts never drop a candidate. Only the model discounts a repo, only after reading at least its README snippet, and every discount is recorded with a reason in `graded.json`.
- **Inclusive ranking.** The ordering score weighs how many queries matched a repo and how recently it was pushed far above its star count, so a good low-star or new repo ranks high.
- **Static only.** Evaluation reads cloned code. It never installs, builds or runs it.

## The four scripts

All four run as `python3 scripts/<name>.py`. `search.py`, `build_corpus.py` and `clone.py` support `--help`; `validate.py` takes no flags, and its usage is `validate.py corpus|graded FILE`.

| Script | What it does |
|---|---|
| `search.py` | Runs every query in `queries.json` through `gh search`, paginates up to `--limit` results per query (ceiling 100) and throttles to stay under GitHub's rate limit. A failing query is recorded with its error and does not stop the rest. Exits with code 2 if `gh` is not authenticated. |
| `build_corpus.py` | Dedups hits by `owner/name`, records which queries and families matched each repo, fetches the first ~100 lines of each README, computes the ordering score and writes `corpus.json` and `corpus.md`. With `--graded`, it validates `graded.json` and renders `graded.md`. |
| `validate.py` | Checks `corpus.json` or `graded.json` against the schema in `references/schema.md`. Prints each error and exits 1 if there are any. |
| `clone.py` | Clones selected repos, blobless, as a shallow clone (current tree, for structure and tests) or a deep clone (full history, for commit cadence and maintenance). Prints one JSON array with one result object per repo; a failed clone does not stop the rest. |

## The artifact and its three checkpoints

The artifact directory holds `queries.json`, `raw_hits.json`, `corpus.json`, `corpus.md`, `graded.json` and `graded.md`.

`corpus.json` lists every repo found. Each starts as `gathered_only` and becomes `qualified` once the model has read it, whether or not it was useful. This marker makes a run resumable: a later "go deeper" continues down the ranked list from where it stopped.

`graded.json` has one entry for every repo the model read:

- `grade`: `solves_whole`, `solves_part`, `useful_snippets` or `not_useful`
- `relevance`: why the repo does or does not fit
- `evidence`: what was read to decide, including why a `not_useful` repo was discounted
- `reuse_plan`: required for every repo graded above `not_useful`. It states which part to take, why it fits and roughly how to lift it.

The run stops at three checkpoints and waits for your direction at each:

1. **High-correlation hit.** At a batch boundary, if a repo looks like a near-exact match for the goal or a whole component, the skill shows it with the evidence and asks whether to dig into it or keep hunting.
2. **Corpus built, nothing discounted.** The skill shows the repo count, errored or capped queries, the top of `corpus.md` and the planned qualify depth. You can reword queries, raise or lower the depth, or abort before any qualifying starts.
3. **Grading complete.** The skill shows `graded.md`: count per grade, survivors with their reuse plans, discounted repos with reasons, and how many repos were never read.

## Layout

```
build-vs-buy-github-repo-search/
  SKILL.md        the workflow Claude follows
  scripts/        search.py, build_corpus.py, validate.py, clone.py,
                  plus shared helpers _ghref.py (owner/name check) and _run.py (process runner)
  references/     schema.md, github-search-qualifiers.md
  templates/      corpus.md.tmpl, graded.md.tmpl
  tests/          pytest suite
```

## Install

Install it through your Claude Code skills marketplace. To install it by hand instead, copy this skill's directory —
`plugins/build-vs-buy-github-repo-search/skills/build-vs-buy-github-repo-search/` — into your Claude Code skills
directory (`~/.claude/skills/build-vs-buy-github-repo-search/`) so the agent can discover it.

It needs `gh` (authenticated — check with `gh auth status`), `git`, and Python 3. The scripts use only the standard library.

## Tests

From this skill's directory:

```
python3 -m pytest tests/
```
