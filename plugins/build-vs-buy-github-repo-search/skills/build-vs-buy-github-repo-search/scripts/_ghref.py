"""The one canonical GitHub `owner/name` check, shared by clone.py and build_corpus.py.

A full_name that passes is safe to splice into a `git clone` URL, a `gh api`
path, and a directory name: it has exactly one `/`, no traversal (`.`/`..`/all-dot
names), nothing option-like (no leading `-`), no whitespace or newline, and no
trailing `.git` (GitHub does not allow it). A leading dot in the NAME part is
allowed because real repos such as `org/.github` use it.
"""
from __future__ import annotations

import re

# owner: alphanumeric start, then alphanumerics/hyphens.
# name: not all dots ("." / ".." / "..."), starts with alphanumeric, "_" or ".", then [A-Za-z0-9._-].
_FULL_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/(?!\.+\Z)[A-Za-z0-9_.][A-Za-z0-9._-]*")


def is_valid_full_name(full_name: object) -> bool:
    """True only for a clean `owner/name`; never raises, whatever the input type."""
    return (
        isinstance(full_name, str)
        and _FULL_NAME_RE.fullmatch(full_name) is not None
        and not full_name.endswith(".git")
    )
