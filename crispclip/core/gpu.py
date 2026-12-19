"""Find this computer's graphics card and what NVIDIA DLSS level it supports.

DLSS runs inside games on NVIDIA RTX cards: DLSS 5 needs an RTX 50 series card, older DLSS
versions work on RTX 20 to 40. Macs and non-NVIDIA PCs don't support DLSS at all.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache

NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


@dataclass(frozen=True)
class GraphicsInfo:
    names: tuple[str, ...]
    rtx_series: int | None  # 20, 30, 40, 50 for NVIDIA RTX cards

    @property
    def primary(self) -> str:
        if self.rtx_series:
            return next(n for n in self.names if _rtx_series(n) == self.rtx_series)
        return self.names[0] if self.names else "Unknown graphics"

    @property
    def dlss5(self) -> bool:
        return bool(self.rtx_series and self.rtx_series >= 50)

    @property
    def dlss(self) -> bool:
        return self.rtx_series is not None

    @property
    def dlss_short(self) -> str:
        if self.dlss5:
            return "DLSS 5 supported"
        if self.dlss:
            return f"Up to DLSS 4 (RTX {self.rtx_series} series)"
        return "Not available (needs NVIDIA RTX)"

    @property
    def dlss_text(self) -> str:
        if self.dlss5:
            return "Supports DLSS 5 in games that have it"
        if self.dlss:
            return "Supports DLSS up to version 4 in games (DLSS 5 needs an RTX 50 series card)"
        return "No DLSS: it needs an NVIDIA RTX graphics card"


def _rtx_series(name: str) -> int | None:
    m = re.search(r"RTX\s*(\d)0\d{2}", name, re.IGNORECASE)
    if not m:
        return None
    series = int(m.group(1)) * 10
    return series if series >= 20 else None


def _run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=15, encoding="utf-8",
                              errors="replace", creationflags=NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _gpu_names() -> list[str]:
    if sys.platform == "darwin":
        try:
            data = json.loads(_run(["system_profiler", "SPDisplaysDataType", "-json"]) or "{}")
            return [d.get("sppci_model", "") for d in data.get("SPDisplaysDataType", []) if d.get("sppci_model")]
        except ValueError:
            return []
    if os.name == "nt":
        names = [n.strip() for n in _run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"]).splitlines()
                 if n.strip()]
        out = _run(["powershell", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name"])
        names += [n.strip() for n in out.splitlines() if n.strip() and n.strip() not in names]
        return names
    out = _run(["lspci"])
    return [line.split(": ", 1)[-1] for line in out.splitlines() if "VGA" in line or "3D controller" in line]


def classify(names: list[str]) -> GraphicsInfo:
    series = [s for s in (_rtx_series(n) for n in names) if s]
    return GraphicsInfo(tuple(names), max(series) if series else None)


@lru_cache(maxsize=None)
def graphics() -> GraphicsInfo:
    return classify(_gpu_names())
