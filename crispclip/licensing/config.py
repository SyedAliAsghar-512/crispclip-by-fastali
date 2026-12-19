"""Shop settings (prices, bank details, order server) from store_config.json."""

from __future__ import annotations

import json
import os
import sys
from functools import lru_cache

PLACEHOLDER_PREFIX = "PASTE_"


def config_path() -> str:
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        candidate = os.path.join(bundle, "crispclip", "store_config.json")
        if os.path.isfile(candidate):
            return candidate
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "store_config.json")


@lru_cache(maxsize=None)
def load() -> dict:
    with open(config_path(), encoding="utf-8") as f:
        return json.load(f)


def is_set(value) -> bool:
    return bool(value) and not str(value).startswith(PLACEHOLDER_PREFIX)


def plans() -> dict:
    return load()["plans"]


def plan_price(plan: str) -> int:
    return int(plans()[plan]["price"])


def format_pkr(amount: int) -> str:
    return f"Rs {amount:,}"
