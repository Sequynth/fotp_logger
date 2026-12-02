# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A Windows desktop GUI (PyQt5 + pyqtgraph) that polls a 4-probe fiber-optic
temperature sensor over a serial COM port, plots the data live, exports CSV, and
fits measurement windows. There is also a standalone CSV replay tool. The README
covers end-user behavior (axis modes, measurements, calibration, serial
protocol) in depth — read it before changing user-facing features.

## Commands

```bash
python fotp_logger.py            # run the live logger
python fotp_logger.py --debug    # also write a hex-level COM transcript to COM_log.txt
python csv_plotter.py [file.csv] # standalone CSV replay tool (no device needed)
pip install -r requirements.txt  # runtime deps (PyQt5, pyqtgraph, pyserial, numpy, scipy)

# Build: uses ONLY the project venv (.venv, git-ignored). One-time setup:
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt   # + pytest, PyInstaller, Pillow
.\build.ps1             # PyInstaller → dist\FOTP_Logger.exe, then copy to
                        #   O:\Permanent\Fischer_J\Software\FOTP_Logger (shared deploy folder)
.\build.ps1 -SkipCopy   # build only (use this when you don't mean to deploy)
.\build.ps1 -SkipBuild  # re-copy existing build only
```

There is **no linter configured**. Verify changes in two steps:

1. `python check.py` (or `.venv\Scripts\python.exe check.py`; pre-approved in
   `.claude/settings.json`). It compiles and imports every top-level `*.py`
   (discovered, so new modules need no edits here) and runs the pytest suite
   in `tests/`; it prints `CHECK OK` and exits non-zero on any failure. The
   tests cover only the Qt-free, device-free modules (`analysis`,
   `startup_splash`); add tests there in `tests/test_<module>.py`.
2. Behavioral check by **replaying a recorded session** — a live device is usually
   not available. `fixtures/2ProbeTest.csv` and `fixtures/measurementData.csv` are
   kept for exactly this; load them with `python csv_plotter.py fixtures/<file.csv>`
   (or via the File menu / drag-and-drop) and confirm plotting, measurements, and
   fits behave.

