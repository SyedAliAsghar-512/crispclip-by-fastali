"""Reusable building blocks for the CrispClip window."""

from __future__ import annotations

import os

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QFileDialog, QFrame, QGraphicsDropShadowEffect, QGridLayout, QHBoxLayout,
                               QLabel, QSizePolicy, QVBoxLayout, QWidget)

from . import theme

VIDEO_EXTENSIONS = (".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".3gp", ".mts", ".m2ts", ".ts", ".wmv", ".flv")
VIDEO_FILTER = "Videos (" + " ".join(f"*{e}" for e in VIDEO_EXTENSIONS) + ");;All files (*)"


def label(text: str = "", name: str | None = None, wrap: bool = False, selectable: bool = False) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    if selectable:
        lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lbl


def card(name: str = "Card", margins: int = 22, spacing: int = 14) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName(name)
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(margins, margins, margins, margins)
    lay.setSpacing(spacing)
    return frame, lay


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())


def shadow(widget: QWidget, blur: int = 40, alpha: int = 110) -> None:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, 10)
    effect.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(effect)


class Badge(QLabel):
    """A round colored icon for a finding level."""

    def __init__(self, level: str, size: int = 26):
        super().__init__(theme.LEVEL_GLYPHS[level])
        color = theme.LEVEL_COLORS[level]
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet(f"background: {theme.alpha(color, 38)}; color: {color}; border: 1px solid {theme.alpha(color, 102)};"
                           f"border-radius: {size // 2}px; font-weight: 800; font-size: {int(size * 0.5)}px;")


class Pill(QLabel):
    def __init__(self, text: str, color: str):
        super().__init__(text)
        self.setStyleSheet(f"background: {theme.alpha(color, 34)}; color: {color}; border: 1px solid {theme.alpha(color, 85)};"
                           "border-radius: 11px; padding: 3px 10px; font-size: 12px; font-weight: 700;")


