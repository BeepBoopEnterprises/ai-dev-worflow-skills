"""Build the candidate corpus from raw `gh search` hit records.

Consumes the records written by search.py ({query_id, family, search_type,
hits, truncated, error}), dedups hits by full_name, unions the queries and
families that surfaced each repo, fetches a README snippet, computes a
presentation-only ordering score, and writes corpus.json + corpus.md. A
`--graded graded.json` mode validates the model-produced graded artifact and
renders graded.md.

Ordering never discards: N unique repos in, N repos out.

Stdlib only. `readme_fetcher` is the external-process boundary (gh).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from string import Template
from typing import Callable

from _ghref import is_valid_full_name
from _run import make_runner
from validate import validate_corpus, validate_graded

README_MAX_LINES = 100
GRADE_ORDER = ("solves_whole", "solves_part", "useful_snippets", "not_useful")
TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"

# Ordering weights. Matched-query count dominates: one extra matching query is
# worth more than the largest realistic recency + star contribution combined
# (RECENCY_WEIGHT + STAR_WEIGHT * log1p(stars) stays well under MATCH_WEIGHT).
MATCH_WEIGHT = 10.0
RECENCY_WEIGHT = 2.0
STAR_WEIGHT = 0.1

ReadmeFetcher = Callable[[str], str]

_gh_runner = make_runner("gh", 60)


def default_readme_fetcher(full_name: str) -> str:
    """Fetch a repo README via gh; any failure returns ''.

    A full_name that is not a clean owner/name (including "unresolved:" placeholders)
    is never passed to gh: it returns ''. Process spawning goes through the shared runner.
    """
    if not is_valid_full_name(full_name):
        return ""
    rc, out, _err = _gh_runner(
        ["gh", "api", f"repos/{full_name}/readme", "-H", "Accept: application/vnd.github.raw"]
    )
    return out if rc == 0 else ""


def _truncate(text: str, max_lines: int = README_MAX_LINES) -> str:
    return "\n".join(text.splitlines()[:max_lines])


def _safe_readme(fetcher: ReadmeFetcher, full_name: str) -> str:
    try:
        text = fetcher(full_name)
    except Exception:
        return ""
    return _truncate(text) if isinstance(text, str) else ""


def _parse_ts(value: str) -> datetime | None:
    try:
        ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def ordering_score(repo: dict, now: datetime | None = None) -> float:
    """Presentation-only score: matches dominate, recency is secondary, stars weak."""
    now = now or datetime.now(timezone.utc)
    matches = len(set(repo.get("matched_queries") or []))
    pushed = _parse_ts(repo.get("pushed_at") or "")
    recency = 0.0
    if pushed is not None:
        age_days = max(0.0, (now - pushed).total_seconds() / 86400)
        recency = 1.0 / (1.0 + age_days / 365.0)  # 1.0 today, 0.5 at one year
    stars = max(0, int(repo.get("stars") or 0))
    return float(MATCH_WEIGHT * matches + RECENCY_WEIGHT * recency + STAR_WEIGHT * math.log1p(stars))


def _repo_from_gh_hit(hit: dict) -> dict:
    lic = hit.get("license")
    stars = hit.get("stargazersCount")
    return {
        "full_name": hit.get("fullName") or "",
        "url": hit.get("url") or "",
        "stars": stars if isinstance(stars, int) and not isinstance(stars, bool) else 0,
        "pushed_at": hit.get("pushedAt") or "",
        "created_at": hit.get("createdAt") or "",
        "language": hit.get("language"),
        "license": lic.get("key") if isinstance(lic, dict) else None,
        "archived": bool(hit.get("isArchived", False)),
        "is_fork": bool(hit.get("isFork", False)),
        "description": hit.get("description"),
        "topics": [],  # gh search repos returns no topics
        "matched_queries": [],
        "matched_families": [],
        "readme_snippet": "",
        "ordering_score": 0.0,
        "status": "gathered_only",
        "metadata_complete": True,  # repo-search metadata is real; code-only entries override this
    }


# Constrain the capture to GitHub's owner/name charset (owner: alphanumerics and
# hyphens; repo: those plus dot and underscore) so trailing punctuation in a URL
# (e.g. `github.com/owner/repo)x`) cannot be captured into the name. Any sink that
# runs git/gh re-validates via is_valid_full_name regardless.
_GITHUB_URL = re.compile(r"github\.com/([A-Za-z0-9-]+/[A-Za-z0-9._-]+)")


def _strip_git_suffix(name: str) -> str:
    return name[:-4] if name.endswith(".git") and len(name) > 4 else name


def _repo_from_code_hit(hit: dict) -> dict:
    """Sparse repo entry from a `gh search code` hit.

    gh's `repository` object field names are not verified against a live call:
    prefer nameWithOwner, fall back to fullName / name, then derive the name from
    a github.com URL, then record whatever identifier exists rather than crash.
    """
    repository = hit.get("repository")
    if isinstance(repository, str):
        repository = {"nameWithOwner": repository}
    if not isinstance(repository, dict):
        repository = {}
    url = repository.get("url") or hit.get("url") or ""
    bare = repository.get("name") or ""
    # A bare repo name (no owner) is ambiguous across owners; only accept it when it is owner/name.
    full_name = (
        repository.get("nameWithOwner")
        or repository.get("fullName")
        or (bare if "/" in bare else "")
        or ""
    )
    if not full_name:
        m = _GITHUB_URL.search(url)
        # Url-less unresolved names are made unique per hit (a -N suffix) by build_corpus().
        full_name = _strip_git_suffix(m.group(1)) if m else f"unresolved:{url or hit.get('path') or 'unknown'}"
    repo_url = repository.get("url")
    if not repo_url:
        resolvable = "/" in full_name and not full_name.startswith("unresolved:")
        repo_url = f"https://github.com/{full_name}" if resolvable else url
    sparse = _repo_from_gh_hit({})
    # stars/dates/language/license here are placeholders, not facts about the repo.
    sparse.update({"full_name": full_name, "url": repo_url, "metadata_complete": False})
    return sparse


def _add(repos: dict[str, dict], rich: set[str], repo: dict, is_rich: bool, qid: str, family: str) -> None:
    key = repo["full_name"].lower()  # GitHub names are case-insensitive
    cur = repos.get(key)
    if cur is None:
        cur = repos[key] = repo
        if is_rich:
            rich.add(key)
    elif is_rich and key not in rich:
        # Upgrade sparse code-hit metadata with real repo-search metadata,
        # keeping the match history already collected. The richer entry's
        # original-cased full_name becomes the stored value.
        repo["matched_queries"] = cur["matched_queries"]
        repo["matched_families"] = cur["matched_families"]
        repo["metadata_complete"] = True  # real repo-search metadata replaces the sparse placeholders
        repos[key] = cur = repo
        rich.add(key)
    if qid not in cur["matched_queries"]:
        cur["matched_queries"].append(qid)
    if family not in cur["matched_families"]:
        cur["matched_families"].append(family)


def build_corpus(
    raw_records: list[dict],
    readme_fetcher: ReadmeFetcher,
    *,
    goal: str,
    components: list[str],
    now: datetime | None = None,
) -> dict:
    """Dedup raw hits into a schema-valid corpus. Never drops a unique repo."""
    now = now or datetime.now(timezone.utc)
    if not isinstance(raw_records, list):
        raise ValueError(f"raw hits must be a JSON list of records, got {type(raw_records).__name__}")
    repos: dict[str, dict] = {}
    rich: set[str] = set()
    queries: list[dict] = []
    unknown_count = 0
    for i, rec in enumerate(raw_records):
        if not isinstance(rec, dict):
            raise ValueError(f"raw record {i} must be an object, got {type(rec).__name__}")
        hits = rec.get("hits")
        if hits is None:
            hits = []
        if not isinstance(hits, list):
            raise ValueError(f"raw record {i}: 'hits' must be a list, got {type(hits).__name__}")
        for j, hit in enumerate(hits):
            if not isinstance(hit, dict):
                raise ValueError(f"raw record {i}: hit {j} must be an object, got {type(hit).__name__}")
        qid, family = rec.get("query_id", ""), rec.get("family", "")
        is_code = rec.get("search_type") == "code"
        queries.append({
            "query_id": qid, "family": family,
            "search_type": rec.get("search_type", "repos"),
            "hit_count": len(hits),
            "truncated": bool(rec.get("truncated", False)),
            "error": rec.get("error"),
        })
        for hit in hits:
            repo = _repo_from_code_hit(hit) if is_code else _repo_from_gh_hit(hit)
            if not repo["full_name"]:
                continue  # a repo-search hit with no name cannot be identified
            if repo["full_name"].startswith("unresolved:") and not repo["url"]:
                # No url or repository: nothing proves two such hits are the same repo
                # (even with an identical path), so keep each as its own entry.
                unknown_count += 1
                repo["full_name"] = f"{repo['full_name']}-{unknown_count}"
            _add(repos, rich, repo, not is_code, qid, family)
    for repo in repos.values():
        if repo["full_name"].startswith("unresolved:"):
            repo["readme_snippet"] = ""  # no real repo to fetch; a guaranteed 404
        else:
            repo["readme_snippet"] = _safe_readme(readme_fetcher, repo["full_name"])
        repo["ordering_score"] = ordering_score(repo, now)
    ordered = sorted(repos.values(), key=lambda r: r["ordering_score"], reverse=True)
    doc = {
        "goal": goal,
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "components": list(components),
        "queries": queries,
        "repos": ordered,
    }
    errors = validate_corpus(doc)
    if errors:
        raise ValueError("built corpus is invalid: " + "; ".join(errors))
    return doc


def _cell(value) -> str:
    """Collapse whitespace and escape the table-column separator."""
    text = "" if value is None else str(value)
    return re.sub(r"\s+", " ", text).replace("|", "\\|").strip()


def _text_cell(value) -> str:
    r"""A table cell for untrusted free text (e.g. a GitHub repo description).

    Escape the backslash FIRST, then the markdown link/image delimiters, so that
    neither a bare `](http://evil)` nor a backslash-laden variant such as
    `\](http://evil)` — crafted so a naive escape's own backslash is absorbed and
    the delimiter stays live — can render as a link. _cell then handles the
    column separator and whitespace.
    """
    text = "" if value is None else str(value)
    for ch in ("\\", "[", "]", "(", ")"):
        text = text.replace(ch, "\\" + ch)
    return _cell(text)


def render_corpus_md(doc: dict, template: str) -> str:
    header = "| Repo | Stars | Pushed | Language | License | Flags | Matched by | Description |"
    rule = "|---|---|---|---|---|---|---|---|"
    rows = []
    for r in doc["repos"]:
        complete = r["metadata_complete"]
        flags = ", ".join(f for f, on in (
            ("archived", r["archived"]), ("fork", r["is_fork"]), ("metadata incomplete", not complete),
        ) if on)
        # Code-search-only rows carry placeholder stars/dates/language/license: show them as unknown.
        stars, pushed, lang, lic = (
            (r["stars"], r["pushed_at"][:10], r["language"], r["license"]) if complete
            else ("unknown", "unknown", "unknown", "unknown")
        )
        rows.append("| " + " | ".join([
            _cell(f"[{r['full_name']}]({r['url']})" if r["url"] else r["full_name"]),
            _cell(stars), _cell(pushed), _cell(lang), _cell(lic),
            _cell(flags), _cell(", ".join(r["matched_queries"])), _text_cell(r["description"]),
        ]) + " |")
    return Template(template).substitute(
        goal=doc["goal"], generated_at=doc["generated_at"], repo_count=len(doc["repos"]),
        components=", ".join(doc["components"]) or "(none listed)",
        table="\n".join([header, rule, *rows]),
    )


def render_graded_md(doc: dict, template: str) -> str:
    repos = doc["repos"]
    grades = list(GRADE_ORDER) + sorted({r["grade"] for r in repos} - set(GRADE_ORDER))
    counts = ", ".join(f"{g}: {sum(1 for r in repos if r['grade'] == g)}" for g in grades)
    sections = []
    for g in grades:
        group = [r for r in repos if r["grade"] == g]
        if not group:
            continue
        parts = [f"## {g} ({len(group)})", ""]
        for r in group:
            if r["metadata_complete"]:
                facts = f"- Stars: {r['stars']}; pushed {r['pushed_at'][:10] or 'unknown'}; license {r['license'] or 'none'}"
            else:
                facts = "- Stars, dates and license: unknown (metadata incomplete: found by code search only)"
            parts += [
                f"### {r['full_name']}", "",
                f"- URL: {r['url']}",
                facts,
                f"- Relevance: {r['relevance']}",
                f"- Evidence: {r['evidence']}",
                f"- Reuse plan: {r.get('reuse_plan') or 'n/a'}", "",
            ]
        sections.append("\n".join(parts))
    return Template(template).substitute(
        goal=doc["goal"], generated_at=doc["generated_at"], repo_count=len(repos),
        grade_counts=counts, sections="\n".join(sections),
    )


def _load_json(path: str):
    """Read a JSON file; on failure print a clean message and return (None, False)."""
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), True
    except (OSError, ValueError) as exc:  # missing/unreadable file, bad JSON/UTF-8
        print(f"build_corpus.py: cannot read {path}: {exc}", file=sys.stderr)
        return None, False


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=Path(argv[0]).name, description=__doc__.split("\n\n")[0])
    ap.add_argument("raw_hits", nargs="?", help="raw-hits JSON written by search.py")
    ap.add_argument("--graded", help="graded.json to validate and render to graded.md")
    ap.add_argument("--out-dir", default=".", help="directory for outputs (default: .)")
    ap.add_argument("--goal", default="", help="the build goal the search serves")
    ap.add_argument("--component", action="append", default=[], help="goal component (repeatable)")
    ap.add_argument("--no-readme", action="store_true", help="skip README fetches")
    args = ap.parse_args(argv[1:])
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    if args.graded:
        doc, ok = _load_json(args.graded)
        if not ok:
            return 2
        errors = validate_graded(doc)
        if errors:
            print("\n".join(errors), file=sys.stderr)
            return 1
        template = (TEMPLATE_DIR / "graded.md.tmpl").read_text(encoding="utf-8")
        (out / "graded.md").write_text(render_graded_md(doc, template), encoding="utf-8")
        return 0

    if not args.raw_hits:
        ap.error("raw_hits is required unless --graded is given")
    raw, ok = _load_json(args.raw_hits)
    if not ok:
        return 2
    fetcher: ReadmeFetcher = (lambda name: "") if args.no_readme else default_readme_fetcher
    try:
        doc = build_corpus(raw, fetcher, goal=args.goal, components=args.component)
    except ValueError as exc:  # wrong-shaped (but valid) JSON in the raw hits
        print(f"build_corpus.py: {args.raw_hits}: {exc}", file=sys.stderr)
        return 2
    (out / "corpus.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    template = (TEMPLATE_DIR / "corpus.md.tmpl").read_text(encoding="utf-8")
    (out / "corpus.md").write_text(render_corpus_md(doc, template), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
