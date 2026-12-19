"""License keys: a small signed record (plan, dates, computer), checked offline with a public key.

Only the Key Maker holds the private key, so keys can't be forged; the signature also makes
any edit to a key detectable.
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import struct
from dataclasses import dataclass
from datetime import date, timedelta

from . import ed25519

VERSION = 1
EPOCH = date(2026, 1, 1)
PLANS = {1: "monthly", 2: "lifetime"}
PLAN_CODES = {v: k for k, v in PLANS.items()}
PAYLOAD = struct.Struct(">BB4sHH8s")  # version, plan, key id, issued day, expiry day (0 = never), machine
PREFIX = "CRISP"


class KeyError_(ValueError):
    """A key that is malformed, forged, for another computer, or otherwise unusable."""


@dataclass(frozen=True)
class License:
    plan: str
    key_id: str
    issued: date
    expires: date | None
    machine_tag: bytes

    def is_expired(self, today: date) -> bool:
        return self.expires is not None and today > self.expires


def machine_tag(machine_id: str) -> bytes:
    return hashlib.sha256(("crispclip-key-v1:" + machine_id).encode("utf-8")).digest()[:8]


def _days(d: date) -> int:
    return (d - EPOCH).days


def _date(n: int) -> date:
    return EPOCH + timedelta(days=n)


def format_key(raw: bytes) -> str:
    text = base64.b32encode(raw).decode("ascii").rstrip("=")
    groups = [text[i:i + 6] for i in range(0, len(text), 6)]
    return PREFIX + "-" + "-".join(groups)


def parse_key_text(text: str) -> bytes:
    cleaned = re.sub(r"[^A-Za-z2-7]", "", text or "").upper()
    if cleaned.startswith(PREFIX):
        cleaned = cleaned[len(PREFIX):]
    try:
        return base64.b32decode(cleaned + "=" * (-len(cleaned) % 8))
    except Exception as exc:  # noqa: BLE001
        raise KeyError_("That doesn't look like a CrispClip key. Copy the whole key from the email.") from exc


def make_key(private_key, machine_id: str, plan: str, issued: date,
             expires: date | None, key_id: bytes | None = None) -> tuple[str, str]:
    """Return (key text, key id). Key Maker only: `private_key` is a cryptography Ed25519PrivateKey."""
    key_id = key_id or os.urandom(4)
    payload = PAYLOAD.pack(VERSION, PLAN_CODES[plan], key_id, _days(issued),
                           _days(expires) if expires else 0, machine_tag(machine_id))
    return format_key(payload + private_key.sign(payload)), "K-" + key_id.hex().upper()


def _raw_public(public_key) -> bytes:
    if isinstance(public_key, (bytes, bytearray)):
        return bytes(public_key)
    from cryptography.hazmat.primitives import serialization  # only when a cryptography key is passed
    return public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def inspect_key(text: str, public_key) -> License:
    """Check the signature and read the key, whichever computer it was made for."""
    raw = parse_key_text(text)
    if len(raw) != PAYLOAD.size + 64:
        raise KeyError_("That key is incomplete. Copy the whole key from the email.")
    payload, signature = raw[:PAYLOAD.size], raw[PAYLOAD.size:]
    if not ed25519.verify(_raw_public(public_key), payload, signature):
        raise KeyError_("That key isn't valid. Check you copied all of it.")
    version, plan_code, key_id, issued, expires, tag = PAYLOAD.unpack(payload)
    if version != VERSION or plan_code not in PLANS:
        raise KeyError_("This key is for a different version of CrispClip.")
    return License(PLANS[plan_code], "K-" + key_id.hex().upper(), _date(issued),
                   _date(expires) if expires else None, tag)


class OtherComputerKey(KeyError_):
    """A genuine key made for another computer (it can be moved here)."""

    def __init__(self, lic: License):
        super().__init__("This key was made for a different computer. Each key works on the computer whose "
                         "Machine ID was sent with the order.")
        self.license = lic


def read_key(text: str, public_key, machine_id: str) -> License:
    lic = inspect_key(text, public_key)
    if lic.machine_tag != machine_tag(machine_id):
        raise OtherComputerKey(lic)
    return lic


def public_key_from_b64(text: str) -> bytes:
    raw = base64.b64decode(text)
    if len(raw) != 32:
        raise ValueError("The public key must be 32 bytes.")
    return raw
