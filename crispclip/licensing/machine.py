"""A stable, anonymous ID for this computer, used to lock a license key to it."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import uuid
from functools import lru_cache

SALT = "crispclip-machine-v1:"


def _raw_id() -> str:
    if sys.platform == "darwin":
        try:
            out = subprocess.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], capture_output=True,
                                 text=True, timeout=10).stdout
            m = re.search(r'"IOPlatformUUID"\s*=\s*"([^"]+)"', out)
            if m:
                return m.group(1)
        except (OSError, subprocess.SubprocessError):
            pass
    elif os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                                winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                return str(winreg.QueryValueEx(key, "MachineGuid")[0])
        except OSError:
            pass
    else:
        for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            try:
                with open(path, encoding="utf-8") as f:
                    value = f.read().strip()
                    if value:
                        return value
            except OSError:
                pass
    return f"fallback-{uuid.getnode():012x}"


def normalize(machine_id: str) -> str:
    """Accept pasted IDs with spaces, dashes or lower case."""
    hexonly = re.sub(r"[^0-9A-Fa-f]", "", machine_id or "").upper()
    if len(hexonly) != 16:
        raise ValueError("A Machine ID has 16 letters and numbers, like AB12-CD34-EF56-7890.")
    return "-".join(hexonly[i:i + 4] for i in range(0, 16, 4))


@lru_cache(maxsize=None)
def machine_id() -> str:
    override = os.environ.get("CRISPCLIP_MACHINE_ID")  # tests only: ignored in the packaged app
    if override and not getattr(sys, "frozen", False):
        return normalize(override)
    digest = hashlib.sha256((SALT + _raw_id()).encode("utf-8")).hexdigest().upper()[:16]
    return normalize(digest)
