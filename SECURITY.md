# Security Policy

This is a personal, source-available project provided with **no warranty** (see [LICENSE](LICENSE)).
Its skills, hooks, and CLIs run shell commands on your machine — git commits made by the
`pause-project` and `compact-to-file` skills, file writes under your project directories, the
`resume-guard` hook reading session transcripts, and the `claude-resume` / `paused-sessions` CLIs
symlinking into `~/.local/bin` and launching `claude` as a child process. Review the source before
installing.

## Reporting a vulnerability

If you find a security issue, please **do not open a public issue**. Report it privately by
opening a GitHub security advisory on this repository
(`https://github.com/BeepBoopEnterprises/ai-dev-worflow-skills` → **Security** → **Report a vulnerability**),
or by contacting the maintainer through the address on the GitHub profile.

Please include what the issue is, how to reproduce it, and the impact. There is no bounty and no
SLA (this is a personal project), but disclosures are taken seriously and will be acknowledged.

## Scope

In scope: the `session-continuity` plugin's skills, hooks, and CLIs in this repository —
`pause-project`, `compact-to-file`, `claude-resume`, `paused-sessions`, and `resume-guard`, and any
command among them that touches the network, filesystem, or another process. Out of scope: the
security of Claude Code itself and anything outside this repository.
