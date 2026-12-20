"""Settings: where exports are saved, updates, license, and about."""

from __future__ import annotations

import os
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QSettings, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QRadioButton, QVBoxLayout, QWidget)

from .. import APP_NAME, CREDIT_LINE, DEVELOPER, VERSION
from ..core import gpu, updates
from ..core.presets import PRESETS
from ..core.tools import tool_summary
from . import theme
from .license_dialog import LicenseDetails, show_move_help
from .widgets import Button, FadeStack, label, separator

if TYPE_CHECKING:
    from .main_window import MainWindow

PAGES = ("General", "Updates", "License", "About")


# ----- export settings, read by the main window -----

def save_mode(settings: QSettings) -> str:
    """'video' = next to each video (default), 'folder' = always the chosen folder."""
    mode = settings.value("output/mode", "", type=str)
    if mode in ("video", "folder"):
        return mode
    return "folder" if settings.value("output/folder", "", type=str) else "video"  # older versions


def default_out_dir(settings: QSettings, video_path: str) -> str:
    folder = settings.value("output/folder", "", type=str)
    if save_mode(settings) == "folder" and folder and os.path.isdir(folder):
        return folder
    return os.path.dirname(os.path.abspath(video_path))


def section(text: str) -> QLabel:
    return label(text.upper(), "Section")


