"""The private signing key, the issued-keys log and Key Maker settings, all kept on the owner's computer."""

from __future__ import annotations

import base64
import csv
import json
import os
import sys
from datetime import date, datetime

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from crispclip.licensing import keys
from crispclip.licensing.machine import normalize


def data_dir() -> str:
    override = os.environ.get("CRISPCLIP_KEYMAKER_DIR")  # tests only
    if override:
        return override
    home = os.path.expanduser("~")
    if os.name == "nt":
        return os.path.join(os.environ.get("APPDATA", home), "CrispClip Key Maker")
    if sys.platform == "darwin":
        return os.path.join(home, "Library", "Application Support", "CrispClip Key Maker")
    return os.path.join(home, ".config", "crispclip-keymaker")


def key_path() -> str:
    return os.path.join(data_dir(), "signing_key.pem")


def load_or_create() -> Ed25519PrivateKey:
    path = key_path()
    if os.path.isfile(path):
        with open(path, "rb") as f:
            return serialization.load_pem_private_key(f.read(), password=None)
    os.makedirs(data_dir(), exist_ok=True)
    private = Ed25519PrivateKey.generate()
    pem = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(pem)
    return private


def public_key_b64(private: Ed25519PrivateKey) -> str:
    raw = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode("ascii")


def export_backup(dest: str) -> None:
    with open(key_path(), "rb") as src, open(dest, "wb") as out:
        out.write(src.read())
    os.chmod(dest, 0o600)


# --- settings ---

def settings_path() -> str:
    return os.path.join(data_dir(), "settings.json")


def load_settings() -> dict:
    try:
        with open(settings_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"orders_url": "", "admin_token": "", "site_repo": ""}


def save_settings(settings: dict) -> None:
    os.makedirs(data_dir(), exist_ok=True)
    fd = os.open(settings_path(), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)


# --- issuing and the log ---

LOG_FIELDS = ["issued_at", "key_id", "plan", "expires", "machine_id", "name", "email", "order_id", "status"]


def log_path() -> str:
    return os.path.join(data_dir(), "issued_keys.csv")


def issue(private: Ed25519PrivateKey, machine_id: str, plan: str, expires: date | None, *,
          name: str = "", email: str = "", order_id: str = "") -> tuple[str, str]:
    machine_id = normalize(machine_id)
    key, key_id = keys.make_key(private, machine_id, plan, date.today(), expires if plan == "monthly" else None)
    new_file = not os.path.isfile(log_path())
    os.makedirs(data_dir(), exist_ok=True)
    with open(log_path(), "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        if new_file:
            writer.writeheader()
        writer.writerow({"issued_at": datetime.now().isoformat(timespec="seconds"), "key_id": key_id, "plan": plan,
                         "expires": expires.isoformat() if expires and plan == "monthly" else "never",
                         "machine_id": machine_id, "name": name, "email": email, "order_id": order_id,
                         "status": "active"})
    return key, key_id


def read_log() -> list[dict]:
    try:
        with open(log_path(), newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def mark_cancelled(key_id: str) -> None:
    rows = read_log()
    for row in rows:
        if row["key_id"] == key_id:
            row["status"] = "cancelled"
    with open(log_path(), "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def add_to_revoked_file(site_repo: str, key_id: str) -> str:
    """Add a key ID to docs/revoked.json in the website repo. Returns the file path (publish = git push)."""
    path = os.path.join(site_repo, "docs", "revoked.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {"revoked": []}
    ids = set(data.get("revoked", []))
    ids.add(key_id)
    data = {"updated": datetime.now().isoformat(timespec="seconds"), "revoked": sorted(ids)}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    return path
