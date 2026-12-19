"""Check for a newer version, download it and start the installer.

The app first reads latest.json from the website (GitHub Pages: no rate limit), and falls back
to the GitHub Releases API. Neither request carries personal data. Downloads are checked against
the size and SHA-256 digest published for the release file.
"""

from __future__ import annotations

import hashlib
import json
import time
import os
import platform
import re
import subprocess
import sys
import threading
import urllib.request
from dataclasses import dataclass
from typing import Callable

from .. import VERSION

RELEASES_REPO = "SyedAliAsghar-512/crispclip"
LATEST_API = f"https://api.github.com/repos/{RELEASES_REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{RELEASES_REPO}/releases/latest"
WEBSITE = "https://syedaliasghar-512.github.io/crispclip/"
LATEST_JSON = WEBSITE + "latest.json"

ASSETS = {
    "windows": "CrispClip-Windows-Setup.exe",
    "mac-arm64": "CrispClip-macOS-Apple-Silicon.dmg",
    "mac-x64": "CrispClip-macOS-Intel.dmg",
}


class UpdateError(RuntimeError):
    pass


@dataclass
class UpdateInfo:
    version: str
    notes: str
    page_url: str
    asset_name: str | None
    asset_url: str | None
    asset_size: int
    asset_sha256: str | None
    required: bool = False  # the owner marked this release as a must-install update


def parse_version(text: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", text.split("-")[0])
    return tuple(int(n) for n in nums[:3]) + (0,) * (3 - min(3, len(nums)))


def is_newer(candidate: str, current: str = VERSION) -> bool:
    return parse_version(candidate) > parse_version(current)


def platform_key() -> str | None:
    if os.name == "nt":
        return "windows"
    if sys.platform == "darwin":
        apple_silicon = platform.machine() == "arm64"
        if not apple_silicon:  # an Intel build running under Rosetta still runs on Apple Silicon
            try:
                out = subprocess.run(["sysctl", "-n", "hw.optional.arm64"], capture_output=True, text=True, timeout=5)
                apple_silicon = out.stdout.strip() == "1"
            except (OSError, subprocess.SubprocessError):
                pass
        return "mac-arm64" if apple_silicon else "mac-x64"
    return None


def _from_website(timeout: float) -> UpdateInfo | None | bool:
    """Read latest.json. Returns UpdateInfo, None (up to date) or False (couldn't read it)."""
    url = f"{LATEST_JSON}?t={int(time.time() // 300)}"  # changes every 5 min: skips stale caches
    req = urllib.request.Request(url, headers={"User-Agent": f"CrispClip/{VERSION}", "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        version = str(data["version"])
    except Exception:  # noqa: BLE001 - fall back to the GitHub API
        return False
    if not is_newer(version):
        return None
    wanted = ASSETS.get(platform_key() or "")
    asset = (data.get("assets") or {}).get(wanted or "", {})
    return UpdateInfo(
        version=version.lstrip("v"),
        notes=str(data.get("notes") or "").strip(),
        page_url=str(data.get("page_url") or RELEASES_PAGE),
        asset_name=wanted if asset.get("url") else None,
        asset_url=asset.get("url"),
        asset_size=int(asset.get("size") or 0),
        asset_sha256=asset.get("sha256"),
        required=bool(data.get("required")) or (bool(data.get("min_version"))
                                                 and is_newer(str(data.get("min_version")))),
    )


def check(timeout: float = 8.0) -> UpdateInfo | None:
    """Return details of a newer release, or None when this version is current."""
    site = _from_website(timeout)
    if site is not False:
        return site
    req = urllib.request.Request(LATEST_API, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"CrispClip/{VERSION}",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - network problems are reported, never fatal
        raise UpdateError("Couldn't reach the update server. Check your internet connection.") from exc
    tag = data.get("tag_name") or ""
    if not tag or data.get("draft") or data.get("prerelease") or not is_newer(tag):
        return None
    wanted = ASSETS.get(platform_key() or "")
    asset = next((a for a in data.get("assets", []) if a.get("name") == wanted), None)
    digest = (asset or {}).get("digest") or ""
    return UpdateInfo(
        version=tag.lstrip("v"),
        notes=(data.get("body") or "").strip(),
        page_url=data.get("html_url") or RELEASES_PAGE,
        asset_name=wanted if asset else None,
        asset_url=asset.get("browser_download_url") if asset else None,
        asset_size=int(asset.get("size") or 0) if asset else 0,
        asset_sha256=digest.split(":", 1)[1] if digest.startswith("sha256:") else None,
    )


def download(info: UpdateInfo, dest_dir: str, on_progress: Callable[[float], None],
             cancel: threading.Event) -> str:
    if not info.asset_url or not info.asset_name:
        raise UpdateError("There's no download for this computer in the new release.")
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, info.asset_name)
    req = urllib.request.Request(info.asset_url, headers={"User-Agent": f"CrispClip/{VERSION}"})
    sha = hashlib.sha256()
    got = 0
    with urllib.request.urlopen(req, timeout=30) as resp, open(dest + ".part", "wb") as out:
        total = int(resp.headers.get("Content-Length") or info.asset_size or 0)
        while True:
            if cancel.is_set():
                out.close()
                os.remove(dest + ".part")
                raise UpdateError("Download cancelled.")
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            out.write(chunk)
            sha.update(chunk)
            got += len(chunk)
            if total:
                on_progress(got / total)
    if info.asset_size and got != info.asset_size:
        os.remove(dest + ".part")
        raise UpdateError("The download was incomplete. Please try again.")
    if info.asset_sha256 and sha.hexdigest() != info.asset_sha256.lower():
        os.remove(dest + ".part")
        raise UpdateError("The download didn't match the release checksum, so it wasn't opened.")
    os.replace(dest + ".part", dest)
    return dest


def start_installer(path: str) -> None:
    """Windows: run the installer silently; it closes and reopens CrispClip. Mac: open the disk image."""
    if os.name == "nt":
        subprocess.Popen([path, "/SILENT", "/SUPPRESSMSGBOXES", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"],
                         creationflags=subprocess.CREATE_NO_WINDOW)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        raise UpdateError("Automatic install isn't supported on this system.")
