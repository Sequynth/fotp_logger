"""Shared configuration: constants and the (debug-only) comms logger.

Low-level module — imports nothing from the rest of the app, so every other
module can import it without creating a cycle.
"""

import os
import sys
import logging

# ── Display / buffering ──────────────────────────────────────────────────────
NUM_PROBES = 4
PROBE_COLORS = ["#e74c3c", "#2ecc71", "#3498db", "#f39c12"]   # R G B Y
PROBE_LABELS = ["Probe 1", "Probe 2", "Probe 3", "Probe 4"]

# Colors cycled for measurement handles — chosen to stand out from PROBE_COLORS.
MEASUREMENT_COLORS = ["#f1c40f", "#9b59b6", "#1abc9c", "#e84393",
                      "#00cec9", "#fab1a0", "#a29bfe", "#ffeaa7"]

# ── Serial timing ────────────────────────────────────────────────────────────bul
# The device replies in < 100 ms, so a short per-read block keeps the poll loop
# responsive, and a tight reply deadline means a silent/disconnected probe costs
# ~0.5 s instead of the full read timeout.
SERIAL_TIMEOUT  = 0.15     # seconds: max block on a single ser.read()
PROBE_TIMEOUT   = 0.5      # seconds: max wait for one probe's complete reply
CAL_ACK_TIMEOUT = 1.0      # seconds: max wait for a calibration ACK (*00 / *FF)
# Turnaround pause after the fresh read, before writing the calibration command.
# The device needs a moment to finish its reply and return to a ready state;
# without this the write races the device and the command is ignored. (This gap
# was previously provided only incidentally by debug-logging disk latency, which
# is why calibration appeared to work under --debug but not in regular mode.)
CAL_TURNAROUND  = 0.05     # seconds

# ── Comms logger (debug only) ────────────────────────────────────────────────
# Writes to COM_log.txt next to the executable. Stays silent (NullHandler) unless
# enable_comms_log() is called from the entry point under --debug.
_LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "COM_log.txt")

comms_log = logging.getLogger("comms")
comms_log.setLevel(logging.DEBUG)
comms_log.propagate = False              # never fall through to the root/stderr handler
comms_log.addHandler(logging.NullHandler())


def asset_path(name: str) -> str:
    """Absolute path to a bundled asset under ``assets/`` (e.g. the app icon).

    Resolves correctly both when run from source (``assets/`` sits next to the
    modules) and when frozen by PyInstaller (the .spec copies ``assets/``
    alongside the executable, so the layout mirrors source)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", name)


def enable_comms_log() -> None:
    """Attach the COM_log.txt file handler. Called only in --debug; idempotent."""
    for h in comms_log.handlers:
        if isinstance(h, logging.FileHandler):
            return
    fh = logging.FileHandler(_LOG_PATH, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter("%(asctime)s.%(msecs)03d  %(message)s",
                                      datefmt="%Y-%m-%d %H:%M:%S"))
    comms_log.addHandler(fh)
