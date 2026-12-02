# FOTP Logger

A real-time 4-probe temperature logger for FOTP sensors. Connects to the sensor unit over a serial (COM) port, polls all four probes at a configurable rate, and plots the data live using pyqtgraph. Sessions can be exported as CSV and replayed in the bundled standalone plotter.

![Main window](docs/screenshot_main.png)
![Measurement analysis](docs/screenshot_measurement.png)

---

## Features

- **Real-time plotting** — all four probes drawn simultaneously; full session history rendered using peak-downsampling and clip-to-view for smooth scrolling even after hours of data
- **Flexible X-axis modes** — Full (entire history), Follow (rolling window), Manual/Fixed (free pan/zoom); the mode switches automatically when the user drags the plot
- **Y-axis control** — auto-range or manual limits; both axes sync back to the spinboxes on mouse pan/zoom
- **Stability indicator** — overall Stable / Unstable LED plus per-probe status (collecting, σ, stale) with a configurable rolling window and threshold
- **Probe naming** — rename probes inline (names flow into the legend and CSV headers) and show/hide individual curves
- **Measurements** — place named time-window markers on the live plot; each measurement can be opened in an analysis window with per-probe statistics and on-demand linear drift / exponential saturation fits
- **Calibration** — single-point probe calibration from the GUI: enter target temperature, worker thread reads a fresh value, computes delta, sends the calibration command, and reports the ACK
- **CSV export** — full session or a named measurement window; the measurement name is the default filename
- **Standalone CSV plotter** (`csv_plotter.py`) — opens any FOTP session CSV via File menu, drag-and-drop, or CLI argument; no live connection required
- **Single-file EXE build** — `build.ps1` produces `dist/FOTP_Logger.exe` via PyInstaller and deploys it to the shared software folder (no Python install needed on the target machine)
- **Debug mode** — `--debug` writes a hex-level COM transcript to `COM_log.txt` and adds buttons to open that log and reload a saved session CSV

---

## Repository layout

```
fotp_logger.py      Entry point: argument parsing, dark Fusion palette, launches MainWindow
config.py           Shared constants (probe count, colors, serial timeouts) and comms logger
version.py          App version string from `git describe` (baked into the EXE at build time)
startup_splash.py   Updates/closes the EXE's startup splash (no-op when run from source)
serial_worker.py    QThread that owns the COM port, polls probes, and handles calibration
analysis.py         Pure maths: linear regression, exponential fit, stability assessment
ui.py               All Qt widgets — MainWindow, MeasurementWindow, calibration dialog
csv_plotter.py      Standalone CSV replay tool (separate entry point)
requirements.txt    Runtime dependencies
requirements-dev.txt Dev/build tooling (pytest, PyInstaller, Pillow); includes requirements.txt
check.py            One-command source check: compile + import every module, run pytest
tests/              pytest suite for the Qt-free modules (analysis, startup_splash)
build.ps1           Builds the one-file EXE from .venv and copies it to the deploy folder
fotp_logger.spec    PyInstaller build recipe (hand-tuned; edit directly)
assets/             App icon (fotp_icon.png/.ico), startup splash (fotp_splash.png) and their generators
fixtures/           Sample session CSVs for testing / replaying in csv_plotter.py
```

---

## Requirements

- Python 3.10+
- PyQt5 ≥ 5.15
- pyqtgraph ≥ 0.13
- pyserial ≥ 3.5
- numpy + scipy (for exponential fitting in `analysis.py`)

Install the runtime dependencies:

```bash
pip install -r requirements.txt
```

Running the tests and building the EXE additionally need pytest, PyInstaller
and Pillow (for the asset generators); all are in `requirements-dev.txt`, see below.

---

## Running from source

```bash
python fotp_logger.py
```

Enable the serial comms debug log:

```bash
python fotp_logger.py --debug
```

`COM_log.txt` is written next to the executable (or the script when run from source). It records every raw byte sent/received plus calibration and poll-interval events. Debug mode also adds a **Data Logging** box to the left panel with **Open COM Log** and **Load Session (CSV)** (reloads a previously saved session into the live window, first sample at t = 0).

---

## Checking changes

There is no linter. One command compiles and imports every top-level module and runs the pytest suite in `tests/`:

```powershell
.venv\Scripts\python.exe check.py     # or: python check.py
```

It prints `CHECK OK`, or `CHECK FAILED` with a non-zero exit code. Modules are discovered automatically, so a new `*.py` file needs no change to the script. The tests cover only the Qt-free, device-free modules (`analysis`, `startup_splash`); add new ones as `tests/test_<module>.py`. pytest is in `requirements-dev.txt`.

GUI behaviour can't be unit-tested here. Check it by replaying a recorded session instead: `python csv_plotter.py fixtures/2ProbeTest.csv` (or `fixtures/measurementData.csv`).

