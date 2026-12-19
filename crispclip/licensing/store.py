"""Saved license state (trial count, key, clock, pending order), kept in several places.

Each copy is tied to this computer and sealed with an HMAC, so editing a copy is detected and
deleting one copy (or reinstalling the app) doesn't reset the free-export count: the highest
count found in any copy wins.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import sys

SEAL = b"crispclip-state-v1|7f3c9a1e"
IS_WINDOWS = os.name == "nt"
FROZEN = bool(getattr(sys, "frozen", False))  # the packaged app
REG_PATH = r"Software\FastAli\CrispClip"


def default_paths() -> list[str]:
    override = None if FROZEN else os.environ.get("CRISPCLIP_STATE_DIRS")  # tests only
    if override:
        return [os.path.join(d, "license.dat") for d in override.split(os.pathsep) if d]
    home = os.path.expanduser("~")
    if IS_WINDOWS:
        appdata = os.environ.get("APPDATA", os.path.join(home, "AppData", "Roaming"))
        local = os.environ.get("LOCALAPPDATA", os.path.join(home, "AppData", "Local"))
        return [os.path.join(appdata, "CrispClip", "license.dat"),
                os.path.join(local, "FastAli", "cc.dat")]
    if sys.platform == "darwin":
        return [os.path.join(home, "Library", "Application Support", "CrispClip", "license.dat"),
                os.path.join(home, "Library", "Preferences", ".com.fastali.cc.dat"),
                os.path.join(home, ".local", "share", ".fastali-cc.dat")]
    return [os.path.join(home, ".config", "crispclip", "license.dat"),
            os.path.join(home, ".local", "share", ".fastali-cc.dat")]


class Store:
    def __init__(self, machine_id: str, paths: list[str] | None = None, use_registry: bool | None = None):
        self.key = hashlib.sha256(SEAL + machine_id.encode("utf-8")).digest()
        self.paths = paths or default_paths()
        self.use_registry = IS_WINDOWS and (FROZEN or not os.environ.get("CRISPCLIP_STATE_DIRS")) if use_registry is None \
            else use_registry

    # --- sealing ---
    def _seal(self, data: dict) -> str:
        body = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
        mac = hmac.new(self.key, body, hashlib.sha256).hexdigest()
        return base64.b64encode(json.dumps({"b": body.decode("utf-8"), "m": mac}).encode("utf-8")).decode("ascii")

    def _open(self, blob: str) -> dict | None:
        """Return the data, None for a missing copy, or {"tampered": True} for an edited one."""
        try:
            outer = json.loads(base64.b64decode(blob))
            body = outer["b"].encode("utf-8")
            if not hmac.compare_digest(hmac.new(self.key, body, hashlib.sha256).hexdigest(), outer["m"]):
                return {"tampered": True}
            return json.loads(body)
        except Exception:  # noqa: BLE001 - unreadable copy counts as tampered
            return {"tampered": True}

    # --- copies ---
    def _read_all(self) -> list[dict]:
        copies = []
        for path in self.paths:
            try:
                with open(path, encoding="utf-8") as f:
                    copies.append(self._open(f.read().strip()))
            except OSError:
                pass
        if self.use_registry:
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as k:
                    copies.append(self._open(winreg.QueryValueEx(k, "s")[0]))
            except OSError:
                pass
        return [c for c in copies if c is not None]

    def load(self) -> dict:
        copies = self._read_all()
        state = {"trial_used": 0, "last_seen": 0.0, "key": None, "activated_at": 0.0, "revoked": [], "moved": [],
                 "revoked_checked": 0.0, "pending_order": None, "trial_unsynced": 0, "tampered": False}
        best_key_time = -1.0
        for c in copies:
            if c.get("tampered"):
                state["tampered"] = True
                continue
            state["trial_used"] = max(state["trial_used"], int(c.get("trial_used", 0)))
            state["trial_unsynced"] = max(state["trial_unsynced"], int(c.get("trial_unsynced", 0)))
            state["last_seen"] = max(state["last_seen"], float(c.get("last_seen", 0.0)))
            if c.get("key") and float(c.get("activated_at", 0.0)) > best_key_time:
                best_key_time = float(c.get("activated_at", 0.0))
                state["key"], state["activated_at"] = c["key"], best_key_time
            if float(c.get("revoked_checked", 0.0)) >= state["revoked_checked"]:
                state["revoked_checked"] = float(c.get("revoked_checked", 0.0))
                state["revoked"] = list(c.get("revoked", []))
                state["moved"] = list(c.get("moved", []))
            if c.get("pending_order"):
                state["pending_order"] = c["pending_order"]
        return state

    def save(self, state: dict) -> None:
        data = {k: v for k, v in state.items() if k != "tampered"}
        blob = self._seal(data)
        for path in self.paths:
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                tmp = path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(blob)
                os.replace(tmp, path)
            except OSError:
                pass
        if self.use_registry:
            try:
                import winreg
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH) as k:
                    winreg.SetValueEx(k, "s", 0, winreg.REG_SZ, blob)
            except OSError:
                pass
