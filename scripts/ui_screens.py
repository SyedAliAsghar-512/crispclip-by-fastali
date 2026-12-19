"""Render every screen to PNG without showing a window (design review, README and website images).

Usage: python scripts/ui_screens.py OUT_DIR VIDEO [FINISHED_EXPORT]
"""

import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

from crispclip.core import pipeline, updates  # noqa: E402
from crispclip.core.media import probe  # noqa: E402
from crispclip.core.verify import Check  # noqa: E402
from crispclip.ui import theme  # noqa: E402
from crispclip.ui.main_window import AboutDialog, MainWindow, UpdateDialog  # noqa: E402
from crispclip.ui.widgets import rounded_pixmap  # noqa: E402


def settle(app, seconds=0.45):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def main():
    out_dir, video = sys.argv[1], sys.argv[2]
    finished = sys.argv[3] if len(sys.argv) > 3 else None
    os.makedirs(out_dir, exist_ok=True)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(theme.app_font())
    app.setStyleSheet(theme.STYLESHEET + theme.extra_stylesheet())
    if os.environ.get("SCREENS_TOOL_LABEL"):  # e.g. "FFmpeg 9.1 (built-in)" as in release builds
        import crispclip.ui.main_window as mw
        mw.tool_summary = lambda: os.environ["SCREENS_TOOL_LABEL"]
    win = MainWindow(check_updates_on_start=False)
    win.resize(1240, 820)
    win.show()

    def snap(name, widget=None):
        settle(app)
        (widget or win).grab().save(os.path.join(out_dir, name))

    snap("1_open.png")
    win.analyzing_title.setText(f"Analyzing {os.path.basename(video)}")
    win.stack.setCurrentWidget(win.analyzing_page)
    snap("2_analyzing.png")

    analysis = pipeline.analyze(video, out_dir)
    win._on_analyzed(analysis)
    shown_dir = os.environ.get("SCREENS_DISPLAY_DIR")  # show a neutral folder in public screenshots
    if shown_dir:
        win.path_field.setText(shown_dir)
        win.path_field.setCursorPosition(0)
        win.name_note.setText("Saves as output.mp4")
    snap("3_review.png")

    win.work_file.setText(os.path.basename(video))
    if analysis.thumb_path:
        win.work_thumb.setPixmap(rounded_pixmap(analysis.thumb_path, 96, 54, 5))
    for key, row in win.step_rows.items():
        row.set_state("done" if key == "check" else "pending")
    win.stack.setCurrentWidget(win.working_page)
    win.work_started = time.monotonic() - 52
    win._on_stage("pass2", pipeline.STAGES[1][1])
    win._on_progress(0.58, 64)
    snap("4_exporting.png")

    if finished:
        out_info = probe(finished)
        checks = [Check(True, "File opens", "H.264 video, AAC audio"),
                  Check(True, "Resolution", f"{out_info.width} × {out_info.height}, as planned"),
                  Check(True, "Steady frame rate", f"{out_info.avg_fps:g} fps, every frame evenly spaced"),
                  Check(True, "No frames lost in the HD patch", "Same frame count before and after"),
                  Check(True, "Picture untouched by the patch", "The video data is identical, bit for bit"),
                  Check(True, "Sound", "AAC 2 ch, 48 kHz"),
                  Check(True, "HD upload patch applied", "File layout rebuilt for full-quality upload")]
        result = pipeline.Result(os.path.join(shown_dir or os.path.dirname(video), "output.mp4"), None, analysis.plan(),
                                 out_info, checks, 151)
        win._build_done(result)
        win.stack.setCurrentWidget(win.done_page)
        snap("5_complete.png")

    about = AboutDialog(win)
    about.show()
    snap("6_about.png", about)
    about.update_status.setText("Checking…")
    snap("6b_about_checking.png", about)
    from crispclip import VERSION
    about.update_status.setText(f"You're up to date ({VERSION}).")
    snap("6c_about_up_to_date.png", about)
    about.update_status.setText("Version 1.2.0 is available.")
    snap("6d_about_new_version.png", about)
    about.close()

    win.stack.setCurrentWidget(win.empty_page)
    win.update_note.setText("Version 1.2.0 is available")
    win.update_note.setVisible(True)
    win.update_button.setVisible(True)
    snap("7a_update_banner.png")
    win.update_note.setVisible(False)
    win.update_button.setVisible(False)

    notes = ("## What's new\n- Faster analysis of long clips\n- Smoother progress bar\n- Small fixes")
    fake = updates.UpdateInfo(version="1.2.0", notes=notes, page_url=updates.RELEASES_PAGE,
                              asset_name="CrispClip-macOS-Intel.dmg", asset_url="https://example.invalid/x.dmg",
                              asset_size=108_000_000, asset_sha256=None)
    dialog = UpdateDialog(fake, win.settings, win)
    dialog.show()
    snap("7b_update_dialog.png", dialog)
    dialog.install.setEnabled(False)
    dialog.skip.setEnabled(False)
    dialog.later.setText("Cancel")
    dialog.bar.setVisible(True)
    dialog.bar.setValue(420)
    dialog.status.setVisible(True)
    dialog.status.setText("Downloading CrispClip-macOS-Intel.dmg (108.0 MB)…")
    snap("7c_update_downloading.png", dialog)
    dialog.close()

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox

    def grab_box():
        for w in app.topLevelWidgets():
            if isinstance(w, QMessageBox) and w.isVisible():
                settle(app, 0.3)
                w.grab().save(os.path.join(out_dir, "8_whats_new.png"))
                w.done(0)
    QTimer.singleShot(600, grab_box)
    win.show_whats_new("1.1.0")
    print("saved to", out_dir)


if __name__ == "__main__":
    main()
