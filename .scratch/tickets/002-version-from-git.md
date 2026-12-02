# 002: Version from git

Category: enhancement
Status: done
Effort: exe-build
Blocked by: None (can start immediately)

**What to build:** FOTP Logger knows its own version and shows it in the main
window title, following the VPS project's `version.py` approach.

The version is the output of `git describe --tags --always --dirty`: the tag
on a tagged commit (`v0.1.0`), `v0.1.0-3-g1a2b3c4` after it, just the hash
while there are no tags, plus `-dirty` for uncommitted changes. Bumping the
version means tagging a commit; there is no constant to edit.

- Source run: `git describe` is run once (no console window flash) and cached.
- Built exe: there is no git at run time, so the spec runs the same command at
  build time, writes a generated, git-ignored `_build_version.py`, and bundles
  it (hidden import). The frozen app reads that.
- Neither available: `"unknown"`.

The version module is Qt-free and imports nothing from the app, so it fits the
bottom of the module layering next to `config.py`.

- [x] Running from source shows `FOTP Logger <git describe>` in the window title
- [x] The built exe shows the version baked in at build time, and the build log prints it
- [x] `_build_version.py` is git-ignored and regenerated on every build
- [x] No git / not a checkout → `unknown`, no crash
- [x] README and CLAUDE.md mention how to bump the version (tag a commit)

## Comments

2026-12-02 — Implemented: `version.py` (`app_version()`), spec writes and bundles
`_build_version.py` and prints `FOTP Logger version: ...`, main window title is
`FOTP Logger <version> – 4-Probe Temperature Monitor`, docs updated. Verified:
source title shows `95b07c4-dirty`; no git → `unknown`; outside a checkout →
`None` → `unknown`; `build.ps1 -SkipCopy` logged `FOTP Logger version:
95b07c4-dirty` and `_build_version.py` is ignored. Not yet verified: launching
`dist\FOTP_Logger.exe` and reading its title (remaining unchecked box).

2026-12-02 — Exe launch confirmed by user: window title shows the baked-in git hash. Closed.
