"""What the Key Maker does with an order: approve (make and email a key), move a license, or reject."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from crispclip.licensing import config, keys, orders
from crispclip.licensing.manager import monthly_expiry

from . import signing

MAX_MOVES = 3  # a license can be moved this many times before Key Maker asks you to check it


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


@dataclass
class MoveCheck:
    license: keys.License | None = None
    old: dict | None = None  # the old key's row in the issued-keys list
    problems: list[str] = field(default_factory=list)  # block approval
    warnings: list[str] = field(default_factory=list)  # shown, owner decides
    moves: int = 0

    @property
    def ok(self) -> bool:
        return self.license is not None and not self.problems


def check_move(order: dict, public_key: bytes | None = None, today: date | None = None) -> MoveCheck:
    """Everything Key Maker shows before moving a license to a new computer."""
    check = MoveCheck()
    public_key = public_key or keys.public_key_from_b64(config.load()["public_key"])
    try:
        lic = keys.inspect_key(order.get("old_key", ""), public_key)
    except keys.KeyError_:
        check.problems.append("The old key isn't a genuine CrispClip key.")
        return check
    check.license = lic
    if str(order.get("transaction_id", "")).replace("Move ", "").strip() not in ("", lic.key_id):
        check.problems.append("The key ID in the request doesn't match the key.")
    if lic.plan != order.get("plan"):
        check.problems.append("The plan in the request doesn't match the key.")
    if lic.is_expired(today or date.today()):
        check.problems.append(f"This monthly license ended on {lic.expires:%d %b %Y}. They need to renew instead.")
    row = signing.find_issued(lic.key_id)
    check.old = row
    if row is None:
        check.warnings.append("This key isn't in your issued keys list on this computer.")
    else:
        if row.get("status") in ("moved", "cancelled"):
            check.problems.append(f"This key was already {row['status']}.")
        if row.get("email", "").strip().lower() != str(order.get("email", "")).strip().lower():
            check.warnings.append(f"The email differs from the one it was sold to ({row.get('email') or 'none'}).")
        if row.get("machine_id") == order.get("machine_id"):
            check.problems.append("The new Machine ID is the same computer.")
    check.moves = signing.move_count(lic.key_id)
    if check.moves >= MAX_MOVES:
        check.warnings.append(f"This license has already been moved {check.moves} times.")
    return check


def approve_move(order: dict, private: Ed25519PrivateKey, url: str, token: str, site_repo: str = "",
                 public_key: bytes | None = None) -> tuple[str, str, date | None, str]:
    """Make a key for the new computer (same plan and end date), email it, and retire the old key."""
    check = check_move(order, public_key)
    if not check.ok:
        raise ValueError(" ".join(check.problems) or "This move can't be approved.")
    lic = check.license
    key, key_id = signing.issue(private, order["machine_id"], lic.plan, lic.expires,
                                name=order.get("name", ""), email=order.get("email", ""),
                                order_id=order.get("order_id", ""), replaces=lic.key_id)
    orders.deliver(url, token, order["order_id"], key, key_id, lic.expires.isoformat() if lic.expires else "never")
    signing.mark_status(lic.key_id, "moved")
    note = signing.publish_revoked(moved_add=lic.key_id, site_repo=site_repo)
    return key, key_id, lic.expires, note


def reject(order_id: str, note: str, url: str, token: str) -> None:
    orders.reject(url, token, order_id, note)
