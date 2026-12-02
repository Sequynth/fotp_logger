# 005: Check script and first tests

Category: enhancement
Status: done
Effort: dev-env
Blocked by: None (can start immediately)

**What to build:** one command verifies the source tree: it compiles and
imports every app module and runs a pytest suite. Modules are discovered, not
listed by name, so adding a module never requires editing the check, CLAUDE.md
or the permission allowlist.

The first tests cover what is testable without Qt or a device:

- `startup_splash`: inactive in a source run; an update or close that raises
  is logged and swallowed and the splash stops being used; `close()` is safe
  to call twice. (The VPS project's splash tests are a close template.)
- `analysis`: OLS fit recovers a known line; the exponential-saturation fit
  recovers known parameters; stability assessment classifies a flat, a rising
  and a stale probe.

CLAUDE.md's "Verify changes" step and the project permission allowlist each
point at the single command instead of the hand-kept compile/import lists
(the current allowlist entries are already stale).

- [x] One command compiles + imports all modules and runs pytest; non-zero exit on any failure
- [x] A new module is picked up without editing the check
- [x] `startup_splash` and `analysis` tests pass; pytest is in the dev requirements
- [x] CLAUDE.md and the allowlist reference only the single command

## Comments

2026-12-02 — Done. `python check.py` (repo root) discovers every top-level
`*.py` except generated `_*.py`, compiles + imports each, then runs
`python -m pytest -q` with the same interpreter; prints `CHECK OK`, exits 1 on
any failure (verified with a throwaway syntax-error module and an unresolvable
import, both auto-discovered). Tests in `tests/test_startup_splash.py` (6) and
`tests/test_analysis.py` (6, incl. degenerate OLS); `pytest.ini` sets
`pythonpath = .`. `pytest==9.1.1` added to `requirements-dev.txt` and installed
into `.venv`; passes there and with the system Python. CLAUDE.md step 1 and
`.claude/settings.json` now reference only `check.py` (stale per-file
compile/import entries removed); README layout lists `check.py` and `tests/`.
