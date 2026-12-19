"""Download static FFmpeg + FFprobe (GPL builds with libx264) into ./bin for packaging.

Usage: python scripts/fetch_ffmpeg.py windows-x64 | macos-arm64 | macos-x64 [--force]

Skips the download when ./bin already holds a working FFmpeg with libx264.

Sources (both linked from ffmpeg.org/download.html):
  Windows: BtbN/FFmpeg-Builds GitHub releases (latest release-branch win64 GPL build)
  macOS:   Martin Riedl's static builds (ffmpeg.martin-riedl.de)
"""

import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import time
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin")
UA = {"User-Agent": "crispclip-build"}


def get(url: str, headers: dict | None = None) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=300) as resp:
        return resp.read(), resp.geturl()


def resolve(url: str) -> str:
    req = urllib.request.Request(url, headers=UA, method="HEAD")
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.geturl()


def extract(data: bytes, wanted: list[str]) -> None:
    os.makedirs(BIN, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for member in zf.namelist():
            base = os.path.basename(member)
            if base in wanted:
                target = os.path.join(BIN, base)
                with zf.open(member) as src, open(target, "wb") as dst:
                    dst.write(src.read())
                os.chmod(target, os.stat(target).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                print(f"  extracted {base}")


def windows() -> None:
    headers = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    data, _ = _with_retries(lambda: get("https://api.github.com/repos/BtbN/FFmpeg-Builds/releases/tags/latest", headers))
    assets = json.loads(data)["assets"]
    pattern = re.compile(r"^ffmpeg-n(\d+(?:\.\d+)*)-latest-win64-gpl-\1\.zip$")
    candidates = []
    for asset in assets:
        m = pattern.match(asset["name"])
        if m:
            candidates.append((tuple(int(x) for x in m.group(1).split(".")), asset))
    if not candidates:
        raise SystemExit("No release-branch win64 GPL build found at BtbN/FFmpeg-Builds")
    version, asset = max(candidates, key=lambda c: c[0])
    print(f"Windows FFmpeg {'.'.join(map(str, version))}: {asset['name']}")
    blob, _ = _with_retries(lambda: get(asset["browser_download_url"]))
    print(f"  sha256 {hashlib.sha256(blob).hexdigest()}")
    extract(blob, ["ffmpeg.exe", "ffprobe.exe"])


# Known-good builds to fall back on when the "latest" redirects are briefly unavailable.
PINNED_MAC = {
    "amd64": "https://ffmpeg.martin-riedl.de/download/macos/amd64/1795212433_9.1",
    "arm64": "https://ffmpeg.martin-riedl.de/download/macos/arm64/1795207104_9.1",
}


def _with_retries(fn, attempts: int = 4, wait: float = 15.0):
    last = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - network hiccups and brief 404s while files are re-published
            last = exc
            if i < attempts - 1:
                print(f"  attempt {i + 1} failed ({exc}); retrying in {wait:.0f}s")
                time.sleep(wait)
    raise last


def macos(arch: str) -> None:
    base = "https://ffmpeg.martin-riedl.de/redirect/latest/macos"
    sources = []
    for channel in ("release", "snapshot"):
        sources.append((channel, lambda c=channel: resolve(f"{base}/{arch}/{c}/ffprobe.zip").rsplit("/", 1)[0]))
    sources.append(("pinned 9.1", lambda: PINNED_MAC[arch]))
    for name, folder_of in sources:
        try:
            def fetch_both():
                folder = folder_of()
                return folder, get(folder + "/ffmpeg.zip")[0], get(folder + "/ffprobe.zip")[0]
            folder, ffmpeg_blob, probe_blob = _with_retries(fetch_both)
            break
        except Exception as exc:  # noqa: BLE001 - try the next source
            print(f"  {name} unavailable: {exc}")
    else:
        raise SystemExit("Could not download FFmpeg for macOS " + arch)
    print(f"macOS FFmpeg ({arch}) from {folder}")
    for name, blob in (("ffmpeg.zip", ffmpeg_blob), ("ffprobe.zip", probe_blob)):
        print(f"  {name} sha256 {hashlib.sha256(blob).hexdigest()}")
        extract(blob, ["ffmpeg", "ffprobe"])


def check() -> None:
    exe = ".exe" if os.name == "nt" else ""
    ffmpeg = os.path.join(BIN, "ffmpeg" + exe)
    ffprobe = os.path.join(BIN, "ffprobe" + exe)
    version = subprocess.run([ffmpeg, "-hide_banner", "-version"], capture_output=True, text=True).stdout.splitlines()[0]
    encoders = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    filters = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    subprocess.run([ffprobe, "-hide_banner", "-version"], capture_output=True, check=True)
    print(version)
    if "libx264" not in encoders:
        raise SystemExit("This FFmpeg build has no libx264 encoder")
    print("  libx264: yes  |  zscale (HDR to SDR): " + ("yes" if " zscale " in filters else "no"))


def already_present() -> bool:
    exe = ".exe" if os.name == "nt" else ""
    if not all(os.path.isfile(os.path.join(BIN, n + exe)) for n in ("ffmpeg", "ffprobe")):
        return False
    try:
        check()
        return True
    except (SystemExit, OSError, subprocess.SubprocessError, IndexError):
        return False


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else ""
    if "--force" not in sys.argv and already_present():
        print("FFmpeg already in ./bin and working; skipping download (use --force to replace it).")
        return
    if target == "windows-x64":
        windows()
    elif target == "macos-arm64":
        macos("arm64")
    elif target == "macos-x64":
        macos("amd64")
    else:
        raise SystemExit(__doc__)
    check()


if __name__ == "__main__":
    main()
