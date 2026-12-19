"""Free exports, counted per computer on the order server (see server/Code.gs, action "trial")."""

from __future__ import annotations

import json
import urllib.request

from .. import VERSION


class TrialServerError(RuntimeError):
    """The order server couldn't be reached or answered with an error."""


class TrialNotSupported(RuntimeError):
    """The order server is an older version without free-export counting."""


def call(url: str, ids: tuple[str, ...] | list[str], use: bool, timeout: float = 20) -> dict:
    """Returns {"used", "left", "allowed", "limit"}. use=True records one finished export."""
    body = json.dumps({"action": "trial", "ids": list(ids), "use": bool(use), "app_version": VERSION}).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "text/plain;charset=utf-8", "User-Agent": f"CrispClip/{VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise TrialServerError("Free exports need an internet connection. Connect and try again, or buy a "
                               "license (licensed exports work offline).") from exc
    if not data.get("ok"):
        if "Unknown action" in str(data.get("error", "")):
            raise TrialNotSupported()
        raise TrialServerError(str(data.get("error") or "The license server returned an error."))
    return {"used": int(data.get("used", 0)), "left": int(data.get("left", 0)),
            "allowed": bool(data.get("allowed")), "limit": int(data.get("limit", 3))}
