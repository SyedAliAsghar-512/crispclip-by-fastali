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


def search_roots(env=os.environ) -> list[str]:
    """Where Veyra's installer (%LOCALAPPDATA%\\Programs\\Veyra (NVIDIA)) and unzipped portable copies end up."""
    home = os.path.expanduser("~")
    local = env.get("LOCALAPPDATA", os.path.join(home, "AppData", "Local"))
    roots = [os.path.join(local, "Programs"), local, env.get("ProgramFiles", ""), env.get("ProgramFiles(x86)", ""),
             os.path.join(home, "Downloads"), os.path.join(home, "Desktop"), os.path.join(home, "Documents"), home,
             "C:\\", "D:\\"]
    return [r for r in dict.fromkeys(roots) if r]


def _exe_in(folder: str, depth: int = 2) -> list[str]:
    """Veyra.exe in a folder or a couple of levels below it (portable ZIPs often add a folder)."""
    found = [os.path.join(folder, exe) for exe in EXE_NAMES if os.path.isfile(os.path.join(folder, exe))]
    if found or depth <= 0:
        return found
    try:
        subs = [e.path for e in os.scandir(folder) if e.is_dir() and not e.name.startswith(".")]
    except OSError:
        return []
    for sub in subs[:40]:
        found += _exe_in(sub, depth - 1)
    return found


def _scan(roots: list[str]) -> list[str]:
    hits = []
    for root in roots:
        try:
            entries = [e for e in os.scandir(root) if e.is_dir() and e.name.lower().startswith("veyra")]
        except OSError:
            continue
        for e in entries:
            hits += _exe_in(e.path)
    return hits


def _registry() -> list[str]:
    """Veyra as listed in Windows' installed apps (its installer registers Veyra.Win64.NVIDIA / .AMD)."""
    if os.name != "nt":
        return []
    import winreg
    hits = []
    places = [(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
              (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
              (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall")]
    for hive, path in places:
        try:
            with winreg.OpenKey(hive, path) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    name = winreg.EnumKey(key, i)
                    try:
                        with winreg.OpenKey(key, name) as app:
                            def value(v):
                                try:
                                    return str(winreg.QueryValueEx(app, v)[0])
                                except OSError:
                                    return ""
                            if not (name.lower().startswith("veyra") or value("DisplayName").lower().startswith("veyra")):
                                continue
                            location = value("InstallLocation").strip().strip('"')
                            icon = value("DisplayIcon").split(",")[0].strip().strip('"')
                            if location:
                                hits += _exe_in(location, 0)
                            if icon.lower().endswith(".exe") and looks_like_veyra(icon) and os.path.isfile(icon):
                                hits.append(icon)
                    except OSError:
                        continue
        except OSError:
            continue
    return hits


def _rank(path: str) -> tuple:
    parts = path.replace("\\", "/").lower().split("/")
    own = "/".join(x for x in parts if x.startswith("veyra"))  # Veyra's own folders, not unrelated parents
    return (0 if "nvidia" in own else 1, 0 if "programs" in parts else 1, len(path))  # the NVIDIA build first


def candidates(roots: list[str] | None = None) -> list[str]:
    hits = _registry() + _scan(roots if roots is not None else search_roots())
    unique = list(dict.fromkeys(os.path.normpath(h) for h in hits if os.path.isfile(h)))
    return sorted(unique, key=_rank)


def find(saved_path: str | None = None, roots: list[str] | None = None) -> str | None:
    """The user's chosen Veyra.exe if it still exists, else wherever Veyra is installed, else None."""
    if saved_path and os.path.isfile(saved_path):
        return saved_path
    found = candidates(roots)
    return found[0] if found else None


def locate_start_folder(env=os.environ) -> str:
    """Where the Locate Veyra window opens: Veyra's install folder if it's there."""
    programs = os.path.join(env.get("LOCALAPPDATA", ""), "Programs")
    for name in ("Veyra (NVIDIA)", "Veyra (AMD)"):
        if os.path.isdir(os.path.join(programs, name)):
            return os.path.join(programs, name)
    return programs if os.path.isdir(programs) else os.path.expanduser("~")


def looks_like_veyra(path: str) -> bool:
    name = os.path.basename(path).lower()
    return name.endswith(".exe") and "veyra" in name


def open_clip(exe: str, video: str) -> None:
    """Start Veyra on its Professional page with the clip open (Veyra 2.x: `--page pro <file>`)."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([exe, "--page", "pro", video], cwd=os.path.dirname(exe) or None, creationflags=flags,
                     close_fds=True)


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
