# oss-surface-polish

Builds and checks a repository's public-facing surface: README, LICENSE,
CONTRIBUTING, SECURITY, NOTICE, CODE_OF_CONDUCT, and onboarding docs.
Inventories what's present, drafts what's missing from templates, triages
what's already there for common gaps, and runs a developer-experience review
asking whether a stranger could clone the repo and get it running in about
five minutes. Stack-agnostic: no language-toolchain dependency.

## When to use it

Before or during open-sourcing a repository — normally right after
`oss-leak-guard` reports a clean gate — or any time someone asks:

- "polish this repo's public surface"
- "is this repo ready for strangers / open-sourcing?"
- "generate a README/LICENSE/CONTRIBUTING"
- "would a stranger be able to clone and run this?"

## What it does

1. Runs `scripts/inventory.sh` to report PRESENT/MISSING across the seven
   expected surface files.
2. Drafts each MISSING file from `templates/`, clearly marked as a generated
   draft with placeholders to fill in.
3. Runs `scripts/triage.sh` on the PRESENT files and reports gaps. Triage
   coverage today is README, CONTRIBUTING, and SECURITY only — see
   `triage-checklist.md` for the full heuristics and what isn't checked yet.
4. Runs a DX review pass through the `personas/oss-dx-consumer.persona` lens
   — a stranger's first five minutes with the repo — and produces ranked
   friction findings. This is a hands-on walkthrough of the repo, not a
   document review; it does not use `spec-review`.

## Output contract

`scripts/inventory.sh` always exits 0 and prints `PRESENT<TAB><name>` or
`MISSING<TAB><name>` per expected file. `scripts/triage.sh` prints
`TRIAGE<TAB><name><TAB><gap>` per failed heuristic and exits non-zero iff it
found at least one gap; a clean run prints nothing and exits 0.

## Files

- `scripts/inventory.sh` — PRESENT/MISSING report across the seven expected
  surface files.
- `scripts/triage.sh` — quality-gap triage for README, CONTRIBUTING, and
  SECURITY.
- `templates/` — draft templates for README, CONTRIBUTING, SECURITY, NOTICE,
  CODE_OF_CONDUCT, and a license-choice note.
- `triage-checklist.md` — the heuristics `triage.sh` implements, and what it
  doesn't check yet.
- `personas/oss-dx-consumer.persona` — the first-contact-adoption lens for the
  DX review pass.
- `tests/` — bats suites, including `skill-structure.bats` for `SKILL.md`
  itself.

## Testing

```
bats oss-surface-polish/tests/*.bats
```

or, from the repo root:

```
make test-oss-surface-polish
```

## Install

Installed as a version-controlled, top-level skill and symlinked into the
local Claude Code skills directory via the `add-skill-to-tooling` skill.
