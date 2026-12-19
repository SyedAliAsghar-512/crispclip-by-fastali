"""Write latest.json for the website: the file the in-app updater reads first (no GitHub API rate limit).

  python scripts/latest_json.py --version v1.1.3 --release-dir release --repo SyedAliAsghar-512/crispclip \
      --notes packaging/RELEASE_NOTES.md --out ../site/docs/latest.json [--required]
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from crispclip.core.updates import ASSETS  # noqa: E402


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--release-dir", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--notes", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--required", action="store_true", help="users must install this update to keep using the app")
    args = ap.parse_args()
    tag = args.version if args.version.startswith("v") else "v" + args.version
    assets = {}
    for name in sorted(set(ASSETS.values())):
        path = os.path.join(args.release_dir, name)
        if not os.path.isfile(path):
            raise SystemExit(f"missing release file: {path}")
        assets[name] = {"url": f"https://github.com/{args.repo}/releases/download/{tag}/{name}",
                        "size": os.path.getsize(path), "sha256": sha256(path)}
    data = {
        "version": tag.lstrip("v"),
        "published": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "required": args.required,
        "notes": open(args.notes, encoding="utf-8").read().strip(),
        "page_url": f"https://github.com/{args.repo}/releases/tag/{tag}",
        "assets": assets,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    print(f"wrote {args.out}: {data['version']} required={data['required']} ({len(assets)} downloads)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