class SettingsDialog(QDialog):
    def __init__(self, window: "MainWindow", page: str = "General"):
        super().__init__(window)
        self.window_ = window
        self.settings: QSettings = window.settings
        self.setWindowTitle("Settings")
        self.setMinimumSize(720, 500)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QWidget()
        side.setObjectName("SettingsSide")
        side.setFixedWidth(176)
        side.setStyleSheet(f"#SettingsSide {{ background: {theme.PANEL}; border-right: 1px solid {theme.BORDER}; }}")
        slay = QVBoxLayout(side)
        slay.setContentsMargins(12, 18, 12, 12)
        slay.addWidget(label("Settings", "PanelTitle"))
        slay.addSpacing(8)
        self.nav = QListWidget()
        self.nav.setObjectName("SettingsNav")
        self.nav.setAccessibleName("Settings sections")
        for name in PAGES:
            QListWidgetItem(name, self.nav)
        slay.addWidget(self.nav, 1)
        root.addWidget(side)

        right = QVBoxLayout()
        right.setContentsMargins(26, 22, 26, 18)
        self.stack = FadeStack()
        self.pages = {"General": self._general(), "Updates": self._updates(), "License": self._license(),
                      "About": self._about()}
        for w in self.pages.values():
            self.stack.addWidget(w)
        right.addWidget(self.stack, 1)
        close = Button("Done", "primary")
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close)
        right.addLayout(row)
        root.addLayout(right, 1)

        self.nav.currentRowChanged.connect(lambda i: self.show_page(PAGES[i], animate=True))
        self.nav.setCurrentRow(PAGES.index(page) if page in PAGES else 0)
        self.show_page(PAGES[self.nav.currentRow()], animate=False)

    def show_page(self, name: str, animate: bool = True) -> None:
        if name == "License":
            self._refresh_license()
        if name == "Updates":
            self._refresh_updates()
        (self.stack.fade_to if animate else self.stack.setCurrentWidget)(self.pages[name])
        if self.nav.currentRow() != PAGES.index(name):
            self.nav.setCurrentRow(PAGES.index(name))

    @staticmethod
    def _page(title: str) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(label(title, "PageTitle"))
        lay.addSpacing(4)
        return page, lay

    # ----- general -----
    def _general(self) -> QWidget:
        page, lay = self._page("General")
        lay.addWidget(section("Save exports to"))
        self.mode_video = QRadioButton("The same folder as the video")
        self.mode_folder = QRadioButton("This folder:")
        group = QButtonGroup(page)
        group.addButton(self.mode_video)
        group.addButton(self.mode_folder)
        lay.addWidget(self.mode_video)
        frow = QHBoxLayout()
        frow.setSpacing(8)
        frow.addWidget(self.mode_folder)
        self.folder_field = QLineEdit(self.settings.value("output/folder", "", type=str)
                                      or os.path.join(os.path.expanduser("~"), "Movies" if os.name != "nt" else "Videos"))
        self.folder_field.setObjectName("Path")
        self.folder_field.setReadOnly(True)
        self.folder_field.setAccessibleName("Export folder")
        self.folder_field.setCursorPosition(0)
        frow.addWidget(self.folder_field, 1)
        choose = Button("Choose…", "secondary")
        choose.clicked.connect(self._choose_folder)
        frow.addWidget(choose)
        lay.addLayout(frow)
        (self.mode_folder if save_mode(self.settings) == "folder" else self.mode_video).setChecked(True)
        self.mode_video.toggled.connect(self._save_mode)
        lay.addWidget(label("Files are named output.mp4, then output1.mp4, output2.mp4 and so on. Nothing is "
                            "overwritten.", "Faint", wrap=True))
        lay.addSpacing(8)
        lay.addWidget(section("Default quality"))
        current = self.settings.value("output/preset", "max", type=str)
        qgroup = QButtonGroup(page)
        for p in PRESETS.values():
            radio = QRadioButton(f"{p.name}  ·  {p.summary.split(' · H.264 ')[1].split(',')[0]}")
            radio.setChecked(p.key == current or (current not in PRESETS and p.key == "max"))
            radio.toggled.connect(lambda on, k=p.key: on and self.settings.setValue("output/preset", k))
            qgroup.addButton(radio)
            lay.addWidget(radio)
            hint = label(p.description, "Faint", wrap=True)
            hint.setContentsMargins(24, 0, 0, 2)
            lay.addWidget(hint)
        lay.addSpacing(8)
        lay.addWidget(section("Exports"))
        self.keep_normal = self._check("Also save an unpatched copy by default", "output/keep_normal", False,
                                       "A normal MP4 for Instagram, YouTube or editing.")
        lay.addWidget(self.keep_normal)
        self.reveal = self._check("Show the file when an export finishes", "output/reveal", False,
                                  "Opens the folder with the exported video selected.")
        lay.addWidget(self.reveal)
        lay.addSpacing(8)
        lay.addWidget(section("After updates"))
        lay.addWidget(self._check("Show what's new after CrispClip updates", "app/show_whats_new", True))
        lay.addStretch(1)
        return page

    def _check(self, text: str, key: str, default: bool, tip: str = "") -> QCheckBox:
        box = QCheckBox(text)
        box.setChecked(self.settings.value(key, default, type=bool))
        if tip:
            box.setToolTip(tip)
        box.toggled.connect(lambda on: self.settings.setValue(key, on))
        return box

    def _save_mode(self):
        self.settings.setValue("output/mode", "video" if self.mode_video.isChecked() else "folder")
        if self.mode_folder.isChecked() and not self.settings.value("output/folder", "", type=str):
            self.settings.setValue("output/folder", self.folder_field.text())

    def _choose_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Save Exports To", self.folder_field.text())
        if path:
            self.folder_field.setText(path)
            self.folder_field.setCursorPosition(0)
            self.settings.setValue("output/folder", path)
            self.mode_folder.setChecked(True)
            self._save_mode()

    # ----- updates -----
    def _updates(self) -> QWidget:
        page, lay = self._page("Updates")
        lay.addWidget(section("Version"))
        self.version_label = label(f"CrispClip {VERSION}", "Big")
        lay.addWidget(self.version_label)
        self.last_check = label("", "Muted")
        lay.addWidget(self.last_check)
        self.update_state = label("", wrap=True)
        lay.addWidget(self.update_state)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.check_btn = Button("Check for Updates", "primary")
        self.check_btn.clicked.connect(self._check_now)
        news = Button("What's New", "secondary")
        news.clicked.connect(lambda: self.window_.show_whats_new())
        row.addWidget(self.check_btn)
        row.addWidget(news)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addSpacing(8)
        lay.addWidget(section("Automatic updates"))
        lay.addWidget(label("CrispClip checks for updates every time it opens and shows what's new before "
                            "installing, so you always have the latest fixes. On Windows the update installs "
                            "and reopens CrispClip by itself; on Mac, drag the new version into Applications.",
                            "Muted", wrap=True))
        lay.addStretch(1)
        return page

    def _refresh_updates(self):
        last = self.settings.value("updates/last_check", 0.0, type=float)
        self.last_check.setText("Last checked " + (time.strftime("%d %b %Y at %H:%M", time.localtime(last))
                                                  if last else "never"))
        pending = self.window_.pending_update
        if pending:
            self.update_state.setText(f"Version {pending.version} is available.")
            self.update_state.setStyleSheet(f"color: {theme.LEVEL_COLORS['info']};")
            self.check_btn.setText(f"Install {pending.version}…")
        else:
            self.update_state.setText("")
            self.check_btn.setText("Check for Updates")

    def _check_now(self):
        if self.window_.pending_update:
            self.window_.open_update_dialog()
            return
        self.check_btn.setEnabled(False)
        self.update_state.setStyleSheet("")
        self.update_state.setText("Checking…")
        self.window_.check_updates(manual=True)

    def on_update_result(self, kind: str, text: str):
        """Called by the main window when a check it started finishes."""
        self.check_btn.setEnabled(True)
        color = {"none": theme.LEVEL_COLORS["good"], "found": theme.LEVEL_COLORS["info"],
                 "error": theme.LEVEL_COLORS["warning"]}[kind]
        self._refresh_updates()
        self.update_state.setText(text)
        self.update_state.setStyleSheet(f"color: {color};")

    # ----- license -----
    def _license(self) -> QWidget:
        page, lay = self._page("License")
        lic = self.window_.license
        if not lic:
            lay.addWidget(label("CrispClip's license data couldn't be read. Reinstall CrispClip.", "Muted", wrap=True))
            lay.addStretch(1)
            return page
        self.details = LicenseDetails(lic)
        lay.addWidget(self.details)
        lay.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.enter_btn = Button("Enter Key", "ghost")
        self.enter_btn.clicked.connect(lambda: self._open_license("activate"))
        self.move_btn = Button("Move to Another Computer…", "ghost")
        self.move_btn.clicked.connect(lambda: show_move_help(self, lic))
        self.upgrade_btn = Button("Upgrade to Lifetime", "secondary")
        self.upgrade_btn.clicked.connect(lambda: self._open_license("upgrade"))
        self.renew_btn = Button("Renew", "secondary")
        self.renew_btn.clicked.connect(lambda: self._open_license("renew"))
        self.buy_btn = Button("Buy License", "primary")
        self.buy_btn.clicked.connect(lambda: self._open_license("plans"))
        for b in (self.enter_btn, self.move_btn):
            row.addWidget(b)
        row.addStretch(1)
        for b in (self.upgrade_btn, self.renew_btn, self.buy_btn):
            row.addWidget(b)
        lay.addLayout(row)
        return page

    def _refresh_license(self):
        if not getattr(self, "details", None):
            return
        s = self.details.refresh()
        monthly = s.plan == "monthly" and s.kind in ("active", "expired")
        self.renew_btn.setVisible(monthly)
        self.upgrade_btn.setVisible(monthly)
        self.move_btn.setVisible(s.kind == "active")
        self.buy_btn.setVisible(s.kind not in ("active", "expired"))

    def _open_license(self, start: str):
        self.window_.open_license(start)
        self._refresh_license()

    # ----- about -----
    def _about(self) -> QWidget:
        page, lay = self._page("About")
        top = QHBoxLayout()
        top.setSpacing(14)
        icon = QLabel()
        icon.setPixmap(theme.icon_pixmap(64))
        top.addWidget(icon, 0, Qt.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(label(APP_NAME, "Big"))
        words.addWidget(label(f"Version {VERSION}", "Muted"))
        words.addWidget(label(CREDIT_LINE, "Strong"))
        top.addLayout(words, 1)
        lay.addLayout(top)
        lay.addSpacing(4)
        lay.addWidget(label("Prepares gameplay videos for full-quality TikTok uploads: checks the video, fixes frame "
                            "timing, exports 1080p H.264 and applies the HD upload patch.", "Muted", wrap=True))
        lay.addWidget(separator())
        g = gpu.graphics()
        lay.addWidget(label(f"Graphics: {g.primary}", "Faint", wrap=True))
        lay.addWidget(label(g.dlss_text, "Faint", wrap=True))
        lay.addWidget(label(f"{tool_summary()} (GPL) · tiktok-lossless-upload (MIT) · Qt for Python (LGPL)",
                            "Faint", wrap=True))
        lay.addWidget(label(f"Not affiliated with TikTok. © 2026 {DEVELOPER}", "Faint", wrap=True))
        lay.addStretch(1)
        row = QHBoxLayout()
        site = Button("Website", "secondary")
        site.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(updates.WEBSITE)))
        news = Button("What's New", "ghost")
        news.clicked.connect(lambda: self.window_.show_whats_new())
        row.addWidget(site)
        row.addWidget(news)
        row.addStretch(1)
        lay.addLayout(row)
        return page
