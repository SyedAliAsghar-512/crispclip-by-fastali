"""What's new in each version, shown once after an update (newest first)."""

NOTES = {
    "1.1.5": [
        "New Smooth Playback quality: 1080p 60 fps at 8 Mbps, so your video plays on TikTok without pausing to "
        "load on normal 4G and Wi-Fi. Switch on the review screen; set the default in Settings.",
        "Veyra is found wherever it's installed, and opens your clip straight on its Professional page, with "
        "step-by-step DLSS 5 instructions.",
    ],
    "1.1.4": [
        "New Settings: choose where exports are saved, check for updates, see your license and more.",
        "Your license at a glance: plan, days left, end date and key ID. Renew any time: renewals add 30 days "
        "on top of the days you have left.",
        "New computer? Move your license to it from Settings > License.",
        "Check for Updates and Choose Different Video are now in the top bar.",
    ],
    "1.1.3": [
        "Fixed on Mac: sending an order and checking for updates no longer say they couldn't reach the server.",
        "Updates now come from the CrispClip website, faster and more reliable.",
        "CrispClip checks for updates every time it opens. Some updates can be marked as required.",
    ],
    "1.1.2": [
        "The DLSS 5 Look button now shows for everyone, and works on Windows PCs with an NVIDIA RTX 30-series "
        "or newer card.",
        "A What's New window like this one after each update.",
    ],
    "1.1.1": [
        "DLSS check: see your graphics card and whether it supports NVIDIA DLSS 5.",
        "DLSS 5 Look on Windows: opens your clip in Veyra, a free third-party app, and loads its export back "
        "automatically.",
    ],
    "1.1.0": [
        "Licenses: 3 free exports, then Monthly (Rs 1,000) or Lifetime (Rs 10,000), paid by bank transfer.",
        "Your key is emailed and activates CrispClip automatically, even offline.",
    ],
}


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in version.split(".") if x.isdigit())


def should_show(last_seen: str | None, current: str) -> bool:
    """Show after an update, not on a brand-new install."""
    return bool(last_seen) and _key(current) > _key(last_seen)


def notes_since(last_seen: str, current: str) -> list[tuple[str, list[str]]]:
    return [(v, items) for v, items in sorted(NOTES.items(), key=lambda kv: _key(kv[0]), reverse=True)
            if _key(last_seen) < _key(v) <= _key(current)]
