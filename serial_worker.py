"""Serial worker thread: owns the COM port, polls each probe, and runs
calibration. Results are reported to the GUI through Qt signals.
"""

import time
import queue
from enum import Enum
from datetime import datetime
from typing import NamedTuple, Optional

import serial

from PyQt5.QtCore import QThread, pyqtSignal

from config import (comms_log, NUM_PROBES,
                    SERIAL_TIMEOUT, PROBE_TIMEOUT, CAL_ACK_TIMEOUT,
                    CAL_TURNAROUND)

_SENTINEL = 9990  # value the device sends when a probe is not connected


class ParseStatus(Enum):
    OK            = "ok"
    NOT_CONNECTED = "not_connected"
    NO_DATA       = "no_data"


class ParseResult(NamedTuple):
    status: ParseStatus
    temp: Optional[float] = None  # °C, only set when status is OK


def parse_response(raw: bytes, probe_num: int) -> ParseResult:
    """Parse a probe's raw reply into a ParseResult."""
    try:
        text   = raw.decode("ascii", errors="replace")
        header = f"A0{probe_num} #01"
        for line in text.splitlines():
            line = line.strip()
            if line.startswith(header):
                parts = line.split()
                if len(parts) >= 4:
                    temp_raw = int(parts[3])
                    if temp_raw == _SENTINEL:
                        return ParseResult(ParseStatus.NOT_CONNECTED)
                    return ParseResult(ParseStatus.OK, temp_raw / 10.0)
    except (ValueError, IndexError):
        pass
    return ParseResult(ParseStatus.NO_DATA)


def _hex(data: bytes) -> str:
    """Readable hex dump of raw bytes (for debug logging)."""
    return " ".join(f"{b:02X}" for b in data)


