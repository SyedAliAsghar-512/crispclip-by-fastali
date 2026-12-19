"""What the Key Maker does with an order: approve (make and email a key) or reject."""

from __future__ import annotations

from datetime import date

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from crispclip.licensing import orders
from crispclip.licensing.manager import monthly_expiry

from . import signing


def expiry_for(order: dict, today: date | None = None) -> date | None:
    if order.get("plan") != "monthly":
        return None
    today = today or date.today()
    current = None
    text = str(order.get("current_expiry") or "")[:10]
    if text:
        try:
            current = date.fromisoformat(text)
        except ValueError:
            current = None
    return monthly_expiry(current, today)


def approve(order: dict, private: Ed25519PrivateKey, url: str, token: str,
            today: date | None = None) -> tuple[str, str, date | None]:
    """Make the key, log it, and have the order sheet email it to the buyer."""
    expires = expiry_for(order, today)
    key, key_id = signing.issue(private, order["machine_id"], order["plan"], expires,
                                name=order.get("name", ""), email=order.get("email", ""),
                                order_id=order.get("order_id", ""))
    orders.deliver(url, token, order["order_id"], key, key_id, expires.isoformat() if expires else "never")
    return key, key_id, expires


def reject(order_id: str, note: str, url: str, token: str) -> None:
    orders.reject(url, token, order_id, note)
