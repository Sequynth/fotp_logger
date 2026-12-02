# 007: Smoke check for the built exe

Category: enhancement
Status: ready-for-agent
Effort: dev-env
Blocked by: None (can start immediately)

**What to build:** one command proves the built `FOTP_Logger.exe` actually
starts: it launches the exe, waits for the main window by its title
(`FOTP Logger <version> ...`), reports the time to the window and the
version, then terminates the app. It fails on timeout or if the process exits
before a window appears. No screen capture: the window title is the signal.

This catches frozen-import failures (e.g. scipy's lazily imported shims)
that a successful build does not reveal. Visual checks (the splash image and
its text) stay with the user.

CLAUDE.md's "launch `dist\FOTP_Logger.exe` after changing the spec or bumping
deps" becomes "run the smoke check; ask the user to eyeball the splash".

- [ ] Passes on a good build and prints startup time and version
- [ ] Fails (non-zero) when the window never appears or the process dies early
- [ ] Leaves no FOTP_Logger process behind in either case
- [ ] CLAUDE.md points at the smoke check

## Comments
