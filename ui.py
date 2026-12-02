"""Qt UI: the main window and the time-range selection viewbox.

Presentation only — all serial I/O lives in ``serial_worker`` and all numeric
work in ``analysis``.
"""

import os
import csv
import time
from datetime import datetime

import serial.tools.list_ports

from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QGroupBox, QLabel, QComboBox, QDoubleSpinBox, QPushButton,
    QCheckBox, QFileDialog, QSplitter, QMessageBox, QGridLayout,
    QListWidget, QListWidgetItem, QFrame, QScrollArea, QLineEdit,
    QDialog
)
from PyQt5.QtCore import pyqtSignal, QThread, QTimer, Qt, QEvent, QRegExp
from PyQt5.QtGui import QFont, QColor, QRegExpValidator, QIcon
import pyqtgraph as pg

from config import (comms_log, _LOG_PATH, NUM_PROBES, asset_path,
                    PROBE_COLORS, PROBE_LABELS, MEASUREMENT_COLORS)
from analysis import (linear_fit_series, exp_fit_series, compute_stability,
                      ProbeStatus, ProbeStability, probe_stats, slice_by_time)
from serial_worker import SerialWorker
from version import app_version


def _parse_timestamp(s: str) -> datetime:
    """Parse a CSV timestamp written by this app (millisecond precision), with a
    fallback for whole-second timestamps."""
    s = s.strip()
    for fmt in ("%d.%m.%Y %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f"Unrecognized timestamp: {s!r}")


def _format_timestamp(ts: datetime) -> str:
    """Format timestamps as DD.MM.YYYY HH:MM:SS.mmm for CSV output."""
    return ts.strftime("%d.%m.%Y %H:%M:%S.%f")[:-3]


# ─────────────────────────────────────────────────────────────────────────────
# Time-range selection ViewBox
# ─────────────────────────────────────────────────────────────────────────────
class SelectionViewBox(pg.ViewBox):
    """ViewBox that intercepts left-button drags for time-range selection.
    Right-button (zoom/stretch) and middle-button (pan) keep their default
    pyqtgraph behaviour.
    """

    range_updated  = pyqtSignal(float, float)   # (t0, t1) live during drag
    range_selected = pyqtSignal(float, float)   # (t0, t1) on mouse release
    range_cleared  = pyqtSignal()               # plain left-click → deselect

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._sel_x0 = None

    def mouseClickEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            ev.accept()
            self.range_cleared.emit()
        else:
            super().mouseClickEvent(ev)

    def mouseDragEvent(self, ev, axis=None):
        if ev.button() != Qt.LeftButton:
            super().mouseDragEvent(ev, axis)
            return
        ev.accept()
        x = self.mapToView(ev.pos()).x()
        if ev.isStart():
            self._sel_x0 = x
            self.range_updated.emit(x, x)
        elif self._sel_x0 is not None:
            t0 = min(self._sel_x0, x)
            t1 = max(self._sel_x0, x)
            self.range_updated.emit(t0, t1)
            if ev.isFinish():
                self._sel_x0 = None
                self.range_selected.emit(t0, t1)


# ─────────────────────────────────────────────────────────────────────────────
# Measurement: a named time window defined by two draggable handles
# ─────────────────────────────────────────────────────────────────────────────
class Measurement:
    """A named [start, end] time window shown as two draggable vertical handles.

    Owns its pyqtgraph items only; it holds no data — the window is just a pair
    of time bounds, and analysis reads the session buffers within those bounds.

    The two physical handles (``line_a``, ``line_b``) can cross freely; when
    they do the "start" / "end" labels swap to follow the left / right position.
    ``label_y`` sets the upper label's vertical position (0–1) so consecutive
    measurements can be staggered to avoid overlapping text.
    """

    def __init__(self, mid: int, name: str, color: str, t0: float, t1: float,
                 label_y: float = 0.92):
        self.id     = mid
        self.name   = name
        self.color  = color
        self.window = None     # MeasurementWindow while its analysis view is open

        pen   = pg.mkPen(color=color, width=2)
        hover = pg.mkPen(color=color, width=3)
        opts_a = {"color": color, "movable": True, "position": label_y}
        opts_b = {"color": color, "movable": True, "position": max(0.05, label_y - 0.07)}
        self.line_a = pg.InfiniteLine(
            pos=t0, angle=90, movable=True, pen=pen, hoverPen=hover,
            label=f"{name} ▏start", labelOpts=opts_a,
        )
        self.line_b = pg.InfiniteLine(
            pos=t1, angle=90, movable=True, pen=pen, hoverPen=hover,
            label=f"{name} ▏end", labelOpts=opts_b,
        )
        # Neither handle may go before t = 0; they may cross each other freely.
        self.line_a.setBounds((0, None))
        self.line_b.setBounds((0, None))
        self.line_a.sigPositionChanged.connect(self._sync_labels)
        self.line_b.sigPositionChanged.connect(self._sync_labels)

    def _sync_labels(self):
        """Swap 'start'/'end' text if the handles have crossed."""
        if self.line_a.value() <= self.line_b.value():
            self.line_a.label.setFormat(f"{self.name} ▏start")
            self.line_b.label.setFormat(f"{self.name} ▏end")
        else:
            self.line_a.label.setFormat(f"{self.name} ▏end")
            self.line_b.label.setFormat(f"{self.name} ▏start")

    @property
    def t0(self) -> float:
        return min(self.line_a.value(), self.line_b.value())

    @property
    def t1(self) -> float:
        return max(self.line_a.value(), self.line_b.value())

    def add_to(self, plot_widget):
        plot_widget.addItem(self.line_a, ignoreBounds=True)
        plot_widget.addItem(self.line_b, ignoreBounds=True)

    def remove_from(self, plot_widget):
        plot_widget.removeItem(self.line_a)
        plot_widget.removeItem(self.line_b)

    def set_active(self, active: bool):
        """Emphasise the handles of the active measurement."""
        width = 3 if active else 2
        for line in (self.line_a, self.line_b):
            line.setPen(pg.mkPen(color=self.color, width=width))

    def set_name(self, name: str):
        """Rename the measurement and update its handle labels + open window."""
        self.name = name
        self._sync_labels()
        if self.window is not None:
            self.window.set_title(name)


# ─────────────────────────────────────────────────────────────────────────────
# Background fit worker
# ─────────────────────────────────────────────────────────────────────────────
class _FitWorker(QThread):
    """Runs linear/exponential curve fits off the main thread.

    ``fit_done`` is emitted with the results once the computation finishes;
    connecting it to a slot on the main-thread widget is safe because Qt
    dispatches cross-thread signals as queued events.
    """

    # seq token  +  list of {probe, x, y, label} dicts  +  any error string
    fit_done = pyqtSignal(int, list, str)

    def __init__(self, fit_type, slices, names, t0, t1, seq, parent=None):
        """
        fit_type : 'linear' | 'exponential'
        slices   : list of (xs_copy, ys_copy) – plain Python lists, one per probe
        seq      : generation token echoed back so stale results can be dropped
        """
        super().__init__(parent)
        self._fit_type = fit_type
        self._slices   = slices
        self._names    = list(names)
        self._t0, self._t1 = t0, t1
        self._seq      = seq

    def run(self):
        results    = []
        error_text = ""
        for i, (xs, ys) in enumerate(self._slices):
            if len(xs) < 2:
                continue
            try:
                if self._fit_type == "linear":
                    s = linear_fit_series(xs, ys, self._t0, self._t1)
                    if s is None:
                        continue
                    label = f"{self._names[i]}: {s['slope']:+.5f} °C/s"
                else:  # exponential
                    s = exp_fit_series(xs, ys, self._t0, self._t1)
                    label = (f"{self._names[i]}:\n  T_sat = {s['T_sat']:+.5f} °C\n"
                             f"  t_change = {s['t_change']:.2f} s\n"
                             f"  SAR = {s['SAR']:.2f} °C/s\n")
                    if not s["reliable"]:
                        label += "\n  ⚠ unreliable (underdetermined)"
                results.append({"probe": i, "x": s["x"], "y": s["y"], "label": label})
            except Exception as exc:
                error_text = str(exc)
        self.fit_done.emit(self._seq, results, error_text)


# ─────────────────────────────────────────────────────────────────────────────
# Measurement analysis window
# ─────────────────────────────────────────────────────────────────────────────
class MeasurementWindow(QMainWindow):
    """Separate window plotting one measurement's data with feature extraction
    (min / max / mean / σ) and per-probe linear fit. Everything is scoped to the
    measurement's [t0, t1] and refreshed live when its handles move in the main
    plot. ``times``/``temps`` are references to the session buffers, so the view
    always reflects current data.
    """

    def __init__(self, measurement, times, temps, names,
                 on_close=None, on_save=None, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self._m          = measurement
        self._times      = times
        self._temps      = temps
        self._names      = names      # reference to the live probe-name list
        self._on_close   = on_close
        self._on_save    = on_save
        self._fit_curves    = [None] * NUM_PROBES
        self._fit_shown     = False
        self._fit_type      = 'linear'
        self._fit_worker    = None          # latest background _FitWorker (kept alive)
        self._fit_seq       = 0             # bumped per fit; stale results are dropped
        self._last_fit_range = (None, None) # (t0, t1) of the last submitted fit
        self._last_fit_signature = None      # per-probe in-range data signature
        self._last_auto_refit_ts = 0.0       # monotonic timestamp of last submitted fit
        self._dragging      = False          # True while a handle is being dragged

        self.setWindowTitle(f"Analyse – {measurement.name}")
        self.resize(820, 560)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)

        # Plot of the measurement's data
        self._plot = pg.PlotWidget(title=measurement.name)
        self._plot.setLabel("left",   "Temperature", units="°C")
        self._plot.setLabel("bottom", "Time",        units="s")
        self._plot.addLegend(offset=(10, 10))
        self._plot.showGrid(x=True, y=True, alpha=0.3)
        self._curves = []
        for i in range(NUM_PROBES):
            c = self._plot.plot([], [], pen=pg.mkPen(color=PROBE_COLORS[i], width=2),
                                name=self._names[i])
            self._curves.append(c)
        layout.addWidget(self._plot, 1)

        # Side panel: feature extraction + fit
        panel = QWidget()
        panel.setFixedWidth(260)
        pv = QVBoxLayout(panel)

        pv.addWidget(QLabel("Feature extraction"))
        self._stats_lbl = QLabel("")
        self._stats_lbl.setFont(QFont("Consolas", 9))
        self._stats_lbl.setStyleSheet("color: #cccccc;")
        self._stats_lbl.setWordWrap(True)
        pv.addWidget(self._stats_lbl)

        self.btn_save = QPushButton("💾  Save to CSV")
        self.btn_save.setToolTip("Save this measurement's data to CSV")
        self.btn_save.clicked.connect(self._save)
        pv.addWidget(self.btn_save)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setFrameShadow(QFrame.Sunken)
        pv.addWidget(sep)

        fit_row = QVBoxLayout()
        self.btn_linear_fit = QPushButton("📈  Linear Fit")
        self.btn_linear_fit.clicked.connect(lambda: self._do_fit("linear"))
        self.btn_exponential_fit = QPushButton("📈  Exponential Fit")
        self.btn_exponential_fit.clicked.connect(lambda: self._do_fit("exponential"))
        self.btn_clear = QPushButton("✖  Clear Fit")
        self.btn_clear.clicked.connect(self._clear_fit)
        fit_row.addWidget(self.btn_linear_fit)
        fit_row.addWidget(self.btn_exponential_fit)
        fit_row.addWidget(self.btn_clear)
        pv.addLayout(fit_row)

        pv.addWidget(QLabel("Fit results"))
        self._fit_results_lbl = QLabel("")
        self._fit_results_lbl.setFont(QFont("Consolas", 9))
        self._fit_results_lbl.setStyleSheet("color: #cccccc;")
        self._fit_results_lbl.setWordWrap(True)
        pv.addWidget(self._fit_results_lbl)

        pv.addStretch()
        layout.addWidget(panel)

        self.refresh()

    def refresh(self, allow_fit=True):
        """Re-slice the session data to the measurement window and redraw.
        With ``allow_fit=False`` the fit is not (re)computed — used during a
        handle drag, where fitting is deferred until the drag finishes."""
        t0, t1 = self._m.t0, self._m.t1
        self.setWindowTitle(f"Analyse – {self._m.name}")
        sig_parts = []
        for i in range(NUM_PROBES):
            xs, ys = slice_by_time(self._times[i], self._temps[i], t0, t1)
            self._curves[i].setData(xs, ys)
            if xs:
                sig_parts.append((len(xs), float(xs[-1])))
            else:
                sig_parts.append((0, None))
        if t1 > t0:
            self._plot.setXRange(t0, t1, padding=0.02)

        lines = [self._m.name,
                 f"Δt = {t1 - t0:.2f} s",
                 f"t = [{t0:.2f}, {t1:.2f}] s", ""]
        for i in range(NUM_PROBES):
            st = probe_stats(self._times[i], self._temps[i], t0, t1)
            if st.n == 0:
                lines.append(f"{self._names[i]}: no data")
            else:
                lines.append(f"{self._names[i]}  (n={st.n})")
                lines.append(f"  min {st.minimum:.3f}   max {st.maximum:.3f} °C")
                lines.append(f"  mean {st.mean:.3f}   σ {st.std:.3f} °C")
                lines.append(f"  span {st.maximum - st.minimum:.3f} °C")
            lines.append("")
        self._stats_lbl.setText("\n".join(lines))
        self.update_legend_names()

        if self._fit_shown and allow_fit and not self._dragging:
            now = time.monotonic()
            sig = tuple(sig_parts)
            range_changed = (t0, t1) != self._last_fit_range
            new_data_in_range = sig != self._last_fit_signature
            # Once any probe has a sample past the end marker, the [t0, t1] window
            # is "closed": its contents can no longer change from incoming data, so
            # we stop the periodic re-fit. Moving a handle (range_changed) still
            # re-fits, which also re-evaluates this condition for the new window.
            latest = max((self._times[i][-1] for i in range(NUM_PROBES)
                          if self._times[i]), default=None)
            window_closed = latest is not None and latest > t1
            if range_changed or (new_data_in_range and not window_closed
                                 and (now - self._last_auto_refit_ts) >= 1.0):
                self._draw_fit(t0, t1)

    def on_handle_drag(self):
        """A handle is being dragged: live-update the data/stats but drop the
        now-stale fit. The fit is recomputed once, on release."""
        if self._fit_shown and not self._dragging:
            self._clear_fit_curves()
            self._fit_results_lbl.setText("Fitting on release…")
        self._dragging = True
        self.refresh(allow_fit=False)

    def on_handle_release(self):
        """Handle drag finished: redraw, then recompute the fit once (if shown)."""
        self._dragging = False
        self.refresh(allow_fit=False)
        if self._fit_shown:
            self._draw_fit(self._m.t0, self._m.t1)

    def update_legend_names(self):
        legend = self._plot.getPlotItem().legend
        if legend is None:
            return
        for sample, label in legend.items:
            for i in range(NUM_PROBES):
                if sample.item is self._curves[i]:
                    label.setText(self._names[i])
                    break

    def _draw_fit(self, t0, t1):
        """Slice data on the main thread (fast), then run curve_fit in the
        background so the event loop – and therefore CSV writes – are never
        blocked. Each fit carries a sequence token so that if a newer fit is
        started first, the stale result is dropped in :meth:`_on_fit_done`."""
        # Slice first (fast, must happen on main thread while buffers are stable)
        slices = []
        for i in range(NUM_PROBES):
            xs, ys = slice_by_time(self._times[i], self._temps[i], t0, t1)
            slices.append((list(xs), list(ys)))   # copies – safe to hand to thread

        self._fit_seq      += 1
        self._last_fit_range = (t0, t1)
        self._last_fit_signature = tuple(
            (len(xs), float(xs[-1]) if xs else None) for xs, _ in slices
        )
        self._last_auto_refit_ts = time.monotonic()
        self._fit_results_lbl.setText("Fitting…")

        worker = _FitWorker(self._fit_type, slices, self._names, t0, t1,
                            self._fit_seq, parent=self)
        worker.fit_done.connect(self._on_fit_done)
        worker.finished.connect(self._on_fit_finished)
        self._fit_worker = worker   # keep a reference so it isn't GC'd mid-run
        worker.start()

    def _on_fit_finished(self):
        """Drop our reference to a finished fit thread and schedule its deletion.
        Keeps ``self._fit_worker`` either a live thread or None, so closeEvent can
        safely call ``isRunning()`` — calling it on a deleteLater'd QThread wrapper
        raises ``RuntimeError: wrapped C/C++ object ... has been deleted``."""
        worker = self.sender()
        if worker is self._fit_worker:
            self._fit_worker = None
        if worker is not None:
            worker.deleteLater()

    def _on_fit_done(self, seq, results, error_text):
        """Slot – always called on the main thread via Qt's queued connection.
        Drops results from a superseded or cleared fit, then replaces the curves
        atomically so a probe can never accumulate more than one fit curve."""
        if seq != self._fit_seq or not self._fit_shown:
            return
        self._clear_fit_curves()
        for r in results:
            i = r["probe"]
            self._fit_curves[i] = self._plot.plot(
                r["x"], r["y"],
                pen=pg.mkPen(color=PROBE_COLORS[i], width=1, style=Qt.DashLine),
            )
        label_lines = [r["label"] for r in results]
        text = "\n".join(label_lines) if label_lines else "No fit (need ≥ 2 points in range)"
        if error_text:
            text += f"\n⚠ {error_text}"
        self._fit_results_lbl.setText(text)

    def _clear_fit_curves(self):
        for i, fc in enumerate(self._fit_curves):
            if fc is not None:
                self._plot.removeItem(fc)
                self._fit_curves[i] = None

    def _do_fit(self, fit_type):
        self._fit_type  = fit_type
        self._fit_shown = True
        self._draw_fit(self._m.t0, self._m.t1)

    def _clear_fit(self):
        self._fit_shown = False
        self._clear_fit_curves()
        self._fit_results_lbl.setText("")

    def _save(self):
        if self._on_save is not None:
            self._on_save()

    def set_title(self, name):
        self.setWindowTitle(f"Analyse – {name}")
        self._plot.setTitle(name)

    def closeEvent(self, event):
        # Block until any in-flight fit finishes; otherwise this window (the fit
        # thread's parent) could be deleted while the QThread is still running.
        if self._fit_worker is not None and self._fit_worker.isRunning():
            self._fit_worker.wait(3000)
        if self._on_close is not None:
            self._on_close()
        event.accept()


# ─────────────────────────────────────────────────────────────────────────────
# Main Window
# ─────────────────────────────────────────────────────────────────────────────
class MainWindow(QMainWindow):
    def __init__(self, debug: bool = False):
        super().__init__()
        self._debug = debug
        self.setWindowTitle(f"FOTP Logger {app_version()} – 4-Probe Temperature Monitor")
        _icon_path = asset_path("fotp_icon.png")
        if os.path.isfile(_icon_path):
            self.setWindowIcon(QIcon(_icon_path))
        self.resize(1200, 700)

        # Editable per-probe names (source of truth; used in legends + CSV headers)
        self._probe_names = list(PROBE_LABELS)

        # Data buffers – full history is retained (the plot only draws the tail)
        self._times      = [[] for _ in range(NUM_PROBES)]   # relative seconds since _t0
        self._temps      = [[] for _ in range(NUM_PROBES)]   # °C
        self._walls      = [[] for _ in range(NUM_PROBES)]   # wall-clock datetime per sample
        self._last_temps = [None] * NUM_PROBES               # last valid reading per probe
        self._t0         = None          # reference time for x-axis (seconds)
        self._worker = None
        self._csv_file   = None
        self._csv_writer = None
        self._logging    = False
        self._pending_log_wall = None   # buffered wall timestamp for row aggregation
        self._pending_log_row  = None   # [ts, p1, p2, p3, p4]
        self._csv_log_path = None       # path for CSV data file
        self._sel_t0     = None
        self._sel_t1     = None
        self._plot_dirty = [False] * NUM_PROBES   # set by _on_data, cleared by _flush_plots

        # Measurements (named [start, end] windows)
        self._measurements = []          # list[Measurement]
        self._meas_counter = 0           # for auto-naming
        self._active_meas  = None        # currently selected Measurement

        self._view_x_mode  = "full"      # "full" | "follow" | "manual"
        self._updating_view = False      # re-entrancy guard for range sync
        # Previous / latest view range, tracked so a manual mouse pan or zoom can
        # tell which axis the user actually changed (see _on_range_changed_manually).
        self._prev_view_range = None
        self._last_view_range = None

        # In debug mode, preselect debug.csv
        if self._debug:
            self._csv_log_path = os.path.join(os.getcwd(), "debug.csv")

        self._build_ui()
        self._refresh_ports()

    # ── UI construction ───────────────────────────────────────────────────────
    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QHBoxLayout(central)
        root_layout.setContentsMargins(6, 6, 6, 6)

        splitter = QSplitter(Qt.Horizontal)
        root_layout.addWidget(splitter)

        # ── Left panel (controls) ─────────────────────────────────────────────
        left_panel = QWidget()
        left_panel.setFixedWidth(320)
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(4, 4, 4, 4)
        left_layout.setSpacing(8)

        # ── Data File ────────────────────────────────────────────────────────
        csv_box = QGroupBox("Data File")
        csv_layout = QHBoxLayout(csv_box)
        csv_layout.setSpacing(6)
        csv_layout.setContentsMargins(8, 8, 8, 8)
        self.line_csv_path = QLineEdit()
        self.line_csv_path.setReadOnly(True)
        self.line_csv_path.setPlaceholderText("No file selected")
        if self._csv_log_path:
            self.line_csv_path.setText(self._csv_log_path)
        csv_layout.addWidget(self.line_csv_path)
        self.btn_select_csv = QPushButton("📁  Browse…")
        self.btn_select_csv.clicked.connect(self._select_csv_file)
        csv_layout.addWidget(self.btn_select_csv)
        left_layout.addWidget(csv_box)

        # ── Connection: two-button row ────────────────────────────────────────
        self._build_conn_dialog()
        conn_row = QHBoxLayout()
        conn_row.setSpacing(6)
        self.btn_conn_settings = QPushButton("⚙  Settings")
        self.btn_conn_settings.setMinimumHeight(34)
        self.btn_conn_settings.setToolTip("Serial port and baud rate settings")
        self.btn_conn_settings.clicked.connect(self._open_conn_settings)
        self.btn_connect = QPushButton("⏵  Connect")
        self.btn_connect.setMinimumHeight(34)
        self.btn_connect.clicked.connect(self._on_connect_toggle)
        conn_row.addWidget(self.btn_conn_settings)
        conn_row.addWidget(self.btn_connect)
        left_layout.addLayout(conn_row)
        self._update_connect_buttons(connected=False)

        # ── Polling ───────────────────────────────────────────────────────────
        poll_box = QGroupBox("Polling")
        poll_grid = QGridLayout(poll_box)
        poll_grid.setVerticalSpacing(6)
        poll_grid.addWidget(QLabel("Poll Interval (s):"), 0, 0)
        self.spin_interval = QDoubleSpinBox()
        self.spin_interval.setRange(0.1, 3600.0)
        self.spin_interval.setSingleStep(0.1)
        self.spin_interval.setDecimals(1)
        self.spin_interval.setValue(1.0)
        self.spin_interval.valueChanged.connect(self._on_poll_interval_changed)
        poll_grid.addWidget(self.spin_interval, 0, 1)
        left_layout.addWidget(poll_box)

        # Temperature display
        temp_box = QGroupBox("Current Temperatures")
        temp_grid = QGridLayout(temp_box)
        temp_grid.setVerticalSpacing(4)
        temp_grid.setColumnStretch(1, 1)
        self.lbl_temps    = []
        self.btn_cal      = []
        self.spin_cal_tgt = []   # target temperature spinboxes
        self.probe_checks = []
        self.name_edits   = []   # editable probe-name fields
        for i, (label, color) in enumerate(zip(self._probe_names, PROBE_COLORS)):
            # Visibility checkbox (no text) + click-to-edit name field
            name_w = QWidget()
            name_lay = QHBoxLayout(name_w)
            name_lay.setContentsMargins(0, 0, 0, 0)
            name_lay.setSpacing(3)
            chk = QCheckBox()
            chk.setChecked(True)
            chk.setToolTip("Show / hide this probe on the plot")
            chk.stateChanged.connect(lambda state, idx=i: self._toggle_probe(idx))
            name_edit = QLineEdit(label)
            name_edit.setFrame(False)
            name_edit.setFixedWidth(96)
            name_edit.setToolTip("Click to rename this probe (no commas)")
            name_edit.setValidator(QRegExpValidator(QRegExp("[^,]*")))
            name_edit.setStyleSheet(
                f"color: {color}; font-weight: bold; background: transparent;"
            )
            name_edit.editingFinished.connect(lambda idx=i: self._rename_probe(idx))
            name_lay.addWidget(chk)
            name_lay.addWidget(name_edit)
            val_lbl = QLabel("---  °C")
            val_lbl.setFont(QFont("Consolas", 12, QFont.Bold))
            val_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            btn = QPushButton("Cal")
            btn.setFixedWidth(36)
            btn.setToolTip("Send one-point calibration for this probe")
            btn.setEnabled(False)   # enabled once a reading arrives
            btn.clicked.connect(lambda checked, idx=i: self._calibrate_probe(idx))
            spin = QDoubleSpinBox()
            spin.setRange(-999.9, 999.9)
            spin.setDecimals(1)
            spin.setSingleStep(0.5)
            spin.setValue(20.0)
            spin.setSuffix(" °C")
            spin.setFixedWidth(80)
            spin.setToolTip("Target / reference temperature for this probe")
            temp_grid.addWidget(name_w,   i, 0)
            temp_grid.addWidget(val_lbl,  i, 1)
            temp_grid.addWidget(btn,      i, 2)
            temp_grid.addWidget(spin,     i, 3)
            self.probe_checks.append(chk)
            self.name_edits.append(name_edit)
            self.lbl_temps.append(val_lbl)
            self.btn_cal.append(btn)
            self.spin_cal_tgt.append(spin)
        left_layout.addWidget(temp_box)

        # Temperature Stability
        stab_box = QGroupBox("Temperature Stability")
        stab_grid = QGridLayout(stab_box)
        stab_grid.setVerticalSpacing(6)

        stab_grid.addWidget(QLabel("Std. Dev <= (°C):"), 0, 0)
        self.spin_stab_thresh = QDoubleSpinBox()
        self.spin_stab_thresh.setRange(0.1, 999.0)
        self.spin_stab_thresh.setSingleStep(0.1)
        self.spin_stab_thresh.setDecimals(2)
        self.spin_stab_thresh.setValue(0.10)
        stab_grid.addWidget(self.spin_stab_thresh, 0, 1)

        stab_grid.addWidget(QLabel("over (s):"), 1, 0)
        self.spin_stab_window = QDoubleSpinBox()
        self.spin_stab_window.setRange(1.0, 9999.0)
        self.spin_stab_window.setSingleStep(1.0)
        self.spin_stab_window.setDecimals(0)
        self.spin_stab_window.setValue(120.0)
        stab_grid.addWidget(self.spin_stab_window, 1, 1)

        stab_ind = QHBoxLayout()
        stab_ind.setSpacing(8)
        self._stab_led = QLabel()
        self._stab_led.setFixedSize(18, 18)
        self._stab_led.setStyleSheet("border-radius: 9px; background-color: #555555;")
        self._stab_txt = QLabel("—  no data")
        stab_ind.addWidget(self._stab_led)
        stab_ind.addWidget(self._stab_txt, 1)
        stab_grid.addLayout(stab_ind, 2, 0, 1, 2)

        # Per-probe stability / staleness readout
        self._stab_probe_lbls = []
        for i in range(NUM_PROBES):
            lbl = QLabel(f"{self._probe_names[i]}:  — no data")
            lbl.setFont(QFont("Consolas", 9))
            lbl.setStyleSheet("color: #888888;")
            stab_grid.addWidget(lbl, 3 + i, 0, 1, 2)
            self._stab_probe_lbls.append(lbl)

        left_layout.addWidget(stab_box)

        self._stab_timer = QTimer(self)
        self._stab_timer.setInterval(1000)
        self._stab_timer.timeout.connect(self._on_second_tick)
        self._stab_timer.start()

        # Plot redraws are decoupled from data ingestion so that the event loop
        # (CSV writes, serial signals) is never held up by pyqtgraph rendering.
        self._plot_timer = QTimer(self)
        self._plot_timer.setInterval(200)   # 5 Hz – smooth enough for temperature
        self._plot_timer.timeout.connect(self._flush_plots)
        self._plot_timer.start()

        # Debug-only affordances: comms log + reload a saved session
        if self._debug:
            # Logging controls (automatic logging starts on connect)
            log_box = QGroupBox("Data Logging")
            log_vbox = QVBoxLayout(log_box)
            btn_open_log = QPushButton("📋 Open COM Log")
            btn_open_log.setToolTip(_LOG_PATH)
            btn_open_log.clicked.connect(self._open_log)
            log_vbox.addWidget(btn_open_log)

            btn_load = QPushButton("📂 Load Session (CSV)")
            btn_load.setToolTip("Reload a previously saved CSV session "
                                "(first sample placed at t = 0). Debug aid.")
            btn_load.clicked.connect(self._load_session)
            log_vbox.addWidget(btn_load)
            left_layout.addWidget(log_box)

        save_box = QGroupBox("Save Data to CSV")
        save_grid = QGridLayout(save_box)
        # Save selection to CSV
        self.btn_save_meas = QPushButton("💾  Save Selection")
        self.btn_save_meas.setEnabled(False)
        self.btn_save_meas.setToolTip("Save data within the selected time range to CSV")
        self.btn_save_meas.clicked.connect(self._save_measurement)
        save_grid.addWidget(self.btn_save_meas, 0, 0)

        # Save all data to CSV
        btn_save_all = QPushButton("💾  Save Everything")
        btn_save_all.setToolTip("Save all buffered data from all probes to CSV")
        btn_save_all.clicked.connect(self._save_everything)
        save_grid.addWidget(btn_save_all, 0, 1)

        left_layout.addWidget(save_box)

        # ── View ─────────────────────────────────────────────────────────────
        view_box = QGroupBox("View")
        view_grid = QGridLayout(view_box)
        view_grid.setVerticalSpacing(4)
        view_grid.setHorizontalSpacing(6)
        view_grid.setColumnStretch(1, 1)

        # X-axis mode toggle
        view_grid.addWidget(QLabel("X:"), 0, 0)
        x_btn_row = QHBoxLayout()
        x_btn_row.setSpacing(2)
        x_btn_row.setContentsMargins(0, 0, 0, 0)
        self._btn_x_full   = QPushButton("Full")
        self._btn_x_follow = QPushButton("Follow")
        self._btn_x_manual = QPushButton("Manual")
        for _b in (self._btn_x_full, self._btn_x_follow, self._btn_x_manual):
            _b.setCheckable(True)
            _b.setFixedHeight(24)
            x_btn_row.addWidget(_b)
        self._btn_x_full.setChecked(True)
        self._btn_x_full.clicked.connect(lambda: self._set_x_mode("full"))
        self._btn_x_follow.clicked.connect(lambda: self._set_x_mode("follow"))
        self._btn_x_manual.clicked.connect(lambda: self._set_x_mode("manual"))
        _x_btn_w = QWidget()
        _x_btn_w.setLayout(x_btn_row)
        view_grid.addWidget(_x_btn_w, 0, 1)

        # Follow window (hidden unless mode == "follow")
        self._lbl_follow_win = QLabel("Window (s):")
        self.spin_follow_win = QDoubleSpinBox()
        self.spin_follow_win.setRange(5.0, 99999.0)
        self.spin_follow_win.setSingleStep(30.0)
        self.spin_follow_win.setDecimals(0)
        self.spin_follow_win.setValue(120.0)
        self.spin_follow_win.setToolTip("Show the most recent N seconds")
        view_grid.addWidget(self._lbl_follow_win, 1, 0)
        view_grid.addWidget(self.spin_follow_win,  1, 1)

        # Manual range (hidden unless mode == "manual")
        self._lbl_x_from = QLabel("From (s):")
        self.spin_x_from = QDoubleSpinBox()
        self.spin_x_from.setRange(0.0, 999999.0)
        self.spin_x_from.setDecimals(1)
        self.spin_x_from.setSingleStep(10.0)
        self.spin_x_from.setValue(0.0)
        self._lbl_x_to = QLabel("To (s):")
        self.spin_x_to = QDoubleSpinBox()
        self.spin_x_to.setRange(0.0, 999999.0)
        self.spin_x_to.setDecimals(1)
        self.spin_x_to.setSingleStep(10.0)
        self.spin_x_to.setValue(300.0)
        self.spin_x_from.valueChanged.connect(lambda _: self._apply_x_view())
        self.spin_x_to.valueChanged.connect(lambda _: self._apply_x_view())
        view_grid.addWidget(self._lbl_x_from, 2, 0)
        view_grid.addWidget(self.spin_x_from,  2, 1)
        view_grid.addWidget(self._lbl_x_to,   3, 0)
        view_grid.addWidget(self.spin_x_to,    3, 1)

        _sep_v = QFrame()
        _sep_v.setFrameShape(QFrame.HLine)
        _sep_v.setFrameShadow(QFrame.Sunken)
        view_grid.addWidget(_sep_v, 4, 0, 1, 2)

        # Y-axis auto / fixed
        view_grid.addWidget(QLabel("Y:"), 5, 0)
        self._chk_y_auto = QCheckBox("Auto-scale")
        self._chk_y_auto.setChecked(True)
        self._chk_y_auto.stateChanged.connect(lambda _: self._on_y_auto_changed())
        view_grid.addWidget(self._chk_y_auto, 5, 1)

        self._lbl_y_min = QLabel("Min (°C):")
        self.spin_y_min = QDoubleSpinBox()
        self.spin_y_min.setRange(-999.9, 9999.9)
        self.spin_y_min.setDecimals(1)
        self.spin_y_min.setSingleStep(5.0)
        self.spin_y_min.setValue(0.0)
        self._lbl_y_max = QLabel("Max (°C):")
        self.spin_y_max = QDoubleSpinBox()
        self.spin_y_max.setRange(-999.9, 9999.9)
        self.spin_y_max.setDecimals(1)
        self.spin_y_max.setSingleStep(5.0)
        self.spin_y_max.setValue(100.0)
        self.spin_y_min.valueChanged.connect(lambda _: self._apply_y_view())
        self.spin_y_max.valueChanged.connect(lambda _: self._apply_y_view())
        view_grid.addWidget(self._lbl_y_min, 6, 0)
        view_grid.addWidget(self.spin_y_min,  6, 1)
        view_grid.addWidget(self._lbl_y_max, 7, 0)
        view_grid.addWidget(self.spin_y_max,  7, 1)

        left_layout.addWidget(view_box)

        # Hide mode-specific rows; only full-mode controls are shown on start
        for _w in (self._lbl_follow_win, self.spin_follow_win,
                   self._lbl_x_from, self.spin_x_from,
                   self._lbl_x_to,   self.spin_x_to):
            _w.setVisible(False)
        for _w in (self._lbl_y_min, self.spin_y_min,
                   self._lbl_y_max, self.spin_y_max):
            _w.setVisible(False)

        # Measurements (fitting now lives in the per-measurement analysis window)
        analysis_box = QGroupBox("Measurements")
        analysis_vbox = QVBoxLayout(analysis_box)

        self.btn_new_meas = QPushButton("➕  New Measurement")
        self.btn_new_meas.setEnabled(False)
        self.btn_new_meas.setToolTip("Select a time range, then create a measurement from it")
        self.btn_new_meas.clicked.connect(self._new_measurement)
        analysis_vbox.addWidget(self.btn_new_meas)

        # List on the left; Save / Analyse / Delete stacked inline on the right.
        meas_row = QHBoxLayout()
        self.meas_list = QListWidget()
        self.meas_list.setFixedHeight(96)
        self.meas_list.currentRowChanged.connect(self._on_meas_selected)
        self.meas_list.itemChanged.connect(self._on_meas_renamed)
        self.meas_list.setToolTip("Double-click a measurement to rename it")
        meas_row.addWidget(self.meas_list, 1)

        side = QVBoxLayout()
        side.setSpacing(3)
        self.btn_meas_save = QPushButton("💾")
        self.btn_meas_save.setToolTip("Save the selected measurement's data to CSV")
        self.btn_meas_save.clicked.connect(self._save_active_measurement)
        self.btn_meas_analyse = QPushButton("🔍")
        self.btn_meas_analyse.setToolTip("Open the selected measurement in an analysis window")
        self.btn_meas_analyse.clicked.connect(self._analyse_measurement)
        self.btn_del_meas = QPushButton("🗑")
        self.btn_del_meas.setToolTip("Delete the selected measurement (data points remain)")
        self.btn_del_meas.clicked.connect(self._delete_measurement)
        for b in (self.btn_meas_save, self.btn_meas_analyse, self.btn_del_meas):
            b.setEnabled(False)
            b.setFixedWidth(34)
            side.addWidget(b)
        side.addStretch()
        meas_row.addLayout(side)
        analysis_vbox.addLayout(meas_row)

        left_layout.addWidget(analysis_box)

        left_layout.addStretch()

        # The controls column can grow taller than the window, so make it scroll.
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setFixedWidth(342)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left_scroll.setWidget(left_panel)
        splitter.addWidget(left_scroll)

        # ── Right panel (plot) ────────────────────────────────────────────────
        pg.setConfigOption("background", "#1e1e1e")
        pg.setConfigOption("foreground", "#cccccc")

        self._sel_vb = SelectionViewBox()
        self._sel_vb.setLimits(xMin=0)
        self.plot_widget = pg.PlotWidget(viewBox=self._sel_vb, title="FOTP temperatures")
        self.plot_widget.setLabel("left",   "Temperature", units="°C")
        self.plot_widget.setLabel("bottom", "Time",        units="s")
        self.plot_widget.addLegend(offset=(10, 10))
        self.plot_widget.showGrid(x=True, y=True, alpha=0.3)
        self.plot_widget.setMinimumWidth(600)
        # The full session is always drawn (no point cap), so let pyqtgraph
        # peak-downsample to the plot's pixel width and skip off-screen points.
        # Keeps redraws cheap even for multi-hour logs.
        _pi = self.plot_widget.getPlotItem()
        _pi.setDownsampling(auto=True, mode="peak")
        _pi.setClipToView(True)

        self._sel_region = pg.LinearRegionItem(
            values=(0, 0),
            brush=pg.mkBrush(255, 255, 150, 30),
            pen=pg.mkPen(color=(255, 255, 150, 100), width=1),
            movable=False,
        )
        self._sel_region.setVisible(False)
        self.plot_widget.addItem(self._sel_region, ignoreBounds=True)
        self._sel_vb.range_updated.connect(self._on_sel_updated)
        self._sel_vb.range_selected.connect(self._on_sel_finished)
        self._sel_vb.range_cleared.connect(self._on_sel_cleared)
        self._sel_vb.sigRangeChanged.connect(self._on_view_range_changed)
        self._sel_vb.sigRangeChangedManually.connect(self._on_range_changed_manually)

        self._curves = []
        for i, (label, color) in enumerate(zip(self._probe_names, PROBE_COLORS)):
            curve = self.plot_widget.plot(
                [], [],
                pen=pg.mkPen(color=color, width=2),
                name=label
            )
            self._curves.append(curve)

        splitter.addWidget(self.plot_widget)
        splitter.setStretchFactor(1, 1)

        # Status bar
        self.status_bar = self.statusBar()
        self.status_bar.showMessage("Ready – not connected")

        # Permanent right-side cursor label (never overwritten by showMessage)
        self._cursor_label = QLabel("")
        self._cursor_label.setMinimumWidth(220)
        self._cursor_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.status_bar.addPermanentWidget(self._cursor_label)

        # Connect plot mouse-move to cursor readout
        self.plot_widget.scene().sigMouseMoved.connect(self._on_mouse_moved)
        self.plot_widget.installEventFilter(self)

    # ── Helpers ───────────────────────────────────────────────────────────────
    def eventFilter(self, obj, event):
        if obj is self.plot_widget and event.type() == QEvent.Leave:
            self._cursor_label.setText("")
        return super().eventFilter(obj, event)

    def _on_mouse_moved(self, scene_pos):
        """Update the permanent cursor label with plot coordinates."""
        if self.plot_widget.sceneBoundingRect().contains(scene_pos):
            pt = self._sel_vb.mapSceneToView(scene_pos)
            self._cursor_label.setText(
                f"t = {pt.x():.2f} s    T = {pt.y():.2f} °C   "
            )
        else:
            self._cursor_label.setText("")

    def _build_conn_dialog(self):
        """Build the connection-settings dialog once; shown/hidden on demand."""
        self._conn_dlg = QDialog(self)
        self._conn_dlg.setWindowTitle("Connection Settings")
        self._conn_dlg.setWindowFlags(
            self._conn_dlg.windowFlags() & ~Qt.WindowContextHelpButtonHint
        )
        dlg_layout = QVBoxLayout(self._conn_dlg)
        dlg_layout.setSpacing(8)

        # Serial port
        conn_box = QGroupBox("Serial Port")
        conn_grid = QGridLayout(conn_box)
        conn_grid.setVerticalSpacing(6)

        conn_grid.addWidget(QLabel("COM Port:"), 0, 0)
        self.cb_port = QComboBox()
        conn_grid.addWidget(self.cb_port, 0, 1)
        btn_refresh = QPushButton("⟳")
        btn_refresh.setFixedWidth(28)
        btn_refresh.setToolTip("Refresh COM ports")
        btn_refresh.clicked.connect(self._refresh_ports)
        conn_grid.addWidget(btn_refresh, 0, 2)

        conn_grid.addWidget(QLabel("Baud Rate:"), 1, 0)
        self.cb_baud = QComboBox()
        for b in [1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200]:
            self.cb_baud.addItem(str(b))
        self.cb_baud.setCurrentText("57600")
        conn_grid.addWidget(self.cb_baud, 1, 1, 1, 2)

        conn_grid.addWidget(QLabel("Data Bits:"), 2, 0)
        self.cb_databits = QComboBox()
        for d in [5, 6, 7, 8]:
            self.cb_databits.addItem(str(d))
        self.cb_databits.setCurrentText("8")
        conn_grid.addWidget(self.cb_databits, 2, 1, 1, 2)

        conn_grid.addWidget(QLabel("Stop Bits:"), 3, 0)
        self.cb_stopbits = QComboBox()
        for s in ["1", "1.5", "2"]:
            self.cb_stopbits.addItem(s)
        self.cb_stopbits.setCurrentText("1")
        conn_grid.addWidget(self.cb_stopbits, 3, 1, 1, 2)

        conn_grid.addWidget(QLabel("Parity:"), 4, 0)
        self.cb_parity = QComboBox()
        for p in ["None", "Even", "Odd", "Mark", "Space"]:
            self.cb_parity.addItem(p)
        self.cb_parity.setCurrentText("None")
        conn_grid.addWidget(self.cb_parity, 4, 1, 1, 2)

        dlg_layout.addWidget(conn_box)

        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self._conn_dlg.hide)
        dlg_layout.addWidget(btn_close)

        self._conn_dlg.adjustSize()
        self._conn_dlg.setFixedWidth(340)

    def _open_conn_settings(self):
        self._conn_dlg.show()
        self._conn_dlg.raise_()
        self._conn_dlg.activateWindow()

    def _refresh_ports(self):
        self.cb_port.clear()
        ports = serial.tools.list_ports.comports()
        for p in sorted(ports, key=lambda x: x.device):
            self.cb_port.addItem(f"{p.device}  –  {p.description}", p.device)
        if self.cb_port.count() == 0:
            self.cb_port.addItem("No ports found", "")

    def _toggle_probe(self, idx):
        visible = self.probe_checks[idx].isChecked()
        self._curves[idx].setVisible(visible)

    def _update_connect_buttons(self, connected: bool):
        if connected:
            self.btn_connect.setText("⏹  Disconnect")
            self.btn_connect.setStyleSheet(
                "background-color: #c0392b; color: white; "
                "font-weight: bold; border: 2px solid #e74c3c;"
            )
            self.btn_connect.setEnabled(True)
            self.btn_connect.setToolTip("")
        else:
            self.btn_connect.setText("⏵  Connect")
            self.btn_connect.setStyleSheet(
                "background-color: #27ae60; color: white; "
                "font-weight: bold; border: 2px solid #2ecc71;"
            )
            # Keep Connect clickable so _on_connect can prompt when no file is selected.
            has_csv_file = self._csv_log_path is not None
            self.btn_connect.setEnabled(True)
            if has_csv_file:
                self.btn_connect.setToolTip("")
            else:
                self.btn_connect.setToolTip("Select a CSV data file before connecting")

    def _on_connect_toggle(self):
        if self._worker is None:
            self._on_connect()
        else:
            self._on_disconnect()

    def _on_poll_interval_changed(self, val: float):
        """Push a live poll-interval change to the worker, if one is running.
        Connected once at startup; the guard makes it a no-op while disconnected."""
        if self._worker is not None:
            self._worker.update_poll_interval(val)

    def _open_log(self):
        import subprocess
        if os.path.exists(_LOG_PATH):
            subprocess.Popen(["notepad.exe", _LOG_PATH])
        else:
            QMessageBox.information(self, "No Log", f"Log file not found yet:\n{_LOG_PATH}")

    # ── Temperature Stability ──────────────────────────────────────────────
    def _on_second_tick(self):
        self._check_stability()
        # Keep open analysis windows current (e.g. measurements ending in the future).
        for m in self._measurements:
            if m.window is not None and m.window.isVisible():
                m.window.refresh()

    def _check_stability(self):
        if self._t0 is None:
            self._set_stability_led(None)
            for i in range(NUM_PROBES):
                self._render_probe_stab(i, ProbeStability(ProbeStatus.NO_DATA))
            return
        now_rel     = time.monotonic() - self._t0
        window      = self.spin_stab_window.value()
        threshold   = self.spin_stab_thresh.value()
        # A probe is "stale" if it has not reported within a few poll intervals.
        stale_after = max(2.0, 3.0 * self.spin_interval.value())
        report = compute_stability(self._times, self._temps, now_rel,
                                   window, threshold, stale_after)
        for i, ps in enumerate(report.probes):
            self._render_probe_stab(i, ps)
        self._set_stability_led(report.overall)

    def _render_probe_stab(self, i, ps: ProbeStability):
        name = self._probe_names[i]
        if ps.status is ProbeStatus.NO_DATA:
            text, color = f"{name}:  — no data", "#888888"
        elif ps.status is ProbeStatus.STALE:
            text, color = f"{name}:  stale ({ps.age:.0f} s ago)", "#e67e22"
        elif ps.status is ProbeStatus.COLLECTING:
            text, color = f"{name}:  collecting…", "#888888"
        elif ps.status is ProbeStatus.STABLE:
            text, color = f"{name}:  σ {ps.std:.2f} °C  ({ps.age:.0f} s ago)", "#2ecc71"
        else:  # UNSTABLE
            text, color = f"{name}:  σ {ps.std:.2f} °C  ({ps.age:.0f} s ago)", "#e74c3c"
        lbl = self._stab_probe_lbls[i]
        lbl.setText(text)
        lbl.setStyleSheet(f"color: {color};")

    def _set_stability_led(self, stable):
        if stable is None:
            self._stab_led.setStyleSheet("border-radius: 9px; background-color: #555555;")
            self._stab_txt.setText("—  no data")
        elif stable:
            self._stab_led.setStyleSheet("border-radius: 9px; background-color: #2ecc71;")
            self._stab_txt.setText("Stable")
        else:
            self._stab_led.setStyleSheet("border-radius: 9px; background-color: #e74c3c;")
            self._stab_txt.setText("Unstable")

    # ── View controls ────────────────────────────────────────────────────────
    def _set_x_mode(self, mode: str, apply: bool = True):
        """Switch the X-axis view mode. ``apply=False`` updates the controls and
        disables auto-range but leaves the current view untouched — used when the
        switch is triggered by a mouse drag whose range must be preserved."""
        self._view_x_mode = mode
        self._btn_x_full.setChecked(mode == "full")
        self._btn_x_follow.setChecked(mode == "follow")
        self._btn_x_manual.setChecked(mode == "manual")
        follow = mode == "follow"
        manual = mode == "manual"
        self._lbl_follow_win.setVisible(follow)
        self.spin_follow_win.setVisible(follow)
        self._lbl_x_from.setVisible(manual)
        self.spin_x_from.setVisible(manual)
        self._lbl_x_to.setVisible(manual)
        self.spin_x_to.setVisible(manual)
        if mode != "full":
            self._sel_vb.enableAutoRange(pg.ViewBox.XAxis, False)
        if mode == "full" and not self._chk_y_auto.isChecked():
            self._chk_y_auto.setChecked(True)   # triggers _on_y_auto_changed → enables Y auto-range
        if mode == "manual" and apply:
            # Seed spinboxes from the current view so the plot doesn't jump
            # when switching to Manual from Full or Follow.
            (x0, x1), _ = self._sel_vb.viewRange()
            for spin, val in ((self.spin_x_from, x0), (self.spin_x_to, x1)):
                spin.blockSignals(True)
                spin.setValue(val)
                spin.blockSignals(False)
        if apply:
            self._apply_x_view()

    def _apply_x_view(self):
        self._updating_view = True
        try:
            if self._view_x_mode == "full":
                self._sel_vb.enableAutoRange(pg.ViewBox.XAxis, True)
            elif self._view_x_mode == "follow":
                latest = max(
                    (self._times[i][-1] for i in range(NUM_PROBES) if self._times[i]),
                    default=0.0,
                )
                win = self.spin_follow_win.value()
                if latest <= 0.0:
                    # No data yet (or only the t=0 sample): show an empty window
                    # instead of a degenerate zero-width [0, 0] range.
                    self._sel_vb.setXRange(0.0, win, padding=0)
                else:
                    self._sel_vb.setXRange(max(0.0, latest - win), latest, padding=0)
            else:  # manual
                t0, t1 = self.spin_x_from.value(), self.spin_x_to.value()
                if t1 > t0:
                    self._sel_vb.setXRange(t0, t1, padding=0)
        finally:
            self._updating_view = False

    def _on_y_auto_changed(self):
        auto = self._chk_y_auto.isChecked()
        for w in (self._lbl_y_min, self.spin_y_min, self._lbl_y_max, self.spin_y_max):
            w.setVisible(not auto)
        self._apply_y_view()

    def _apply_y_view(self):
        self._updating_view = True
        try:
            if self._chk_y_auto.isChecked():
                self._sel_vb.enableAutoRange(pg.ViewBox.YAxis, True)
            else:
                ymin, ymax = self.spin_y_min.value(), self.spin_y_max.value()
                if ymax > ymin:
                    self._sel_vb.setYRange(ymin, ymax, padding=0)
        finally:
            self._updating_view = False

    def _on_view_range_changed(self, _, ranges):
        """Reflect the live view range into the manual/fixed spinboxes when the
        user pans or zooms. Signals are blocked while writing the values so this
        does NOT re-apply the range (which would fight the user's drag) and the
        view stays exactly where it was dragged."""
        (x0, x1), (y0, y1) = ranges
        # Track range history regardless of the guard so a following manual-drag
        # event can detect which axis the user changed.
        self._prev_view_range = self._last_view_range
        self._last_view_range = ((x0, x1), (y0, y1))
        if self._updating_view:
            return
        if self._view_x_mode == "manual":
            for spin, val in ((self.spin_x_from, x0), (self.spin_x_to, x1)):
                spin.blockSignals(True)
                spin.setValue(val)
                spin.blockSignals(False)
        if not self._chk_y_auto.isChecked():
            for spin, val in ((self.spin_y_min, y0), (self.spin_y_max, y1)):
                spin.blockSignals(True)
                spin.setValue(val)
                spin.blockSignals(False)

    def _on_range_changed_manually(self, _):
        """A mouse pan/zoom changed the view. Adopt it into the controls: the
        touched X axis switches to Manual and the touched Y axis to Fixed, so the
        plot stops auto-ranging and respects what the user dragged to."""
        if self._prev_view_range is None or self._last_view_range is None:
            return
        (px0, px1), (py0, py1) = self._prev_view_range
        (x0, x1), (y0, y1)     = self._last_view_range
        if (px0, px1) != (x0, x1) and self._view_x_mode != "manual":
            for spin, val in ((self.spin_x_from, x0), (self.spin_x_to, x1)):
                spin.blockSignals(True)
                spin.setValue(val)
                spin.blockSignals(False)
            self._set_x_mode("manual", apply=False)
        if (py0, py1) != (y0, y1) and self._chk_y_auto.isChecked():
            for spin, val in ((self.spin_y_min, y0), (self.spin_y_max, y1)):
                spin.blockSignals(True)
                spin.setValue(val)
                spin.blockSignals(False)
            self._chk_y_auto.setChecked(False)   # → _on_y_auto_changed reveals + applies the fixed range

    # ── Time-range selection ──────────────────────────────────────────────────
    def _on_sel_cleared(self):
        self._sel_t0 = None
        self._sel_t1 = None
        self._sel_region.setVisible(False)
        self.btn_save_meas.setEnabled(False)
        self.btn_new_meas.setEnabled(False)
        self.status_bar.clearMessage()

    def _on_sel_updated(self, t0: float, t1: float):
        self._sel_region.setRegion((t0, t1))
        self._sel_region.setVisible(True)
        self.status_bar.showMessage(
            f"Selecting…   t_start = {t0:.2f} s    t_end = {t1:.2f} s    Δt = {t1 - t0:.2f} s"
        )

    def _on_sel_finished(self, t0: float, t1: float):
        self._sel_t0 = t0
        self._sel_t1 = t1
        self.btn_save_meas.setEnabled(True)
        self.btn_new_meas.setEnabled(True)
        self.status_bar.showMessage(
            f"Selection:   t_start = {t0:.2f} s    t_end = {t1:.2f} s    Δt = {t1 - t0:.2f} s"
        )

    # ── Measurements ────────────────────────────────────────────────────────
    def _new_measurement(self):
        if self._sel_t0 is None or self._sel_t1 is None:
            return
        self._meas_counter += 1
        name    = f"M {self._meas_counter}"
        color   = MEASUREMENT_COLORS[(self._meas_counter - 1) % len(MEASUREMENT_COLORS)]
        label_y = 0.92 - ((self._meas_counter - 1) % 6) * 0.14
        m = Measurement(self._meas_counter, name, color, self._sel_t0, self._sel_t1,
                        label_y=label_y)
        m.add_to(self.plot_widget)
        # Live-update while a handle is dragged; fit only after the drag finishes.
        m.line_a.sigDragged.connect(lambda *_, _m=m: self._on_handle_dragging(_m))
        m.line_b.sigDragged.connect(lambda *_, _m=m: self._on_handle_dragging(_m))
        m.line_a.sigPositionChangeFinished.connect(lambda *_, _m=m: self._on_handle_released(_m))
        m.line_b.sigPositionChangeFinished.connect(lambda *_, _m=m: self._on_handle_released(_m))
        self._measurements.append(m)

        self.meas_list.blockSignals(True)   # don't treat setup as a rename
        item = QListWidgetItem(name)
        item.setForeground(QColor(color))
        item.setFlags(item.flags() | Qt.ItemIsEditable)
        self.meas_list.addItem(item)
        self.meas_list.blockSignals(False)

        # Creating a measurement consumes the transient selection.
        self._on_sel_cleared()
        self.meas_list.setCurrentRow(self.meas_list.count() - 1)   # selects + activates
        self.status_bar.showMessage(
            f"Created {name}:  t = [{m.t0:.2f}, {m.t1:.2f}] s", 5000
        )

    def _delete_measurement(self):
        row = self.meas_list.currentRow()
        if not (0 <= row < len(self._measurements)):
            return
        m = self._measurements.pop(row)
        if m.window is not None:
            m.window.close()           # WA_DeleteOnClose; on_close clears m.window
        m.remove_from(self.plot_widget)
        if self._active_meas is m:
            self._active_meas = None
        self.meas_list.takeItem(row)   # fires currentRowChanged → refresh
        self.status_bar.showMessage(f"Deleted {m.name} (data kept)", 4000)

    def _on_meas_selected(self, row):
        for m in self._measurements:
            m.set_active(False)
        if 0 <= row < len(self._measurements):
            self._active_meas = self._measurements[row]
            self._active_meas.set_active(True)
        else:
            self._active_meas = None
        self._update_meas_buttons()

    def _on_meas_renamed(self, item):
        row = self.meas_list.row(item)
        if not (0 <= row < len(self._measurements)):
            return
        m = self._measurements[row]
        name = item.text().strip()
        if not name:                       # revert empty names
            name = m.name
            self.meas_list.blockSignals(True)
            item.setText(name)
            self.meas_list.blockSignals(False)
        m.set_name(name)                   # updates handle labels + window title

    def _update_meas_buttons(self):
        has = self._active_meas is not None
        self.btn_del_meas.setEnabled(has)
        self.btn_meas_save.setEnabled(has)
        self.btn_meas_analyse.setEnabled(has)

    def _on_handle_dragging(self, m):
        # Handle is being dragged: live-update the window's view, no fitting yet.
        if m.window is not None and m.window.isVisible():
            m.window.on_handle_drag()

    def _on_handle_released(self, m):
        # Handle drag finished: refresh and recompute the fit once.
        if m.window is not None and m.window.isVisible():
            m.window.on_handle_release()

    def _save_active_measurement(self):
        if self._active_meas is not None:
            self._export_csv(self._active_meas.t0, self._active_meas.t1,
                             default_name=self._active_meas.name)

    def _analyse_measurement(self):
        m = self._active_meas
        if m is None:
            return
        if m.window is not None:
            m.window.raise_()
            m.window.activateWindow()
            m.window.refresh()
            return
        m.window = MeasurementWindow(
            m, self._times, self._temps, self._probe_names,
            on_close=lambda _m=m: setattr(_m, "window", None),
            on_save=lambda _m=m: self._export_csv(_m.t0, _m.t1, default_name=_m.name),
            parent=self,
        )
        # Safety net: clear the reference whenever the C++ object is destroyed by
        # ANY path (close button, deleteLater, parent teardown). on_close only
        # fires from closeEvent, which Qt skips when a parent is destroyed.
        m.window.destroyed.connect(lambda *_, _m=m: setattr(_m, "window", None))
        m.window.show()

    # ── Probe renaming ──────────────────────────────────────────────────────
    def _rename_probe(self, i):
        name = self.name_edits[i].text().strip().replace(",", "")
        if not name:
            name = self._probe_names[i]   # revert empty edits
        self._apply_probe_name(i, name)

    def _apply_probe_name(self, i, name):
        self._probe_names[i] = name
        edit = self.name_edits[i]
        if edit.text() != name:
            edit.blockSignals(True)
            edit.setText(name)
            edit.blockSignals(False)
        self._update_legend_label(self._curves[i], name)
        for m in self._measurements:
            if m.window is not None and m.window.isVisible():
                m.window.update_legend_names()
        self._check_stability()

    def _update_legend_label(self, curve, name):
        legend = self.plot_widget.getPlotItem().legend
        if legend is None:
            return
        for sample, label in legend.items:
            if sample.item is curve:
                label.setText(name)
                return

    def _export_csv(self, t0=None, t1=None, default_name=None):
        """Write buffered data to CSV: one column per probe (header = probe
        names), wall-clock timestamps. Samples with identical timestamps are
        merged into a single output row.
        With ``t0``/``t1`` given, only samples in that range are written.
        ``default_name`` pre-fills the save dialog's filename (e.g. a measurement
        name); invalid filename characters are replaced with underscores.
        """
        title = "Save Selection CSV" if t0 is not None else "Save All Data CSV"
        suggested = ""
        if default_name:
            safe = default_name.translate({ord(c): "_" for c in '<>:"/\\|?*'}).strip()
            if safe:
                suggested = safe + ".csv"
        path, _ = QFileDialog.getSaveFileName(self, title, suggested, "CSV Files (*.csv)")
        if not path:
            return
        try:
            rows = []   # (wall, probe_idx, temp)
            for probe_idx in range(NUM_PROBES):
                for t, wall, v in zip(self._times[probe_idx],
                                      self._walls[probe_idx],
                                      self._temps[probe_idx]):
                    if t0 is not None and not (t0 <= t <= t1):
                        continue
                    rows.append((wall, probe_idx, v))
            rows.sort(key=lambda r: (r[0], r[1]))
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f, delimiter=",")
                writer.writerow(["Timestamp"] + list(self._probe_names))
                merged_count = 0
                cur_wall = None
                out = None
                for wall, probe_idx, v in rows:
                    if cur_wall is None or wall != cur_wall:
                        if out is not None:
                            writer.writerow(out)
                            merged_count += 1
                        cur_wall = wall
                        out = [_format_timestamp(wall)] + [""] * NUM_PROBES
                    out[1 + probe_idx] = f"{v:.1f}"
                if out is not None:
                    writer.writerow(out)
                    merged_count += 1
            self.status_bar.showMessage(f"Saved {merged_count} rows to {path}", 6000)
        except OSError as exc:
            QMessageBox.critical(self, "Save Error", str(exc))

    def _save_measurement(self):
        if self._sel_t0 is None or self._sel_t1 is None:
            return
        self._export_csv(self._sel_t0, self._sel_t1)

    def _save_everything(self):
        self._export_csv()

    # ── Load session from CSV (debug aid) ──────────────────────────────────
    def _clear_session(self):
        """Drop all buffered data, curves, measurements, fits and selection."""
        for m in list(self._measurements):
            if m.window is not None:
                m.window.close()
            m.remove_from(self.plot_widget)
        self._measurements.clear()
        self.meas_list.clear()
        self._active_meas = None
        self._update_meas_buttons()
        self._on_sel_cleared()
        for i in range(NUM_PROBES):
            self._times[i].clear()
            self._temps[i].clear()
            self._walls[i].clear()
            self._curves[i].setData([], [])
            self._last_temps[i] = None
            self.lbl_temps[i].setText("---  °C")
            self.btn_cal[i].setEnabled(False)
        self._t0 = None

    def _load_session(self):
        if self._worker is not None or self._logging:
            QMessageBox.warning(self, "Busy",
                                "Disconnect and stop logging before loading a session.")
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Load Session CSV", "", "CSV Files (*.csv)"
        )
        if not path:
            return
        try:
            with open(path, newline="", encoding="utf-8") as f:
                sample = f.read(4096)
                f.seek(0)
                try:
                    dialect = csv.Sniffer().sniff(sample, delimiters="\t,;")
                    delim = dialect.delimiter
                except csv.Error:
                    delim = ","
                all_rows = list(csv.reader(f, delimiter=delim))
        except OSError as exc:
            QMessageBox.critical(self, "Load Error", str(exc))
            return

        header = all_rows[0] if all_rows else []
        has_header = bool(header) and header[0].strip().lower() == "timestamp"
        # Legacy long format: Timestamp, Probe, Temperature_C
        long_format = (has_header and len(header) >= 3
                       and header[1].strip().lower() == "probe")
        data = all_rows[1:] if has_header else all_rows

        names = None
        rows = []   # (wall_datetime, probe_num, temp)
        try:
            if long_format:
                for raw in data:
                    if len(raw) < 3:
                        continue
                    probe = int(raw[1])
                    if not (1 <= probe <= NUM_PROBES):
                        continue
                    rows.append((_parse_timestamp(raw[0]), probe, float(raw[2])))
            else:
                # Wide format: Timestamp, <name1>, <name2>, …  (one value per row,
                # but multiple populated columns are tolerated).
                if has_header:
                    names = [h.strip() for h in header[1:]]
                for raw in data:
                    if len(raw) < 2:
                        continue
                    wall = _parse_timestamp(raw[0])
                    for col in range(1, len(raw)):
                        cell = raw[col].strip()
                        if not cell:
                            continue
                        probe = col              # column N → probe N (1-based)
                        if not (1 <= probe <= NUM_PROBES):
                            continue
                        rows.append((wall, probe, float(cell)))
        except ValueError as exc:
            QMessageBox.critical(self, "Load Error", f"Could not parse file:\n{exc}")
            return
        if not rows:
            QMessageBox.warning(self, "Load", "No usable data rows found in file.")
            return
        self._apply_loaded_rows(rows, names)

    def _apply_loaded_rows(self, rows, names=None):
        rows.sort(key=lambda r: (r[0], r[1]))
        base = rows[0][0]                       # earliest timestamp → t = 0
        self._clear_session()
        for wall, probe, temp in rows:
            i = probe - 1
            self._times[i].append((wall - base).total_seconds())
            self._temps[i].append(temp)
            self._walls[i].append(wall)
            self._last_temps[i] = temp

        max_t = 0.0
        for i in range(NUM_PROBES):
            if not self._times[i]:
                continue
            self._curves[i].setData(self._times[i], self._temps[i])
            self.lbl_temps[i].setText(f"{self._temps[i][-1]:.1f} °C")
            self.btn_cal[i].setEnabled(True)
            max_t = max(max_t, self._times[i][-1])

        # Restore probe names from the (wide-format) header.
        if names:
            for i in range(min(NUM_PROBES, len(names))):
                nm = names[i].strip().replace(",", "")
                if nm:
                    self._apply_probe_name(i, nm)

        # Anchor "now" to the end of the loaded data so stability/staleness and
        # any later live data continue coherently from the loaded session.
        self._t0 = time.monotonic() - max_t
        if self._view_x_mode == "full":
            self._sel_vb.autoRange()   # immediate range reset for the full-data view
        else:
            self._apply_x_view()
        self._apply_y_view()
        total = sum(len(t) for t in self._times)
        self.status_bar.showMessage(
            f"Loaded {total} rows (span {max_t:.1f} s, first sample at t = 0)", 6000
        )

    def _calibrate_probe(self, probe_idx: int):
        """Queue a calibration. The worker reads a fresh temperature, computes
        the delta to the target, and sends the command (see request_calibration).
        """
        if not self._worker:
            QMessageBox.warning(self, "Not Connected",
                                "Connect to the device before calibrating.")
            return
        probe_num = probe_idx + 1
        target    = self.spin_cal_tgt[probe_idx].value()
        comms_log.info(f"CAL UI  probe={probe_num}  target={target:.1f}")
        self._worker.request_calibration(probe_num, target)
        self.status_bar.showMessage(
            f"Calibration requested – Probe {probe_num}: "
            f"reading fresh value, target = {target:.1f} °C …",
            4000
        )

    def _on_cal_result(self, probe_num: int, status: str,
                       fresh_temp: float, target: float, delta_tenths: int):
        """Called when the worker finishes a calibration attempt."""
        if status == "no_reading":
            self.status_bar.showMessage(
                f"✘  Probe {probe_num}: calibration aborted – no fresh reading", 8000
            )
        elif status == "noop":
            self.status_bar.showMessage(
                f"Probe {probe_num}: already at target ({fresh_temp:.1f} °C) – nothing sent", 6000
            )
        elif status == "ok":
            self.status_bar.showMessage(
                f"✔  Probe {probe_num}: calibrated (fresh = {fresh_temp:.1f} °C → "
                f"target = {target:.1f} °C, Δ = {delta_tenths/10:+.1f} °C) – ACK *00", 6000
            )
        else:  # rejected
            self.status_bar.showMessage(
                f"✘  Probe {probe_num}: calibration REJECTED by device "
                f"(fresh = {fresh_temp:.1f} °C, Δ = {delta_tenths/10:+.1f} °C)", 8000
            )

    # ── Connect / Disconnect ──────────────────────────────────────────────────
    def _on_connect(self):
        if not self._csv_log_path:
            QMessageBox.warning(self, "No File", "Please select a CSV data file first.")
            return

        port = self.cb_port.currentData()
        if not port:
            QMessageBox.warning(self, "No Port", "Please select a valid COM port.")
            return

        baudrate      = int(self.cb_baud.currentText())
        databits      = int(self.cb_databits.currentText())
        stopbits_str  = self.cb_stopbits.currentText()
        stopbits      = float(stopbits_str)
        parity        = self.cb_parity.currentText()
        poll_interval = self.spin_interval.value()

        if poll_interval < 1.0:
            QMessageBox.information(
                self,
                "CSV Row Format",
                "With polling below 1.0 s, the CSV file stores each sample of each probe in a separate row."
            )

        self._worker = SerialWorker(
            port=port, baudrate=baudrate,
            bytesize=databits, stopbits=stopbits, parity=parity,
            poll_interval=poll_interval
        )
        self._worker.data_ready.connect(self._on_data)
        self._worker.error_signal.connect(self._on_error)
        self._worker.status_signal.connect(self.status_bar.showMessage)
        self._worker.cal_result.connect(self._on_cal_result)
        self._worker.start()

        # Auto-start logging with the selected CSV file
        self._start_logging(self._csv_log_path)

        self._update_connect_buttons(connected=True)
        self._set_settings_enabled(False)

    def _on_disconnect(self):
        if self._worker:
            self._worker.stop()
            self._worker.wait(3000)
            self._worker = None

        self._update_connect_buttons(connected=False)
        self._set_settings_enabled(True)

        if self._logging:
            self._stop_logging()

    def _select_csv_file(self):
        """Open a file dialog to select or create a CSV data file."""
        path, _ = QFileDialog.getSaveFileName(
            self, "Select CSV Data File", "", "CSV Files (*.csv);;All Files (*)"
        )
        if path:
            self._csv_log_path = path
            self.line_csv_path.setText(path)
            # Enable Connect button when a file is selected
            self._update_connect_buttons(connected=False)

    def _set_settings_enabled(self, enabled: bool):
        for w in [self.cb_port, self.cb_baud, self.cb_databits,
                  self.cb_stopbits, self.cb_parity]:
            w.setEnabled(enabled)
        # Keep spin_interval enabled so polling interval can be changed during measurement
        self.spin_interval.setEnabled(True)
        # Disable CSV file selection during measurement
        self.btn_select_csv.setEnabled(enabled)

    # ── Data handling ─────────────────────────────────────────────────────────
    def _on_data(self, probe_idx: int, temp: float, mono_ts: float, wall: datetime):
        if self._t0 is None:
            self._t0 = mono_ts

        t    = mono_ts - self._t0
        self._times[probe_idx].append(t)
        self._temps[probe_idx].append(temp)
        self._walls[probe_idx].append(wall)

        # Update current-temperature label
        self._last_temps[probe_idx] = temp
        self.lbl_temps[probe_idx].setText(f"{temp:.1f} °C")
        self.btn_cal[probe_idx].setEnabled(True)

        # Mark the curve as needing a redraw; _flush_plots() does the actual
        # setData() call at a fixed 5 Hz rate so plot rendering never delays
        # data ingestion or CSV writes.
        self._plot_dirty[probe_idx] = True

        # Write to CSV if logging (flush each row so data survives a crash)
        if self._logging and self._csv_writer:
            if self._pending_log_wall is None or wall != self._pending_log_wall:
                self._flush_pending_log_row()
                ts = _format_timestamp(wall)
                self._pending_log_wall = wall
                self._pending_log_row = [ts] + [""] * NUM_PROBES
            self._pending_log_row[1 + probe_idx] = f"{temp:.1f}"

    def _flush_plots(self):
        """Called by _plot_timer at 5 Hz. Redraws only curves that received new
        data since the last call, keeping the main-thread event loop free between
        ticks for signal delivery and CSV writes."""
        for i in range(NUM_PROBES):
            if self._plot_dirty[i]:
                self._curves[i].setData(self._times[i], self._temps[i])
                self._plot_dirty[i] = False
        # Re-apply view mode each tick: Full keeps auto-range live; Follow
        # scrolls to latest data; Manual is driven only by spinbox changes.
        if self._view_x_mode == "full":
            self._sel_vb.enableAutoRange(pg.ViewBox.XAxis, True)
        elif self._view_x_mode == "follow":
            self._apply_x_view()
        if self._chk_y_auto.isChecked():
            self._sel_vb.enableAutoRange(pg.ViewBox.YAxis, True)

    def _on_error(self, msg: str):
        self.status_bar.showMessage(f"⚠  {msg}", 5000)
        # Communication errors imply an unexpected disconnect; stop logging.
        if self._logging:
            self._stop_logging()

    # ── CSV Logging ───────────────────────────────────────────────────────────
    def _start_logging(self, path: str):
        try:
            self._csv_file   = open(path, "w", newline="", encoding="utf-8")
            self._csv_writer = csv.writer(self._csv_file, delimiter=",")
            self._csv_writer.writerow(["Timestamp"] + list(self._probe_names))
            self._pending_log_wall = None
            self._pending_log_row = None
            self._logging    = True
            self.status_bar.showMessage(f"Logging to {path}")
        except OSError as exc:
            QMessageBox.critical(self, "File Error", str(exc))

    def _flush_pending_log_row(self):
        if self._csv_writer and self._pending_log_row is not None:
            self._csv_writer.writerow(self._pending_log_row)
            self._csv_file.flush()
        self._pending_log_wall = None
        self._pending_log_row = None

    def _stop_logging(self):
        self._logging = False
        self._flush_pending_log_row()
        if self._csv_file:
            self._csv_file.close()
            self._csv_file   = None
            self._csv_writer = None

    # ── Close event ───────────────────────────────────────────────────────────
    def closeEvent(self, event):
        self._on_disconnect()
        self._stop_logging()
        event.accept()
