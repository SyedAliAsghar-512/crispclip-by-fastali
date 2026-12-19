"""Render every screen to PNG without showing a window (for design review and docs).

Usage: python scripts/ui_screens.py OUT_DIR VIDEO [FINISHED_HD_FILE]
"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

from crispclip.core import pipeline  # noqa: E402
from crispclip.core.hdpatch import WATERMARK  # noqa: E402
from crispclip.core.media import probe  # noqa: E402
from crispclip.core.presets import MAX_QUALITY  # noqa: E402
from crispclip.core.verify import Check  # noqa: E402
from crispclip.ui import theme  # noqa: E402
from crispclip.ui.main_window import MainWindow  # noqa: E402


def main():
    out_dir, video = sys.argv[1], sys.argv[2]
    finished = sys.argv[3] if len(sys.argv) > 3 else None
    os.makedirs(out_dir, exist_ok=True)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(theme.app_font())
    app.setStyleSheet(theme.STYLESHEET)
    win = MainWindow()
    win.resize(1280, 860)
    win.show()

    def snap(name, widget=None):
        app.processEvents()
        (widget or win).grab().save(os.path.join(out_dir, name))

    snap("1_start.png")
    win.loading_name.setText(os.path.basename(video))
    win.stack.setCurrentWidget(win.loading_page)
    snap("2_checking.png")

    analysis = pipeline.analyze(video, out_dir)
    win._on_analyzed(analysis)
    snap("3_review.png")
    win._select_preset("balanced")
    snap("3b_review_balanced.png")
    win._select_preset("max")

    win.busy = False
    win.start_processing = lambda: None
    win.work_file.setText(f"{os.path.basename(video)}  →  Max Quality")
    from crispclip.ui.widgets import rounded_pixmap
    if analysis.thumb_path:
        win.work_thumb.setPixmap(rounded_pixmap(analysis.thumb_path, 112, 63, 8))
    win.stack.setCurrentWidget(win.working_page)
    for key, row in win.step_rows.items():
        row.set_state("done" if key == "check" else "pending")
    win._on_stage("pass2", "Encoding HD video (pass 2 of 2)")
    win._on_progress(0.58, 64)
    snap("4_working.png")

    if finished:
        out_info = probe(finished)
        checks = [Check(True, "File opens", "H264 video, AAC audio"),
                  Check(True, "Resolution", f"{out_info.width}×{out_info.height} (planned)"),
                  Check(True, "Steady frame rate", "60 fps, every frame evenly spaced"),
                  Check(True, "No frames lost in the HD patch", "Same frame count before and after"),
                  Check(True, "Picture untouched by the patch", "The video data is identical, bit for bit"),
                  Check(True, "Sound", "AAC 2 ch, 48 kHz"),
                  Check(True, "HD upload patch applied", "File layout rebuilt for full-quality upload")]
        result = pipeline.Result(finished, None, analysis.plan(MAX_QUALITY), out_info, checks, 151)
        win._on_finished(result)
        snap("5_done.png")
        area = win.done_page.layout().itemAt(0).widget()
        if area is not None:
            area.verticalScrollBar().setValue(area.verticalScrollBar().maximum())
            snap("5b_done_scrolled.png")
    assert WATERMARK
    print("saved to", out_dir)


if __name__ == "__main__":
    main()
