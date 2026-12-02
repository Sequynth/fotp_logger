"""Verify the source tree in one command: compile + import every app module,
then run the pytest suite.

    python check.py                  # with whichever interpreter has the deps
    .venv\\Scripts\\python.exe check.py

App modules are *discovered*, not listed: every ``*.py`` file in the repo root
except generated ones (leading underscore, e.g. the build-time
``_build_version.py``). Adding a module therefore never requires editing this
script, CLAUDE.md or the permission allowlist.

Exits non-zero if any module fails to compile or import, or if pytest fails.
Entry points (``fotp_logger.py``, ``csv_plotter.py``) are safe to import: their
GUI only starts under ``if __name__ == "__main__"``.
"""

import importlib
import py_compile
import subprocess
import sys
import traceback
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parent


def discover_modules(root: Path = ROOT) -> List[str]:
    """Names of the app modules in ``root`` (top-level ``*.py``, generated
    ``_*.py`` files excluded), sorted."""
    return sorted(p.stem for p in root.glob("*.py")
                  if not p.name.startswith("_"))


# ── Steps ────────────────────────────────────────────────────────────────────

def compile_modules(names: List[str]) -> List[str]:
    """Byte-compile each module; return the names that failed."""
    failed = []
    for name in names:
        try:
            py_compile.compile(str(ROOT / f"{name}.py"), doraise=True)
        except py_compile.PyCompileError as exc:
            print(f"  COMPILE FAIL  {name}: {exc.msg}")
            failed.append(name)
    return failed


def import_modules(names: List[str]) -> List[str]:
    """Import each module; return the names that failed."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    failed = []
    for name in names:
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001 - report every failure, keep going
            print(f"  IMPORT FAIL   {name}:")
            print("    " + traceback.format_exc().replace("\n", "\n    "))
            failed.append(name)
    return failed


def run_pytest() -> int:
    """Run the suite with this interpreter; return pytest's exit code."""
    sys.stdout.flush()                      # keep our report above pytest's
    return subprocess.call([sys.executable, "-m", "pytest", "-q"], cwd=ROOT)


# ── Main ─────────────────────────────────────────────────────────────────────

def main() -> int:
    names = discover_modules()
    print(f"Modules ({len(names)}): {', '.join(names)}")

    compile_failed = compile_modules(names)
    print("Compile:", "FAIL" if compile_failed else "OK")

    # A module that does not compile cannot import either; skip it to keep the
    # report to one line per root cause.
    import_failed = import_modules([n for n in names if n not in compile_failed])
    print("Import: ", "FAIL" if import_failed else "OK")

    print("Pytest:")
    pytest_rc = run_pytest()

    ok = not compile_failed and not import_failed and pytest_rc == 0
    print("CHECK OK" if ok else "CHECK FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
