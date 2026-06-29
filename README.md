# FOTP Logger

A real-time 4-probe temperature logger for FOTP sensors. Connects to the sensor unit over a serial (COM) port, polls all four probes at a configurable rate, and plots the data live using pyqtgraph. Sessions can be exported as CSV and replayed in the bundled standalone plotter.

![Main window](docs/screenshot_main.png)
![Measurement analysis](docs/screenshot_measurement.png)

---

## Features

- **Real-time plotting** — all four probes drawn simultaneously; full session history rendered using peak-downsampling and clip-to-view for smooth scrolling even after hours of data
- **Flexible X-axis modes** — Full (entire history), Follow (rolling window), Manual/Fixed (free pan/zoom); the mode switches automatically when the user drags the plot
- **Y-axis control** — auto-range or manual limits; both axes sync back to the spinboxes on mouse pan/zoom
- **Stability indicator** — per-probe status (Collecting → Stable / Unstable) with a configurable rolling window and threshold
- **Measurements** — place named time-window markers on the live plot; each measurement opens a detail window with per-probe statistics, linear drift and exponential saturation fits
- **Calibration** — single-point probe calibration from the GUI: enter target temperature, worker thread reads a fresh value, computes delta, sends the calibration command, and reports the ACK
- **CSV export** — full session or a named measurement window; the measurement name is the default filename
- **Standalone CSV plotter** (`csv_plotter.py`) — opens any FOTP session CSV via File menu, drag-and-drop, or CLI argument; no live connection required
- **Single-file EXE build** — `build.bat` produces `dist/FOTP_Logger.exe` via PyInstaller (no Python install needed on the target machine)
- **Debug comms log** — `--debug` flag writes a hex-level COM transcript to `COM_log.txt`

---

## Repository layout

```
fotp_logger.py      Entry point: argument parsing, dark Fusion palette, launches MainWindow
config.py           Shared constants (probe count, colors, serial timeouts) and comms logger
serial_worker.py    QThread that owns the COM port, polls probes, and handles calibration
analysis.py         Pure maths: linear regression, exponential fit, stability assessment
ui.py               All Qt widgets — MainWindow, MeasurementWindow, calibration dialog
csv_plotter.py      Standalone CSV replay tool (separate entry point)
requirements.txt    Python dependencies
build.bat           One-click PyInstaller EXE build script
fotp_logger.spec    PyInstaller build recipe (hand-tuned; edit directly)
assets/             Application icon (fotp_icon.png/.ico) and generate_icon.py
fixtures/           Sample session CSVs for testing / replaying in csv_plotter.py
```

---

## Requirements

- Python 3.10+
- PyQt5 ≥ 5.15
- pyqtgraph ≥ 0.13
- pyserial ≥ 3.5
- numpy + scipy (for exponential fitting in `analysis.py`)
- PyInstaller ≥ 6.0 (only for building the EXE)

Install everything at once:

```bash
pip install -r requirements.txt
```

---

## Running from source

```bash
python fotp_logger.py
```

Enable the serial comms debug log:

```bash
python fotp_logger.py --debug
```

`COM_log.txt` is written next to the executable (or the script when run from source). It records every raw byte sent/received plus calibration and poll-interval events.

---

## Building a standalone EXE (Windows)

```bat
build.bat
```

This runs `pip install -r requirements.txt` then `pyinstaller fotp_logger.spec`. The resulting executable is at `dist\FOTP_Logger.exe`. Build options (single-file, windowed, app icon, bundled assets) live in `fotp_logger.spec` — edit that file to change them.

### Regenerating the icon (optional)

The icon is committed under `assets/`. To rebuild it from `assets/generate_icon.py` you also need **Pillow** (`pip install pillow`); it is a build-time tool only and is not in `requirements.txt`:

```bash
python assets/generate_icon.py   # rewrites assets/fotp_icon.png and .ico
```

---

## Usage

### 1. Connect

Click the **⚙** (settings) button to open the connection settings panel and choose the COM port and baud rate. Then click **Connect**. The status bar confirms the connection. All four probe curves appear immediately as readings arrive.

Before connecting, select a CSV data file in the **Data File** section using **Browse…** — the logger writes every incoming sample to that file in real time.

### 2. Poll interval

Adjust the **Poll interval** spinbox (seconds) while connected; the new rate takes effect on the next cycle without reconnecting.

### 3. Axis controls

| Control | Behaviour |
|---------|-----------|
| **Full** | Auto-range: shows the entire session; also re-enables Y auto-scale |
| **Follow** | Rolling window of *N* seconds; tracks the latest sample |
| **Manual** | Locks to the current view limits; From/To spinboxes let you adjust the range |
| Mouse pan/zoom | Automatically switches X to Manual and Y to Fixed; spinboxes update to match |
| **Y auto** checkbox | Auto-range on Y; uncheck to set Min/Max manually |

### 4. Measurements

Drag on the plot to select a time range (a highlighted region appears), then click **New Measurement**. The measurement is auto-named (M 1, M 2, …); double-click its entry in the list to rename it. Two draggable vertical handles define the window boundaries. A detail window opens showing:

- Per-probe mean, std, min, max over the window
- **Linear fit** — slope in °C/s and °C/min
- **Exponential fit** — saturation temperature *T*_sat, time constant *τ*, and specific absorption rate (SAR = *A*/*τ*)

Fits clear when you start dragging a handle and recompute on release. Periodic re-fitting stops once data exists past the end marker (the measurement window is "closed").

Click **Save CSV** in the measurement window to export just that window; the measurement name is pre-filled as the filename.

### 5. Calibration

Each probe row in the left panel has a **Cal** button and a target temperature spinbox. Set the reference temperature in the spinbox and click **Cal**; the worker thread reads a fresh value, computes the signed delta in tenths of °C, sends the calibration command, and reports the result in the status bar. The Cal button is disabled until the first reading arrives.

### 6. Export data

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

- **`SerialWorker`** runs in its own `QThread`; all communication with the GUI is through Qt signals (`data_ready`, `cal_result`, `error_signal`). Calibration and poll-interval changes are sent via thread-safe queues.
- **Slow polling alignment**: when `poll_interval ≥ 1 s`, all probes in a cycle are timestamped to the cycle's mean wall-clock time so CSV rows align cleanly.
- **`analysis.py`** is pure Python/NumPy with no Qt dependency — independently testable.
- **Fit thread safety**: each `MeasurementWindow` tracks a generation counter (`_fit_seq`) so stale fit results from a superseded worker are discarded silently.
- **Close safety**: `MeasurementWindow.closeEvent` waits up to 3 s for an in-flight fit worker before accepting; a `destroyed` signal on the window nulls the back-reference in the main window so there is no dangling pointer.

---

## License

Licensed under the **GNU General Public License v3.0** — see [LICENSE](LICENSE)
for the full text.

This project links PyQt5 (also GPL), so the distributed application as a whole is
governed by the GPLv3: if you distribute the program or a derivative, you must make
the corresponding source available under the same license.
