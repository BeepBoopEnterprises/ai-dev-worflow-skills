"""Shared fixture factories: the single source of truth for fixture shapes.

make_gh_hit mirrors the REAL `gh search repos --json` output (raw producer);
the corpus/graded factories mirror the shapes in references/schema.md.
Every factory returns a schema-valid object by default.
"""
from __future__ import annotations

import copy


def make_gh_hit(**overrides) -> dict:
    """One element of `gh search repos --json fullName,owner,...` output.

    Real-shape notes: `license` is an object (or null), not a string; there is
    no `topics` field; `owner` is an object; dates are ISO-8601 strings.
    """
    base = {
        "fullName": "octo/widget",
        "owner": {"id": "MDQ6VXNlcjE=", "login": "octo", "type": "User", "url": "https://github.com/octo"},
        "name": "widget",
        "stargazersCount": 1234,
        "pushedAt": "2026-11-01T12:00:00Z",
        "updatedAt": "2026-11-02T08:30:00Z",
        "createdAt": "2023-05-04T10:00:00Z",
        "language": "Python",
        "description": "A widget library",
        "license": {"key": "mit", "name": "MIT License", "url": "https://api.github.com/licenses/mit"},
        "isArchived": False,
        "isFork": False,
        "url": "https://github.com/octo/widget",
    }
    return {**copy.deepcopy(base), **overrides}


def make_corpus_repo(**overrides) -> dict:
    """One element of corpus `repos` (license is the resolved spdx string or None)."""
    base = {
        "full_name": "octo/widget",
        "url": "https://github.com/octo/widget",
        "stars": 1234,
        "pushed_at": "2026-11-01T12:00:00Z",
        "created_at": "2023-05-04T10:00:00Z",
        "language": "Python",
        "license": "mit",
        "archived": False,
        "is_fork": False,
        "description": "A widget library",
        "topics": [],
        "matched_queries": ["n1"],  # query IDs (as build_corpus writes them), not query text
        "matched_families": ["keyword"],
        "readme_snippet": "Widget is a library for building widgets.",
        "ordering_score": 0.5,
        "status": "gathered_only",
        # True for repo-search metadata; False for code-search-only entries whose
        # stars/dates/language/license are placeholders, not facts.
        "metadata_complete": True,
    }
    return {**copy.deepcopy(base), **overrides}


def make_corpus(**overrides) -> dict:
    base = {
        "goal": "Build a widget pipeline",
        "generated_at": "2026-12-11T00:00:00Z",
        "components": ["widget parsing"],
        # Mirrors build_corpus.build_corpus(): one entry per raw record, keyed by query_id.
        "queries": [{
            "query_id": "n1", "family": "keyword", "search_type": "repos",
            "hit_count": 1, "truncated": False, "error": None,
        }],
        "repos": [make_corpus_repo()],
    }
    return {**base, **overrides}


def make_graded_repo(**overrides) -> dict:
    base = {
        **make_corpus_repo(status="qualified"),
        "grade": "solves_whole",
        "relevance": "Directly implements widget parsing.",
        "evidence": "README documents a parse() API covering the goal.",
        "reuse_plan": "Add as a dependency and call parse().",
    }
    return {**base, **overrides}


def make_graded(**overrides) -> dict:
    """A graded artifact. Repo-level overrides (grade, reuse_plan, ...) apply to
    its single repo; doc-level keys (goal, repos, ...) apply to the document."""
    doc_keys = {"goal", "generated_at", "components", "queries", "repos"}
    doc_overrides = {k: v for k, v in overrides.items() if k in doc_keys}
    repo_overrides = {k: v for k, v in overrides.items() if k not in doc_keys}
    doc = make_corpus(repos=[make_graded_repo(**repo_overrides)])
    return {**doc, **doc_overrides}
