"""The private signing key, the issued-keys log and Key Maker settings, all kept on the owner's computer."""

from __future__ import annotations

import base64
import csv
import json
import os
import shutil
import subprocess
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

LOG_FIELDS = ["issued_at", "key_id", "plan", "expires", "machine_id", "name", "email", "order_id", "status",
              "replaces"]
SITE_REPO = "SyedAliAsghar-512/crispclip"  # the website, where docs/revoked.json is served from


def log_path() -> str:
    return os.path.join(data_dir(), "issued_keys.csv")


def issue(private: Ed25519PrivateKey, machine_id: str, plan: str, expires: date | None, *,
          name: str = "", email: str = "", order_id: str = "", replaces: str = "") -> tuple[str, str]:
    machine_id = normalize(machine_id)
    key, key_id = keys.make_key(private, machine_id, plan, date.today(), expires if plan == "monthly" else None)
    rows = read_log()
    rows.append({"issued_at": datetime.now().isoformat(timespec="seconds"), "key_id": key_id, "plan": plan,
                 "expires": expires.isoformat() if expires and plan == "monthly" else "never",
                 "machine_id": machine_id, "name": name, "email": email, "order_id": order_id,
                 "status": "active", "replaces": replaces})
    _write_log(rows)
    return key, key_id


def _write_log(rows: list[dict]) -> None:
    os.makedirs(data_dir(), exist_ok=True)
    tmp = log_path() + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=LOG_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows([{k: row.get(k) or "" for k in LOG_FIELDS} for row in rows])
    os.replace(tmp, log_path())


def find_issued(key_id: str) -> dict | None:
    return next((r for r in read_log() if r.get("key_id") == key_id), None)


def move_count(key_id: str) -> int:
    """How many times this license has already been moved (follows the chain of replaced keys)."""
    by_id = {r["key_id"]: r for r in read_log()}
    count, seen = 0, set()
    row = by_id.get(key_id)
    while row and row.get("replaces") and row["replaces"] not in seen:
        seen.add(row["replaces"])
        count += 1
        row = by_id.get(row["replaces"])
    return count


def read_log() -> list[dict]:
    try:
        with open(log_path(), newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def mark_status(key_id: str, status: str) -> None:
    rows = read_log()
    for row in rows:
        if row["key_id"] == key_id:
            row["status"] = status
    _write_log(rows)


def mark_cancelled(key_id: str) -> None:
    mark_status(key_id, "cancelled")


def _gh() -> str | None:
    """The GitHub command-line tool, also where a Finder-launched app's PATH doesn't reach."""
    found = shutil.which("gh")
    if found:
        return found
    home = os.path.expanduser("~")
    for path in (os.path.join(home, ".local", "bin", "gh"), "/opt/homebrew/bin/gh", "/usr/local/bin/gh",
                 r"C:\Program Files\GitHub CLI\gh.exe"):
        if os.path.isfile(path):
            return path
    return None


def _merge_revoked(data: dict, revoked_add: str | None, moved_add: str | None) -> dict:
    revoked, moved = set(data.get("revoked", [])), set(data.get("moved", []))
    if revoked_add:
        revoked.add(revoked_add)
    if moved_add:
        moved.add(moved_add)
    return {"updated": datetime.now().isoformat(timespec="seconds"), "revoked": sorted(revoked),
            "moved": sorted(moved)}


def publish_revoked(revoked_add: str | None = None, moved_add: str | None = None, site_repo: str = "") -> str:
    """Add a cancelled or moved key to the website's docs/revoked.json. Returns a sentence for the owner.

    Publishes through the GitHub CLI (signed in as the website's owner). Without it, writes the file in the
    website folder from Settings, to be published by hand.
    """
    gh = _gh()
    api = f"repos/{SITE_REPO}/contents/docs/revoked.json"
    if gh:
        try:
            got = subprocess.run([gh, "api", api], capture_output=True, text=True, timeout=30)
            if got.returncode == 0:
                current = json.loads(got.stdout)
                data = json.loads(base64.b64decode(current["content"]).decode("utf-8"))
                new = _merge_revoked(data, revoked_add, moved_add)
                body = base64.b64encode((json.dumps(new, indent=2) + "\n").encode("utf-8")).decode("ascii")
                what = moved_add or revoked_add
                put = subprocess.run([gh, "api", "-X", "PUT", api, "-f", f"message=Key Maker: {what}",
                                      "-f", f"content={body}", "-f", f"sha={current['sha']}"],
                                     capture_output=True, text=True, timeout=30)
                if put.returncode == 0:
                    return "Published to the website. Apps pick it up within a day when online."
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            pass
    if site_repo and os.path.isdir(os.path.join(site_repo, "docs")):
        path = os.path.join(site_repo, "docs", "revoked.json")
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(_merge_revoked(data, revoked_add, moved_add), f, indent=2)
            f.write("\n")
        return f"Saved in {path}. Publish the website to apply it."
    return ("Couldn't publish it: install the GitHub CLI (gh) and sign in, or set the website folder in "
            "Settings.")


def add_to_revoked_file(site_repo: str, key_id: str) -> str:
    """Add a key ID to docs/revoked.json in a local website folder. Returns the file path."""
    path = os.path.join(site_repo, "docs", "revoked.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(_merge_revoked(data, key_id, None), f, indent=2)
        f.write("\n")
    return path