---

## Building a standalone EXE (Windows)

Builds use the project's own virtual environment, `.venv` (git-ignored). Create it once:

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

Then build and deploy with one command:

```powershell
.\build.ps1             # build dist\FOTP_Logger.exe and copy it to the deploy folder
.\build.ps1 -SkipCopy   # build only
.\build.ps1 -SkipBuild  # only (re-)copy the existing dist\FOTP_Logger.exe
```

The deploy folder is `O:\Permanent\Fischer_J\Software\FOTP_Logger` (override with
`-DeployDir <path>`); an existing `FOTP_Logger.exe` there is overwritten and the
copy's size is checked. The script stops on the first error. If the copy fails
because `FOTP_Logger.exe` is still running from the deploy folder (Windows locks
running executables), close it and re-run with `-SkipBuild`.

The result is a single self-contained file — the target machine needs no Python.
Build options (one-file only, windowed, no UPX, app icon, bundled assets, trimmed
Qt DLLs) live in `fotp_logger.spec`, whose header explains why a one-directory
build must not be used.

Because a one-file EXE spends several seconds unpacking before the window
appears, the EXE shows a **startup splash** (`assets/fotp_splash.png`) within a
second of the double-click. Its status strip reads `Starting FOTP Logger
<version>...`, then `Loading libraries...`, and it closes once the main window
has painted (or if startup fails). The splash is drawn by PyInstaller's
bootloader with a bundled Tcl/Tk, so **building needs Tcl/Tk in the build
Python** — the python.org installer includes it by default (check with
`.venv\Scripts\python.exe -c "import tkinter"`). A source run never shows a
splash.

### Versioning

The version shown in the window title is the output of
`git describe --tags --always --dirty`: the tag on a tagged commit (`v0.1.0`),
`v0.1.0-3-g1a2b3c4` three commits after it, just the commit hash while there are
no tags, plus `-dirty` for uncommitted changes (`unknown` without git or outside
a checkout). **To bump the version, tag a commit** — there is no constant to edit:

```powershell
git tag v0.2.0
.\build.ps1
```

A source run asks git directly. The EXE has no git at run time, so the build runs
the same command, writes the git-ignored `_build_version.py`, bundles it, and
prints `FOTP Logger version: ...` in the build log. Build from a clean, tagged
commit so the deployed EXE doesn't report `-dirty`.

### Regenerating the icon and splash (optional)

The icon and splash images are committed under `assets/`. To rebuild them from their generator scripts you also need **Pillow**; it is a build-time tool only, installed into `.venv` by `requirements-dev.txt`:

```powershell
.venv\Scripts\python.exe assets/generate_icon.py                  # rewrites assets/fotp_icon.png and .ico
.venv\Scripts\python.exe assets/generate_splash.py                # rewrites assets/fotp_splash.png
.venv\Scripts\python.exe assets/generate_splash.py --candidates   # all designs as fotp_splash_A/B/C.png (git-ignored)
```

The splash keeps its bottom 34 px empty: the bootloader writes the status text
there (`text_pos` in `fotp_logger.spec`). Change both together.

---

## Usage

### 1. Connect

First select a CSV data file in the **Data File** section using **Browse…**. The logger writes every incoming sample to that file in real time, so **Connect** stays disabled until a file is chosen.

Click **⚙ Settings** to open the connection settings dialog and choose the COM port (**⟳** refreshes the list), baud rate, data bits, stop bits and parity. Then click **Connect**. The status bar confirms the connection, and the probe curves appear as readings arrive. While the mouse is over the plot, the status bar shows the cursor position (*t*, *T*).

In **Current Temperatures**, each probe row has a checkbox to show or hide its curve and an editable name. The name is used in the legend, the measurement windows and the CSV header (commas are stripped).

### 2. Poll interval

Adjust the **Poll interval** spinbox (seconds) while connected; the new rate takes effect on the next cycle without reconnecting.

### 3. Stability

The **Temperature Stability** box shows an overall Stable / Unstable LED and one line per probe. A probe is *stable* when the standard deviation of its readings over the last *N* seconds (**over (s)**) is at most the threshold (**Std. Dev <= (°C)**). Each line shows *collecting…* until the window has enough data, then σ and the age of the last reading. A probe that hasn't reported for several poll intervals is shown as *stale*.

### 4. Axis controls

| Control | Behaviour |
|---------|-----------|
| **Full** | Auto-range: shows the entire session; also re-enables Y auto-scale |
| **Follow** | Rolling window of *N* seconds; tracks the latest sample |
| **Manual** | Locks to the current view limits; From/To spinboxes let you adjust the range |
| Mouse pan/zoom | Automatically switches X to Manual and Y to Fixed; spinboxes update to match |
| **Y auto** checkbox | Auto-range on Y; uncheck to set Min/Max manually |

