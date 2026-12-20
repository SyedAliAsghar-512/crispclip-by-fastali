"""Reusable building blocks: animated buttons, fading pages, smooth progress, panels."""

from __future__ import annotations

import os

from PySide6.QtCore import (QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QVariantAnimation,
                            Signal)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QFileDialog, QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QLabel,
                               QProgressBar, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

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


def panel(margins: int = 16, spacing: int = 12) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("Panel")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(margins, margins, margins, margins)
    lay.setSpacing(spacing)
    return frame, lay


def separator() -> QFrame:
    line = QFrame()
    line.setObjectName("Separator")
    line.setFrameShape(QFrame.NoFrame)
    return line


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())


def choose_video(parent) -> str:
    path, _ = QFileDialog.getOpenFileName(parent, "Open Video", os.path.expanduser("~"), VIDEO_FILTER)
    return path


class Button(QPushButton):
    """A flat button whose colors ease in and out on hover instead of switching instantly."""

    VARIANTS = {
        #            base                 hover                pressed              text           border
        "primary": (theme.ACCENT, theme.ACCENT_HOVER, theme.ACCENT_PRESS, "#FFFFFF", None),
        "secondary": (theme.PANEL_2, theme.PANEL_3, "#2A2A30", theme.TEXT, theme.BORDER_2),
        "ghost": ("#0018181B", theme.PANEL_2, theme.PANEL_3, theme.TEXT_2, None),
        "danger": (theme.PANEL_2, "#3A2427", "#30201F", "#FF7B72", theme.BORDER_2),
    }

    def __init__(self, text: str, variant: str = "secondary", large: bool = False, parent=None):
        super().__init__(text, parent)
        self.variant = variant
        self.large = large
        self._hover = 0.0
        self._keyboard_focus = False
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_Hover)
        f = QFont(self.font())
        f.setWeight(QFont.DemiBold)
        f.setPixelSize(14 if large else 13)
        self.setFont(f)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._set_hover)

    def _set_hover(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _animate(self, end: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(end)
        self._anim.start()

    def focusInEvent(self, event):
        # Show the focus ring only for keyboard navigation, like native apps do.
        self._keyboard_focus = event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason)
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self._keyboard_focus = False
        super().focusOutEvent(event)

    def enterEvent(self, event):
        self._animate(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._animate(0.0)
        super().leaveEvent(event)

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        return QSize(fm.horizontalAdvance(self.text()) + (40 if self.large else 28), 40 if self.large else 32)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, event):
        base, hover, pressed, fg, border = self.VARIANTS[self.variant]
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if not self.isEnabled():
            bg, text_color, edge = QColor(theme.PANEL_2), QColor(theme.FAINT), QColor(theme.BORDER)
        else:
            bg = QColor(pressed) if self.isDown() else theme.mix(QColor(base), QColor(hover), self._hover)
            text_color = QColor(fg)
            edge = theme.mix(QColor(border), QColor(theme.FAINT), self._hover) if border else None
        path = QPainterPath()
        path.addRoundedRect(r, 6, 6)
        p.fillPath(path, bg)
        if edge is not None:
            p.setPen(QPen(edge, 1))
            p.drawPath(path)
        if self.hasFocus() and self._keyboard_focus:
            ring = QPainterPath()
            ring.addRoundedRect(r.adjusted(1.5, 1.5, -1.5, -1.5), 5, 5)
            p.setPen(QPen(QColor(theme.ACCENT_HOVER), 2))
            p.drawPath(ring)
        p.setPen(text_color)
        p.setFont(self.font())
        p.drawText(r, Qt.AlignCenter, self.text())
        p.end()


class Segmented(QFrame):
    """A two-or-more option switch, like the quality choice."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], current: str, name: str = ""):
        super().__init__()
        self.setObjectName("Segmented")
        self.setAccessibleName(name)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(3)
        group = QButtonGroup(self)
        group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            b = QPushButton(text)
            b.setObjectName("Segment")
            b.setCheckable(True)
            b.setChecked(key == current)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _checked=False, k=key: self.changed.emit(k))
            group.addButton(b)
            lay.addWidget(b, 1)
            self.buttons[key] = b

    def current(self) -> str:
        return next((k for k, b in self.buttons.items() if b.isChecked()), "")


class FadeStack(QStackedWidget):
    """Switches pages with a short fade."""

    def fade_to(self, widget: QWidget, duration: int = 180) -> None:
        if widget is self.currentWidget():
            return
        self.setCurrentWidget(widget)
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", widget)
        anim.setDuration(duration)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.finished.connect(lambda: widget.setGraphicsEffect(None))
        anim.start(QPropertyAnimation.DeleteWhenStopped)


class SmoothProgress(QProgressBar):
    """A progress bar that glides to new values."""

    def __init__(self):
        super().__init__()
        self.setTextVisible(False)
        self.setRange(0, 1000)
        self._anim = QPropertyAnimation(self, b"value", self)
        self._anim.setDuration(320)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def glide_to(self, value: int) -> None:
        if value < self.value():
            self._anim.stop()
            self.setValue(value)
            return
        self._anim.stop()
        self._anim.setStartValue(self.value())
        self._anim.setEndValue(value)
        self._anim.start()

    def reset_to_zero(self) -> None:
        self._anim.stop()
        self.setValue(0)


class Spinner(QWidget):
    """A small rotating arc for the step that is running."""

    def __init__(self, size: int = 14):
        super().__init__()
        self.setFixedSize(size, size)
        self._angle = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(360.0)
        self._anim.setDuration(900)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._turn)

    def _turn(self, v) -> None:
        self._angle = float(v)
        self.update()

    def showEvent(self, e):
        self._anim.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self._anim.stop()
        super().hideEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        p.setPen(QPen(QColor(theme.PANEL_3), 2))
        p.drawEllipse(r)
        p.setPen(QPen(QColor(theme.ACCENT_HOVER), 2, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(r, int(-self._angle * 16), 100 * 16)
        p.end()


class StatusIcon(QLabel):
    def __init__(self, level: str, size: int = 16):
        super().__init__()
        self.setFixedSize(size, size)
        self.setPixmap(theme.status_pixmap(level, size))
        self.setAccessibleName(theme.LEVEL_NAMES[level])


class DropArea(QFrame):
    """Empty state: drop a file anywhere in the box, click it, or press Enter."""

    fileChosen = Signal(str)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Drop a video here, or press Enter to open a file")
        self.setMinimumSize(560, 340)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._t = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._set_t)

        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(8)
        icon = QLabel()
        icon.setAlignment(Qt.AlignCenter)
        icon.setPixmap(self._film_icon(44))
        lay.addWidget(icon)
        lay.addSpacing(6)
        title = label("Drop a video to get started", "PageTitle")
        title.setAlignment(Qt.AlignCenter)
        lay.addWidget(title)
        sub = label("MP4, MOV, MKV, WebM and other common formats", "Muted")
        sub.setAlignment(Qt.AlignCenter)
        lay.addWidget(sub)
        lay.addSpacing(12)
        self.open_button = Button("Open Video…", "primary")
        self.open_button.clicked.connect(self._choose)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.open_button)
        row.addStretch(1)
        lay.addLayout(row)

    @staticmethod
    def _film_icon(size: int) -> QPixmap:
        dpr = 2.0
        pm = QPixmap(int(size * dpr), int(size * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        s = float(size)
        p.setPen(QPen(QColor(theme.MUTED), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        body = QRectF(s * 0.12, s * 0.2, s * 0.76, s * 0.6)
        p.drawRoundedRect(body, 4, 4)
        for i in range(4):
            x = s * (0.2 + i * 0.18)
            p.drawLine(QPointF(x, s * 0.2), QPointF(x, s * 0.28))
            p.drawLine(QPointF(x, s * 0.72), QPointF(x, s * 0.8))
        p.setPen(QPen(QColor(theme.ACCENT_HOVER), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        c = s / 2
        p.drawLine(QPointF(c, s * 0.62), QPointF(c, s * 0.38))
        p.drawLine(QPointF(c - s * 0.09, s * 0.47), QPointF(c, s * 0.38))
        p.drawLine(QPointF(c + s * 0.09, s * 0.47), QPointF(c, s * 0.38))
        p.end()
        return pm

    def _set_t(self, v) -> None:
        self._t = float(v)
        self.update()

    def _highlight(self, on: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._t)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def _choose(self) -> None:
        path = choose_video(self)
        if path:
            self.fileChosen.emit(path)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)
        p.fillPath(path, theme.mix(theme.PANEL, theme.PANEL_2, self._t * 0.7))
        pen = QPen(theme.mix(theme.BORDER_2, theme.ACCENT, self._t), 1.5, Qt.DashLine)
        pen.setDashPattern([5, 4])
        p.setPen(pen)
        p.drawPath(path)
        p.end()

    def enterEvent(self, e):
        self._highlight(True)

    def leaveEvent(self, e):
        self._highlight(False)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._choose()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self._choose()
        else:
            super().keyPressEvent(e)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._highlight(True)

    def dragLeaveEvent(self, e):
        self._highlight(False)

    def dropEvent(self, e):
        self._highlight(False)
        for url in e.mimeData().urls():
            if url.isLocalFile():
                self.fileChosen.emit(url.toLocalFile())
                return


class PropertyList(QWidget):
    """Key/value rows, like a media inspector."""

    def __init__(self, rows: list[tuple[str, str]], key_width: int = 118):
        super().__init__()
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(7)
        for r, (key, value) in enumerate(rows):
            k = label(key, "Key")
            k.setFixedWidth(key_width)
            k.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            v = label(value, "Value", wrap=True, selectable=True)
            grid.addWidget(k, r, 0)
            grid.addWidget(v, r, 1)
        grid.setColumnStretch(1, 1)


class IssueRow(QWidget):
    def __init__(self, level: str, title: str, detail: str, fix: str = ""):
        super().__init__()
        self.setAccessibleName(f"{theme.LEVEL_NAMES[level]}: {title}. {detail} {fix}".strip())
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 10)
        lay.setSpacing(10)
        icon = StatusIcon(level)
        lay.addWidget(icon, 0, Qt.AlignTop)
        body = QVBoxLayout()
        body.setSpacing(2)
        body.addWidget(label(title, "Strong", wrap=True))
        body.addWidget(label(detail, "Muted", wrap=True))
        if fix:
            tip = label(f"<span style='color:{theme.TEXT_2}; font-weight:600'>Tip</span>"
                        f"<span style='color:{theme.MUTED}'>  {fix}</span>", wrap=True)
            body.addWidget(tip)
        lay.addLayout(body, 1)


class StepRow(QWidget):
    def __init__(self, text: str):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 3, 0, 3)
        lay.setSpacing(10)
        self.slot = QStackedWidget()
        self.slot.setFixedSize(16, 16)
        self.pending_icon = QLabel()
        self.pending_icon.setFixedSize(16, 16)
        self.pending_icon.setStyleSheet(f"border: 1.5px solid {theme.BORDER_2}; border-radius: 7px; margin: 1px;")
        self.spinner = Spinner(16)
        self.done_icon = StatusIcon("good")
        for w in (self.pending_icon, self.spinner, self.done_icon):
            self.slot.addWidget(w)
        self.text = label(text)
        lay.addWidget(self.slot)
        lay.addWidget(self.text, 1)
        self.set_state("pending")

    def set_state(self, state: str) -> None:
        if state == "done":
            self.slot.setCurrentWidget(self.done_icon)
            self.text.setStyleSheet(f"color: {theme.MUTED};")
        elif state == "active":
            self.slot.setCurrentWidget(self.spinner)
            self.text.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600;")
        else:
            self.slot.setCurrentWidget(self.pending_icon)
            self.text.setStyleSheet(f"color: {theme.FAINT};")


class CompareTable(QWidget):
    """Rows of: property | source | output."""

    def __init__(self, rows: list[tuple[str, str, str]]):
        super().__init__()
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        for col, head in enumerate(("", "Source", "Output")):
            h = label(head, "Faint")
            h.setStyleSheet(f"color: {theme.FAINT}; font-weight: 600;")
            grid.addWidget(h, 0, col)
        for r, (name, before, after) in enumerate(rows, start=1):
            grid.addWidget(label(name, "Key"), r, 0)
            grid.addWidget(label(before, "Muted", wrap=True), r, 1)
            grid.addWidget(label(after, "Value", wrap=True), r, 2)
        grid.setColumnMinimumWidth(0, 96)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)


def rounded_pixmap(path: str, width: int, height: int, radius: int = 6) -> QPixmap:
    src = QPixmap(path)
    dpr = 2.0
    out = QPixmap(int(width * dpr), int(height * dpr))
    out.setDevicePixelRatio(dpr)
    out.fill(Qt.transparent)
    if src.isNull():
        return out
    scaled = src.scaled(int(width * dpr), int(height * dpr), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    scaled.setDevicePixelRatio(dpr)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, width, height), radius, radius)
    p.setClipPath(clip)
    p.fillRect(QRectF(0, 0, width, height), QColor("#000"))
    sw, sh = scaled.width() / dpr, scaled.height() / dpr
    p.drawPixmap(QPointF((width - sw) / 2, (height - sh) / 2), scaled)
    p.end()
    return out
