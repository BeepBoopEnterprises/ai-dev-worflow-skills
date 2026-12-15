"""Stdlib validators for the build-vs-buy corpus and graded JSON artifacts.

Both validators return a list of human-readable error strings; an empty list
means the document is valid. The shapes are documented in
references/schema.md and must be changed in lockstep with it.
"""
from __future__ import annotations

import json
import math
import sys
from typing import Any

STATUSES = ("gathered_only", "qualified")
GRADES = ("solves_whole", "solves_part", "useful_snippets", "not_useful")

# field name -> (predicate, expected-type description)
_STR = "str"
_STR_OR_NONE = "str|null"
_INT = "int"
_NUM = "number"
_BOOL = "bool"
_STR_LIST = "list[str]"

CORPUS_REPO_FIELDS: dict[str, str] = {
    "full_name": _STR,
    "url": _STR,
    "stars": _INT,
    "pushed_at": _STR,
    "created_at": _STR,
    "language": _STR_OR_NONE,
    "license": _STR_OR_NONE,
    "archived": _BOOL,
    "is_fork": _BOOL,
    "description": _STR_OR_NONE,
    "topics": _STR_LIST,
    "matched_queries": _STR_LIST,
    "matched_families": _STR_LIST,
    "readme_snippet": _STR,
    "ordering_score": _NUM,
    "status": _STR,  # additionally enum-checked
    # False for code-search-only entries: stars/dates/language/license are placeholders, not facts.
    "metadata_complete": _BOOL,
}

CORPUS_DOC_FIELDS: dict[str, str] = {
    "goal": _STR,
    "generated_at": _STR,
    "components": _STR_LIST,
}


def _is_type(value: Any, kind: str) -> bool:
    if kind == _STR:
        return isinstance(value, str)
    if kind == _STR_OR_NONE:
        return value is None or isinstance(value, str)
    # bool is a subclass of int; a boolean is never a valid count or score.
    if kind == _INT:
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == _NUM:
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)  # NaN/inf are not valid JSON numbers
        )
    if kind == _BOOL:
        return isinstance(value, bool)
    if kind == _STR_LIST:
        return isinstance(value, list) and all(isinstance(v, str) for v in value)
    raise ValueError(f"unknown kind {kind!r}")


def _check_fields(obj: Any, fields: dict[str, str], where: str) -> list[str]:
    if not isinstance(obj, dict):
        return [f"{where}: expected object, got {type(obj).__name__}"]
    errors: list[str] = []
    for name, kind in fields.items():
        if name not in obj:
            errors.append(f"{where}: missing required field '{name}'")
        elif not _is_type(obj[name], kind):
            errors.append(
                f"{where}: field '{name}' must be {kind}, got {type(obj[name]).__name__} ({obj[name]!r})"
            )
    return errors


def _check_enum(obj: dict, name: str, allowed: tuple[str, ...], where: str) -> list[str]:
    if name in obj and isinstance(obj[name], str) and obj[name] not in allowed:
        return [f"{where}: field '{name}' must be one of {list(allowed)}, got {obj[name]!r}"]
    return []


def _check_corpus_repo(repo: Any, where: str) -> list[str]:
    errors = _check_fields(repo, CORPUS_REPO_FIELDS, where)
    if isinstance(repo, dict):
        errors += _check_enum(repo, "status", STATUSES, where)
    return errors


def validate_corpus(doc: Any) -> list[str]:
    errors = _check_fields(doc, CORPUS_DOC_FIELDS, "corpus")
    if not isinstance(doc, dict):
        return errors
    queries = doc.get("queries")
    if "queries" not in doc:
        errors.append("corpus: missing required field 'queries'")
    elif not isinstance(queries, list) or not all(isinstance(q, dict) for q in queries):
        errors.append("corpus: field 'queries' must be list[object]")
    repos = doc.get("repos")
    if "repos" not in doc:
        errors.append("corpus: missing required field 'repos'")
    elif not isinstance(repos, list):
        errors.append("corpus: field 'repos' must be list[object]")
    else:
        for i, repo in enumerate(repos):
            errors += _check_corpus_repo(repo, f"repos[{i}]")
    return errors


def validate_graded(doc: Any) -> list[str]:
    """Validate a graded artifact: a corpus doc whose repos also carry grades."""
    errors = validate_corpus(doc)
    if not isinstance(doc, dict) or not isinstance(doc.get("repos"), list):
        return errors
    seen: dict[str, int] = {}
    for i, repo in enumerate(doc["repos"]):
        if not isinstance(repo, dict):
            continue  # already reported by validate_corpus
        where = f"repos[{i}]"
        # Locally checkable invariants: a graded repo was read (qualified), and appears once.
        # Cross-checking against corpus.json is out of scope: this sees one file.
        if "status" in repo and repo["status"] != "qualified":
            errors.append(f"{where}: field 'status' must be 'qualified' in a graded document, got {repo['status']!r}")
        name = repo.get("full_name")
        if isinstance(name, str):
            key = name.lower()  # GitHub names are case-insensitive
            if key in seen:
                errors.append(f"{where}: duplicate full_name {name!r} (first at repos[{seen[key]}])")
            else:
                seen[key] = i
        for name in ("grade", "relevance", "evidence"):
            if name not in repo:
                errors.append(f"{where}: missing required field '{name}'")
            elif not isinstance(repo[name], str):
                errors.append(f"{where}: field '{name}' must be str, got {type(repo[name]).__name__}")
        errors += _check_enum(repo, "grade", GRADES, where)
        plan = repo.get("reuse_plan")
        if plan is not None and not isinstance(plan, str):
            errors.append(f"{where}: field 'reuse_plan' must be str|null, got {type(plan).__name__}")
        elif repo.get("grade") != "not_useful" and not (isinstance(plan, str) and plan.strip()):
            errors.append(f"{where}: field 'reuse_plan' is required (non-empty) unless grade is 'not_useful'")
    return errors


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[1] not in ("corpus", "graded"):
        print("usage: validate.py corpus|graded FILE.json", file=sys.stderr)
        return 2
    try:
        with open(argv[2], encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:  # missing/unreadable file, bad JSON/UTF-8
        print(f"validate.py: cannot read {argv[2]}: {exc}", file=sys.stderr)
        return 2
    errors = (validate_corpus if argv[1] == "corpus" else validate_graded)(doc)
    for e in errors:
        print(e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
