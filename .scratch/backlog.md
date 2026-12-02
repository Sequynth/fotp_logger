# Backlog

Index of every ticket ever opened. Tickets live one per file in
[tickets/](tickets/) as `NNN-<slug>.md`. Add a row when a ticket is opened and
update its Status when it changes; never remove rows. Conventions are in
[docs/agents/issue-tracker.md](../docs/agents/issue-tracker.md), status values
in [docs/agents/triage-labels.md](../docs/agents/triage-labels.md).

| #   | Title                                                                         | Category    | Status          | Effort    | Blocked by |
|-----|-------------------------------------------------------------------------------|-------------|-----------------|-----------|------------|
| 001 | [Build-and-deploy script](tickets/001-build-and-deploy-script.md)             | enhancement | ready-for-human | exe-build |            |
| 002 | [Version from git](tickets/002-version-from-git.md)                           | enhancement | done            | exe-build |            |
| 003 | [Startup splash](tickets/003-startup-splash.md)                               | enhancement | done            | exe-build | 002        |
| 004 | [About dialog with bundled README](tickets/004-about-dialog.md)               | enhancement | ready-for-agent | exe-build | 002        |
| 005 | [Check script and first tests](tickets/005-check-script-and-first-tests.md)   | enhancement | done            | dev-env   |            |
| 006 | [Pre-commit hook running the check](tickets/006-pre-commit-check.md)          | enhancement | ready-for-agent | dev-env   | 005        |
| 007 | [Smoke check for the built exe](tickets/007-exe-smoke-check.md)               | enhancement | ready-for-agent | dev-env   |            |
| 008 | [Quiet build log](tickets/008-quiet-build-log.md)                             | enhancement | ready-for-agent | dev-env   |            |
| 009 | [Coding standards file for the reviewer](tickets/009-coding-standards-file.md) | enhancement | ready-for-agent | dev-env   |            |
