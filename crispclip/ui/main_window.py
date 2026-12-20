"""The CrispClip window: open, analyze, export, done. Plus settings, license and software updates."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time

from PySide6.QtCore import QObject, QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QMessageBox, QProgressBar, QScrollArea, QTextBrowser, QVBoxLayout, QWidget)

from .. import APP_NAME, APP_SHORT, CREDIT_LINE, DEVELOPER, VERSION
from ..core import checks as checks_mod
from ..core import gpu, pipeline, updates, veyra
from .. import whats_new
from ..core.encoder import Cancelled
from ..core.presets import MAX_QUALITY, PRESETS, preset_for
from ..core.tools import ToolMissing, find_tool, tool_summary
from ..licensing import config as shop_config
from ..licensing import fingerprint
from ..licensing import orders as shop_orders
from ..licensing import trial as trial_server
from ..licensing.manager import LicenseError, LicenseManager
from . import theme
from .license_dialog import LicenseDialog
from .settings_dialog import SettingsDialog, default_out_dir
from .widgets import (Button, CompareTable, DropArea, FadeStack, IssueRow, PropertyList, Segmented, SmoothProgress,
                      StatusIcon, StepRow, choose_video, clear_layout, label, panel, rounded_pixmap, separator)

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


def scroll(content: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    area.setWidget(content)
    return area


def panel_header(title: str, right: QWidget | str | None = None) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(8)
    row.addWidget(label(title, "PanelTitle"))
    row.addStretch(1)
    if isinstance(right, str):
        row.addWidget(label(right, "Muted"))
    elif right is not None:
        row.addWidget(right)
    return row


class Bridge(QObject):
    """Carries results from worker threads back to the window thread."""

    analyzed = Signal(object)
    analyzeFailed = Signal(str)
    stage = Signal(str, str)
    progress = Signal(float, object)
    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    orderChecked = Signal(dict)
    updateFound = Signal(object, bool)
    updateNone = Signal(bool)
    updateError = Signal(str, bool)
    trialChecked = Signal(dict)


class UpdateDialog(QDialog):
    """Shows what's new, then downloads, verifies and opens the installer."""

    progressed = Signal(float)
    downloaded = Signal(str)
    downloadFailed = Signal(str)

    def __init__(self, info: updates.UpdateInfo, settings: QSettings, parent=None):
        super().__init__(parent)
        self.info = info
        self.settings = settings
        self.cancel = threading.Event()
        self.setWindowTitle("Software Update")
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(14)
        icon = QLabel()
        icon.setPixmap(theme.icon_pixmap(56))
        top.addWidget(icon, 0, Qt.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(2)
        title = f"Update required: {APP_SHORT} {info.version}" if info.required else \
            f"{APP_SHORT} {info.version} is available"
        words.addWidget(label(title, "PageTitle"))
        words.addWidget(label(f"You have version {VERSION}." + (" Install this update to keep using CrispClip."
                                                                 if info.required else ""), "Muted", wrap=True))
        top.addLayout(words, 1)
        lay.addLayout(top)
        notes = QTextBrowser()
        notes.setOpenExternalLinks(True)
        notes.setMarkdown(info.notes or "Bug fixes and improvements.")
        notes.setMinimumHeight(160)
        lay.addWidget(notes)
        self.bar = SmoothProgress()
        self.bar.setAccessibleName("Download progress")
        self.bar.setVisible(False)
        lay.addWidget(self.bar)
        self.status = label("", "Muted", wrap=True)
        self.status.setVisible(False)
        lay.addWidget(self.status)
        row = QHBoxLayout()
        self.later = Button("Quit CrispClip" if info.required else "Later", "secondary")
        self.install = Button("Download and Install" if info.asset_url else "Open Download Page", "primary")
        row.addStretch(1)
        row.addWidget(self.later)
        row.addWidget(self.install)
        lay.addLayout(row)
        self.later.clicked.connect(self._later)
        self.install.clicked.connect(self._install)
        self.install.setDefault(True)
        self.progressed.connect(lambda f: self.bar.glide_to(int(f * 1000)))
        self.downloaded.connect(self._run_installer)
        self.downloadFailed.connect(self._failed)

    def _later(self):
        self.cancel.set()
        self.reject()
        if self.info.required and self.parent():
            QTimer.singleShot(0, self.parent().close)  # required update: no using the old version

    def reject(self):
        # Esc or the window's close button on a required update also means "quit"
        super().reject()
        if self.info.required and self.parent() and not self.cancel.is_set():
            self.cancel.set()
            QTimer.singleShot(0, self.parent().close)

    def _install(self):
        if not self.info.asset_url:
            QDesktopServices.openUrl(QUrl(self.info.page_url))
            self.accept()
            return
        self.install.setEnabled(False)
        if not self.info.required:
            self.later.setText("Cancel")
        self.bar.setVisible(True)
        self.status.setVisible(True)
        self.status.setText(f"Downloading {self.info.asset_name} ({fmt_size(self.info.asset_size)})…")
        dest = os.path.join(tempfile.gettempdir(), "CrispClip-update")

        def work():
            try:
                self.downloaded.emit(updates.download(self.info, dest, self.progressed.emit, self.cancel))
            except Exception as exc:  # noqa: BLE001 - shown to the user
                self.downloadFailed.emit(str(exc))

        threading.Thread(target=work, daemon=True).start()

    def _failed(self, message: str):
        if self.cancel.is_set():
            return
        self.status.setText(message)
        self.install.setEnabled(True)
        self.install.setText("Try Again")
        self.later.setText("Quit CrispClip" if self.info.required else "Later")

    def _run_installer(self, path: str):
        try:
            updates.start_installer(path)
        except Exception as exc:  # noqa: BLE001
            self._failed(str(exc))
            return
        self.cancel.set()  # closing from here on is not "quit without updating"
        if IS_WINDOWS:
            self.status.setText("Installing… CrispClip will reopen when it's done.")
            delay = 600
        else:
            # the old app has to be closed for the new one to replace it
            self.status.setText("The installer is open. CrispClip will close now: drag CrispClip into Applications "
                                "to replace the old version, then open it again.")
            delay = 3500
        self.later.setVisible(False)
        QTimer.singleShot(delay, self._close_app)

    def _close_app(self):
        parent = self.parent()
        self.accept()
        if parent:
            parent.close()


class MainWindow(QMainWindow):
    def __init__(self, check_updates_on_start: bool = True):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(theme.icon_pixmap(256)))
        self.setMinimumSize(1040, 700)
        self.resize(1240, 820)

        self.settings = QSettings(QSettings.defaultFormat(), QSettings.UserScope, "FastAli", "CrispClip")
        self.analysis: pipeline.Analysis | None = None
        self.out_dir: str | None = self.settings.value("output/folder", "", type=str) or None
        self.preset = preset_for(self.settings.value("output/preset", "max", type=str))
        self._keep_normal: bool | None = None
        self.cancel_event: threading.Event | None = None
        self.busy = False
        self.work_started = 0.0
        self.settings_dialog: SettingsDialog | None = None
        self.pending_update: updates.UpdateInfo | None = None
        self.checking_updates = False
        self.workdir = tempfile.mkdtemp(prefix="crispclip_ui_")
        try:
            self.license: LicenseManager | None = LicenseManager()
            self.license_error = ""
        except Exception as exc:  # noqa: BLE001 - a broken license file blocks exports with a clear message
            self.license = None
            self.license_error = str(exc)

        self.bridge = Bridge()
        self.bridge.analyzed.connect(self._on_analyzed)
        self.bridge.analyzeFailed.connect(self._on_analyze_failed)
        self.bridge.stage.connect(self._on_stage)
        self.bridge.progress.connect(self._on_progress)
        self.bridge.finished.connect(self._on_finished)
        self.bridge.failed.connect(self._on_failed)
        self.bridge.cancelled.connect(self._on_cancelled)
        self.bridge.orderChecked.connect(self._on_order_checked)
        self.bridge.updateFound.connect(self._on_update_found)
        self.bridge.updateNone.connect(self._on_update_none)
        self.bridge.updateError.connect(self._on_update_error)
        self.bridge.trialChecked.connect(self._on_trial_checked)

        root = QWidget()
        root.setObjectName("Root")
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._build_toolbar())
        self.stack = FadeStack()
        v.addWidget(self.stack, 1)
        v.addWidget(self._build_statusbar())
        self.setCentralWidget(root)

        self.empty_page = self._build_empty()
        self.analyzing_page = self._build_analyzing()
        self.review_page = QWidget()
        self.working_page = self._build_working()
        self.done_page = QWidget()
        for page in (self.empty_page, self.analyzing_page, self.review_page, self.working_page, self.done_page):
            self.stack.addWidget(page)
        self.stack.setCurrentWidget(self.empty_page)
        self.stack.currentChanged.connect(lambda _i: self._update_toolbar())
        self._update_toolbar()
        self._shortcuts()
        self.elapsed_timer = QTimer(self)
        self.elapsed_timer.setInterval(1000)
        self.elapsed_timer.timeout.connect(self._tick)

        self._refresh_license_ui()
        if check_updates_on_start:
            QTimer.singleShot(1500, self._license_startup)
            QTimer.singleShot(900, self._maybe_whats_new)
        if check_updates_on_start:
            QTimer.singleShot(2500, lambda: self.check_updates(manual=False))  # every launch

    # ----- frame -----

    def _build_toolbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("Toolbar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(theme.icon_pixmap(26))
        lay.addWidget(logo)
        lay.addWidget(label(APP_SHORT, "AppName"))
        lay.addWidget(label("By FastAli", "AppSub"))
        lay.addStretch(1)
        self.change_video_btn = Button("Choose Different Video…", "secondary")
        self.change_video_btn.setToolTip("Open another video (Ctrl+O / ⌘O)")
        self.change_video_btn.clicked.connect(self._open_dialog)
        self.license_button = Button("Buy License", "secondary")
        self.license_button.clicked.connect(lambda: self.open_license())
        self.update_btn = Button("Check for Updates", "ghost")
        self.update_btn.clicked.connect(self._update_clicked)
        self.settings_btn = Button("Settings", "ghost")
        self.settings_btn.setToolTip("Settings (Ctrl+, / ⌘,)")
        self.settings_btn.clicked.connect(lambda: self.open_settings())
        for b in (self.change_video_btn, self.license_button, self.update_btn, self.settings_btn):
            lay.addWidget(b)
        return bar

    def _update_toolbar(self) -> None:
        self.change_video_btn.setVisible(self.stack.currentWidget() in (self.review_page, self.done_page)
                                         and not self.busy)

    def _build_statusbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("StatusBar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(16, 6, 12, 6)
        lay.setSpacing(10)
        lay.addWidget(label(CREDIT_LINE, "Faint"))
        lay.addStretch(1)
        self.update_note = label("", "UpdateNote")
        self.update_note.setVisible(False)
        self.veyra_stop = Button("Stop Waiting", "ghost")
        self.veyra_stop.setVisible(False)
        self.veyra_stop.clicked.connect(lambda: self._stop_veyra_watch())
        lay.addWidget(self.veyra_stop)
        lay.addWidget(self.update_note)
        tools = label(f"{tool_summary()}  ·  v{VERSION}  ·  Not affiliated with TikTok", "Faint")
        lay.addWidget(tools)
        return bar

    def _shortcuts(self) -> None:
        QShortcut(QKeySequence.Open, self, activated=self._open_dialog)
        QShortcut(QKeySequence(Qt.CTRL | Qt.Key_Return), self, activated=self.start_processing)
        QShortcut(QKeySequence(Qt.CTRL | Qt.Key_Enter), self, activated=self.start_processing)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.cancel_processing)
        QShortcut(QKeySequence.New, self, activated=self._new_export)
        QShortcut(QKeySequence(Qt.CTRL | Qt.Key_Comma), self, activated=lambda: self.open_settings())

    # ----- empty -----

    def _build_empty(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(40, 36, 40, 36)
        lay.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.drop = DropArea()
        self.drop.setMaximumSize(720, 400)
        self.drop.fileChosen.connect(self.open_video)
        row.addWidget(self.drop, 4)
        row.addStretch(1)
        lay.addLayout(row, 4)
        lay.addSpacing(14)
        self.preset_hint = label(f"{self.preset.name}  ·  {self.preset.summary}", "Faint")
        self.preset_hint.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.preset_hint)
        self.tool_warning = label("", wrap=True)
        self.tool_warning.setAlignment(Qt.AlignCenter)
        self.tool_warning.setStyleSheet(f"color: {theme.LEVEL_COLORS['problem']};")
        self.tool_warning.setVisible(False)
        lay.addWidget(self.tool_warning)
        if not (find_tool("ffmpeg") and find_tool("ffprobe")):
            self.tool_warning.setText("FFmpeg with H.264 support wasn't found, so videos can't be exported. "
                                      "Reinstall CrispClip to restore its built-in copy.")
            self.tool_warning.setVisible(True)
        lay.addStretch(1)
        return page

    def _open_dialog(self) -> None:
        if self.busy:
            return
        path = choose_video(self)
        if path:
            self.open_video(path)

    def _new_export(self) -> None:
        if not self.busy:
            self.stack.fade_to(self.empty_page)

    # ----- analyzing -----

    def _build_analyzing(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setAlignment(Qt.AlignCenter)
        box, inner = panel(22, 10)
        box.setFixedWidth(460)
        self.analyzing_title = label("Analyzing", "PanelTitle")
        inner.addWidget(self.analyzing_title)
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        bar.setAccessibleName("Analyzing video")
        inner.addWidget(bar)
        inner.addWidget(label("Reading the format, measuring frame timing and checking detail.", "Muted", wrap=True))
        lay.addWidget(box, 0, Qt.AlignCenter)
        return page

    def open_video(self, path: str) -> None:
        if self.busy:
            return
        if not (find_tool("ffmpeg") and find_tool("ffprobe")):
            QMessageBox.critical(self, APP_NAME, "FFmpeg with H.264 support wasn't found, so this video can't be "
                                                 "exported. Reinstall CrispClip.")
            return
        self.busy = True
        self.analyzing_title.setText(f"Analyzing {os.path.basename(path)}")
        self.stack.fade_to(self.analyzing_page)
        thumb_dir = tempfile.mkdtemp(prefix="thumb_", dir=self.workdir)

        def work():
            try:
                analysis = pipeline.analyze(path, thumb_dir)
                gpu.graphics()  # cache the graphics check off the UI thread
                self.bridge.analyzed.emit(analysis)
            except Exception as exc:  # noqa: BLE001 - shown to the user
                self.bridge.analyzeFailed.emit(friendly_error(exc))

        threading.Thread(target=work, daemon=True).start()

    def _on_analyze_failed(self, message: str) -> None:
        self.busy = False
        self.stack.fade_to(self.empty_page)
        QMessageBox.warning(self, APP_NAME, f"This video can't be opened.\n\n{message}")

    def _on_analyzed(self, analysis: pipeline.Analysis) -> None:
        self.busy = False
        self.analysis = analysis
        self.out_dir = default_out_dir(self.settings, analysis.info.path)
        self.preset = preset_for(self.settings.value("output/preset", "max", type=str))  # each video starts on the default
        self._keep_normal = None
        self._build_review()
        self.stack.fade_to(self.review_page)

    # ----- review -----

    def _replace_page(self, attr: str) -> QWidget:
        old = getattr(self, attr)
        new = QWidget()
        self.stack.insertWidget(self.stack.indexOf(old), new)
        self.stack.removeWidget(old)
        old.deleteLater()
        setattr(self, attr, new)
        return new

    def _set_preset(self, key: str) -> None:
        if key == self.preset.key or self.busy:
            return
        self.preset = preset_for(key)
        self._keep_normal = self.keep_normal.isChecked()
        self._build_review()
        self.stack.setCurrentWidget(self.review_page)

    def _build_review(self) -> None:
        a = self.analysis
        info = a.info
        plan = a.plan(self.preset)
        page = self._replace_page("review_page")

        content = QWidget()
        row = QHBoxLayout(content)
        row.setContentsMargins(20, 18, 20, 18)
        row.setSpacing(16)

        left = QVBoxLayout()
        left.setSpacing(16)

        src, slay = panel()
        slay.addLayout(panel_header("Source", os.path.basename(info.path)))
        top = QHBoxLayout()
        top.setSpacing(16)
        thumb = QLabel()
        thumb.setFixedSize(288, 162)
        thumb.setAccessibleName("Video preview")
        if a.thumb_path:
            thumb.setPixmap(rounded_pixmap(a.thumb_path, 288, 162))
        top.addWidget(thumb, 0, Qt.AlignTop)
        timing = a.timing
        rate = fmt_fps(info.avg_fps)
        if timing and timing.frames > 2:
            rate += ", steady" if timing.is_steady else f", uneven ({timing.uneven_gaps:,} frames off)"
        color = "HDR (" + {"smpte2084": "PQ", "arib-std-b67": "HLG"}.get(info.color_transfer, "") + ")" if info.is_hdr \
            else f"SDR, {info.bit_depth}-bit"
        audio = (f"{info.acodec.upper()}, {'stereo' if info.channels == 2 else ('mono' if info.channels == 1 else f'{info.channels} ch')}, "
                 f"{info.sample_rate / 1000:g} kHz" + (f", {info.audio_bitrate // 1000} kbps" if info.audio_bitrate else "")) \
            if info.has_audio else "None"
        top.addWidget(PropertyList([
            ("Resolution", f"{info.width} × {info.height}  ({info.resolution_label}, "
                           f"{'portrait' if info.is_portrait else 'landscape'})"),
            ("Frame rate", rate),
            ("Video", f"{info.vcodec.upper()} {info.vprofile}".strip() + f", {fmt_mbps(info.video_bitrate)}"),
            ("Audio", audio),
            ("Color", color),
            ("Duration", fmt_time(info.duration)),
            ("File size", fmt_size(info.size_bytes)),
            ("Container", info.container.upper()),
        ]), 1)
        slay.addLayout(top)
        left.addWidget(src)

        findings = a.findings(self.preset)
        counts = {lvl: sum(1 for f in findings if f.level == lvl) for lvl in theme.LEVEL_COLORS}
        words = {"problem": ("problem", "problems"), "warning": ("warning", "warnings"),
                 "info": ("note", "notes"), "good": ("passed", "passed")}
        summary = "  ·  ".join(f"{counts[l]} {words[l][0] if counts[l] == 1 else words[l][1]}"
                               for l in ("problem", "warning", "info", "good") if counts[l])
        ana, alay = panel(spacing=0)
        alay.addLayout(panel_header("Analysis", summary))
        alay.addSpacing(4)
        for i, f in enumerate(findings):
            if i:
                alay.addWidget(separator())
            alay.addWidget(IssueRow(f.level, f.title, f.detail, f.fix))
        left.addWidget(ana)
        left.addStretch(1)
        row.addLayout(left, 1)

        right_box = QWidget()
        right_box.setFixedWidth(340)
        right = QVBoxLayout(right_box)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(16)
        out, olay = panel()
        olay.addLayout(panel_header("Output"))
        quality = Segmented([(p.key, p.name) for p in PRESETS.values()], self.preset.key, "Export quality")
        quality.changed.connect(self._set_preset)
        olay.addWidget(quality)
        olay.addWidget(label(self.preset.description, "Faint", wrap=True))
        olay.addWidget(PropertyList([
            ("Format", "MP4 (H.264 + AAC)"),
            ("Resolution", f"{plan.width} × {plan.height}"),
            ("Frame rate", f"{plan.fps} fps, constant"),
            ("Video", f"{plan.video_kbps / 1000:g} Mbps, two-pass"),
            ("Audio", f"AAC {plan.audio_kbps} kbps, 48 kHz stereo"),
            ("HD upload patch", "On"),
            ("Estimated size", fmt_size(plan.est_bytes)),
        ], key_width=110))
        g = gpu.graphics()
        olay.addWidget(separator())
        olay.addWidget(PropertyList([("Graphics", g.primary), ("DLSS", g.dlss_short)], key_width=110))
        can_use, reason = veyra.availability(g.rtx_series)
        vbtn = Button("DLSS 5 Look in Veyra…", "secondary")
        vbtn.setToolTip("Opens this clip in Veyra, a free third-party Windows app, then loads its export back.")
        vbtn.setEnabled(can_use)
        vbtn.clicked.connect(self._open_in_veyra)
        olay.addWidget(vbtn)
        olay.addWidget(label(reason, "Faint", wrap=True))
        right.addWidget(out)

        dest, dlay = panel(spacing=10)
        dlay.addLayout(panel_header("Save To"))
        drow = QHBoxLayout()
        drow.setSpacing(8)
        self.path_field = QLineEdit(self.out_dir)
        self.path_field.setObjectName("Path")
        self.path_field.setReadOnly(True)
        self.path_field.setAccessibleName("Output folder")
        self.path_field.setCursorPosition(0)
        drow.addWidget(self.path_field, 1)
        change = Button("Choose…", "secondary")
        change.clicked.connect(self._choose_out_dir)
        drow.addWidget(change)
        dlay.addLayout(drow)
        self.name_note = label("", "Faint")
        dlay.addWidget(self.name_note)
        self.keep_normal = QCheckBox("Also save an unpatched copy")
        self.keep_normal.setToolTip("A normal MP4 for Instagram, YouTube or editing")
        self.keep_normal.setChecked(self._keep_normal if self._keep_normal is not None
                                    else self.settings.value("output/keep_normal", False, type=bool))
        dlay.addWidget(self.keep_normal)
        right.addWidget(dest)

        self.go_button = Button("Start Export", "primary", large=True)
        self.go_button.setToolTip("Start (Ctrl+Enter / ⌘↩)")
        self.go_button.clicked.connect(self.start_processing)
        right.addWidget(self.go_button)
        self.trial_note = label("", "Faint")
        self.trial_note.setAlignment(Qt.AlignCenter)
        right.addWidget(self.trial_note)
        self._refresh_license_ui()
        right.addStretch(1)
        row.addWidget(right_box, 0, Qt.AlignTop)

        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll(content))
        self._update_name_note()

    def _update_name_note(self) -> None:
        name = os.path.basename(pipeline.unique_path(self.out_dir))
        self.name_note.setText(f"Saves as {name}")

    def _choose_out_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Save To", self.out_dir or os.path.expanduser("~"))
        if path:
            self.out_dir = path
            self.settings.setValue("output/folder", path)
            self.settings.setValue("output/mode", "folder")
            self.path_field.setText(path)
            self.path_field.setCursorPosition(0)
            self._update_name_note()

    # ----- working -----

    def _build_working(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setAlignment(Qt.AlignCenter)
        box, inner = panel(22, 12)
        box.setFixedWidth(560)
        top = QHBoxLayout()
        top.setSpacing(14)
        self.work_thumb = QLabel()
        self.work_thumb.setFixedSize(96, 54)
        top.addWidget(self.work_thumb)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(label("Exporting", "PageTitle"))
        self.work_file = label("", "Muted")
        names.addWidget(self.work_file)
        top.addLayout(names, 1)
        inner.addLayout(top)
        inner.addSpacing(4)
        self.stage_label = label("", "Strong")
        inner.addWidget(self.stage_label)
        self.progress = SmoothProgress()
        self.progress.setAccessibleName("Export progress")
        inner.addWidget(self.progress)
        prow = QHBoxLayout()
        self.percent_label = label("0%", "Percent")
        self.time_label = label("", "Muted")
        prow.addWidget(self.percent_label)
        prow.addStretch(1)
        prow.addWidget(self.time_label)
        inner.addLayout(prow)
        inner.addWidget(separator())
        self.step_rows = {"check": StepRow("Analyze source")}
        inner.addWidget(self.step_rows["check"])
        for key, text, _ in pipeline.STAGES:
            self.step_rows[key] = StepRow(text)
            inner.addWidget(self.step_rows[key])
        inner.addSpacing(6)
        brow = QHBoxLayout()
        brow.addWidget(label("You can keep using your computer while this runs.", "Faint"))
        brow.addStretch(1)
        cancel = Button("Cancel", "danger")
        cancel.setToolTip("Cancel (Esc)")
        cancel.clicked.connect(self.cancel_processing)
        brow.addWidget(cancel)
        inner.addLayout(brow)
        lay.addWidget(box, 0, Qt.AlignCenter)
        return page

    def start_processing(self) -> None:
        if self.busy or not self.analysis or self.stack.currentWidget() is not self.review_page:
            return
        if not os.access(self.out_dir, os.W_OK):
            QMessageBox.warning(self, APP_NAME, "CrispClip can't save to that folder. Choose another one.")
            return
        if self.pending_update and self.pending_update.required:
            self._open_update_dialog()
            return
        if not self._license_allows_export():
            return
        if self.license.status().kind == "trial" and shop_config.is_set(shop_config.load().get("orders_url")):
            self._check_trial_then_export()
            return
        self._begin_export()

    def _check_trial_then_export(self) -> None:
        """Free exports are counted per computer on the order server, so reinstalling doesn't reset them."""
        self.go_button.setEnabled(False)
        self.go_button.setText("Checking free exports…")
        lic, url = self.license, shop_config.load()["orders_url"]

        def work():
            try:
                ids = fingerprint.hardware_ids()
                sent = 0
                for _ in range(min(lic.trial_unsynced(), 3)):  # exports made while offline
                    trial_server.call(url, ids, use=True)
                    sent += 1
                result = trial_server.call(url, ids, use=False)
                self.bridge.trialChecked.emit({"ok": True, "sent": sent, **result})
            except trial_server.TrialNotSupported:
                self.bridge.trialChecked.emit({"ok": True, "unsupported": True})
            except Exception as exc:  # noqa: BLE001 - shown to the user
                self.bridge.trialChecked.emit({"ok": False, "error": str(exc)})

        threading.Thread(target=work, daemon=True).start()

    def _on_trial_checked(self, result: dict) -> None:
        try:
            self.go_button.setEnabled(True)
            self.go_button.setText("Start Export")
        except RuntimeError:  # the review page was rebuilt meanwhile
            return
        if not result.get("ok"):
            QMessageBox.warning(self, APP_NAME, result.get("error", "Couldn't check your free exports."))
            return
        if not result.get("unsupported"):
            self.license.sync_trial(result["used"], result.get("sent", 0))
            self._refresh_license_ui()
            if result["left"] <= 0:
                QMessageBox.information(self, APP_NAME, "You've used the 3 free exports on this computer. Buy a "
                                                        "license to keep exporting; it works offline.")
                self.open_license()
                return
        self._begin_export()

    def _record_trial_use(self) -> None:
        """Tell the server about a finished free export (kept and sent later when offline)."""
        lic = self.license
        url = shop_config.load().get("orders_url")
        if not lic or not shop_config.is_set(url) or lic.trial_unsynced() <= 0:
            return

        def work():
            try:
                result = trial_server.call(url, fingerprint.hardware_ids(), use=True)
                lic.sync_trial(result["used"], sent=1)
            except Exception:  # noqa: BLE001 - offline or an older server: sent before the next free export
                pass

        threading.Thread(target=work, daemon=True).start()

    def _begin_export(self) -> None:
        if getattr(self, "veyra_timer", None) and self.veyra_timer.isActive():
            self._stop_veyra_watch()
        self.busy = True
        self._update_toolbar()
        a = self.analysis
        self.work_file.setText(os.path.basename(a.info.path))
        if a.thumb_path:
            self.work_thumb.setPixmap(rounded_pixmap(a.thumb_path, 96, 54, 5))
        self.progress.reset_to_zero()
        self.percent_label.setText("0%")
        self.time_label.setText("Starting…")
        for key, row in self.step_rows.items():
            row.set_state("done" if key == "check" else "pending")
        self.stack.fade_to(self.working_page)
        self.cancel_event = threading.Event()
        self.work_started = time.monotonic()
        self.last_eta = None
        self.elapsed_timer.start()
        out_dir, keep, cancel, preset = self.out_dir, self.keep_normal.isChecked(), self.cancel_event, self.preset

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
        if self.busy and self.cancel_event and self.stack.currentWidget() is self.working_page:
            self.cancel_event.set()
            self.stage_label.setText("Cancelling…")

    def _tick(self) -> None:
        elapsed = time.monotonic() - self.work_started
        text = f"Elapsed {fmt_time(elapsed)}"
        if self.last_eta is not None:
            text += f"  ·  about {fmt_time(self.last_eta)} left" if self.last_eta >= 1 else "  ·  almost done"
        self.time_label.setText(text)

    def _on_stage(self, key: str, text: str) -> None:
        self.stage_label.setText(text)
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
        self.progress.glide_to(int(frac * 1000))
        self.percent_label.setText(f"{int(frac * 100)}%")
        self.last_eta = eta
        self._tick()

    def _stop_work(self) -> None:
        self.busy = False
        self.elapsed_timer.stop()
        self._update_toolbar()

    def _on_cancelled(self) -> None:
        self._stop_work()
        self.stack.fade_to(self.review_page)
        self._update_name_note()

    def _on_failed(self, message: str) -> None:
        self._stop_work()
        self.stack.fade_to(self.review_page)
        QMessageBox.warning(self, APP_NAME, f"The export didn't finish.\n\n{message}")

    # ----- done -----

    def _on_finished(self, result: pipeline.Result) -> None:
        self._stop_work()
        if self.license:
            was_trial = self.license.status().kind == "trial"
            self.license.record_export()
            self._refresh_license_ui()
            if was_trial:
                self._record_trial_use()
        if self.settings.value("output/reveal", False, type=bool):
            show_in_folder(result.output_path)
        for row in self.step_rows.values():
            row.set_state("done")
        self.progress.glide_to(1000)
        self._build_done(result)
        QTimer.singleShot(250, lambda: self.stack.fade_to(self.done_page))

    def _build_done(self, result: pipeline.Result) -> None:
        page = self._replace_page("done_page")
        info = self.analysis.info
        out = result.out_info
        content = QWidget()
        col = QVBoxLayout(content)
        col.setContentsMargins(20, 18, 20, 18)
        col.setSpacing(16)

        head, hlay = panel(18, 10)
        trow = QHBoxLayout()
        trow.setSpacing(10)
        trow.addWidget(StatusIcon("good" if result.all_ok else "warning", 20))
        trow.addWidget(label("Export complete" if result.all_ok else "Export finished with warnings", "PageTitle"))
        trow.addStretch(1)
        trow.addWidget(label(f"Took {fmt_time(result.seconds)}", "Muted"))
        hlay.addLayout(trow)
        path = label(result.output_path, "Muted", selectable=True)
        hlay.addWidget(path)
        if result.normal_copy_path:
            hlay.addWidget(label(f"Unpatched copy: {result.normal_copy_path}", "Faint", selectable=True))
        brow = QHBoxLayout()
        brow.setSpacing(8)
        reveal = Button("Reveal in Finder" if IS_MAC else ("Show in Explorer" if IS_WINDOWS else "Open Folder"), "primary")
        reveal.clicked.connect(lambda: show_in_folder(result.output_path))
        studio = Button("Open TikTok Studio", "secondary")
        studio.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(TIKTOK_STUDIO_URL)))
        again = Button("New Export", "ghost")
        again.setToolTip("New export (Ctrl+N / ⌘N)")
        again.clicked.connect(self._new_export)
        for b in (reveal, studio, again):
            brow.addWidget(b)
        brow.addStretch(1)
        hlay.addSpacing(4)
        hlay.addLayout(brow)
        col.addWidget(head)

        row = QHBoxLayout()
        row.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(16)
        cmp_panel, clay = panel()
        clay.addLayout(panel_header("Source and Output"))
        if out:
            steady = not self.analysis.timing or self.analysis.timing.is_steady
            clay.addWidget(CompareTable([
                ("Resolution", f"{info.width} × {info.height}", f"{out.width} × {out.height}"),
                ("Frame rate", fmt_fps(info.avg_fps) + ("" if steady else ", uneven"), f"{fmt_fps(out.avg_fps)}, constant"),
                ("Video", f"{info.vcodec.upper()}, {fmt_mbps(info.video_bitrate)}", f"H.264, {fmt_mbps(out.video_bitrate)}"),
                ("Audio", info.acodec.upper() or "None", f"AAC, {out.sample_rate / 1000:g} kHz stereo"),
                ("File size", fmt_size(info.size_bytes), fmt_size(out.size_bytes)),
                ("On TikTok", "Re-compressed by TikTok", "Served as uploaded"),
            ]))
        left.addWidget(cmp_panel)
        ver, vlay = panel(spacing=0)
        passed = sum(1 for c in result.checks if c.ok)
        vlay.addLayout(panel_header("Verification", f"{passed} of {len(result.checks)} passed"))
        vlay.addSpacing(4)
        for i, c in enumerate(result.checks):
            if i:
                vlay.addWidget(separator())
            vlay.addWidget(IssueRow("good" if c.ok else "problem", c.title, c.detail))
        left.addWidget(ver)
        left.addStretch(1)
        row.addLayout(left, 1)

        right_box = QWidget()
        right_box.setFixedWidth(380)
        right = QVBoxLayout(right_box)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(16)
        up, ulay = panel(spacing=0)
        ulay.addLayout(panel_header("Upload Checklist"))
        ulay.addSpacing(6)
        for i, (title, detail) in enumerate(checks_mod.UPLOAD_STEPS, start=1):
            if i > 1:
                ulay.addWidget(separator())
            r = QHBoxLayout()
            r.setContentsMargins(0, 10, 0, 10)
            r.setSpacing(10)
            num = QLabel(str(i))
            num.setFixedSize(20, 20)
            num.setAlignment(Qt.AlignCenter)
            num.setStyleSheet(f"border: 1px solid {theme.BORDER_2}; border-radius: 10px; color: {theme.TEXT_2};"
                              "font-size: 11px; font-weight: 600;")
            r.addWidget(num, 0, Qt.AlignTop)
            t = QVBoxLayout()
            t.setSpacing(2)
            t.addWidget(label(title, "Strong", wrap=True))
            t.addWidget(label(detail, "Muted", wrap=True))
            r.addLayout(t, 1)
            holder = QWidget()
            holder.setLayout(r)
            holder.setAccessibleName(f"Step {i}: {title}. {detail}")
            ulay.addWidget(holder)
        right.addWidget(up)
        right.addStretch(1)
        row.addWidget(right_box, 0, Qt.AlignTop)
        col.addLayout(row)

        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll(content))

    # ----- what's new -----

    def _maybe_whats_new(self) -> None:
        last = self.settings.value("app/last_version", "", type=str)
        self.settings.setValue("app/last_version", VERSION)
        if whats_new.should_show(last, VERSION) and self.settings.value("app/show_whats_new", True, type=bool):
            self.show_whats_new(last)

    def show_whats_new(self, since: str = "1.0.0") -> None:
        sections = whats_new.notes_since(since, VERSION) or whats_new.notes_since("0", VERSION)[:1]
        text = "".join(f"<p><b>Version {v}</b></p><ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>"
                       for v, items in sections)
        box = QMessageBox(self)
        box.setWindowTitle("What's New")
        box.setIconPixmap(theme.icon_pixmap(56))
        box.setTextFormat(Qt.RichText)
        box.setText(f"<h3 style='margin:0'>What's new in CrispClip {VERSION}</h3>{text}")
        box.exec()

    # ----- Veyra (third-party, Windows) -----

    def _open_in_veyra(self) -> None:
        if not self.analysis:
            return
        g = gpu.graphics()
        exe = veyra.find(self.settings.value("veyra/path", "", type=str))
        if exe:
            self.settings.setValue("veyra/path", exe)  # found once, opens instantly next time
        if not exe:
            box = QMessageBox(self)
            box.setWindowTitle("Veyra")
            box.setText("Veyra isn't installed yet.")
            box.setInformativeText(
                "Veyra is a free Windows app, made by others, that adds a DLSS 5-style look on NVIDIA RTX "
                "cards. Download Veyra-…-NVIDIA-win64-setup.exe only from its GitHub Releases page; fake sites "
                "have spread infected copies.\n\nAlready installed? Click Locate Veyra and choose Veyra.exe "
                "(usually in AppData\\Local\\Programs\\Veyra (NVIDIA)).")
            get = box.addButton("Get Veyra", QMessageBox.AcceptRole)
            locate = box.addButton("Locate Veyra…", QMessageBox.ActionRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            if box.clickedButton() is get:
                QDesktopServices.openUrl(QUrl(veyra.RELEASES_URL))
                return
            if box.clickedButton() is not locate:
                return
            path, _ = QFileDialog.getOpenFileName(self, "Locate Veyra", veyra.locate_start_folder(), "Programs (*.exe)")
            if not path:
                return
            if not veyra.looks_like_veyra(path):
                QMessageBox.warning(self, APP_NAME, "That doesn't look like Veyra.exe.")
                return
            self.settings.setValue("veyra/path", path)
            exe = path
        started = time.time()
        try:
            veyra.open_clip(exe, self.analysis.info.path)
        except OSError as exc:
            QMessageBox.warning(self, APP_NAME, f"Veyra couldn't be opened.\n\n{exc}")
            return
        self._watch_veyra(exe, started)
        note = "" if g.dlss5 else ("\n\nVeyra's DLSS 5 look needs an NVIDIA RTX graphics card; this computer has "
                                   f"{g.primary}.")
        QMessageBox.information(
            self, APP_NAME,
            "Veyra is opening your clip on its Professional page.\n\n"
            "1. At the top, choose List. In the Picture tab, turn on NR (RTX50 · NVIDIA original on RTX 50 cards, "
            "RTX20–50 · SF on others). Start with 1 layer and total strength 1.5–2.\n"
            "2. Pause on a close-up and hold V to compare. The effect mainly changes people and faces seen up "
            "close, so wide gameplay shots change little.\n"
            "3. Move the mouse to the bottom edge, open Export, choose MP4 at 20–30 Mbps and save it next to "
            "your clip.\n\n"
            f"When the export finishes, CrispClip picks it up automatically for your TikTok export.{note}")

    def _watch_veyra(self, exe: str, started: float) -> None:
        clip = self.analysis.info.path
        self.veyra_watcher = veyra.ExportWatcher(veyra.default_watch_folders(clip, exe), started, exclude=clip)
        self.veyra_deadline = started + 3 * 3600
        if not hasattr(self, "veyra_timer"):
            self.veyra_timer = QTimer(self)
            self.veyra_timer.setInterval(3000)
            self.veyra_timer.timeout.connect(self._poll_veyra)
        self.veyra_timer.start()
        self.update_note.setText("Waiting for Veyra's export…")
        self.update_note.setVisible(True)
        self.veyra_stop.setVisible(True)

    def _stop_veyra_watch(self, note: str = "") -> None:
        if hasattr(self, "veyra_timer"):
            self.veyra_timer.stop()
        self.veyra_stop.setVisible(False)
        self.update_note.setText(note)
        self.update_note.setVisible(bool(note))

    def _poll_veyra(self) -> None:
        if time.time() > self.veyra_deadline:
            self._stop_veyra_watch()
            return
        if self.busy:
            return
        path = self.veyra_watcher.poll()
        if path:
            self._stop_veyra_watch(f"Loaded Veyra's export: {os.path.basename(path)}")
            self.open_video(path)

    # ----- license -----

    def _license_allows_export(self) -> bool:
        if not self.license:
            QMessageBox.critical(self, APP_NAME, "CrispClip's license data couldn't be read, so exporting is "
                                                 f"turned off. Reinstall CrispClip.\n\n{self.license_error}")
            return False
        status = self.license.status()
        if status.can_export:
            return True
        if status.kind == "clock":
            QMessageBox.warning(self, APP_NAME, "Your computer's date and time look wrong, so your monthly license "
                                                "can't be checked. Set the correct date and time, then try again.")
            return False
        self.open_license()
        return bool(self.license and self.license.status().can_export)

    def open_license(self, start: str | None = None) -> None:
        if not self.license:
            self._license_allows_export()
            return
        dialog = LicenseDialog(self.license, self, start=start)
        dialog.activated.connect(lambda _s: self._refresh_license_ui())
        dialog.exec()
        self._refresh_license_ui()

    def open_settings(self, page: str = "General") -> None:
        self.settings_dialog = SettingsDialog(self, page)
        self.settings_dialog.exec()
        self.settings_dialog = None
        self._refresh_license_ui()
        default = preset_for(self.settings.value("output/preset", "max", type=str))
        self.preset_hint.setText(f"{default.name}  ·  {default.summary}")
        if not self.analysis:
            self.preset = default

    def _refresh_license_ui(self) -> None:
        if not hasattr(self, "license_button"):
            return
        if not self.license:
            self.license_button.setText("License Error")
            return
        status = self.license.status()
        self.license_button.setText(status.chip_text)
        self.license_button.setToolTip(status.short_text + ". Click for details.")
        soon = status.kind == "active" and status.plan == "monthly" and (status.days_left or 0) <= 3
        self.license_button.variant = ("ghost" if status.kind == "active" and not soon else
                                       "secondary" if status.kind in ("trial", "active") else "primary")
        self.license_button.updateGeometry()
        self.license_button.update()
        note = getattr(self, "trial_note", None)
        if note is not None:
            try:
                if status.kind == "trial":
                    note.setText(f"Free trial: {status.trial_left} of 3 exports left")
                elif status.kind == "moved":
                    note.setText("This license was moved to another computer.")
                elif status.kind == "expired":
                    note.setText("Your monthly license ended. Renew to export.")
                elif not status.can_export:
                    note.setText("Free exports used. Buy a license to export.")
                else:
                    note.setText("")
            except RuntimeError:  # the label belonged to a review page that was rebuilt
                pass

    def _license_startup(self) -> None:
        """Quietly check cancelled keys and any pending order (online only); remind about renewals."""
        if not self.license:
            return
        lic = self.license
        order = lic.pending_order()
        url = shop_config.load().get("orders_url")

        def work():
            lic.refresh_revoked()
            if lic.trial_unsynced() > 0 and shop_config.is_set(url):  # free exports made while offline
                try:
                    ids = fingerprint.hardware_ids()
                    sent = 0
                    for _ in range(min(lic.trial_unsynced(), 3)):
                        result = trial_server.call(url, ids, use=True)
                        sent += 1
                    lic.sync_trial(result["used"], sent)
                except Exception:  # noqa: BLE001
                    pass
            if order and order.get("via") == "sheet" and shop_config.is_set(url):
                try:
                    self.bridge.orderChecked.emit(shop_orders.status(url, order["order_id"], lic.machine_id))
                except Exception:  # noqa: BLE001 - offline: try again next launch
                    pass

        threading.Thread(target=work, daemon=True).start()
        days = lic.renew_warning()
        if days is not None:
            self.update_note.setText(f"Monthly license ends in {max(days, 0)} day(s)")
            self.update_note.setVisible(True)
        self._refresh_license_ui()

    def _on_order_checked(self, result: dict) -> None:
        if result.get("status") == "sent" and result.get("key") and self.license:
            try:
                status = self.license.activate(result["key"])
            except LicenseError:
                return
            self._refresh_license_ui()
            QMessageBox.information(self, APP_NAME, f"Your license is active: {status.short_text}. Thank you!")
        elif result.get("status") == "rejected" and self.license:
            self.license.set_pending_order(None)
            note = f": {result['note']}" if result.get("note") else "."
            QMessageBox.warning(self, APP_NAME, f"Your order couldn't be confirmed{note} Contact us if you've paid.")

    # ----- updates -----

    def _update_clicked(self) -> None:
        if self.pending_update:
            self.open_update_dialog()
        else:
            self.check_updates(manual=True)

    def _set_update_button(self) -> None:
        if self.pending_update:
            v = self.pending_update.version
            self.update_btn.setText(f"Update to {v}" if not self.pending_update.required else f"Required Update {v}")
            self.update_btn.variant = "primary"
        else:
            self.update_btn.setText("Checking…" if self.checking_updates else "Check for Updates")
            self.update_btn.variant = "ghost"
        self.update_btn.setEnabled(not self.checking_updates)
        self.update_btn.updateGeometry()
        self.update_btn.update()

    def check_updates(self, manual: bool) -> None:
        if self.checking_updates:
            return
        self.checking_updates = True
        if manual:
            self._set_update_button()

        def work():
            try:
                info = updates.check()
                if info:
                    self.bridge.updateFound.emit(info, manual)
                else:
                    self.bridge.updateNone.emit(manual)
            except Exception as exc:  # noqa: BLE001 - never interrupt the user for a failed background check
                self.bridge.updateError.emit(str(exc), manual)

        threading.Thread(target=work, daemon=True).start()

    def _on_update_found(self, info: updates.UpdateInfo, manual: bool) -> None:
        self.checking_updates = False
        self.settings.setValue("updates/last_check", time.time())
        self.pending_update = info
        self._set_update_button()
        if self.settings_dialog:
            self.settings_dialog.on_update_result("found", f"Version {info.version} is available.")
        if not self.busy:
            self.open_update_dialog()

    def _on_update_none(self, manual: bool) -> None:
        self.checking_updates = False
        self.settings.setValue("updates/last_check", time.time())
        self._set_update_button()
        if not manual:
            return
        if self.settings_dialog:
            self.settings_dialog.on_update_result("none", f"You're up to date. {VERSION} is the newest version.")
        else:
            QMessageBox.information(self, APP_NAME, f"You're up to date.\n\nCrispClip {VERSION} is the newest version.")

    def _on_update_error(self, message: str, manual: bool) -> None:
        self.checking_updates = False
        self._set_update_button()
        if not manual:
            return
        if self.settings_dialog:
            self.settings_dialog.on_update_result("error", message)
        else:
            QMessageBox.warning(self, APP_NAME, message)

    def open_update_dialog(self) -> None:
        if self.pending_update:
            UpdateDialog(self.pending_update, self.settings, self).exec()

    _open_update_dialog = open_update_dialog  # older name

    def closeEvent(self, event):
        if self.busy and self.cancel_event and not self.cancel_event.is_set():
            answer = QMessageBox.question(self, APP_NAME, "An export is still running. Stop it and quit?")
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.cancel_event.set()
        event.accept()
