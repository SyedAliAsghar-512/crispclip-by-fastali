"""Draw the app icon and save assets/icon.png, icon.ico (Windows) and icon.icns (macOS, needs iconutil)."""

import os
import shutil
import struct
import subprocess
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from crispclip.ui.theme import icon_pixmap  # noqa: E402


def png_bytes(size: int) -> bytes:
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    icon_pixmap(size).save(buf, "PNG")
    return bytes(buf.data())


def write_ico(path: str, sizes=(16, 24, 32, 48, 64, 128, 256)) -> None:
    images = [png_bytes(s) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b""
    for size, data in zip(sizes, images):
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    with open(path, "wb") as f:
        f.write(header + entries + b"".join(images))


def write_icns(path: str) -> bool:
    if not shutil.which("iconutil"):
        return False
    with tempfile.TemporaryDirectory() as tmp:
        iconset = os.path.join(tmp, "icon.iconset")
        os.makedirs(iconset)
        for base in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                name = f"icon_{base}x{base}{'@2x' if scale == 2 else ''}.png"
                with open(os.path.join(iconset, name), "wb") as f:
                    f.write(png_bytes(base * scale))
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o", path], check=True)
    return True


def main():
    QGuiApplication(sys.argv)
    assets = os.path.join(ROOT, "assets")
    os.makedirs(assets, exist_ok=True)
    with open(os.path.join(assets, "icon.png"), "wb") as f:
        f.write(png_bytes(1024))
    write_ico(os.path.join(assets, "icon.ico"))
    made_icns = write_icns(os.path.join(assets, "icon.icns"))
    print("icons written" + ("" if made_icns else " (icns skipped: iconutil not found)"))


if __name__ == "__main__":
    main()
