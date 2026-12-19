"""Prices are in PKR; buyers elsewhere also see an estimate in their own currency."""

from __future__ import annotations

import json
import os
import time
import urllib.request

from .. import VERSION
from . import config

CACHE_MAX_AGE_S = 3 * 24 * 3600


def _cache_path() -> str:
    home = os.path.expanduser("~")
    base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else os.path.join(home, "Library", "Caches") \
        if os.path.isdir(os.path.join(home, "Library")) else os.path.join(home, ".cache")
    return os.path.join(base or home, "CrispClip", "rates.json")


def load_rates(refresh: bool = True, timeout: float = 6.0) -> dict:
    """Rates as {"USD": 0.00357, ...} meaning 1 PKR = x of that currency."""
    path = _cache_path()
    cached = None
    try:
        with open(path, encoding="utf-8") as f:
            cached = json.load(f)
    except (OSError, ValueError):
        pass
    fresh = cached and time.time() - cached.get("fetched", 0) < CACHE_MAX_AGE_S
    if refresh and not fresh and config.load().get("rates_url"):
        req = urllib.request.Request(config.load()["rates_url"], headers={"User-Agent": f"CrispClip/{VERSION}"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if data.get("base") == "PKR" and isinstance(data.get("rates"), dict):
                cached = {"fetched": time.time(), "rates": data["rates"], "updated": data.get("updated", "")}
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(cached, f)
        except Exception:  # noqa: BLE001 - offline: fall back to cached or built-in rates
            pass
    if cached and cached.get("rates"):
        return cached["rates"]
    return config.load().get("fallback_rates", {})


def estimate(amount_pkr: int, currency: str, rates: dict) -> str | None:
    """'≈ 3.57 USD' for buyers outside Pakistan, or None when PKR or unknown."""
    currency = (currency or "").upper()
    if not currency or currency == "PKR" or currency not in rates:
        return None
    value = amount_pkr * float(rates[currency])
    digits = 0 if value >= 100 else 2
    return f"≈ {value:,.{digits}f} {currency}"
