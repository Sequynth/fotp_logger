# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec file for FOTP_Logger
# Run with:  pyinstaller fotp_logger.spec

import os

block_cipher = None

# The app imports only QtCore/QtGui/QtWidgets (and pyqtgraph, which uses the
# same). Everything below is never used at runtime but gets pulled in by
# PyInstaller's broad Qt collection; excluding it shrinks the EXE substantially.
_EXCLUDES = [
    'PyQt6', 'PySide2', 'PySide6',
    # heavy third-party libs dragged in transitively but never used by the app.
    # NB: do not exclude numpy.f2py — scipy.optimize reaches into it on import.
    'matplotlib', 'PIL', 'tkinter', 'pandas', 'IPython',
    # Qt modules the app never imports
    'PyQt5.QtWebEngine', 'PyQt5.QtWebEngineCore', 'PyQt5.QtWebEngineWidgets',
    'PyQt5.QtQml', 'PyQt5.QtQuick', 'PyQt5.QtQuick3D', 'PyQt5.QtQuickWidgets',
    'PyQt5.QtMultimedia', 'PyQt5.QtMultimediaWidgets',
    'PyQt5.QtBluetooth', 'PyQt5.QtNfc', 'PyQt5.QtSensors',
    'PyQt5.QtSql', 'PyQt5.QtTest', 'PyQt5.QtDesigner', 'PyQt5.QtHelp',
    'PyQt5.QtXmlPatterns', 'PyQt5.QtLocation', 'PyQt5.QtPositioning',
    'PyQt5.QtSerialPort', 'PyQt5.QtWebSockets', 'PyQt5.QtWebChannel',
]

# Big Qt DLLs that survive module exclusion (collected as plain binaries).
# Removed by basename after Analysis. opengl32sw is a 21 MB software-GL
# fallback unneeded by raster widgets / pyqtgraph 2D. Kept on purpose:
# Qt5Network/Qt5Xml/Qt5Svg/Qt5PrintSupport and the ANGLE libs (libEGL,
# libGLESv2, d3dcompiler) so rendering still works on GPU-less machines.
_DROP_DLLS = {
    'opengl32sw.dll',
    'qt5quick.dll', 'qt5qml.dll', 'qt5qmlmodels.dll', 'qt5quickwidgets.dll',
    'qt5quicktemplates2.dll', 'qt5quickcontrols2.dll', 'qt5quickshapes.dll',
    'qt5quickparticles.dll', 'qt5quick3d.dll', 'qt5quick3druntimerender.dll',
    'qt5quick3dutils.dll', 'qt5quick3dassetimport.dll', 'qt5quick3drender.dll',
    'qt5designer.dll', 'qt5designercomponents.dll',
    'qt5xmlpatterns.dll', 'qt5location.dll', 'qt5positioning.dll',
    'qt5multimedia.dll', 'qt5multimediawidgets.dll', 'qt5multimediaquick.dll',
    'qt5bluetooth.dll', 'qt5nfc.dll', 'qt5sensors.dll', 'qt5serialport.dll',
    'qt5websockets.dll', 'qt5webchannel.dll', 'qt5sql.dll', 'qt5test.dll',
    'qt5help.dll',
    'qt5webenginecore.dll', 'qt5webenginewidgets.dll', 'qt5webengine.dll',
}

a = Analysis(
    ['fotp_logger.py'],
    pathex=[],
    binaries=[],
    datas=[('assets/fotp_icon.png', 'assets')],
    hiddenimports=[
        'pyqtgraph',
        'serial',
        'serial.tools',
        'serial.tools.list_ports',
        'PyQt5',
        'PyQt5.QtWidgets',
        'PyQt5.QtCore',
        'PyQt5.QtGui',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=_EXCLUDES,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# Strip the large unused Qt DLLs that module-level excludes don't catch.
a.binaries = [b for b in a.binaries
              if os.path.basename(b[0]).lower() not in _DROP_DLLS]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='FOTP_Logger',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,     # no console window (GUI only)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/fotp_icon.ico',
)
