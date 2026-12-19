"""The CrispClip window: start, checking, review, working and done screens."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFontMetrics, QIcon
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QProgressBar, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout,
                               QWidget)

from .. import APP_NAME, APP_SHORT, CREDIT_LINE, DEVELOPER, VERSION
from ..core import checks as checks_mod
from ..core import pipeline
from ..core.encoder import Cancelled
from ..core.presets import BALANCED, MAX_QUALITY, PRESETS
from ..core.tools import ToolMissing, find_tool, ffmpeg_version
from . import theme
from .widgets import (Badge, CompareTable, DropZone, FindingRow, Pill, PresetCard, StatTile, StepRow, card,
                      clear_layout, label, rounded_pixmap, shadow)

TIKTOK_STUDIO_URL = "https://www.tiktok.com/tiktokstudio/upload"
IS_MAC = sys.platform == "darwin"
IS_WINDOWS = os.name == "nt"


def fmt_size(n: int) -> str:
    if n >= 1e9:
        return f"{n / 1e9:.2f} GB"
    if n >= 1e6:
        return f"{n / 1e6:.1f} MB"
    return f"{n / 1e3:.0f} KB"


def fmt_time(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_mbps(bps: int) -> str:
    return f"{bps / 1e6:.1f} Mbps"


def fmt_fps(fps: float) -> str:
    return f"{fps:.0f} fps" if abs(fps - round(fps)) < 0.05 else f"{fps:.2f} fps"


def friendly_error(exc: BaseException) -> str:
    if isinstance(exc, ToolMissing):
        return str(exc)
    text = str(exc).strip() or exc.__class__.__name__
    return text if len(text) < 700 else text[-700:]


def show_in_folder(path: str) -> None:
    if IS_MAC:
        subprocess.Popen(["open", "-R", path])
    elif IS_WINDOWS:
        subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])


class Bridge(QObject):
    """Carries results from worker threads back to the window thread."""

    analyzed = Signal(object)
    analyzeFailed = Signal(str)
    stage = Signal(str, str)
    progress = Signal(float, object)
    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(theme.icon_pixmap(256)))
        self.setMinimumSize(1080, 720)
        self.resize(1280, 860)

        self.preset = MAX_QUALITY
        self.analysis: pipeline.Analysis | None = None
        self.out_dir: str | None = None
        self.cancel_event: threading.Event | None = None
        self.busy = False
        self.workdir = tempfile.mkdtemp(prefix="crispclip_ui_")

        self.bridge = Bridge()
        self.bridge.analyzed.connect(self._on_analyzed)
        self.bridge.analyzeFailed.connect(self._on_analyze_failed)
        self.bridge.stage.connect(self._on_stage)
        self.bridge.progress.connect(self._on_progress)
        self.bridge.finished.connect(self._on_finished)
        self.bridge.failed.connect(self._on_failed)
        self.bridge.cancelled.connect(self._on_cancelled)

        root = QWidget()
        root.setObjectName("Root")
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._build_header())
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        v.addWidget(self._build_footer())
        self.setCentralWidget(root)

        self.start_page = self._build_start()
        self.loading_page = self._build_loading()
        self.review_page = QWidget()
        self.working_page = self._build_working()
        self.done_page = QWidget()
        for page in (self.start_page, self.loading_page, self.review_page, self.working_page, self.done_page):
            self.stack.addWidget(page)
        self.stack.setCurrentWidget(self.start_page)

    # ----- frame -----

    def _build_header(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("Header")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(26, 14, 26, 14)
        logo = QLabel()
        logo.setPixmap(theme.icon_pixmap(40))
        lay.addWidget(logo)
        lay.addSpacing(10)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label(APP_SHORT, "Brand"))
        names.addWidget(label("By FastAli", "BrandSub"))
        lay.addLayout(names)
        lay.addStretch(1)
        about = QPushButton("About")
        about.setObjectName("Secondary")
        about.setCursor(Qt.PointingHandCursor)
        about.clicked.connect(self._show_about)
        lay.addWidget(about)
        return bar

    def _build_footer(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("Footer")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(26, 10, 26, 10)
        lay.addWidget(label(CREDIT_LINE, "Credit"))
        lay.addWidget(label(f"·  {APP_NAME} v{VERSION}", "Faint"))
        lay.addStretch(1)
        lay.addWidget(label("Not affiliated with TikTok", "Faint"))
        return bar

    @staticmethod
    def _scroll(content: QWidget) -> QScrollArea:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setWidget(content)
        return area

    # ----- start -----

    def _build_start(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(40, 30, 40, 30)
        col = QVBoxLayout()
        col.setSpacing(14)
        eyebrow = label("FOR GAMING CLIPS", "Eyebrow")
        eyebrow.setStyleSheet(f"color: {theme.ACCENT_2}; font-size: 12px; font-weight: 800; letter-spacing: 2px;")
        col.addWidget(eyebrow, 0, Qt.AlignHCenter)
        h1 = label("Upload your gameplay in full HD", "H1")
        h1.setAlignment(Qt.AlignCenter)
        col.addWidget(h1)
        sub = label("Drop a clip. CrispClip checks it, fixes stutter, and makes a 1080p file that keeps its "
                    "quality on TikTok, the same recipe as your 'check 2' upload.", "Muted", wrap=True)
        sub.setAlignment(Qt.AlignCenter)
        sub.setStyleSheet(f"color: {theme.MUTED}; font-size: 15px;")
        col.addWidget(sub)
        col.addSpacing(10)
        self.drop = DropZone()
        self.drop.fileChosen.connect(self.open_video)
        col.addWidget(self.drop, 1)
        chips = QHBoxLayout()
        chips.setSpacing(10)
        chips.addStretch(1)
        for text in ("1080p · up to 60 fps", "Smart quality warnings", "Stutter fix", "HD upload patch",
                     "Checks every result"):
            chips.addWidget(label(text, "Chip"))
        chips.addStretch(1)
        col.addLayout(chips)
        self.tool_warning = label("", wrap=True)
        self.tool_warning.setAlignment(Qt.AlignCenter)
        self.tool_warning.setStyleSheet(f"color: {theme.LEVEL_COLORS['problem']}; font-weight: 600;")
        self.tool_warning.setVisible(False)
        col.addWidget(self.tool_warning)
        if not (find_tool("ffmpeg") and find_tool("ffprobe")):
            self.tool_warning.setText("FFmpeg is missing, so videos can't be processed. Download CrispClip again "
                                      "from the official release.")
            self.tool_warning.setVisible(True)

        wrap = QHBoxLayout()
        wrap.addStretch(1)
        holder = QWidget()
        holder.setMaximumWidth(820)
        holder.setLayout(col)
        wrap.addWidget(holder, 6)
        wrap.addStretch(1)
        outer.addLayout(wrap, 1)
        return page

    # ----- checking -----

    def _build_loading(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setAlignment(Qt.AlignCenter)
        box, inner = card()
        box.setFixedWidth(520)
        shadow(box)
        inner.setSpacing(12)
        inner.addWidget(label("Checking your video…", "H2"))
        self.loading_name = label("", "Muted", wrap=True)
        inner.addWidget(self.loading_name)
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        inner.addWidget(bar)
        inner.addWidget(label("Reading the format, measuring frame timing and testing real detail.", "Faint", wrap=True))
        lay.addWidget(box, 0, Qt.AlignCenter)
        return page

    def open_video(self, path: str) -> None:
        if self.busy:
            return
        if not (find_tool("ffmpeg") and find_tool("ffprobe")):
            QMessageBox.critical(self, APP_NAME, "FFmpeg is missing, so this video can't be processed.")
            return
        self.busy = True
        self.loading_name.setText(os.path.basename(path))
        self.stack.setCurrentWidget(self.loading_page)
        thumb_dir = tempfile.mkdtemp(prefix="thumb_", dir=self.workdir)

        def work():
            try:
                self.bridge.analyzed.emit(pipeline.analyze(path, thumb_dir))
            except Exception as exc:  # noqa: BLE001 - shown to the user
                self.bridge.analyzeFailed.emit(friendly_error(exc))

        threading.Thread(target=work, daemon=True).start()

    def _on_analyze_failed(self, message: str) -> None:
        self.busy = False
        self.stack.setCurrentWidget(self.start_page)
        QMessageBox.warning(self, APP_NAME, f"This video can't be used.\n\n{message}")

    def _on_analyzed(self, analysis: pipeline.Analysis) -> None:
        self.busy = False
        self.analysis = analysis
        if not self.out_dir or not os.path.isdir(self.out_dir):
            self.out_dir = os.path.dirname(os.path.abspath(analysis.info.path))
        self._build_review()
        self.stack.setCurrentWidget(self.review_page)

    # ----- review -----

    def _build_review(self) -> None:
        a = self.analysis
        info = a.info
        old = self.review_page
        self.review_page = QWidget()
        self.stack.insertWidget(self.stack.indexOf(old), self.review_page)
        self.stack.removeWidget(old)
        old.deleteLater()

        content = QWidget()
        row = QHBoxLayout(content)
        row.setContentsMargins(30, 26, 30, 26)
        row.setSpacing(22)

        left = QVBoxLayout()
        left.setSpacing(18)

        # File summary
        fcard, flay = card()
        top = QHBoxLayout()
        top.setSpacing(18)
        thumb = QLabel()
        thumb.setFixedSize(240, 135)
        if a.thumb_path:
            thumb.setPixmap(rounded_pixmap(a.thumb_path, 240, 135))
        top.addWidget(thumb)
        meta = QVBoxLayout()
        meta.setSpacing(6)
        meta.addWidget(label("YOUR VIDEO", "Eyebrow"))
        name = label(os.path.basename(info.path), "H2", wrap=True)
        meta.addWidget(name)
        meta.addWidget(label(f"{fmt_time(info.duration)}  ·  {fmt_size(info.size_bytes)}  ·  {info.container.upper()}", "Muted"))
        pills = QHBoxLayout()
        pills.setSpacing(8)
        pills.addWidget(Pill(info.resolution_label, theme.ACCENT_2))
        pills.addWidget(Pill("Portrait" if info.is_portrait else "Landscape", theme.MUTED))
        if a.timing and a.timing.frames > 2:
            steady = a.timing.is_steady
            pills.addWidget(Pill("Steady frames" if steady else "Stutter found",
                                 theme.LEVEL_COLORS["good" if steady else "warning"]))
        pills.addStretch(1)
        meta.addLayout(pills)
        meta.addStretch(1)
        top.addLayout(meta, 1)
        flay.addLayout(top)

        grid = QGridLayout()
        grid.setSpacing(12)
        timing = a.timing
        fps_note, fps_color = "", None
        if timing and timing.frames > 2:
            if timing.is_steady:
                fps_note, fps_color = "Even frame timing", theme.LEVEL_COLORS["good"]
            else:
                fps_note, fps_color = f"{timing.uneven_gaps:,} uneven frames", theme.LEVEL_COLORS["warning"]
        color_value = "HDR" if info.is_hdr else f"SDR {info.bit_depth}-bit"
        color_note = {"smpte2084": "HDR10 / Dolby Vision", "arib-std-b67": "HLG"}.get(info.color_transfer,
                                                                                    info.color_primaries or "Standard")
        sound_value = f"{info.acodec.upper()} {'stereo' if info.channels == 2 else ('mono' if info.channels == 1 else f'{info.channels} ch')}" \
            if info.has_audio else "No sound"
        sound_note = (f"{info.sample_rate / 1000:g} kHz" + (f" · {info.audio_bitrate // 1000} kbps" if info.audio_bitrate else "")) \
            if info.has_audio else "A silent track will be added"
        tiles = [
            ("Resolution", f"{info.width}×{info.height}", info.resolution_label, None),
            ("Frame rate", fmt_fps(info.avg_fps), fps_note, fps_color),
            ("Bitrate", fmt_mbps(info.video_bitrate), f"{info.vcodec.upper()} {info.vprofile}".strip(), None),
            ("Length", fmt_time(info.duration), fmt_size(info.size_bytes), None),
            ("Sound", sound_value, sound_note, None),
            ("Color", color_value, color_note, None),
        ]
        for i, (cap, val, note, col) in enumerate(tiles):
            grid.addWidget(StatTile(cap, val, note, col), i // 3, i % 3)
        flay.addLayout(grid)
        left.addWidget(fcard)

        # Findings
        self.findings_card, self.findings_layout = card()
        left.addWidget(self.findings_card)
        left.addStretch(1)
        row.addLayout(left, 1)

        # Right column
        right_box = QWidget()
        right_box.setFixedWidth(400)
        right = QVBoxLayout(right_box)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(16)
        pcard, play = card()
        play.addWidget(label("Choose quality", "H2"))
        self.preset_cards = {}
        badges = {"max": "check 2", "balanced": "check 3"}
        for preset in PRESETS:
            pc = PresetCard(preset.key, preset.name, preset.tagline, preset.description, badges.get(preset.key, ""))
            pc.clicked.connect(self._select_preset)
            play.addWidget(pc)
            self.preset_cards[preset.key] = pc

        plan_box = QFrame()
        plan_box.setObjectName("SubCard")
        pb = QVBoxLayout(plan_box)
        pb.setContentsMargins(16, 14, 16, 14)
        pb.setSpacing(4)
        pb.addWidget(label("YOUR HD FILE", "Eyebrow"))
        self.plan_value = label("", "H3", wrap=True)
        self.plan_note = label("", "Muted", wrap=True)
        pb.addWidget(self.plan_value)
        pb.addWidget(self.plan_note)
        play.addWidget(plan_box)
        right.addWidget(pcard)

        ocard, olay = card(spacing=10)
        olay.addWidget(label("Save to", "H3"))
        orow = QHBoxLayout()
        self.out_label = label("", "Muted")
        self.out_label.setToolTip(self.out_dir)
        orow.addWidget(self.out_label, 1)
        change = QPushButton("Change")
        change.setObjectName("Secondary")
        change.setCursor(Qt.PointingHandCursor)
        change.clicked.connect(self._choose_out_dir)
        orow.addWidget(change)
        olay.addLayout(orow)
        self.keep_normal = QCheckBox("Also save a normal copy (for Instagram, YouTube…)")
        olay.addWidget(self.keep_normal)
        right.addWidget(ocard)

        self.go_button = QPushButton("Make HD video")
        self.go_button.setObjectName("Primary")
        self.go_button.setCursor(Qt.PointingHandCursor)
        self.go_button.clicked.connect(self.start_processing)
        right.addWidget(self.go_button)
        another = QPushButton("Choose another video")
        another.setObjectName("Link")
        another.setCursor(Qt.PointingHandCursor)
        another.clicked.connect(lambda: self.stack.setCurrentWidget(self.start_page))
        right.addWidget(another, 0, Qt.AlignHCenter)
        right.addStretch(1)
        row.addWidget(right_box, 0, Qt.AlignTop)

        page_lay = QVBoxLayout(self.review_page)
        page_lay.setContentsMargins(0, 0, 0, 0)
        page_lay.addWidget(self._scroll(content))
        self._update_out_label()
        self._select_preset(self.preset.key)

    def _select_preset(self, key: str) -> None:
        self.preset = next(p for p in PRESETS if p.key == key)
        for k, pc in self.preset_cards.items():
            pc.set_selected(k == key)
        plan = self.analysis.plan(self.preset)
        self.plan_value.setText(f"{plan.width}×{plan.height}  ·  {plan.fps} fps  ·  {plan.video_kbps / 1000:g} Mbps")
        self.plan_note.setText(f"About {fmt_size(plan.est_bytes)}  ·  H.264 + AAC  ·  viewers need about "
                               f"{plan.viewer_mbps} Mbps internet")
        self._fill_findings()

    def _fill_findings(self) -> None:
        lay = self.findings_layout
        clear_layout(lay)
        findings = self.analysis.findings(self.preset)
        head = QHBoxLayout()
        head.addWidget(label("What we found", "H2"))
        head.addStretch(1)
        counts = {lvl: sum(1 for f in findings if f.level == lvl) for lvl in theme.LEVEL_COLORS}
        words = {"problem": ("problem", "problems"), "warning": ("warning", "warnings"),
                 "info": ("note", "notes"), "good": ("good", "good")}
        for lvl in ("problem", "warning", "info", "good"):
            if counts[lvl]:
                one, many = words[lvl]
                head.addWidget(Pill(f"{counts[lvl]} {one if counts[lvl] == 1 else many}", theme.LEVEL_COLORS[lvl]))
        lay.addLayout(head)
        lay.addWidget(label("Things that can lower quality after upload, and what CrispClip does about them.",
                            "Muted", wrap=True))
        for f in findings:
            lay.addWidget(FindingRow(f.level, f.title, f.detail, f.fix))

    def _choose_out_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Save HD videos to", self.out_dir or os.path.expanduser("~"))
        if path:
            self.out_dir = path
            self._update_out_label()

    def _update_out_label(self) -> None:
        metrics = QFontMetrics(self.out_label.font())
        self.out_label.setText(metrics.elidedText(self.out_dir or "", Qt.ElideMiddle, 250))
        self.out_label.setToolTip(self.out_dir)

    # ----- working -----

    def _build_working(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setAlignment(Qt.AlignCenter)
        box, inner = card(margins=28, spacing=14)
        box.setFixedWidth(640)
        shadow(box)
        top = QHBoxLayout()
        top.setSpacing(14)
        self.work_thumb = QLabel()
        self.work_thumb.setFixedSize(112, 63)
        top.addWidget(self.work_thumb)
        names = QVBoxLayout()
        names.setSpacing(2)
        self.work_title = label("Making your HD video", "H2")
        self.work_file = label("", "Muted", wrap=True)
        names.addWidget(self.work_title)
        names.addWidget(self.work_file)
        top.addLayout(names, 1)
        inner.addLayout(top)
        inner.addSpacing(6)
        self.stage_label = label("", "H3")
        inner.addWidget(self.stage_label)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        inner.addWidget(self.progress)
        prow = QHBoxLayout()
        self.percent_label = label("0%", "StatValue")
        self.eta_label = label("", "Muted")
        prow.addWidget(self.percent_label)
        prow.addStretch(1)
        prow.addWidget(self.eta_label)
        inner.addLayout(prow)
        inner.addSpacing(4)
        self.step_rows = {"check": StepRow("Checked your video")}
        inner.addWidget(self.step_rows["check"])
        for key, text, _ in pipeline.STAGES:
            self.step_rows[key] = StepRow(text)
            inner.addWidget(self.step_rows[key])
        inner.addSpacing(6)
        hint = label("Two passes give the best quality for the file size. You can keep using your computer.",
                     "Faint", wrap=True)
        inner.addWidget(hint)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("Danger")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.clicked.connect(self.cancel_processing)
        inner.addWidget(cancel, 0, Qt.AlignRight)
        lay.addWidget(box, 0, Qt.AlignCenter)
        return page

    def start_processing(self) -> None:
        if self.busy or not self.analysis:
            return
        if not os.access(self.out_dir, os.W_OK):
            QMessageBox.warning(self, APP_NAME, "CrispClip can't save to that folder. Choose another one.")
            return
        self.busy = True
        a = self.analysis
        self.work_file.setText(f"{os.path.basename(a.info.path)}  →  {self.preset.name}")
        if a.thumb_path:
            self.work_thumb.setPixmap(rounded_pixmap(a.thumb_path, 112, 63, 8))
        self.progress.setValue(0)
        self.percent_label.setText("0%")
        self.eta_label.setText("Starting…")
        for key, row in self.step_rows.items():
            row.set_state("done" if key == "check" else "pending")
        self.stack.setCurrentWidget(self.working_page)
        self.cancel_event = threading.Event()
        preset, out_dir, keep = self.preset, self.out_dir, self.keep_normal.isChecked()
        cancel = self.cancel_event

        def work():
            try:
                result = pipeline.process(a, preset, out_dir, keep,
                                          on_stage=self.bridge.stage.emit,
                                          on_progress=self.bridge.progress.emit,
                                          cancel=cancel)
                self.bridge.finished.emit(result)
            except Cancelled:
                self.bridge.cancelled.emit()
            except Exception as exc:  # noqa: BLE001 - shown to the user
                self.bridge.failed.emit(friendly_error(exc))

        threading.Thread(target=work, daemon=True).start()

    def cancel_processing(self) -> None:
        if self.cancel_event:
            self.cancel_event.set()
            self.stage_label.setText("Stopping…")

    def _on_stage(self, key: str, text: str) -> None:
        self.stage_label.setText(text + "…")
        seen = False
        for k, row in self.step_rows.items():
            if k == key:
                row.set_state("active")
                seen = True
            elif not seen:
                row.set_state("done")
            else:
                row.set_state("pending")

    def _on_progress(self, frac: float, eta) -> None:
        self.progress.setValue(int(frac * 1000))
        self.percent_label.setText(f"{int(frac * 100)}%")
        if eta is not None:
            self.eta_label.setText(f"About {fmt_time(eta)} left" if eta >= 1 else "Almost done")

    def _on_cancelled(self) -> None:
        self.busy = False
        self.stack.setCurrentWidget(self.review_page)

    def _on_failed(self, message: str) -> None:
        self.busy = False
        self.stack.setCurrentWidget(self.review_page)
        QMessageBox.warning(self, APP_NAME, f"Something went wrong while making the HD video.\n\n{message}")

    # ----- done -----

    def _on_finished(self, result: pipeline.Result) -> None:
        self.busy = False
        for row in self.step_rows.values():
            row.set_state("done")
        self._build_done(result)
        self.stack.setCurrentWidget(self.done_page)

    def _build_done(self, result: pipeline.Result) -> None:
        old = self.done_page
        self.done_page = QWidget()
        self.stack.insertWidget(self.stack.indexOf(old), self.done_page)
        self.stack.removeWidget(old)
        old.deleteLater()

        info = self.analysis.info
        out = result.out_info
        content = QWidget()
        col = QVBoxLayout(content)
        col.setContentsMargins(30, 26, 30, 26)
        col.setSpacing(18)

        banner, blay = card(margins=26)
        top = QHBoxLayout()
        top.setSpacing(18)
        level = "good" if result.all_ok else "warning"
        top.addWidget(Badge(level, 56), 0, Qt.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(4)
        text.addWidget(label("Your HD video is ready" if result.all_ok else "Finished, with warnings", "H1"))
        text.addWidget(label(result.output_path, "Muted", wrap=True, selectable=True))
        took = f"Made in {fmt_time(result.seconds)}"
        if result.normal_copy_path:
            took += f"  ·  Normal copy saved as {os.path.basename(result.normal_copy_path)}"
        text.addWidget(label(took, "Faint"))
        top.addLayout(text, 1)
        blay.addLayout(top)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        show = QPushButton("Show in Finder" if IS_MAC else ("Show in Explorer" if IS_WINDOWS else "Open folder"))
        show.setObjectName("Primary")
        show.setStyleSheet("padding: 11px 20px; font-size: 14px;")
        show.clicked.connect(lambda: show_in_folder(result.output_path))
        studio = QPushButton("Open TikTok Studio")
        studio.setObjectName("Secondary")
        studio.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(TIKTOK_STUDIO_URL)))
        again = QPushButton("Make another")
        again.setObjectName("Secondary")
        again.clicked.connect(lambda: self.stack.setCurrentWidget(self.start_page))
        for b in (show, studio, again):
            b.setCursor(Qt.PointingHandCursor)
            buttons.addWidget(b)
        buttons.addStretch(1)
        blay.addLayout(buttons)
        col.addWidget(banner)

        row = QHBoxLayout()
        row.setSpacing(18)
        left = QVBoxLayout()
        left.setSpacing(18)
        ccard, clay = card()
        clay.addWidget(label("Before and after", "H2"))
        plan = result.plan
        if out:
            rows = [
                ("Resolution", f"{info.width}×{info.height}", f"{out.width}×{out.height}"),
                ("Frame rate", fmt_fps(info.avg_fps) + ("" if not self.analysis.timing or self.analysis.timing.is_steady
                                                        else " (uneven)"), f"{fmt_fps(out.avg_fps)} (steady)"),
                ("Video", f"{info.vcodec.upper()} · {fmt_mbps(info.video_bitrate)}", f"H.264 · {fmt_mbps(out.video_bitrate)}"),
                ("Sound", f"{info.acodec.upper() or 'None'}", f"AAC stereo · {out.sample_rate / 1000:g} kHz"),
                ("File size", fmt_size(info.size_bytes), fmt_size(out.size_bytes)),
                ("TikTok gets", "Re-compressed copy", "This exact file"),
            ]
            clay.addWidget(CompareTable(rows))
        else:
            clay.addWidget(label(f"Planned: {plan.width}×{plan.height}, {plan.fps} fps", "Muted"))
        left.addWidget(ccard)

        vcard, vlay = card(spacing=10)
        vlay.addWidget(label("Quality checks", "H2"))
        for c in result.checks:
            r = QHBoxLayout()
            r.setSpacing(12)
            r.addWidget(Badge("good" if c.ok else "problem", 22), 0, Qt.AlignTop)
            t = QVBoxLayout()
            t.setSpacing(1)
            t.addWidget(label(c.title, "H3"))
            t.addWidget(label(c.detail, "Muted", wrap=True))
            r.addLayout(t, 1)
            vlay.addLayout(r)
        left.addWidget(vcard)
        left.addStretch(1)
        row.addLayout(left, 1)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(18)
        ucard, ulay = card(spacing=12)
        ulay.addWidget(label("Before you upload", "H2"))
        for i, (title, detail) in enumerate(checks_mod.UPLOAD_STEPS, start=1):
            r = QHBoxLayout()
            r.setSpacing(12)
            num = QLabel(str(i))
            num.setFixedSize(26, 26)
            num.setAlignment(Qt.AlignCenter)
            num.setStyleSheet(f"background: {theme.ACCENT}; color: white; border-radius: 13px; font-weight: 800;")
            r.addWidget(num, 0, Qt.AlignTop)
            t = QVBoxLayout()
            t.setSpacing(1)
            t.addWidget(label(title, "H3"))
            t.addWidget(label(detail, "Muted", wrap=True))
            r.addLayout(t, 1)
            ulay.addLayout(r)
        if plan.viewer_mbps >= 15:
            note = label(f"Viewers need about {plan.viewer_mbps} Mbps internet to play this smoothly. If many of your "
                         "viewers use slow mobile data, make a Balanced version too.", wrap=True)
            note.setStyleSheet(f"color: {theme.LEVEL_COLORS['warning']}; font-weight: 600;")
            ulay.addWidget(note)
        right.addWidget(ucard)

        rcard, rlay = card(spacing=10)
        rcard.setStyleSheet(f"#Card {{ background: {theme.alpha(theme.LEVEL_COLORS['warning'], 15)}; border: 1px solid "
                            f"{theme.alpha(theme.LEVEL_COLORS['warning'], 68)}; border-radius: 16px; }}")
        rlay.addWidget(label("Know the risks", "H2"))
        for title, detail in checks_mod.RISK_NOTES:
            r = QHBoxLayout()
            r.setSpacing(12)
            r.addWidget(Badge("warning", 22), 0, Qt.AlignTop)
            t = QVBoxLayout()
            t.setSpacing(1)
            t.addWidget(label(title, "H3"))
            t.addWidget(label(detail, "Muted", wrap=True))
            r.addLayout(t, 1)
            rlay.addLayout(r)
        right.addWidget(rcard)
        right.addStretch(1)
        right_box = QWidget()
        right_box.setFixedWidth(440)
        right_box.setLayout(right)
        row.addWidget(right_box, 0, Qt.AlignTop)
        col.addLayout(row)

        page_lay = QVBoxLayout(self.done_page)
        page_lay.setContentsMargins(0, 0, 0, 0)
        page_lay.addWidget(self._scroll(content))

    # ----- misc -----

    def _show_about(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle(f"About {APP_NAME}")
        box.setIconPixmap(theme.icon_pixmap(72))
        box.setTextFormat(Qt.RichText)
        box.setText(
            f"<h2 style='margin:0'>{APP_NAME}</h2>"
            f"<p>Version {VERSION}<br><b>{CREDIT_LINE}</b></p>"
            "<p>Prepares gameplay clips for full-quality TikTok uploads: checks the video, fixes frame timing, "
            "encodes 1080p H.264 and applies the open-source HD upload patch.</p>"
            "<p style='color:#93A0B8'>Uses FFmpeg (" + ffmpeg_version() + ", GPL), "
            "tiktok-lossless-upload (MIT) and Qt for Python (LGPL). See THIRD_PARTY_NOTICES.</p>"
            "<p style='color:#93A0B8'>Not affiliated with or endorsed by TikTok. The HD patch may break TikTok's "
            f"Terms of Service. Use at your own risk.</p><p>© 2026 {DEVELOPER}</p>")
        box.exec()

    def closeEvent(self, event):
        if self.busy and self.cancel_event and not self.cancel_event.is_set():
            answer = QMessageBox.question(self, APP_NAME, "A video is still being made. Stop and quit?")
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.cancel_event.set()
        event.accept()
