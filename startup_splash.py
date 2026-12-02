"""Control the PyInstaller startup splash screen from the app.

``FOTP_Logger.exe`` (one-file) shows ``assets/fotp_splash.png`` from the
bootloader before it unpacks the bundle (``Splash`` target in
``fotp_logger.spec``). The app process talks to it through ``pyi_splash``, a
module that only exists in a frozen build with a splash. Everywhere else — a
source run, ``csv_plotter.py`` — there is no such module and every call here
is a no-op.

Bottom layer, like ``config.py`` and ``version.py``: Qt-free and imports
nothing from the app or any third-party package. ``fotp_logger.py`` imports
it first, and importing it sets the splash to "Loading libraries..." while
NumPy, SciPy, PyQt5 and pyqtgraph are imported, which is most of the startup
time after unpacking.

Failures never propagate: the splash is cosmetic, and a broken IPC
connection must not stop the logger from starting. They are reported once to
stderr, which is None in the windowed build, so the write is guarded.
"""

import sys
from types import ModuleType
from typing import Callable, Optional


def _import_pyi_splash() -> Optional[ModuleType]:
    """Return the ``pyi_splash`` module, or None outside a splash build."""
    try:
        import pyi_splash  # only present in a frozen build with a Splash target
    except ImportError:
        return None
    return pyi_splash


def _log_to_stderr(message: str) -> None:
    """Fallback logger that tolerates a detached stderr (windowed build)."""
    stream = sys.stderr
    if stream is None:
        return
    try:
        stream.write(message + "\n")
    except (OSError, UnicodeEncodeError):
        pass


class StartupSplash:
    """Thin, failure-proof wrapper around ``pyi_splash``.

    ``module`` is the ``pyi_splash`` module, a stand-in, or None for "no
    splash" (every call is then a no-op); ``log`` is called with a message
    when a splash call fails.
    """

    def __init__(self, module: Optional[ModuleType],
                 log: Callable[[str], None] = _log_to_stderr) -> None:
        self._module = module
        self._log    = log

    @property
    def active(self) -> bool:
        """True while a splash is connected and not yet closed by us."""
        return self._module is not None

    def update(self, text: str) -> None:
        """Show ``text`` in the splash's status strip (plain ASCII: Tk's font
        may lack other glyphs)."""
        if self._module is None:
            return
        try:
            self._module.update_text(text)
        except Exception as exc:  # noqa: BLE001 - cosmetic, never fatal
            self._fail("update", exc)

    def close(self) -> None:
        """Close the splash. Safe to call any number of times."""
        if self._module is None:
            return
        module, self._module = self._module, None
        try:
            module.close()
        except Exception as exc:  # noqa: BLE001 - cosmetic, never fatal
            self._log(f"Splash screen: close failed: {exc!r}")

    def _fail(self, action: str, exc: Exception) -> None:
        """Log a failed call and stop using the splash."""
        self._log(f"Splash screen: {action} failed: {exc!r}")
        self.close()


LOADING_TEXT = "Loading libraries..."

SPLASH = StartupSplash(_import_pyi_splash())
"""The process-wide splash; inactive unless running from a splash build."""

# Set on import, so fotp_logger.py only needs to import this module before its
# heavy imports. Until now the status strip shows the bootloader's
# "Starting FOTP Logger <version>..." (text_default in the spec).
SPLASH.update(LOADING_TEXT)
