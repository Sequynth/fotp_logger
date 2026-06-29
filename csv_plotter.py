"""Standalone CSV plotter for FOTP Logger session files.

Open a CSV produced by fotp_logger (File > Open or drag-and-drop), converts
wall-clock timestamps to relative seconds, and draws one curve per probe.
Accepts an optional path as a command-line argument.
"""

import sys
import os
import csv
from datetime import datetime
from typing import List, Optional, Tuple

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QFileDialog, QAction,
    QWidget, QVBoxLayout, QLabel, QSizePolicy, QMessageBox,
)
from PyQt5.QtGui import QColor, QPalette
from PyQt5.QtCore import Qt

import pyqtgraph as pg

PROBE_COLORS = ["#e74c3c", "#2ecc71", "#3498db", "#f39c12"]


# ── CSV parsing ───────────────────────────────────────────────────────────────

def _parse_timestamp(s: str) -> datetime:
    for fmt in ("%d.%m.%Y %H:%M:%S.%f", "%d.%m.%Y %H:%M:%S",
                "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f"Unrecognized timestamp: {s!r}")


def load_csv(path: str) -> Tuple[List[str], List[List[float]], List[List[float]]]:
    """Return (probe_names, times_per_probe, temps_per_probe).

    times are relative seconds from the first timestamp in the file.
    Probes with no data are included (empty lists) so indices stay aligned.
    """
    with open(path, newline="", encoding="utf-8") as f:
        sample = f.read(4096)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters="\t,;")
            delim = dialect.delimiter
        except csv.Error:
            delim = ","
        rows = list(csv.reader(f, delimiter=delim))

    if not rows:
        raise ValueError("File is empty.")
    header = rows[0]
    if len(header) < 2 or header[0].lower() != "timestamp":
        raise ValueError(f"Unexpected CSV header: {header!r}\n"
                         "Expected first column to be 'Timestamp'.")

    probe_names = [h.strip() for h in header[1:]]
    n = len(probe_names)
    times: List[List[float]] = [[] for _ in range(n)]
    temps: List[List[float]] = [[] for _ in range(n)]
    t0: Optional[datetime] = None

    for row in rows[1:]:
        if not row or not row[0].strip():
            continue
        try:
            wall = _parse_timestamp(row[0].strip())
        except ValueError:
            continue
        if t0 is None:
            t0 = wall
        rel = (wall - t0).total_seconds()
        for i in range(n):
            cell = row[i + 1].strip() if i + 1 < len(row) else ""
            if cell:
                try:
                    temps[i].append(float(cell))
                    times[i].append(rel)
                except ValueError:
                    pass

    if t0 is None:
        raise ValueError("No valid data rows found in the file.")
    return probe_names, times, temps


# ── Main window ───────────────────────────────────────────────────────────────

class PlotterWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FOTP CSV Plotter")
        self.resize(1050, 600)
        self.setAcceptDrops(True)
        self._curves = []
        self._build_menu()
        self._build_ui()

    def _build_menu(self):
        file_menu = self.menuBar().addMenu("File")
        act_open = QAction("Open CSV…", self)
        act_open.setShortcut("Ctrl+O")
        act_open.triggered.connect(self._open_file_dialog)
        file_menu.addAction(act_open)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(8, 8, 8, 8)

        self._hint = QLabel("Open a session CSV via  File > Open  or drag-and-drop it here.")
        self._hint.setAlignment(Qt.AlignCenter)
        self._hint.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        layout.addWidget(self._hint)

        self._pw = pg.PlotWidget(background="#2d2d2d")
        self._pw.setLabel("bottom", "Time", units="s")
        self._pw.setLabel("left", "Temperature", units="°C")
        self._pw.showGrid(x=True, y=True, alpha=0.3)
        self._pw.hide()
        layout.addWidget(self._pw)

    # ── File handling ─────────────────────────────────────────────────────────

    def _open_file_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open FOTP Session CSV", "", "CSV Files (*.csv);;All Files (*)"
        )
        if path:
            self._load(path)

    def _load(self, path: str):
        try:
            probe_names, times_per_probe, temps_per_probe = load_csv(path)
        except Exception as exc:
            QMessageBox.critical(self, "Load Error", str(exc))
            return

        pi = self._pw.getPlotItem()
        pi.clear()
        if pi.legend is not None:
            pi.legend.close()
            pi.legend = None
        pi.addLegend(offset=(10, 10))

        n = len(probe_names)
        plotted = 0
        for i in range(n):
            if not times_per_probe[i]:
                continue
            color = PROBE_COLORS[i % len(PROBE_COLORS)]
            pi.plot(
                times_per_probe[i],
                temps_per_probe[i],
                pen=pg.mkPen(color=color, width=2),
                name=probe_names[i],
            )
            plotted += 1

        if plotted == 0:
            QMessageBox.warning(self, "No Data", "The file contained no temperature readings.")
            return

        self._hint.hide()
        self._pw.show()
        self.setWindowTitle(f"FOTP CSV Plotter — {os.path.basename(path)}")
        self.statusBar().showMessage(
            f"Loaded {os.path.basename(path)}  ·  {plotted} probe(s)", 5000
        )

    # ── Drag-and-drop ─────────────────────────────────────────────────────────

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            if any(u.toLocalFile().lower().endswith(".csv")
                   for u in event.mimeData().urls()):
                event.acceptProposedAction()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(".csv"):
                self._load(path)
                break


# ── App setup ─────────────────────────────────────────────────────────────────

def _apply_dark_palette(app):
    p = app.palette()
    p.setColor(QPalette.Window,          QColor(45,  45,  45))
    p.setColor(QPalette.WindowText,      QColor(220, 220, 220))
    p.setColor(QPalette.Base,            QColor(30,  30,  30))
    p.setColor(QPalette.AlternateBase,   QColor(53,  53,  53))
    p.setColor(QPalette.ToolTipBase,     QColor(25,  25,  25))
    p.setColor(QPalette.ToolTipText,     QColor(220, 220, 220))
    p.setColor(QPalette.Text,            QColor(220, 220, 220))
    p.setColor(QPalette.Button,          QColor(53,  53,  53))
    p.setColor(QPalette.ButtonText,      QColor(220, 220, 220))
    p.setColor(QPalette.BrightText,      QColor(255, 0,   0))
    p.setColor(QPalette.Link,            QColor(42,  130, 218))
    p.setColor(QPalette.Highlight,       QColor(42,  130, 218))
    p.setColor(QPalette.HighlightedText, QColor(35,  35,  35))
    app.setPalette(p)


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    _apply_dark_palette(app)

    win = PlotterWindow()
    win.show()

    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        win._load(sys.argv[1])

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
