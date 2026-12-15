# oss-leak-guard

Pre-publish safety gate for a repository's working tree. Finds private material
before it ships: leaked absolute/home paths, tracker references, internal URLs,
symlinks with absolute targets or pointing into a tooling checkout,
operator-confirmed domain vocabulary, and withheld assets. Flags when the git history itself is a leak risk and a clean-init
publish is worth recommending. Detect-and-suggest only — every script here reports
a finding; none of them edit a file or touch git history. Stack-agnostic: text and
pattern based, no language-toolchain dependency.

## When to use it

Before a repository's first public push, or any time a repo is about to flip from
private to public:

- "check this repo for leaks before open-sourcing"
- "pre-publish sanitize"
- "is it safe to make this repo public?"
- "scan for private paths before I push this publicly"

## What it does

1. Runs a fail-closed gate (`scripts/gate.sh`) combining a deterministic static
   scanner (`scripts/scan-static.sh`) with an operator-confirmed blocklist
   enforcer (`scripts/scan-confirmed.sh`).
2. Surfaces candidate private vocabulary for the operator to confirm
   (`scripts/discover-vocab.sh`) — frequency-weighted candidate surfacing, not a
   precision filter.
3. Records confirmed terms and asset globs in a gitignored
   `.oss-leak-guard.blocklist`, then re-enforces until the gate reports "no leaks".
4. Checks whether the git history itself is a leak risk
   (`scripts/detect-history.sh`) and, when it is, recommends — never performs — a
   clean-init publish from the already-sanitized snapshot.
5. Hands off to the `oss-surface-polish` skill to build the rest of the
   public-facing surface.

## Output contract

`scripts/scan-static.sh` and `scripts/scan-confirmed.sh` (and `scripts/gate.sh`,
which runs both) emit tab-delimited findings —
`CATEGORY<TAB>path<TAB>line<TAB>detail` — and exit non-zero iff a finding was
emitted; a clean run prints nothing (or, for `gate.sh`, "no leaks") and exits 0.
`scripts/discover-vocab.sh` and `scripts/detect-history.sh` are advisory: they
always exit 0, regardless of what they find.

## Files

- `scripts/scan-static.sh` — deterministic scan (`ABS_PATH`, `TRACKER_REF`,
  `INTERNAL_URL`, `SYMLINK`).
- `scripts/discover-vocab.sh` — ranked candidate-term surfacing.
- `scripts/scan-confirmed.sh` — enforces `.oss-leak-guard.blocklist`
  (`DOMAIN_VOCAB`, `WITHHELD_ASSET`).
- `scripts/gate.sh` — runs both enforcement scanners; owns the grouped report and
  the fail-closed pass/fail decision.
- `scripts/detect-history.sh` — clean-init history recommendation.
- `data/baseline-words.txt` — generic wordlist `discover-vocab.sh` treats as
  "ordinary prose, not a candidate."
- `.oss-leak-guard.blocklist` — gitignored, operator-maintained; created on first
  confirmed term.
- `tests/` — bats suites for every script, plus `skill-structure.bats` for
  `SKILL.md` itself.

## Testing

```
bats oss-leak-guard/tests/*.bats
```

or, from the repo root:

```
make test-oss-leak-guard
```

## Install

Installed as a version-controlled, top-level skill and symlinked into the local
Claude Code skills directory via the `add-skill-to-tooling` skill.
