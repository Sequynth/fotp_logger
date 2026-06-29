@echo off
REM ─────────────────────────────────────────────────────────────────────────
REM  build.bat  –  Installs dependencies and creates a single-file EXE
REM ─────────────────────────────────────────────────────────────────────────

echo [1/3] Installing Python dependencies...
pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: pip install failed.
    pause
    exit /b 1
)

echo.
echo [2/3] Building EXE with PyInstaller...
pyinstaller fotp_logger.spec

if errorlevel 1 (
    echo ERROR: PyInstaller build failed.
    pause
    exit /b 1
)

echo.
echo [3/3] Done!
echo The executable is located at:  dist\FOTP_Logger.exe
pause
