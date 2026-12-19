"""Talk to the order sheet (a free Google Apps Script web app). See server/SETUP.md.

Public calls: submit an order, check an order's status. Admin calls (Key Maker only, with the
admin token): list orders, deliver a key, reject an order.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.request

from .. import VERSION

MAX_SCREENSHOT_BYTES = 5 * 1024 * 1024


class OrderError(RuntimeError):
    pass


def _call(url: str, payload: dict, timeout: float = 25.0) -> dict:
    body = json.dumps(payload).encode("utf-8")
    # text/plain keeps Apps Script happy; it follows with a redirect that urllib handles.
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "text/plain;charset=utf-8", "User-Agent": f"CrispClip/{VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise OrderError("Couldn't reach the order server. Check your internet connection and try again.") from exc
    if not data.get("ok"):
        raise OrderError(data.get("error") or "The order server returned an error.")
    return data


def submit(url: str, *, name: str, email: str, phone: str, plan: str, amount_pkr: int, machine_id: str,
           transaction_id: str, current_expiry: str | None = None, screenshot_path: str | None = None) -> str:
    payload = {"action": "submit", "name": name.strip(), "email": email.strip(), "phone": phone.strip(),
               "plan": plan, "amount": amount_pkr, "machine_id": machine_id, "transaction_id": transaction_id.strip(),
               "current_expiry": current_expiry or "", "app_version": VERSION}
    if screenshot_path:
        size = os.path.getsize(screenshot_path)
        if size > MAX_SCREENSHOT_BYTES:
            raise OrderError("The screenshot is larger than 5 MB. Choose a smaller image.")
        with open(screenshot_path, "rb") as f:
            payload["screenshot"] = base64.b64encode(f.read()).decode("ascii")
        payload["screenshot_name"] = os.path.basename(screenshot_path)
    return _call(url, payload)["order_id"]


def transfer(url: str, *, name: str, email: str, old_key: str, old_key_id: str, plan: str,
             expires: str | None, machine_id: str) -> str:
    """Ask to move a license to this computer. Returns the order ID; the new key arrives like a purchase."""
    return _call(url, {"action": "transfer", "name": name.strip(), "email": email.strip(), "old_key": old_key,
                       "old_key_id": old_key_id, "plan": plan, "expires": expires or "", "machine_id": machine_id,
                       "app_version": VERSION})["order_id"]


def status(url: str, order_id: str, machine_id: str) -> dict:
    """Returns {"status": "pending"|"sent"|"rejected", "key": str|None, "note": str}."""
    data = _call(url, {"action": "status", "order_id": order_id, "machine_id": machine_id})
    return {"status": data.get("status", "pending"), "key": data.get("key") or None, "note": data.get("note", "")}


# --- admin (Key Maker) ---

def list_orders(url: str, token: str, include_done: bool = False) -> list[dict]:
    return _call(url, {"action": "list", "token": token, "include_done": include_done}).get("orders", [])


def deliver(url: str, token: str, order_id: str, key: str, key_id: str, expires: str) -> None:
    _call(url, {"action": "deliver", "token": token, "order_id": order_id, "key": key, "key_id": key_id,
                "expires": expires})


def reject(url: str, token: str, order_id: str, note: str) -> None:
    _call(url, {"action": "reject", "token": token, "order_id": order_id, "note": note})
