"""Start the CrispClip window. `--selftest DIR` checks a packaged build and exits."""

from __future__ import annotations

import json
import os
import sys


def _selftest(out_dir: str) -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from . import APP_NAME, VERSION
    from .core.tools import find_tool, ffmpeg_version, has_filter, toolset
    from .ui import theme
    from .ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(theme.app_font())
    app.setStyleSheet(theme.STYLESHEET + theme.extra_stylesheet())
    win = MainWindow(check_updates_on_start=False)
    win.resize(1240, 820)
    win.show()
    app.processEvents()
    os.makedirs(out_dir, exist_ok=True)
    win.grab().save(os.path.join(out_dir, "selftest_start.png"))
    def crypto_ok() -> bool:
        """Sign and verify a throwaway key, proving the bundled crypto library works."""
        try:
            from datetime import date
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            from .licensing import keys
            k = Ed25519PrivateKey.generate()
            text, _ = keys.make_key(k, "AB12-CD34-EF56-7890", "lifetime", date.today(), None)
            return keys.read_key(text, k.public_key(), "AB12-CD34-EF56-7890").plan == "lifetime"
        except Exception:  # noqa: BLE001
            return False

    report = {
        "app": APP_NAME,
        "crypto_ok": crypto_ok(),
        "version": VERSION,
        "ffmpeg": find_tool("ffmpeg"),
        "ffprobe": find_tool("ffprobe"),
        "ffmpeg_version": ffmpeg_version(),
        "source": toolset().source if toolset() else None,
        "zscale": has_filter("zscale"),
        "libx264": toolset() is not None,  # toolset() only accepts an FFmpeg that has libx264
        "license": win.license.status().short_text if win.license else f"error: {win.license_error}",
        "machine_id": win.license.machine_id if win.license else None,
    }
    print(json.dumps(report, indent=2))
    with open(os.path.join(out_dir, "selftest.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    win.close()
    return 0 if report["ffmpeg"] and report["ffprobe"] and report["libx264"] and report["crypto_ok"] else 1


def main() -> int:
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        return _selftest(sys.argv[2])

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from . import APP_NAME
    from .ui import theme
    from .ui.main_window import MainWindow

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setStyle("Fusion")
    app.setFont(theme.app_font())
    app.setStyleSheet(theme.STYLESHEET + theme.extra_stylesheet())
    app.setWindowIcon(QIcon(theme.icon_pixmap(256)))
    win = MainWindow()
    win.show()
    if len(sys.argv) >= 2 and os.path.isfile(sys.argv[-1]):
        win.open_video(sys.argv[-1])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
