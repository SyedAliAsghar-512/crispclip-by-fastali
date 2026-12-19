"""The license rules: 3 free exports per computer, then a Monthly or Lifetime key. Works offline."""

from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .. import VERSION
from . import config, keys
from .machine import machine_id as this_machine
from .store import Store

CLOCK_TOLERANCE_S = 2 * 24 * 3600
REVOKED_CHECK_INTERVAL_S = 24 * 3600
RENEW_WARNING_DAYS = 3


class LicenseError(ValueError):
    pass


@dataclass
class Status:
    kind: str  # trial | trial_over | active | expired | revoked | clock
    trial_left: int = 0
    plan: str | None = None
    expires: date | None = None
    key_id: str | None = None

    @property
    def can_export(self) -> bool:
        return self.kind == "active" or (self.kind == "trial" and self.trial_left > 0)

    @property
    def days_left(self) -> int | None:
        return None if not self.expires else (self.expires - date.today()).days

    @property
    def short_text(self) -> str:
        if self.kind == "active":
            if self.plan == "lifetime":
                return "Lifetime license"
            return f"Monthly license · until {self.expires:%d %b %Y}"
        if self.kind == "trial":
            return f"Free trial · {self.trial_left} of 3 exports left" if self.trial_left else "Free trial used"
        return {"trial_over": "Free trial used", "expired": "Monthly license expired",
                "revoked": "License cancelled", "clock": "Check your computer's date"}.get(self.kind, "")


class LicenseManager:
    def __init__(self, public_key_b64: str | None = None, store: Store | None = None,
                 machine_id: str | None = None, trial_exports: int | None = None, clock=time.time):
        cfg = config.load()
        self.machine_id = machine_id or this_machine()
        self.public_key = keys.public_key_from_b64(public_key_b64 or cfg["public_key"])
        self.store = store or Store(self.machine_id)
        self.trial_exports = cfg.get("trial_exports", 3) if trial_exports is None else trial_exports
        self.clock = clock

    # --- state ---
    def _state(self) -> dict:
        state = self.store.load()
        now = self.clock()
        if state["tampered"]:  # an edited copy can't be trusted to hold the real count
            state["trial_used"] = max(state["trial_used"], self.trial_exports)
        rollback = state["last_seen"] - now > CLOCK_TOLERANCE_S
        state["_rollback"] = rollback
        if not rollback and now > state["last_seen"]:
            state["last_seen"] = now
            self.store.save(state)
        return state

    def status(self) -> Status:
        state = self._state()
        today = datetime.fromtimestamp(self.clock()).date()
        if state["key"]:
            try:
                lic = keys.read_key(state["key"], self.public_key, self.machine_id)
            except keys.KeyError_:
                lic = None
            if lic:
                if lic.key_id in state["revoked"]:
                    return Status("revoked", plan=lic.plan, key_id=lic.key_id)
                if lic.plan == "monthly":
                    if state["_rollback"]:
                        return Status("clock", plan=lic.plan, expires=lic.expires, key_id=lic.key_id)
                    if lic.is_expired(today):
                        return Status("expired", plan=lic.plan, expires=lic.expires, key_id=lic.key_id)
                return Status("active", plan=lic.plan, expires=lic.expires, key_id=lic.key_id)
        left = max(0, self.trial_exports - state["trial_used"])
        return Status("trial" if left else "trial_over", trial_left=left)

    def can_export(self) -> bool:
        return self.status().can_export

    def record_export(self) -> Status:
        """Call after a successful export; uses one free export when there's no active key."""
        status = self.status()
        if status.kind == "trial" and status.trial_left > 0:
            state = self._state()
            state["trial_used"] += 1
            self.store.save(state)
        return self.status()

    def activate(self, key_text: str) -> Status:
        try:
            lic = keys.read_key(key_text, self.public_key, self.machine_id)
        except keys.KeyError_ as exc:
            raise LicenseError(str(exc)) from exc
        state = self._state()
        if lic.key_id in state["revoked"]:
            raise LicenseError("This key was cancelled. Contact us if you think that's a mistake.")
        today = datetime.fromtimestamp(self.clock()).date()
        if lic.is_expired(today):
            raise LicenseError(f"This key expired on {lic.expires:%d %b %Y}. Renew to get a new key.")
        state["key"] = keys.format_key(keys.parse_key_text(key_text))
        state["activated_at"] = self.clock()
        state["pending_order"] = None
        self.store.save(state)
        return self.status()

    def renew_warning(self) -> int | None:
        s = self.status()
        if s.kind == "active" and s.plan == "monthly" and s.days_left is not None and s.days_left <= RENEW_WARNING_DAYS:
            return s.days_left
        return None

    # --- pending order ---
    def pending_order(self) -> dict | None:
        return self._state().get("pending_order")

    def set_pending_order(self, order: dict | None) -> None:
        state = self._state()
        state["pending_order"] = order
        self.store.save(state)

    # --- cancelled keys ---
    def apply_revoked(self, key_ids: list[str]) -> None:
        state = self._state()
        state["revoked"] = sorted(set(key_ids))
        state["revoked_checked"] = self.clock()
        self.store.save(state)

    def refresh_revoked(self, force: bool = False, timeout: float = 8.0) -> bool:
        """Fetch the cancelled-keys list from the website (only when online). Returns True if checked."""
        state = self._state()
        if not force and self.clock() - state["revoked_checked"] < REVOKED_CHECK_INTERVAL_S:
            return False
        url = config.load().get("revoked_url")
        if not url:
            return False
        req = urllib.request.Request(url, headers={"User-Agent": f"CrispClip/{VERSION}", "Cache-Control": "no-cache"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception:  # noqa: BLE001 - offline: keep working with the last list
            return False
        self.apply_revoked([str(k) for k in data.get("revoked", [])])
        return True

    # --- renewals ---
    def current_expiry(self) -> date | None:
        s = self.status()
        return s.expires if s.plan == "monthly" and s.kind in ("active", "expired") else None


def monthly_expiry(current_expiry: date | None, today: date, days: int = 30) -> date:
    """A renewal adds 30 days on top of any time that's left."""
    start = max(today, current_expiry) if current_expiry else today
    return start + timedelta(days=days)
