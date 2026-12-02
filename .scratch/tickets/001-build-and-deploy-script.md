# 001: Build-and-deploy script

Category: enhancement
Status: ready-for-human
Effort: exe-build
Blocked by: None (can start immediately)

**What to build:** one command, `.\build.ps1`, that builds the one-file
`FOTP_Logger.exe` from the project's own `.venv` and copies it to the shared
deploy folder `O:\Permanent\Fischer_J\Software\FOTP_Logger`, modelled on the
VPS project's `build.ps1` (`C:\PhD\02_Coding\03_Python\01_VPS`). `build.bat`
is dropped.

The script runs PyInstaller with `--noconfirm` through `.venv\Scripts\python.exe`,
stops on the first error, reports the built exe's size and timestamp, and
copies it over any existing copy in the deploy folder (creating the folder if
needed). `-SkipBuild` only re-copies an existing build; `-SkipCopy` only
builds. If the copy fails because the exe is running from the deploy folder,
the error says so and suggests closing it and re-running with `-SkipBuild`.
After the copy, sizes are compared.

The project gets a `.venv`: runtime deps stay in `requirements.txt`, build/dev
tooling (PyInstaller, Pillow for the asset generators) moves to a
`requirements-dev.txt` that includes the runtime file. If `.venv` is missing,
the script fails with a message explaining how to create it.

Spec hardening, following `vps.spec`: one-file only, with a header docstring
explaining why (a one-dir exe copied alone fails at launch), `upx=False`, and
comments on why the icon is both embedded (EXE) and bundled (datas).

- [x] `.\build.ps1` produces `dist\FOTP_Logger.exe` using only `.venv`, and copies it to `O:\Permanent\Fischer_J\Software\FOTP_Logger\FOTP_Logger.exe`
- [x] `-SkipBuild` and `-SkipCopy` behave as described; a missing `.venv` or missing build output gives a clear error
- [x] A locked target exe gives the "close it and re-run with -SkipBuild" error
- [x] `build.bat` is deleted; `requirements-dev.txt` exists; `.venv/` is git-ignored
- [x] Spec is one-file, `upx=False`, with the rationale documented in its header
- [ ] The built exe launches on a machine without Python and replays `fixtures/2ProbeTest.csv`-style data correctly (or at minimum: starts, shows the icon in the title bar and taskbar)
- [x] README "Building" section and CLAUDE.md "Commands" updated (venv setup, `build.ps1` usage, deploy folder)

## Comments

2026-12-02 — Implemented. `build.ps1`, `requirements-dev.txt` (pyinstaller 6.20.0,
pillow 12.1.1), `.venv/` ignored, `build.bat` removed, spec hardened, README +
CLAUDE.md updated. Verified on the dev machine: missing `.venv` and missing
`dist\FOTP_Logger.exe` errors, `-SkipCopy`, `-SkipBuild`, deploy to the O: folder
with size check, and the locked-target message (exe launched from the deploy
folder). Deviations from the VPS script: PyInstaller runs with
`ErrorActionPreference=Continue` (PS 5.1 makes redirected native stderr fatal
under `Stop`), and the error message uses `${DeployDir}?` — `"$DeployDir?"`
expands an undefined `$DeployDir?` variable (same bug exists in VPS `build.ps1`).
The fresh venv pulled scipy 1.18, whose `scipy._external.array_api_compat` shims
the current hooks miss: the first exe built fine but died on launch. The spec
now collects them explicitly; the rebuilt exe opens its main window (~7 s).
Remaining for a human: launch the deployed exe on a machine without Python,
eyeball the title-bar/taskbar icon, and replay a fixture + run a fit in it.
