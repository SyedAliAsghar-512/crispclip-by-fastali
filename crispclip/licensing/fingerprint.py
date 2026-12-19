"""Anonymous hardware IDs used to count free exports on the order server.

Several IDs are sent (hashed with a salt, never the raw values), so changing one of them, deleting the app's
files or reinstalling doesn't give a computer new free exports.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import uuid
from functools import lru_cache

from .machine import machine_id

SALT = "crispclip-trial-v1:"
JUNK = re.compile(r"^(0+|f+|none|null|default string|to be filled by o\.e\.m\.|system serial number|"
                  r"not applicable|not specified|0123456789|123456789|[-0]+|[-f]+)$", re.I)
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _run(cmd: list[str], timeout: float = 8) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _raw_values() -> list[str]:
    values: list[str] = []
    if sys.platform == "darwin":
        out = _run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"])
        for name in ("IOPlatformUUID", "IOPlatformSerialNumber"):
            m = re.search(rf'"{name}"\s*=\s*"([^"]+)"', out)
            if m:
                values.append(name + ":" + m.group(1))
    elif os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                                winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                values.append("MachineGuid:" + str(winreg.QueryValueEx(key, "MachineGuid")[0]))
        except OSError:
            pass
        script = ("$p=Get-CimInstance Win32_ComputerSystemProduct; $b=Get-CimInstance Win32_BaseBoard; "
                  "$s=Get-CimInstance Win32_BIOS; $d=Get-CimInstance Win32_DiskDrive | Select-Object -First 1; "
                  "'uuid=' + $p.UUID; 'board=' + $b.SerialNumber; 'bios=' + $s.SerialNumber; 'disk=' + $d.SerialNumber")
        out = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout=15)
        for line in out.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                values.append(k.strip() + ":" + v.strip())
    else:
        for path in ("/etc/machine-id", "/sys/class/dmi/id/product_uuid", "/sys/class/dmi/id/board_serial"):
            try:
                with open(path, encoding="utf-8") as f:
                    values.append(os.path.basename(path) + ":" + f.read().strip())
            except OSError:
                pass
    node = uuid.getnode()
    if not (node >> 40) & 1:  # a real network card address, not a random one
        values.append(f"mac:{node:012x}")
    return [v for v in values if v.split(":", 1)[1].strip() and not JUNK.match(v.split(":", 1)[1].strip())]


@lru_cache(maxsize=None)
def hardware_ids() -> tuple[str, ...]:
    ids = [machine_id().replace("-", "")]
    for value in _raw_values():
        ids.append(hashlib.sha256((SALT + value.lower()).encode("utf-8")).hexdigest()[:20].upper())
    return tuple(dict.fromkeys(ids))  # unique, in order
