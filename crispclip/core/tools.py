"""Locate and run the bundled FFmpeg tools on macOS and Windows."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from functools import lru_cache

IS_WINDOWS = os.name == "nt"
# Keep ffmpeg from flashing a console window on Windows.
NO_WINDOW = subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0


class ToolMissing(RuntimeError):
    pass


def _search_dirs() -> list[str]:
    dirs = []
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        dirs.append(os.path.join(bundle, "bin"))
    dirs.append(os.path.join(os.path.dirname(sys.executable), "bin"))
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    dirs.append(os.path.join(repo_root, "bin"))
    return dirs


@lru_cache(maxsize=None)
def find_tool(name: str) -> str | None:
    exe = name + (".exe" if IS_WINDOWS else "")
    for d in _search_dirs():
        candidate = os.path.join(d, exe)
        if os.path.isfile(candidate):
            return candidate
    found = shutil.which(name)
    if found:
        return found
    # Apps opened from Finder get a short PATH without Homebrew's folders.
    for d in ("/opt/homebrew/bin", "/usr/local/bin"):
        candidate = os.path.join(d, exe)
        if os.path.isfile(candidate):
            return candidate
    return None


def tool(name: str) -> str:
    path = find_tool(name)
    if not path:
        raise ToolMissing(f"{name} was not found. Reinstall CrispClip, or install FFmpeg.")
    return path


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


@lru_cache(maxsize=None)
def ffmpeg_version() -> str:
    try:
        first = run([tool("ffmpeg"), "-hide_banner", "-version"], timeout=30).stdout.splitlines()[0]
        return first.replace("ffmpeg version ", "").split(" Copyright")[0]
    except Exception:
        return "unknown"
