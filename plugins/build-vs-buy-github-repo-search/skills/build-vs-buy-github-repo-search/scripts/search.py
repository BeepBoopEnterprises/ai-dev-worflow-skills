"""Run the planned `gh search` queries and write one raw-hit record per query.

Reads a queries.json plan, runs each query through `gh`, and emits records of
shape {query_id, family, search_type, hits, truncated, error}. A failing query
is recorded (error set, hits empty) and never aborts the rest.

Stdlib only. The `runner` argument is the external-process boundary (gh).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Callable

from _run import Runner, make_runner

GH_REPO_FIELDS = (
    "fullName,owner,name,stargazersCount,pushedAt,updatedAt,createdAt,"
    "language,description,license,isArchived,isFork,url"
)
GH_CODE_FIELDS = "path,repository,sha,url"
MAX_LIMIT = 100  # this skill's own per-query cap (gh's --limit defaults to 30; the API allows up to 1,000)
# GitHub's search API allows ~30 requests/min; sleep a hair over 60/30 s.
MIN_SECONDS_BETWEEN_SEARCHES = 2.1
GH_TIMEOUT_SECONDS = 120


def build_gh_command(q: dict, limit: int) -> list[str]:
    """Return the `gh search ...` argv for one query entry."""
    limit = max(1, int(limit))  # the result cap (MAX_LIMIT) is applied by run_searches
    # `--` must come AFTER all flags and immediately before the positional
    # query, so the query (even one starting with `-`) is never parsed as an
    # option. Flags placed after `--` would themselves be swallowed as
    # positional search terms, so keep every flag ahead of it and the query last.
    if q.get("search_type") == "code":
        return ["gh", "search", "code", "--json", GH_CODE_FIELDS, "--limit", str(limit), "--", q["query"]]
    return ["gh", "search", "repos", "--json", GH_REPO_FIELDS, "--limit", str(limit), "--", q["query"]]


default_runner = make_runner("gh", GH_TIMEOUT_SECONDS)


def preflight_auth(runner: Runner) -> str | None:
    """Return an error message if gh is not authenticated, else None."""
    rc, _out, err = runner(["gh", "auth", "status"])
    if rc != 0:
        return f"gh auth status failed: {err.strip() or 'not authenticated'}"
    return None


REQUIRED_QUERY_KEYS = ("id", "family", "query")


def _record(q, hits: list, truncated: bool, error: str | None) -> dict:
    """One raw-hit record; tolerant of a malformed entry so it can carry an error."""
    q = q if isinstance(q, dict) else {}
    qid, family, stype = q.get("id", ""), q.get("family", ""), q.get("search_type", "repos")
    return {
        # Always strings: build_corpus feeds query_id/family into list[str] fields.
        "query_id": qid if isinstance(qid, str) else "",
        "family": family if isinstance(family, str) else "",
        "search_type": stype if isinstance(stype, str) else "repos",
        "hits": hits,
        "truncated": truncated,
        "error": error,
    }


def run_searches(
    queries: list[dict],
    runner: Runner,
    *,
    limit: int = 100,
    sleep: Callable[[float], None] = time.sleep,
) -> list[dict]:
    """Run every query; one raw-hit record each, in input order."""
    effective_limit = max(1, min(int(limit), MAX_LIMIT))
    # Fetch one more than we keep so `truncated` distinguishes "more results
    # exist" from "exactly effective_limit exist" (a bare >= check flags the
    # latter as truncated even though nothing was cut off).
    probe_limit = effective_limit + 1
    records: list[dict] = []
    seen_ids: set[str] = set()
    searched = False  # throttle only BETWEEN real gh calls; leading malformed entries make none
    for q in queries:
        missing = [k for k in REQUIRED_QUERY_KEYS if not isinstance(q, dict) or k not in q]
        if missing:
            records.append(_record(q, [], False, f"malformed query entry: missing {', '.join(missing)}"))
            continue
        bad = [k for k in REQUIRED_QUERY_KEYS if not isinstance(q[k], str) or not q[k].strip()]
        if bad:
            records.append(_record(q, [], False, f"malformed query entry: {', '.join(bad)} must be a non-empty string"))
            continue
        if q["id"] in seen_ids:
            # matched_queries and ordering key on the id; a repeat would be silently merged.
            records.append(_record(q, [], False, f"duplicate query id {q['id']!r}: not run; ids must be unique"))
            continue
        seen_ids.add(q["id"])
        if searched:
            sleep(MIN_SECONDS_BETWEEN_SEARCHES)
        searched = True
        try:
            rc, stdout, stderr = runner(build_gh_command(q, probe_limit))
        except OSError as exc:
            records.append(_record(q, [], False, f"gh could not run: {exc}"))
            continue
        if rc != 0:
            records.append(_record(q, [], False, stderr.strip() or f"gh exited {rc}"))
            continue
        try:
            fetched = json.loads(stdout) if stdout.strip() else []
            if not isinstance(fetched, list):
                raise ValueError("expected a JSON array")
        except ValueError as exc:
            records.append(_record(q, [], False, f"unparseable gh output: {exc}"))
            continue
        # We fetched probe_limit; keep effective_limit and flag truncation only
        # when strictly more than that was available.
        records.append(_record(q, fetched[:effective_limit], len(fetched) > effective_limit, None))
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queries", help="path to queries.json")
    parser.add_argument("-o", "--output", default="raw_hits.json", help="where to write raw hits")
    parser.add_argument("--limit", type=int, default=MAX_LIMIT)
    args = parser.parse_args(argv)

    try:
        with open(args.queries, encoding="utf-8") as fh:
            plan = json.load(fh)
    except (OSError, ValueError) as exc:  # missing/unreadable file, bad JSON/UTF-8
        print(f"search.py: cannot read {args.queries}: {exc}", file=sys.stderr)
        return 2

    problem = preflight_auth(default_runner)
    if problem:
        print(problem, file=sys.stderr)
        return 2

    if not isinstance(plan, dict) or not isinstance(plan.get("queries"), list):
        print(f"malformed plan {args.queries}: expected a JSON object with a 'queries' list", file=sys.stderr)
        return 2

    records = run_searches(plan["queries"], default_runner, limit=args.limit)
    with open(args.output, "w", encoding="utf-8") as fh:
        json.dump(records, fh, indent=2)
    failed = sum(1 for r in records if r["error"])
    print(f"wrote {len(records)} records to {args.output} ({failed} errored)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
