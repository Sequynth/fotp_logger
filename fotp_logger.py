"""
FOTP Logger - 4-Probe Temperature Logger
Connects to a temperature sensor via COM port, polls 4 probes,
and plots the data in real time using pyqtgraph.

Entry point: parses --debug (enables COM_log.txt comms logging) and launches
the GUI. The implementation lives in config / analysis / serial_worker / ui.
"""

import sys
import os
import argparse

from PyQt5.QtWidgets import QApplication
from PyQt5.QtGui import QColor, QPalette, QIcon

import config
from ui import MainWindow


def _apply_dark_palette(app):
    palette = app.palette()
    palette.setColor(QPalette.Window,          QColor(45,  45,  45))
    palette.setColor(QPalette.WindowText,      QColor(220, 220, 220))
    palette.setColor(QPalette.Base,            QColor(30,  30,  30))
    palette.setColor(QPalette.AlternateBase,   QColor(53,  53,  53))
    palette.setColor(QPalette.ToolTipBase,     QColor(25,  25,  25))
    palette.setColor(QPalette.ToolTipText,     QColor(220, 220, 220))
    palette.setColor(QPalette.Text,            QColor(220, 220, 220))
    palette.setColor(QPalette.Button,          QColor(53,  53,  53))
    palette.setColor(QPalette.ButtonText,      QColor(220, 220, 220))
    palette.setColor(QPalette.BrightText,      QColor(255, 0,   0))
    palette.setColor(QPalette.Link,            QColor(42,  130, 218))
    palette.setColor(QPalette.Highlight,       QColor(42,  130, 218))
    palette.setColor(QPalette.HighlightedText, QColor(35,  35,  35))
    app.setPalette(palette)


def main():
    # Tell Windows this is a distinct app so the taskbar shows our icon instead
    # of the generic python.exe icon.  Must be called before QApplication().
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "FOTP.Logger.4Probe"
        )

    parser = argparse.ArgumentParser(
        description="FOTP Logger – 4-probe temperature monitor"
    )
    parser.add_argument(
        "--debug", action="store_true",
        help="enable serial comms logging to COM_log.txt (off by default)"
    )
    args, _ = parser.parse_known_args()
    if args.debug:
        config.enable_comms_log()

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    _apply_dark_palette(app)

    _icon_path = config.asset_path("fotp_icon.png")
    if os.path.isfile(_icon_path):
        app.setWindowIcon(QIcon(_icon_path))

    win = MainWindow(debug=args.debug)
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
