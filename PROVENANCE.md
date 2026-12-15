# Provenance

The `session-continuity` plugin bundles five components — the `pause-project` and
`compact-to-file` skills, the `claude-resume` and `paused-sessions` CLIs, and the
`resume-guard` hook — that were originally developed together in the author's
private tooling repository and extracted here for public release.

The `extract-to-marketplace` plugin bundles three skills — `extract-to-marketplace`
itself, plus `oss-leak-guard` and `oss-surface-polish`, which it calls internally as
part of its own publish workflow — extracted from the same private tooling
repository. `oss-leak-guard` and `oss-surface-polish` are vendored in rather than
left as external dependencies, so the plugin installs and runs standalone.

The `build-vs-buy-github-repo-search` plugin bundles a single skill of the same
name, extracted from the same private tooling repository and sanitized for public
release. Its scripts gather candidate repositories and never discard; the model
does the judging.
