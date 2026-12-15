"""Clone selected repos into a throwaway directory for inspection.

Reads selections of shape {full_name, tier} and clones each one blobless
(`--filter=blob:none`): `shallow` adds `--depth=1`; `deep` keeps history so
churn and commit cadence can be read. Cloning never executes repo code (no
hooks run on clone, nothing is installed or built). Each repo yields
{full_name, tier, path, ok, error}; a failing clone is recorded and never
aborts the rest.

Stdlib only. The `runner` argument is the external-process boundary (git).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile

from _ghref import is_valid_full_name
from _run import Runner, make_runner

TIERS = ("shallow", "deep")
CLONE_TIMEOUT_SECONDS = 300


def build_clone_command(full_name: str, tier: str, dest: str) -> list[str]:
    """Return the `git clone` argv for one repo; `dest` is the last element."""
    if tier not in TIERS:
        raise ValueError(f"unknown clone tier {tier!r}; expected one of {TIERS}")
    cmd = ["git", "clone", "--filter=blob:none"]
    if tier == "shallow":
        cmd.insert(2, "--depth=1")
    cmd += ["--", f"https://github.com/{full_name}", dest]
    return cmd


# Credential prompts are disabled (a private/renamed repo must fail, not block on a
# terminal prompt) and each clone is bounded by CLONE_TIMEOUT_SECONDS.
default_runner = make_runner("git", CLONE_TIMEOUT_SECONDS, env={"GIT_TERMINAL_PROMPT": "0"})


def _result(full_name: str, tier: str, path: str | None, ok: bool, error: str | None) -> dict:
    return {"full_name": full_name, "tier": tier, "path": path, "ok": ok, "error": error}


def clone_repos(selections: list[dict], runner: Runner, *, dest_root: str) -> list[dict]:
    """Clone every selection; one result each, in input order. Never raises per repo."""
    results: list[dict] = []
    for sel in selections:
        if not isinstance(sel, dict):
            results.append(_result(repr(sel), "", None, False, f"invalid selection {sel!r}: expected an object"))
            continue
        full_name = str(sel.get("full_name", ""))
        tier = str(sel.get("tier", ""))
        if not is_valid_full_name(full_name):
            results.append(_result(full_name, tier, None, False, f"invalid full_name {full_name!r}"))
            continue
        if tier not in TIERS:
            results.append(_result(full_name, tier, None, False, f"unknown tier {tier!r}"))
            continue
        dest = os.path.join(dest_root, full_name.replace("/", "__"))
        try:
            rc, _out, err = runner(build_clone_command(full_name, tier, dest))
        # These two guard injected custom runners; default_runner maps both to rc 124/126.
        except subprocess.TimeoutExpired:
            results.append(_result(full_name, tier, dest, False, "clone timed out (timeout)"))
            continue
        except OSError as exc:
            results.append(_result(full_name, tier, dest, False, f"clone could not run: {exc}"))
            continue
        if rc != 0:
            results.append(_result(full_name, tier, dest, False, err.strip() or f"git exited {rc}"))
            continue
        results.append(_result(full_name, tier, dest, True, None))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("selections", help="path to a JSON list of {full_name, tier}")
    parser.add_argument(
        "--dest-root",
        default=None,
        help="throwaway directory to clone into (default: a fresh temp dir; pass a session scratchpad path)",
    )
    args = parser.parse_args(argv)

    try:
        with open(args.selections, encoding="utf-8") as fh:
            selections = json.load(fh)
    except (OSError, ValueError) as exc:  # missing/unreadable file, bad JSON/UTF-8
        print(f"clone.py: cannot read {args.selections}: {exc}", file=sys.stderr)
        return 2

    if not isinstance(selections, list):
        print(
            f"clone.py: {args.selections} must be a JSON list of {{full_name, tier}} objects",
            file=sys.stderr,
        )
        return 2

    dest_root = args.dest_root or tempfile.mkdtemp(prefix="build-vs-buy-clones-")
    os.makedirs(dest_root, exist_ok=True)

    results = clone_repos(selections, default_runner, dest_root=dest_root)
    print(json.dumps(results, indent=2))
    failed = sum(1 for r in results if not r["ok"])
    print(f"cloned {len(results) - failed}/{len(results)} into {dest_root}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
