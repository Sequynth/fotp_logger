# 004: About dialog with bundled README

Category: enhancement
Status: ready-for-agent
Effort: exe-build
Blocked by: 002

**What to build:** a Help → About entry in the main window that shows the app
name, version, and a short how-to, with an "Open README" button that renders
the README as Markdown in its own window. Follows the VPS project's
`AboutDialog` / README viewer.

The README is bundled into the exe so this works on machines without the
source tree; asset/resource lookup must resolve it identically from source
and from the bundle. If the README can't be read, the viewer shows the error
text instead of failing.

- [ ] Help → About shows the same version as the window title, in source and exe
- [ ] "Open README" renders the README in both source run and built exe
- [ ] The short how-to is kept in step with the README's usage section (note in README/CLAUDE.md)
- [ ] Unreadable README shows an error message, no crash

## Comments
