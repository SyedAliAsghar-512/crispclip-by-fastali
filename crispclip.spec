# -*- mode: python ; coding: utf-8 -*-
# PyInstaller recipe for CrispClip By FastAli (macOS .app and Windows folder build).
# Run scripts/fetch_ffmpeg.py first so ffmpeg and ffprobe sit in ./bin and get bundled.

import os
import re
import sys

APP = "CrispClip By FastAli"
IS_MAC = sys.platform == "darwin"
IS_WIN = os.name == "nt"
VERSION = re.search(r'VERSION = "([^"]+)"', open("crispclip/__init__.py", encoding="utf-8").read()).group(1)

binaries = []
for name in ("ffmpeg", "ffprobe"):
    path = os.path.join("bin", name + (".exe" if IS_WIN else ""))
    if os.path.isfile(path):
        binaries.append((path, "bin"))
if len(binaries) < 2:
    print("WARNING: ffmpeg/ffprobe not found in ./bin; the build will rely on a system FFmpeg.")

from PyInstaller.utils.hooks import collect_data_files

datas = collect_data_files("certifi") + [  # trusted HTTPS certificates (see crispclip/net.py)
    ("LICENSE", "licenses"),
    ("THIRD_PARTY_NOTICES.md", "licenses"),
    ("crispclip/vendor/LICENSE.tiktok-lossless-upload", "licenses"),
    ("crispclip/store_config.json", "crispclip"),
]

excludes = ["keymaker", "cryptography", "tkinter", "unittest", "pydoc", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick",
            "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtMultimedia",
            "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtPdf", "PySide6.QtCharts"]

a = Analysis(
    ["run_crispclip.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=["certifi"],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

version_file = None
if IS_WIN:
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                     VarFileInfo, VarStruct, VSVersionInfo)
    nums = tuple(int(x) for x in (VERSION.split(".") + ["0", "0", "0"])[:4])
    version_file = VSVersionInfo(
        ffi=FixedFileInfo(filevers=nums, prodvers=nums),
        kids=[
            StringFileInfo([StringTable("040904B0", [
                StringStruct("CompanyName", "Syed Ali Asghar"),
                StringStruct("FileDescription", APP),
                StringStruct("FileVersion", VERSION),
                StringStruct("InternalName", "CrispClip"),
                StringStruct("LegalCopyright", "© 2026 Syed Ali Asghar"),
                StringStruct("OriginalFilename", APP + ".exe"),
                StringStruct("ProductName", APP),
                StringStruct("ProductVersion", VERSION),
            ])]),
            VarFileInfo([VarStruct("Translation", [1033, 1200])]),
        ],
    )

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP,
    console=False,
    icon="assets/icon.ico" if IS_WIN else "assets/icon.icns",
    version=version_file,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=APP)

if IS_MAC:
    app = BUNDLE(
        coll,
        name=APP + ".app",
        icon="assets/icon.icns",
        bundle_identifier="com.fastali.crispclip",
        version=VERSION,
        info_plist={
            "CFBundleDisplayName": APP,
            "CFBundleName": APP,
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
            "NSHumanReadableCopyright": "© 2026 Syed Ali Asghar",
            "CFBundleDocumentTypes": [{
                "CFBundleTypeName": "Video",
                "CFBundleTypeRole": "Viewer",
                "LSHandlerRank": "Alternate",
                "LSItemContentTypes": ["public.movie", "public.mpeg-4", "com.apple.quicktime-movie"],
            }],
        },
    )
