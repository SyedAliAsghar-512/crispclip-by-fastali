"""Make the website's icons and social preview image.

Usage: python scripts/site_assets.py DOCS_DIR SCREENSHOT_PNG
"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap  # noqa: E402

from crispclip.ui import theme  # noqa: E402


def font(px: int, weight=QFont.Normal) -> QFont:
    f = QFont()
    f.setFamilies(["SF Pro Display", "Segoe UI", "Helvetica Neue", "Arial"])
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def og_image(path: str, screenshot: str) -> None:
    w, h = 1200, 630
    pm = QPixmap(w, h)
    pm.fill(QColor("#0E0E10"))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawPixmap(64, 70, theme.icon_pixmap(104))
    p.setPen(QColor(theme.TEXT))
    p.setFont(font(62, QFont.Bold))
    p.drawText(QRectF(64, 196, 520, 80), Qt.AlignLeft | Qt.AlignVCenter, "CrispClip")
    p.setPen(QColor(theme.MUTED))
    p.setFont(font(26, QFont.DemiBold))
    p.drawText(QRectF(68, 270, 520, 40), Qt.AlignLeft | Qt.AlignVCenter, "By FastAli")
    p.setPen(QColor(theme.TEXT_2))
    p.setFont(font(30))
    p.drawText(QRectF(64, 340, 470, 140), Qt.AlignLeft | Qt.TextWordWrap,
               "Gameplay exports that stay sharp on TikTok. 1080p, up to 60 fps.")
    p.setPen(QColor(theme.FAINT))
    p.setFont(font(20))
    p.drawText(QRectF(64, 520, 520, 40), Qt.AlignLeft | Qt.AlignVCenter, "Mac and Windows  ·  by Syed Ali Asghar")

    shot = QPixmap(screenshot)
    target = QRectF(560, 86, 760, 760 * shot.height() / shot.width())
    clip = QPainterPath()
    clip.addRoundedRect(target, 14, 14)
    p.save()
    p.setClipPath(clip)
    p.drawPixmap(target, shot, QRectF(shot.rect()))
    p.restore()
    p.setPen(QPen(QColor(theme.BORDER_2), 2))
    p.drawPath(clip)
    p.end()
    pm.save(path, "PNG")


def main():
    docs, screenshot = sys.argv[1], sys.argv[2]
    QGuiApplication(sys.argv)
    os.makedirs(os.path.join(docs, "images"), exist_ok=True)
    for name, size in (("favicon.png", 32), ("apple-touch-icon.png", 180), ("icon-192.png", 192), ("icon-512.png", 512)):
        theme.icon_pixmap(size).save(os.path.join(docs, name), "PNG")
    og_image(os.path.join(docs, "images", "og-image.png"), screenshot)
    print("site assets written to", docs)


if __name__ == "__main__":
    main()
