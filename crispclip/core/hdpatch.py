"""Apply the open-source HD upload patch (the 'obx' method of tiktok-lossless-upload).

Only the byte-level patch function is used. The upstream script's online settings download
is never called, so the result depends only on the bundled, reviewed code.
"""

from __future__ import annotations

import os

from ..vendor import tiktok_lossless_patch as upstream

WATERMARK = upstream.WATERMARK


class PatchError(RuntimeError):
    pass


def patch_file(src: str, dst: str) -> None:
    with open(src, "rb") as handle:
        data = handle.read()
    try:
        patched = upstream.patch_bytes_obx(data)
    except Exception as exc:  # the upstream code signals unsupported files with assertions
        raise PatchError("The HD patch could not be applied to this file.") from exc
    finally:
        del data
    tmp = dst + ".part"
    with open(tmp, "wb") as handle:
        handle.write(patched)
    os.replace(tmp, dst)
