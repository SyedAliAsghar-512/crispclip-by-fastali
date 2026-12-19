"""Open a clip in Veyra, a free third-party Windows app with a DLSS 5-style look for NVIDIA RTX cards.

CrispClip only launches Veyra if the user has installed it; it doesn't bundle Veyra or any NVIDIA files.
Veyra is a separate project (https://github.com/Likely7/Veyra-NRVideo, GPL-3.0), not affiliated with
CrispClip or NVIDIA.
"""

from __future__ import annotations

import os
import re
import subprocess

RELEASES_URL = "https://github.com/Likely7/Veyra-NRVideo/releases"
EXE_NAMES = ("Veyra.exe", "VeyraNRVideo.exe", "Veyra-NRVideo.exe")


def supported() -> bool:
    return os.name == "nt"


def availability(rtx_series: int | None, windows: bool | None = None) -> tuple[bool, str]:
    """Whether the DLSS 5 look can be used here, and why not. Veyra needs Windows and an RTX 30 card or newer."""
    windows = supported() if windows is None else windows
    if not windows:
        return False, "Needs a Windows PC with an NVIDIA RTX 30-series or newer graphics card."
    if not rtx_series:
        return False, "Needs an NVIDIA RTX 30-series or newer graphics card. This PC doesn't have one."
    if rtx_series < 30:
        return False, f"Needs an NVIDIA RTX 30-series or newer card. This PC has an RTX {rtx_series} series card."
    if rtx_series < 50:
        return True, "Works on this PC. RTX 50-series cards give the best DLSS 5 results."
    return True, "Works on this PC."


def _guesses() -> list[str]:
    env = os.environ.get
    roots = [env("LOCALAPPDATA", ""), os.path.join(env("LOCALAPPDATA", ""), "Programs"), env("ProgramFiles", ""),
             env("ProgramFiles(x86)", ""), os.path.join(os.path.expanduser("~"), "Downloads")]
    folders = ("Veyra", "Veyra-NRVideo", "VeyraNRVideo", "Veyra NRVideo")
    return [os.path.join(r, f, exe) for r in roots if r for f in folders for exe in EXE_NAMES]


def find(saved_path: str | None = None) -> str | None:
    """The user's chosen Veyra.exe if it still exists, else a usual install location, else None."""
    if saved_path and os.path.isfile(saved_path):
        return saved_path
    for path in _guesses():
        if os.path.isfile(path):
            return path
    return None


def looks_like_veyra(path: str) -> bool:
    name = os.path.basename(path).lower()
    return name.endswith(".exe") and "veyra" in name


def open_clip(exe: str, video: str) -> None:
    """Start Veyra with the clip. Veyra opens the file if it accepts paths; otherwise it just starts."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([exe, video], cwd=os.path.dirname(exe) or None, creationflags=flags, close_fds=True)


# ---------- picking up Veyra's export automatically ----------

VIDEO_EXTS = (".mp4", ".mkv", ".mov", ".m4v")


def default_watch_folders(clip_path: str, exe: str | None) -> list[str]:
    """Where Veyra's export usually lands: next to the clip, the user's video folders, Veyra's own folder."""
    home = os.path.expanduser("~")
    folders = [os.path.dirname(os.path.abspath(clip_path)), os.path.join(home, "Videos"),
               os.path.join(home, "Videos", "Veyra"), os.path.join(home, "Downloads"),
               os.path.join(home, "Documents", "Veyra"), os.path.join(home, "Desktop")]
    if exe:
        base = os.path.dirname(exe)
        folders += [base, os.path.join(base, "export"), os.path.join(base, "exports"), os.path.join(base, "output")]
    seen, unique = set(), []
    for f in folders:
        key = os.path.normcase(f)
        if key not in seen and os.path.isdir(f):
            seen.add(key)
            unique.append(f)
    return unique


class ExportWatcher:
    """Finds the first new video file that appears after `since` and has stopped growing."""

    def __init__(self, folders: list[str], since: float, exclude: str = ""):
        self.folders = folders
        self.since = since
        self.exclude = os.path.normcase(os.path.abspath(exclude)) if exclude else ""
        self._last_sizes: dict[str, int] = {}

    def _candidates(self) -> list[tuple[float, str]]:
        found = []
        for folder in self.folders:
            try:
                names = os.listdir(folder)
            except OSError:
                continue
            for name in names:
                if not name.lower().endswith(VIDEO_EXTS) or name.startswith("."):
                    continue
                if re.fullmatch(r"output\d*(-normal\d*)?\.mp4", name.lower()):  # CrispClip's own exports
                    continue
                path = os.path.join(folder, name)
                if os.path.normcase(os.path.abspath(path)) == self.exclude:
                    continue
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                if st.st_mtime >= self.since - 1 and st.st_size > 0:
                    found.append((st.st_mtime, path))
        return sorted(found, reverse=True)

    def poll(self) -> str | None:
        """Call every few seconds. Returns the finished export, or None while waiting."""
        for _, path in self._candidates():
            size = os.path.getsize(path)
            stable = self._last_sizes.get(path) == size
            self._last_sizes[path] = size
            if stable:
                try:
                    with open(path, "rb") as f:  # Windows refuses while Veyra is still writing
                        f.read(1)
                except OSError:
                    continue
                return path
        return None