class DropZone(QFrame):
    fileChosen = Signal(str)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._hover = False
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(10)
        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignCenter)
        self.icon.setPixmap(self._upload_icon(84))
        title = label("Drop your video here", "H2")
        title.setAlignment(Qt.AlignCenter)
        sub = label("or click to choose a file  ·  MP4, MOV, MKV and more", "Muted")
        sub.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.icon)
        lay.addSpacing(6)
        lay.addWidget(title)
        lay.addWidget(sub)

    @staticmethod
    def _upload_icon(size: int) -> QPixmap:
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        tint = QColor(theme.ACCENT)
        tint.setAlpha(51)
        p.setBrush(tint)
        p.drawEllipse(QRectF(0, 0, size, size))
        pen = QPen(QColor(theme.ACCENT_2), size * 0.07, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        c = size / 2
        p.drawLine(QPointF(c, size * 0.28), QPointF(c, size * 0.62))
        p.drawLine(QPointF(c - size * 0.14, size * 0.42), QPointF(c, size * 0.28))
        p.drawLine(QPointF(c + size * 0.14, size * 0.42), QPointF(c, size * 0.28))
        p.drawLine(QPointF(size * 0.30, size * 0.72), QPointF(size * 0.70, size * 0.72))
        p.end()
        return pm

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        path = QPainterPath()
        path.addRoundedRect(r, 20, 20)
        p.fillPath(path, QColor(theme.SURFACE_2 if self._hover else theme.SURFACE))
        pen = QPen(QColor(theme.ACCENT_2 if self._hover else theme.BORDER), 2, Qt.DashLine)
        pen.setDashPattern([6, 5])
        p.setPen(pen)
        p.drawPath(path)
        p.end()

    def _set_hover(self, on: bool):
        self._hover = on
        self.update()

    def enterEvent(self, e):
        self._set_hover(True)

    def leaveEvent(self, e):
        self._set_hover(False)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            path, _ = QFileDialog.getOpenFileName(self, "Choose a video", os.path.expanduser("~"), VIDEO_FILTER)
            if path:
                self.fileChosen.emit(path)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._set_hover(True)

    def dragLeaveEvent(self, e):
        self._set_hover(False)

    def dropEvent(self, e):
        self._set_hover(False)
        for url in e.mimeData().urls():
            if url.isLocalFile():
                self.fileChosen.emit(url.toLocalFile())
                return


class StatTile(QFrame):
    def __init__(self, caption: str, value: str, note: str = "", note_color: str | None = None):
        super().__init__()
        self.setObjectName("SubCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)
        lay.addWidget(label(caption.upper(), "Eyebrow"))
        lay.addWidget(label(value, "StatValue"))
        n = label(note, "Faint", wrap=True)
        if note_color:
            n.setStyleSheet(f"color: {note_color}; font-weight: 600;")
        lay.addWidget(n)


class FindingRow(QFrame):
    def __init__(self, level: str, title: str, detail: str, fix: str = ""):
        super().__init__()
        color = theme.LEVEL_COLORS[level]
        self.setStyleSheet(f"FindingRow {{ background: {theme.alpha(color, 18)}; border: 1px solid {theme.alpha(color, 70)}; border-radius: 12px; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(12)
        lay.addWidget(Badge(level), 0, Qt.AlignTop)
        body = QVBoxLayout()
        body.setSpacing(3)
        t = label(title, "H3", wrap=True)
        body.addWidget(t)
        body.addWidget(label(detail, "Muted", wrap=True))
        if fix:
            f = label(f"<b>How to avoid it:</b> {fix}", wrap=True)
            f.setStyleSheet(f"color: {theme.ACCENT_2}; font-size: 12px;")
            body.addWidget(f)
        lay.addLayout(body, 1)


class PresetCard(QFrame):
    clicked = Signal(str)

    def __init__(self, key: str, name: str, tagline: str, description: str, badge: str = ""):
        super().__init__()
        self.key = key
        self.setCursor(Qt.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)
        top = QHBoxLayout()
        self.radio = QLabel()
        self.radio.setFixedSize(18, 18)
        top.addWidget(self.radio)
        top.addSpacing(6)
        top.addWidget(label(name, "H3"))
        top.addStretch(1)
        if badge:
            top.addWidget(Pill(badge, theme.ACCENT_2))
        lay.addLayout(top)
        tl = label(tagline)
        tl.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; padding-left: 24px;")
        lay.addWidget(tl)
        d = label(description, "Muted", wrap=True)
        d.setStyleSheet("padding-left: 24px;")
        lay.addWidget(d)
        self.set_selected(False)

    def set_selected(self, on: bool):
        border = theme.ACCENT if on else theme.BORDER
        bg = theme.SURFACE_3 if on else theme.SURFACE_2
        self.setStyleSheet(f"PresetCard {{ background: {bg}; border: 2px solid {border}; border-radius: 14px; }}")
        fill = theme.ACCENT if on else "transparent"
        self.radio.setStyleSheet(f"border: 2px solid {border}; border-radius: 9px; background: {fill};")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self.key)


class StepRow(QWidget):
    def __init__(self, text: str):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(12)
        self.dot = QLabel()
        self.dot.setFixedSize(22, 22)
        self.dot.setAlignment(Qt.AlignCenter)
        self.text = label(text)
        lay.addWidget(self.dot)
        lay.addWidget(self.text, 1)
        self.set_state("pending")

    def set_state(self, state: str):
        if state == "done":
            self.dot.setText("✓")
            self.dot.setStyleSheet(f"background: {theme.LEVEL_COLORS['good']}; color: {theme.BG};"
                                   "border-radius: 11px; font-weight: 900; font-size: 12px;")
            self.text.setStyleSheet(f"color: {theme.MUTED};")
        elif state == "active":
            self.dot.setText("")
            self.dot.setStyleSheet(f"background: {theme.ACCENT}; border: 4px solid {theme.alpha(theme.ACCENT, 85)}; border-radius: 11px;")
            self.text.setStyleSheet(f"color: {theme.TEXT}; font-weight: 700;")
        else:
            self.dot.setText("")
            self.dot.setStyleSheet(f"border: 2px solid {theme.BORDER}; border-radius: 11px;")
            self.text.setStyleSheet(f"color: {theme.FAINT};")


class CompareTable(QWidget):
    """Before/after rows: label | before | after."""

    def __init__(self, rows: list[tuple[str, str, str]]):
        super().__init__()
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(10)
        for col, head in enumerate(("", "YOUR FILE", "CRISPCLIP HD")):
            grid.addWidget(label(head, "Eyebrow"), 0, col)
        for r, (name, before, after) in enumerate(rows, start=1):
            grid.addWidget(label(name, "Muted"), r, 0)
            grid.addWidget(label(before), r, 1)
            a = label(after)
            a.setStyleSheet("font-weight: 700;")
            grid.addWidget(a, r, 2)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)


def rounded_pixmap(path: str, width: int, height: int, radius: int = 12) -> QPixmap:
    src = QPixmap(path)
    out = QPixmap(width, height)
    out.fill(Qt.transparent)
    if src.isNull():
        return out
    scaled = src.scaled(width, height, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, width, height), radius, radius)
    p.setClipPath(clip)
    p.fillRect(out.rect(), QColor("#000"))
    p.drawPixmap((width - scaled.width()) // 2, (height - scaled.height()) // 2, scaled)
    p.end()
    return out


def bold_font(px: int) -> QFont:
    f = QFont()
    f.setPixelSize(px)
    f.setBold(True)
    return f
