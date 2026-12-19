"""HTTPS set-up for packaged builds.

A packaged app carries its own OpenSSL, which looks for trusted certificates in a folder that exists only on
the build machine. Without this, every HTTPS request fails on users' Macs ("could not reach server").
setup() trusts the system's certificates plus the bundled certifi list for all urllib requests.
"""

from __future__ import annotations

import ssl
import urllib.request

_done = False


def context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()  # system certificates where Python can find them (always on Windows)
    try:
        import certifi
        ctx.load_verify_locations(cafile=certifi.where())
    except Exception:  # noqa: BLE001 - keep whatever the system offers
        pass
    return ctx


def setup() -> None:
    global _done
    if _done:
        return
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.HTTPSHandler(context=context())))
    _done = True


def https_check(url: str = "https://syedaliasghar-512.github.io/crispclip/rates.json", timeout: float = 10) -> str:
    """'ok', or the reason an HTTPS request failed (for the self-test)."""
    setup()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "CrispClip-selftest"}),
                                    timeout=timeout) as resp:
            resp.read(64)
        return "ok"
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"
