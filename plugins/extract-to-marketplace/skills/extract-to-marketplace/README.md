# extract-to-marketplace

Carves a named subset of this monorepo's skills into one or more installable
Claude Code plugins and publishes them to a marketplace. It closes the loop
`oss-leak-guard` and `oss-surface-polish` leave open: those two make an
*existing* repo safe and presentable; this skill *produces* that repo (or
plugin) from a slice of the monorepo, then calls them as its sanitize-and-
polish steps.

## When to use it

Any time a subset of this monorepo's skills should become something other
people can install:

- "extract these skills into a plugin"
- "publish this skill publicly"
- "carve this out into its own marketplace"
- "turn X into a shareable plugin"
- "spin this off for other people to install"

## The workflow at a glance

A confirm-gated pipeline — most steps stop for an operator decision before
the next one runs:

1. **Select the subset** — the operator names the skill directories.
2. **Build and report the dependency graph** (`analyze-deps.sh`) — what the
   subset references outside itself.
3. **Operator approves the vendor set**, then **vendor** (`vendor.sh`) —
   approved dependencies are copied in; anything declined is `UNMET`, never
   silently shipped.
4. **Propose plugin groupings** (`propose-groups.sh`) — operator confirms or
   adjusts; one run can produce several plugins.
5. **Scaffold each plugin** (`scaffold-plugin.sh`) — lays out the plugin and
   writes or extends `marketplace.json`.
6. **Sanitize, polish, verify** — `oss-leak-guard` to a clean gate,
   `oss-surface-polish` for the public surface and DX, then
   `verify-install.sh` to prove the bundle actually installs in isolation.
7. **Recommend a destination** — a new marketplace repo, or a known one from
   `known-marketplaces.toml` that fits; operator confirms or overrides.
8. **Stop and ask, then publish** — no repo creation, push, or PR happens
   without the operator's explicit go-ahead on that specific action.

See `SKILL.md` for the full procedure, including each script's exact
invocation and what to do with its output.

## Scripts

| Script | Role |
|---|---|
| `scripts/analyze-deps.sh` | Dependency-graph analyzer: reports every reference the selected subset makes outside itself. Report only, always exits 0. |
| `scripts/vendor.sh` | Copies operator-approved dependencies into the staging bundle; reports `VENDORED` / `UNMET`. Non-zero exit iff any `UNMET` remains. |
| `scripts/propose-groups.sh` | Clusters the selected skills into candidate plugin groups from the dependency graph. Proposal only, always exits 0. |
| `scripts/scaffold-plugin.sh` | Lays out one plugin in the Claude Code plugin format and writes or extends the marketplace's `marketplace.json`. |
| `scripts/verify-install.sh` | Real, isolated `claude plugin install` proof. Exit 0 PASS / 1 FAILED / 2 SKIPPED — SKIPPED is never a pass. |

## Delegated skills

- **`oss-leak-guard`** — scans the staged bundle for private material before
  anything ships. Detect-and-report only; the operator applies every fix.
- **`oss-surface-polish`** — drafts and triages the plugin's public-facing
  surface and runs the first-five-minutes DX review, once `oss-leak-guard`
  is clean.

## Known marketplaces

`known-marketplaces.toml` holds the operator's maintained set of marketplace
repos they have push access to — see that file for the documented shape
(name, repo, the path inside the repo holding `marketplace.json`, push
access, contribution mode, and a theme hint). It ships empty of real
entries.

## Guarantees

- **Nothing is vendored without approval.** A dependency outside the
  selected subset ships only after the operator names it as approved;
  anything else is reported `UNMET`, never dropped silently and never
  shipped silently.
- **Nothing ships past a red leak-guard gate.** `oss-leak-guard` must report
  clean before a bundle reaches the destination-recommendation or publish
  steps.
- **Nothing goes outward without a stop-and-ask.** Creating a repo, pushing,
  and opening a PR each require the operator's explicit confirmation of that
  exact action — every run, with no carryover from a prior approval.
- **"Installs" means a real pass, not an inference.** A plugin counts as
  installable only on a `PASS` (exit 0) from `verify-install.sh` — a real
  `claude plugin install` into an isolated config directory that resolved a
  non-empty `SKILL.md`. A `SKIPPED` result (`claude` missing from `PATH`) is
  reported as unverified, never as a pass.

## Testing

```
bats extract-to-marketplace/tests/*.bats
```

or, from the repo root:

```
make test-extract-to-marketplace
```

## Install

Installed as a version-controlled, top-level skill and symlinked into the
local Claude Code skills directory via the `add-skill-to-tooling` skill.
That symlink step is deferred until after this skill merges.
