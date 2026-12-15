# `gh search` qualifier cheatsheet

Use this when writing `queries.json`. Each query string is passed to `gh search repos <query>`
(or `gh search code <query>` when `search_type` is `code`) as written, so qualifiers go inside
the `query` field.

## Repo search vs code search

| | `gh search repos` (`search_type: "repos"`) | `gh search code` (`search_type: "code"`) |
|---|---|---|
| Matches | Repo name, description, topics, README | File contents and paths |
| Use for | Narrow and per-component queries | Broad queries that catch a repo that contains the thing but is not named for it |
| Metadata returned | Full (stars, pushed, language, license, ...) | Sparse: only the repo identity; `build_corpus.py` upgrades it if a repo search also hits |
| Limits | About 30 requests/min, shared with all search | Stricter rate limit; needs auth |

Prefer repo search by default. Use code search for a distinctive identifier, import, or API name
that a project would contain without advertising it (for example `import quickbooks`).

## Qualifiers

| Qualifier | Meaning | Example |
|---|---|---|
| `language:` | Primary language of the repo | `language:python` |
| `stars:` | Star count; accepts `>N`, `<N`, `N..M` | `stars:>5`, `stars:5..200` |
| `pushed:` | Last push date; accepts `>`, `<`, ranges | `pushed:>2025-06-01` |
| `created:` | Repo creation date | `created:>2025-01-01` |
| `topic:` | GitHub topic tag | `topic:quickbooks` |
| `in:name`, `in:description`, `in:readme` | Restrict which field the keywords match | `sap integration in:readme` |
| `license:` | License key | `license:mit` |
| `archived:` | Include or exclude archived repos | `archived:false` |
| `fork:` | Forks: `true` includes, `only` restricts | `fork:true` |
| `user:`, `org:` | Restrict to one owner | `org:vendor-name` |

Combine qualifiers with the keywords in one string:
`sap quickbooks sync language:python pushed:>2025-01-01`.

## Choosing qualifiers without hiding good repos

The gather phase must not filter good repos out, so keep qualifiers loose.

- Do not add `stars:>N` with a large N. New, useful repos often have single-digit stars.
- Use `pushed:` only to exclude clearly dead repos in a family that has plenty of results; leave
  it off in narrow queries.
- Use `in:readme` to widen a query beyond name and description matches.
- Run the same idea with and without `language:` when the language is not a hard constraint.
- Vary wording instead of adding filters: synonyms and related terms surface different repos.

## Limits

- Repo search returns at most **1,000 results per query**. The scripts keep at most 100 per
  query (the skill's own `MAX_LIMIT` cap; `gh search --limit` defaults to 30 and the API allows up to 1,000). `search.py` asks gh for one more than the cap, so a query with *more* results than the cap is
  marked `truncated` in the corpus; a query returning exactly the cap is not. If a truncated
  query is clearly on target, split it into narrower queries instead of paging deeper.
- GitHub's search API allows about **30 requests per minute** when authenticated. `search.py`
  sleeps about 2.1 seconds between queries to stay under that.
- **Code search needs auth** and is rate-limited more strictly than repo search. Keep the number
  of `code` queries small.
- `gh` must be authenticated (`gh auth status`). `search.py` exits with code 2 before running any
  query if it is not.
- `gh search repos` returns no `topics` field, so `topic:` works as a query qualifier but corpus
  entries carry `topics: []`.