`fotp_logger.spec` is a hand-tuned PyInstaller build recipe (one-file only,
`upx=False`, custom icon, `hiddenimports`, windowed mode) — edit it directly and keep
it committed; `build.ps1` just invokes it. Its header explains why one-dir is
forbidden. A successful build is not proof the exe starts: frozen-import
failures (e.g. scipy's lazily imported `array_api_compat` shims) only show at
launch, so launch `dist\FOTP_Logger.exe` after changing the spec or bumping deps.

**Versioning:** the version is `git describe --tags --always --dirty`
(`version.py`); bump it by tagging a commit (`git tag v0.2.0`) — there is no
version constant. The spec bakes it into a generated, git-ignored
`_build_version.py` for the frozen exe; never commit or hand-edit that file.

`COM_log.txt` is a generated artifact (written only under `--debug`), not source —
don't treat it as input.

## Architecture

Seven modules in a strict dependency layering (lower never imports higher), so
each can be reasoned about in isolation:

- **`config.py`** — constants only (`NUM_PROBES`, colors, serial timeouts), the
  debug comms logger, and `asset_path()` (resolves files under `assets/`, e.g. the
  window icon, identically from source and from a PyInstaller bundle). Imports
  nothing from the app, so anything can import it without a cycle. The logger is a
  `NullHandler` until `enable_comms_log()` is called under `--debug`.
- **`version.py`** — `app_version()` (cached `git describe`, or the build-time
  `_build_version.py` when frozen, else `"unknown"`). Same bottom layer as
  `config.py`: Qt-free, imports nothing from the app; the spec imports it too.
- **`startup_splash.py`** — `SPLASH`, a never-raising wrapper around PyInstaller's
  `pyi_splash` (the exe's bootloader splash); every call is a no-op outside a
  frozen splash build. Bottom layer too. `fotp_logger.py` must import it
  *before* its heavy imports (importing it sets "Loading libraries...") and
  closes it in a `finally` once the main window has painted.
- **`analysis.py`** — pure math (OLS `linreg`, exponential saturation `curve_fit`,
  per-probe stability assessment). No Qt, no I/O. All policy (thresholds, staleness
  windows) is passed in by the UI; this module only computes. Independently testable.
- **`serial_worker.py`** — `SerialWorker(QThread)` owns the COM port end to end.
- **`ui.py`** — every Qt widget: `MainWindow`, `MeasurementWindow`, the connection
  dialog, the `Measurement` model, and `_FitWorker`. ~1800 lines; this is where
  almost all work happens.
- **`fotp_logger.py`** — thin entry point: arg parsing, dark Fusion palette,
  Windows taskbar AppUserModelID, launches `MainWindow`.

### Threading & timestamps (the core invariant)

All device I/O lives in `SerialWorker`'s thread; it never touches widgets. The
GUI thread never touches the serial port. They communicate **only** through Qt
signals (`data_ready`, `cal_result`, `status_signal`, `error_signal`) and two
thread-safe `queue.Queue`s for inbound requests (calibration, poll-interval
changes), drained at the top of each poll cycle.

Every sample carries **two** timestamps: a `monotonic()` clock for plotting/elapsed
math (immune to wall-clock jumps) and a `datetime` wall clock for CSV rows. They
are captured in the worker thread the instant a reply arrives, so GUI/CSV-write
jitter never skews them. The UI's plot x-axis is `mono_ts - self._t0` (relative
seconds from the first sample).

When `poll_interval >= 1 s`, all probes in a cycle are re-stamped to the cycle's
**mean** timestamp so CSV rows for the four probes merge onto one line.

### Plot rendering is decoupled from data ingestion

`_on_data` only appends to buffers and sets a per-probe `_plot_dirty` flag — it
never calls `setData`. A separate 5 Hz `_plot_timer` (`_flush_plots`) redraws only
dirty curves. This keeps the event loop free for signal delivery and CSV writes
even with hours of history. If you add data handling, preserve this split.

### Measurement fit lifecycle (thread safety)

Fits run in `_FitWorker(QThread)`. Each `MeasurementWindow` holds a generation
counter (`_fit_seq`); results tagged with a stale seq are discarded silently, so a
superseded fit can't overwrite a newer one. `closeEvent` waits up to 3 s for an
in-flight worker, and a `destroyed` signal nulls the main window's back-reference
to avoid a dangling pointer.

### Serial protocol gotcha

ASCII request/response (see README for the wire format). The non-obvious trap:
after the fresh read in calibration, the device needs a short pause before the
calibration write or it races and ignores the command — this is `CAL_TURNAROUND`
in `config.py`. It was historically masked by debug-logging disk latency, which is
why calibration "only worked under `--debug`." Don't remove that sleep.

## Conventions

Match the existing style when editing — it is consistent across the codebase:

- Column-aligned inline comments and `em-dash ──────` section-header comment banners.
- Type hints on public functions; results returned as typed `NamedTuple`s
  (`ParseResult`, `ProbeStats`, `ProbeStability`) and `Enum` status fields
  (`ParseStatus`, `ProbeStatus`) rather than bare tuples or magic strings.
- Keep `analysis.py` Qt-free and I/O-free, and keep the strict module layering —
  these are what make the math and the serial logic independently reasoned about.

## Agent skills

### Issue tracker

Local markdown under `.scratch/`: every ticket is one file in `.scratch/tickets/NNN-<slug>.md` (global numbering; efforts grouped by an `Effort:` line), and `.scratch/backlog.md` indexes every ticket ever opened. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five roles (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`) as the `Status:` line, plus `bug`/`enhancement` as `Category:`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` + `docs/adr/` at the repo root, created lazily. See `docs/agents/domain.md`.
