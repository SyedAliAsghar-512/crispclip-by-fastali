"""Start the CrispClip window. `--selftest DIR` checks a packaged build and exits."""

from __future__ import annotations

import json
import os
import sys


def _network_report() -> dict:
    """Real HTTPS requests to the website, the update file and the order server (what users rely on)."""
    from . import net
    from .core import updates
    from .licensing import config

    net.setup()
    report = {"website": net.https_check()}
    site = updates._from_website(10)
    report["update_file"] = "error: couldn't read latest.json" if site is False else "ok"
    try:
        info = updates.check()
        report["update_check"] = f"ok ({'update ' + info.version if info else 'up to date'})"
    except Exception as exc:  # noqa: BLE001
        report["update_check"] = f"error: {exc} ({exc.__cause__!r})"
    try:
        import json as _json
        import urllib.request
        req = urllib.request.Request(config.load()["orders_url"], method="POST",
                                     data=_json.dumps({"action": "status", "order_id": "K-SELFTEST",
                                                       "machine_id": "selftest"}).encode(),
                                     headers={"Content-Type": "text/plain;charset=utf-8", "User-Agent": "CrispClip-selftest"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            _json.loads(resp.read().decode("utf-8"))  # any JSON answer means the server was reached
        report["order_server"] = "ok"
    except Exception as exc:  # noqa: BLE001
        report["order_server"] = f"error: {type(exc).__name__}: {exc}"
    return report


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
        """Check the RFC 8032 test vector with the built-in signature checker."""
        from .licensing import ed25519
        pub = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
        sig = bytes.fromhex("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
        return ed25519.verify(pub, b"", sig) and not ed25519.verify(pub, b"x", sig)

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
        "graphics": __import__("crispclip.core.gpu", fromlist=["graphics"]).graphics().primary,
        "dlss": __import__("crispclip.core.gpu", fromlist=["graphics"]).graphics().dlss_text,
        "network": _network_report(),
    }
    print(json.dumps(report, indent=2))
    with open(os.path.join(out_dir, "selftest.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    win.close()
    network_ok = all(str(v).startswith("ok") for v in report["network"].values())
    return 0 if report["ffmpeg"] and report["ffprobe"] and report["libx264"] and report["crypto_ok"] and network_ok \
        else 1


def main() -> int:
    from . import net
    net.setup()  # HTTPS certificates for orders, updates and prices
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