### 5. Measurements

Left-drag on the plot to select a time range (a highlighted region appears; a plain left-click clears it), then click **➕ New Measurement**. The measurement is auto-named (M 1, M 2, …); double-click its entry in the list to rename it. Two draggable vertical handles on the plot define the window boundaries.

The buttons under the list act on the selected measurement:

| Button | Action |
|--------|--------|
| **💾** | Export the measurement's data to CSV (name pre-filled as filename) |
| **🔍** | Open the analysis window (or bring it to the front) |
| **🗑** | Delete the measurement; the recorded data stays |

The analysis window shows the measurement's data with per-probe *n*, min, max, mean, σ and span. Fits run only on request:

- **📈 Linear Fit** — slope in °C/s per probe
- **📈 Exponential Fit** — fits *T* = *T*_sat − *A*·exp(−*t* / *t*_change) and reports the saturation temperature *T*_sat, time constant *t*_change, and initial slope SAR = *A* / *t*_change (°C/s). A fit the data can't determine is flagged *unreliable*.
- **✖ Clear Fit** — removes the fit curves

While a fit is shown, it clears as soon as you drag a handle and recomputes when you release it. It also re-fits about once a second as new data arrives, and stops once data exists past the end marker (the measurement window is "closed"). **💾 Save to CSV** in the analysis window exports just that window.

### 6. Calibration

Each probe row in the left panel has a **Cal** button and a target temperature spinbox. Set the reference temperature in the spinbox and click **Cal**; the worker thread reads a fresh value, computes the signed delta in tenths of °C, sends the calibration command, and reports the result in the status bar. The Cal button is disabled until the first reading arrives.

### 7. Export data

The **Save Data to CSV** section in the left panel has two buttons:

- **Save Selection** — exports only the currently selected time range
- **Save Everything** — exports all buffered data for every probe with wall-clock timestamps

---

## CSV plotter

The standalone plotter can open any session CSV produced by FOTP Logger:

```bash
python csv_plotter.py                        # open via File > Open or drag-and-drop
python csv_plotter.py path/to/session.csv    # load directly from the command line
```

Expected CSV format (auto-detected delimiter: `,` / `;` / `\t`):

```
Timestamp,Probe 1,Probe 2,Probe 3,Probe 4
27.05.2026 14:32:01.123,37.4,36.9,,38.1
...
```

The first column must be `Timestamp`. Timestamps can be `DD.MM.YYYY HH:MM:SS[.mmm]` or ISO format. Empty cells (disconnected probes) are skipped.

---

## Serial protocol

The device uses a simple ASCII request/response protocol over RS-232:

| Direction | Format | Example |
|-----------|--------|---------|
| Query | `A0N ?01 1\n\r` | `A02 ?01 1\n\r` — read probe 2 |
| Response | `A0N #01 0 TTTT\n\rA0N *00\r\n` | Temperature = `TTTT / 10` °C |
| Sentinel | `TTTT = 9990` | Probe not connected |
| Calibration | `A0N :75 1 DDDD\n\r` | `DDDD` = signed delta in tenths of °C (hex) |
| Cal ACK | `*00` accepted / `*FF` rejected | |

Default serial settings: **9600 baud, 8N1**. All parameters are adjustable in the connection panel.

---

## Architecture notes

- **`SerialWorker`** runs in its own `QThread`; all communication with the GUI is through Qt signals (`data_ready`, `cal_result`, `status_signal`, `error_signal`). Calibration and poll-interval changes are sent via thread-safe queues.
- **Two timestamps per sample**: a `monotonic()` clock for the plot's x-axis (immune to wall-clock jumps) and a wall-clock `datetime` for CSV rows, both captured in the worker thread when the reply arrives.
- **Slow polling alignment**: when `poll_interval ≥ 1 s`, all probes in a cycle are re-stamped to the cycle's mean timestamp (both clocks) so the four probes share one CSV row.
- **Decoupled rendering**: incoming data only fills buffers; a 5 Hz timer redraws the curves that changed, so plotting never delays signal delivery or CSV writes.
- **`analysis.py`** is pure Python/NumPy/SciPy with no Qt dependency and no I/O, so it is covered by the pytest suite.
- **Fit thread safety**: each `MeasurementWindow` tracks a generation counter (`_fit_seq`) so stale fit results from a superseded worker are discarded silently.
- **Close safety**: `MeasurementWindow.closeEvent` waits up to 3 s for an in-flight fit worker before accepting; a `destroyed` signal on the window nulls the back-reference in the main window so there is no dangling pointer.

---

## License

Licensed under the **GNU General Public License v3.0** — see [LICENSE](LICENSE)
for the full text.

This project links PyQt5 (also GPL), so the distributed application as a whole is
governed by the GPLv3: if you distribute the program or a derivative, you must make
the corresponding source available under the same license.