class SerialWorker(QThread):
    """Polls all probes sequentially and emits temperature readings."""

    # probe_index (0-3), temp_celsius, monotonic sample time, wall-clock sample time
    data_ready    = pyqtSignal(int, float, float, object)
    error_signal  = pyqtSignal(str)
    status_signal = pyqtSignal(str)
    # probe_num (1-4), status ("ok"/"rejected"/"no_reading"/"noop"),
    # fresh_temp °C, target °C, delta in tenths of °C
    cal_result    = pyqtSignal(int, str, float, float, int)

    def __init__(self, port, baudrate, bytesize, stopbits, parity,
                 poll_interval, parent=None):
        super().__init__(parent)
        self.port          = port
        self.baudrate      = baudrate
        self.bytesize      = bytesize
        self.stopbits      = stopbits
        self.parity        = parity
        self.poll_interval = poll_interval   # seconds between full poll cycles
        self._running      = False
        self._ser          = None
        self._cmd_queue    = queue.Queue()    # calibration requests from main thread
        self._interval_queue = queue.Queue()  # poll interval updates from main thread

    # map UI strings → pyserial constants
    @staticmethod
    def _bytesize_map(bits):
        return {5: serial.FIVEBITS, 6: serial.SIXBITS,
                7: serial.SEVENBITS, 8: serial.EIGHTBITS}.get(bits, serial.EIGHTBITS)

    @staticmethod
    def _stopbits_map(bits):
        return {1: serial.STOPBITS_ONE, 1.5: serial.STOPBITS_ONE_POINT_FIVE,
                2: serial.STOPBITS_TWO}.get(bits, serial.STOPBITS_ONE)

    @staticmethod
    def _parity_map(par):
        return {"None": serial.PARITY_NONE, "Even": serial.PARITY_EVEN,
                "Odd": serial.PARITY_ODD, "Mark": serial.PARITY_MARK,
                "Space": serial.PARITY_SPACE}.get(par, serial.PARITY_NONE)

    def run(self):
        self._running = True
        comms_log.info("=" * 70)
        comms_log.info(f"SESSION START  port={self.port}  baud={self.baudrate}  "
                       f"bits={self.bytesize}  stop={self.stopbits}  parity={self.parity}  "
                       f"poll_interval={self.poll_interval}s")
        try:
            self._ser = serial.Serial(
                port     = self.port,
                baudrate = self.baudrate,
                bytesize = self._bytesize_map(self.bytesize),
                stopbits = self._stopbits_map(self.stopbits),
                parity   = self._parity_map(self.parity),
                timeout  = SERIAL_TIMEOUT,
                write_timeout = 2.0
            )
            comms_log.info(f"PORT OPENED: {self.port}")
            self.status_signal.emit(f"Connected to {self.port} @ {self.baudrate} baud")
        except serial.SerialException as exc:
            comms_log.error(f"PORT ERROR: {exc}")
            self.error_signal.emit(f"Cannot open {self.port}: {exc}")
            self._running = False
            return

        while self._running:
            cycle_start = time.monotonic()
            cycle_samples = []  # (probe_idx, temp, mono_ts, wall_dt)

            # ── check for poll interval updates ────────────────────────────────
            while not self._interval_queue.empty():
                try:
                    new_interval = self._interval_queue.get_nowait()
                    if new_interval > 0:
                        self.poll_interval = new_interval
                        comms_log.info(f"POLL INTERVAL UPDATED: {self.poll_interval}s")
                except queue.Empty:
                    break

            # ── flush any pending calibration requests first ──────────────
            while not self._cmd_queue.empty():
                try:
                    probe_num, target_celsius = self._cmd_queue.get_nowait()
                except queue.Empty:
                    break
                self._do_calibration(probe_num, target_celsius)

            for probe_idx in range(NUM_PROBES):  # 0 → A01, 1 → A02, …
                if not self._running:
                    break
                probe_num = probe_idx + 1
                try:
                    response = self._query_probe(probe_num)
                    # Timestamp at the moment the reply was received, in the
                    # worker thread – so GUI/CSV-write jitter never skews it.
                    mono = time.monotonic()
                    wall = datetime.now()
                    result = parse_response(response, probe_num)
                    if result.status is ParseStatus.OK:
                        comms_log.debug(f"PARSED P{probe_num}  temp={result.temp:.1f} °C")
                        cycle_samples.append((probe_idx, result.temp, mono, wall))
                    elif result.status is ParseStatus.NOT_CONNECTED:
                        # Expected when a probe is unplugged – keep it quiet.
                        comms_log.debug(f"SENTINEL P{probe_num}  (probe not connected)")
                    else:  # NO_DATA – unexpected, worth flagging in the debug log
                        comms_log.warning(
                            f"PARSE FAIL P{probe_num}  raw repr={repr(response)}"
                        )
                except serial.SerialException as exc:
                    comms_log.error(f"SERIAL EXCEPTION P{probe_num}: {exc}")
                    self.error_signal.emit(f"Serial error: {exc}")
                    self._running = False
                    break

            # For slower polling, align all probe samples in a cycle to the
            # cycle's mean timestamp so CSV rows can be merged cleanly.
            if cycle_samples:
                if self.poll_interval >= 1.0:
                    mean_mono = sum(mono for _, _, mono, _ in cycle_samples) / len(cycle_samples)
                    mean_wall_ts = sum(wall.timestamp() for _, _, _, wall in cycle_samples) / len(cycle_samples)
                    mean_wall = datetime.fromtimestamp(mean_wall_ts)
                    for probe_idx, temp, _, _ in cycle_samples:
                        self.data_ready.emit(probe_idx, temp, mean_mono, mean_wall)
                else:
                    for probe_idx, temp, mono, wall in cycle_samples:
                        self.data_ready.emit(probe_idx, temp, mono, wall)

            # Wait the remainder of the poll interval before the next cycle
            elapsed = time.monotonic() - cycle_start
            wait    = self.poll_interval - elapsed
            if wait > 0:
                # Sleep in small steps so we can be interrupted quickly
                slept = 0.0
                while slept < wait and self._running:
                    time.sleep(min(0.05, wait - slept))
                    slept += 0.05

        if self._ser and self._ser.is_open:
            self._ser.close()
        comms_log.info("SESSION END")
        comms_log.info("=" * 70)
        self.status_signal.emit("Disconnected")

    def _query_probe(self, probe_num: int) -> bytes:
        """Send the read query for one probe and return the raw response bytes.
        Reads until the ``*00`` terminator or PROBE_TIMEOUT. May raise
        serial.SerialException.
        """
        # Drain any leftover bytes from the previous response
        self._ser.reset_input_buffer()
        time.sleep(0.01)   # let the UART settle
        leftover = self._ser.read(self._ser.in_waiting)
        if leftover:
            comms_log.debug(f"DRAIN P{probe_num}  discarded={repr(leftover)}  hex=[{_hex(leftover)}]")
        cmd_bytes = f"A0{probe_num} ?01 1\n\r".encode("ascii")
        comms_log.debug(f"TX P{probe_num}  repr={repr(cmd_bytes)}  hex=[{_hex(cmd_bytes)}]")
        self._ser.write(cmd_bytes)

        response = b""
        deadline = time.monotonic() + PROBE_TIMEOUT
        while time.monotonic() < deadline:
            chunk = self._ser.read(self._ser.in_waiting or 1)
            if chunk:
                response += chunk
                # Expected: "A0N #01 0 TEMP\n\rA0N *00\r\n"
                if b"*00" in response:
                    break
            else:
                time.sleep(0.005)
        comms_log.debug(
            f"RX P{probe_num}  repr={repr(response)}  hex=[{_hex(response)}]  len={len(response)}"
        )
        return response

    def _read_ack(self, timeout: float = CAL_ACK_TIMEOUT) -> bytes:
        """Read a calibration acknowledgement (``*00`` accept / ``*FF`` reject)."""
        ack = b""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            chunk = self._ser.read(self._ser.in_waiting or 1)
            if chunk:
                ack += chunk
                if b"*00" in ack or b"*FF" in ack:
                    break
            else:
                time.sleep(0.005)
        return ack

    def _do_calibration(self, probe_num: int, target_celsius: float):
        """Read a fresh temperature, compute the delta to ``target_celsius``,
        and send the one-point calibration command. Emits :attr:`cal_result`.
        """
        try:
            # 1) read the most recent temperature value for this probe
            result = parse_response(self._query_probe(probe_num), probe_num)
            if result.status is not ParseStatus.OK:
                comms_log.warning(f"CAL ABORT P{probe_num}: no fresh reading")
                self.cal_result.emit(probe_num, "no_reading", 0.0, target_celsius, 0)
                return
            fresh = result.temp

            # 2) calculate the difference (signed tenths of °C)
            delta_tenths = round((target_celsius - fresh) * 10)
            if delta_tenths == 0:
                comms_log.info(f"CAL NOOP P{probe_num}: fresh={fresh:.1f} already at target")
                self.cal_result.emit(probe_num, "noop", fresh, target_celsius, 0)
                return

            # 3) send the delta command and read the ACK
            cmd = f"A0{probe_num} :75 1 {delta_tenths & 0xFFFF:04X}\n\r".encode("ascii")
            comms_log.info(
                f"CAL TX P{probe_num}  fresh={fresh:.1f}  target={target_celsius:.1f}  "
                f"delta_tenths={delta_tenths:+d}  cmd={repr(cmd)}"
            )
            # Let the device finish its read reply and return to a ready state
            # before issuing the calibration write. Must not depend on logging
            # latency (see CAL_TURNAROUND) or calibration only works under --debug.
            time.sleep(CAL_TURNAROUND)
            self._ser.reset_input_buffer()
            self._ser.write(cmd)
            ack = self._read_ack()
            comms_log.info(f"CAL RX P{probe_num}  repr={repr(ack)}  hex=[{_hex(ack)}]")
            status = "ok" if b"*00" in ack else "rejected"
            self.cal_result.emit(probe_num, status, fresh, target_celsius, delta_tenths)
        except serial.SerialException as exc:
            comms_log.error(f"CAL SERIAL ERROR P{probe_num}: {exc}")
            self.error_signal.emit(f"Calibration serial error: {exc}")
            self._running = False

    def request_calibration(self, probe_num: int, target_celsius: float):
        """Queue a one-point calibration request. The delta is computed against a
        fresh reading taken in the worker thread (see :meth:`_do_calibration`)."""
        comms_log.info(f"CAL QUEUED  probe={probe_num}  target={target_celsius:.1f} °C")
        self._cmd_queue.put((probe_num, target_celsius))

    def update_poll_interval(self, interval: float):
        """Queue a poll interval update to be applied on the next cycle."""
        if interval > 0:
            comms_log.info(f"POLL INTERVAL QUEUED: {interval}s")
            self._interval_queue.put(interval)

    def stop(self):
        self._running = False
