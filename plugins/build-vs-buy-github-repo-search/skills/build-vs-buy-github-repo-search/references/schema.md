# JSON contract

Two artifacts flow through the skill: the **corpus** (gathered and qualified
repos) and the **graded** document (the corpus plus per-repo grades).
`scripts/validate.py` enforces these shapes with stdlib checks;
`tests/factories.py` is the single source of truth for fixtures. Change all
three together.

Validate from the command line:

```
python3 scripts/validate.py corpus corpus.json
python3 scripts/validate.py graded graded.json
```

Each validator returns a list of error strings; an empty list means valid.

## Corpus document

| Field | Type | Notes |
|-------|------|-------|
| `goal` | str | The build goal the search serves |
| `generated_at` | str | ISO-8601 timestamp |
| `components` | list[str] | Goal components that queries target |
| `queries` | list[object] | One object per raw record, in input order: `{query_id, family, search_type, hit_count, truncated, error}`. Only "object" is validated; `query_id` is the `id` from `queries.json` |
| `repos` | list[repo] | See below |

## Corpus repo

All fields are required.

| Field | Type | Notes |
|-------|------|-------|
| `full_name` | str | `owner/name` |
| `url` | str | |
| `stars` | int | Booleans are rejected |
| `pushed_at` | str | ISO-8601 |
| `created_at` | str | ISO-8601 |
| `language` | str or null | |
| `license` | str or null | Resolved spdx/license key (for example `mit`), not the raw `gh` object |
| `archived` | bool | |
| `is_fork` | bool | |
| `description` | str or null | |
| `topics` | list[str] | `gh search repos` returns no topics; the producer defaults to `[]` |
| `matched_queries` | list[str] | Query IDs (the `id` of each `queries.json` entry, equal to `queries[].query_id`) that surfaced the repo; not query text |
| `matched_families` | list[str] | Query families that surfaced the repo |
| `readme_snippet` | str | May be empty |
| `ordering_score` | number | int or float; booleans and strings are rejected |
| `status` | enum | `gathered_only` or `qualified` |
| `metadata_complete` | bool | `true` when `stars`, `pushed_at`, `created_at`, `language`, `license`, `archived`, `is_fork` and `description` come from a repo search. `false` for an entry found only by code search: those fields are placeholders (`0`, `""`, `false`, `null`) — including `archived: false` and `is_fork: false` — meaning unknown, not real values. A later repo-search hit for the same repo upgrades it to `true` |

Entries found by code search with no usable repository identifier get a distinct
`full_name` of the form `unresolved:<url>` when a url is present, or `unresolved:<path>-N` /
`unresolved:unknown-N` (a per-hit counter) when it is not, so none is dropped; they are never
fetched or cloned.

## Graded document

A corpus document whose repos also carry:

| Field | Type | Notes |
|-------|------|-------|
| `grade` | enum | `solves_whole`, `solves_part`, `useful_snippets`, `not_useful` |
| `relevance` | str | Why the repo does or does not fit |
| `evidence` | str | What was read to decide |
| `reuse_plan` | str or null | Required and non-empty unless `grade` is `not_useful` |

`validate.py graded` also enforces two checks that need only this one file: every repo has
`status: "qualified"`, and no `full_name` appears twice (compared case-insensitively). It does
not cross-check the graded repos against `corpus.json`.

## Raw `gh search repos --json` hit (producer input, not validated)

`tests/factories.py::make_gh_hit` mirrors the real field names and shapes:
`fullName, owner, name, stargazersCount, pushedAt, updatedAt, createdAt,
language, description, license, isArchived, isFork, url`.

- `license` is an object such as `{"key": "mit", "name": "MIT License", "url": ...}`, or `null`. The gather step maps it to its `.key` (or `None`) for the corpus repo.
- `owner` is an object (`login`, `type`, ...), not a string.
- There is no `topics` field.
