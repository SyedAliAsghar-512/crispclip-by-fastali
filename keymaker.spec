# -*- mode: python ; coding: utf-8 -*-
# PyInstaller recipe for CrispClip Key Maker. Build it only on your own computer: it is never published.
# The signing key is NOT bundled; the app reads it from your user Library folder.
import re

APP = "CrispClip Key Maker"
VERSION = re.search(r'VERSION = "([^"]+)"', open("crispclip/__init__.py", encoding="utf-8").read()).group(1)

from PyInstaller.utils.hooks import collect_data_files

a = Analysis(["run_keymaker.py"], pathex=["."], binaries=[], hiddenimports=["certifi"],
             datas=collect_data_files("certifi") + [("crispclip/store_config.json", "crispclip")],
             excludes=["tkinter", "unittest", "pydoc", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtWebEngineCore",
                       "PySide6.QtMultimedia", "PySide6.QtPdf", "PySide6.QtCharts"],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=APP, console=False, icon="assets/icon.icns", upx=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=APP)
app = BUNDLE(coll, name=APP + ".app", icon="assets/icon.icns", bundle_identifier="com.fastali.crispclip.keymaker",
             version=VERSION, info_plist={"CFBundleDisplayName": APP, "CFBundleShortVersionString": VERSION,
                                          "NSHighResolutionCapable": True, "LSMinimumSystemVersion": "11.0"})
