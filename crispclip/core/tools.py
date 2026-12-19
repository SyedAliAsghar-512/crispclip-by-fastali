"""Find a working FFmpeg once, and run it without console windows.

Order: the copy bundled inside the app, then an FFmpeg already installed on the computer
(only if it can encode H.264 with libx264). Nothing is ever downloaded or reinstalled.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache

IS_WINDOWS = os.name == "nt"
# Keep ffmpeg from flashing a console window on Windows.
NO_WINDOW = subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0
EXE = ".exe" if IS_WINDOWS else ""


class ToolMissing(RuntimeError):
    pass


@dataclass(frozen=True)
class ToolSet:
    ffmpeg: str
    ffprobe: str
    source: str  # "built-in" or "installed"
    version: str


def _bundled_dirs() -> list[str]:
    dirs = []
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        dirs.append(os.path.join(bundle, "bin"))
    dirs.append(os.path.join(os.path.dirname(sys.executable), "bin"))
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    dirs.append(os.path.join(repo_root, "bin"))
    return dirs


def _installed_dirs() -> list[str]:
    dirs = []
    found = shutil.which("ffmpeg")
    if found:
        dirs.append(os.path.dirname(os.path.realpath(found)))
        dirs.append(os.path.dirname(found))
    if IS_WINDOWS:
        env = os.environ.get
        dirs += [
            os.path.join(env("ProgramFiles", r"C:\Program Files"), "ffmpeg", "bin"),
            r"C:\ffmpeg\bin",
            os.path.join(env("ProgramData", r"C:\ProgramData"), "chocolatey", "bin"),
            os.path.join(env("USERPROFILE", ""), "scoop", "shims"),
            os.path.join(env("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links"),
        ]
    else:
        # Apps opened from Finder get a short PATH without Homebrew's or MacPorts' folders.
        dirs += ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin", "/usr/bin"]
    seen, unique = set(), []
    for d in dirs:
        key = os.path.normcase(os.path.abspath(d)) if d else ""
        if d and key not in seen:
            seen.add(key)
            unique.append(d)
    return unique


def _pair(directory: str) -> tuple[str, str] | None:
    ffmpeg = os.path.join(directory, "ffmpeg" + EXE)
    ffprobe = os.path.join(directory, "ffprobe" + EXE)
    if os.path.isfile(ffmpeg) and os.path.isfile(ffprobe):
        return ffmpeg, ffprobe
    return None


def _quick(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=20, creationflags=NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _usable(ffmpeg: str) -> str | None:
    """Return the version if this FFmpeg runs and has the libx264 encoder."""
    if "libx264" not in _quick([ffmpeg, "-hide_banner", "-encoders"]):
        return None
    first = (_quick([ffmpeg, "-hide_banner", "-version"]).splitlines() or ["unknown"])[0]
    version = first.replace("ffmpeg version ", "").split(" Copyright")[0].strip()
    # Builds decorate the number ("n9.1-3-gab12-20261219", "9.1-essentials_build-www.gyan.dev",
    # "N-122320-g38e89fe502-https://..."); keep just "9.1" or "N-122320".
    release = re.match(r"^n?(\d+(?:\.\d+)+)", version)
    if release:
        return release.group(1)
    nightly = re.match(r"^(N-\d+)", version)
    return nightly.group(1) if nightly else (version[:20] or "unknown")


@lru_cache(maxsize=None)
def toolset() -> ToolSet | None:
    for source, dirs in (("built-in", _bundled_dirs()), ("installed", _installed_dirs())):
        for d in dirs:
            pair = _pair(d)
            if pair:
                version = _usable(pair[0])
                if version:
                    return ToolSet(pair[0], pair[1], source, version)
    return None


def find_tool(name: str) -> str | None:
    ts = toolset()
    if not ts:
        return None
    return {"ffmpeg": ts.ffmpeg, "ffprobe": ts.ffprobe}.get(name)


def tool(name: str) -> str:
    path = find_tool(name)
    if not path:
        raise ToolMissing("FFmpeg with H.264 support was not found. Reinstall CrispClip to restore its "
                          "built-in copy.")
    return path


def ffmpeg_version() -> str:
    ts = toolset()
    return ts.version if ts else "not found"


def tool_summary() -> str:
    ts = toolset()
    return f"FFmpeg {ts.version} ({ts.source})" if ts else "FFmpeg not found"


def run(cmd: list[str], timeout: float | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=NO_WINDOW,
    )


def popen(cmd: list[str]) -> subprocess.Popen:
    return subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=NO_WINDOW,
    )


@lru_cache(maxsize=None)
def has_filter(name: str) -> bool:
    try:
        out = run([tool("ffmpeg"), "-hide_banner", "-filters"], timeout=30).stdout
    except Exception:
        return False
    return any(line.split()[1:2] == [name] for line in out.splitlines() if line.strip())
