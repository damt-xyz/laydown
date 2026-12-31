# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec — one spec for Windows, macOS and Linux.

PyInstaller cannot cross-compile: each platform's artifact has to be built on that
platform, which is why the release workflow runs a job per OS rather than building
everything here. This file only handles what differs *per platform*: the icon format
and the macOS .app bundle.

Run via the packaging scripts (packaging/<os>/build.*), not directly, so the version
and output names come from laydown/__init__.py.
"""

import os
import sys

sys.path.insert(0, os.path.abspath("."))
from laydown import __version__  # noqa: E402

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

# The Microsoft Store edition (packaging/windows/build.ps1 -Store) is the only one that can
# sell anything. It says so in a file beside the program; see laydown/ui/shop.py.
IS_STORE = IS_WIN and os.environ.get("LAYDOWN_EDITION") == "store"
store_files, store_imports = [], []
if IS_STORE:
    os.makedirs("build", exist_ok=True)
    with open("build/edition.txt", "w", encoding="ascii") as note:
        note.write("store")
    store_files = [("build/edition.txt", "laydown")]
    store_imports = ["winrt.runtime.interop", "winrt.windows.services.store",
                     "winrt.windows.foundation", "winrt.windows.foundation.collections"]

# Windows wants .ico, macOS wants .icns, Linux ships the PNGs and uses a .desktop file.
if IS_WIN:
    icon = "assets/icons/laydown.ico"
elif IS_MAC:
    icon = "assets/icons/laydown.icns" if os.path.exists(
        "assets/icons/laydown.icns") else None
else:
    icon = None

a = Analysis(
    ["laydown/__main__.py"],
    pathex=[],
    binaries=[],
    datas=[("assets/icons", "assets/icons"), ("laydown/locale/*.po", "laydown/locale"),
           ("laydown/pictures", "laydown/pictures"), *store_files],
    # Only what the app imports. Collecting every PyQt6 submodule used to pull in Qt's
    # QML, PDF, multimedia and database engines: twice the download, none of it used.
    hiddenimports=["fitz", "PyQt6.QtSvg", "PyQt6.QtNetwork",
                   "PyQt6.QtPrintSupport", *store_imports],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter", "matplotlib", "numpy", "scipy", "pandas", "PIL",
        "IPython", "notebook", "pytest", "pytest_qt",
        # Qt modules the app never touches — each is tens of MB.
        "PyQt6.QtWebEngineCore", "PyQt6.QtWebEngineWidgets", "PyQt6.QtQuick",
        "PyQt6.QtQml", "PyQt6.Qt3DCore", "PyQt6.QtMultimedia", "PyQt6.QtBluetooth",
        "PyQt6.QtCharts", "PyQt6.QtDataVisualization", "PyQt6.QtSql",
        "PyQt6.QtTest", "PyQt6.QtNetworkAuth", "PyQt6.QtPositioning",
        "PyQt6.QtPdf", "PyQt6.QtPdfWidgets", "PyQt6.QtDesigner", "PyQt6.QtHelp",
        "PyQt6.QtOpenGL", "PyQt6.QtOpenGLWidgets", "PyQt6.QtDBus",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Laydown",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    # UPX mangles Qt libraries on macOS and is not worth the risk on Linux either.
    upx=IS_WIN,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=IS_MAC,   # lets Finder "open with" pass the PDF path through
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon,
)

# A windowed Windows program has no console to print to, so the command line gets an
# executable of its own. It is the same program and shares every file with the other one.
# Not in the Store edition: nobody finds it inside a Store package, and it has no limit.
programs = [exe]
if IS_WIN and not IS_STORE:
    programs.append(EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="laydown-cli",
        debug=False,
        strip=False,
        upx=False,
        console=True,
        icon=icon,
    ))

coll = COLLECT(
    *programs,
    a.binaries,
    a.datas,
    strip=False,
    upx=IS_WIN,
    upx_exclude=[],
    name="Laydown",
)

if IS_MAC:
    app = BUNDLE(
        coll,
        name="Laydown.app",
        icon=icon,
        bundle_identifier="xyz.damt.laydown",
        version=__version__,
        info_plist={
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
            "CFBundleDocumentTypes": [{
                "CFBundleTypeName": "PDF document",
                "CFBundleTypeRole": "Editor",
                "LSItemContentTypes": ["com.adobe.pdf"],
                "LSHandlerRank": "Alternate",
            }],
        },
    )
