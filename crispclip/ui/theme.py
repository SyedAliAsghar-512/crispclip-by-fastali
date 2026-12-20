"""Colors, type and drawing helpers: a neutral dark theme with one blue accent."""

import os
import tempfile

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

BG = "#18181B"
PANEL = "#1F1F23"
PANEL_2 = "#27272C"
PANEL_3 = "#303036"
FIELD = "#141417"
BORDER = "#2E2E34"
BORDER_2 = "#3C3C44"
TEXT = "#ECECEE"
TEXT_2 = "#C9C9D0"
MUTED = "#9D9DA6"
FAINT = "#6B6B74"
ACCENT = "#3B82F6"
ACCENT_HOVER = "#5592F8"
ACCENT_PRESS = "#2F6FDB"

LEVEL_COLORS = {
    "good": "#3FB950",
    "info": "#58A6FF",
    "warning": "#D29922",
    "problem": "#F85149",
}
LEVEL_NAMES = {"good": "Passed", "info": "Note", "warning": "Warning", "problem": "Problem"}


def alpha(hex_color: str, a: int) -> str:
    """A stylesheet color with transparency (Qt reads 8-digit hex as #AARRGGBB, so avoid it)."""
    c = QColor(hex_color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {a})"


def mix(a, b, t: float) -> QColor:
    ca, cb = QColor(a), QColor(b)
    return QColor(
        round(ca.red() + (cb.red() - ca.red()) * t),
        round(ca.green() + (cb.green() - ca.green()) * t),
        round(ca.blue() + (cb.blue() - ca.blue()) * t),
        round(ca.alpha() + (cb.alpha() - ca.alpha()) * t),
    )


STYLESHEET = f"""
QWidget {{ color: {TEXT}; font-size: 13px; }}
#Root {{ background: {BG}; }}
QScrollArea, QScrollArea > QWidget > QWidget, QStackedWidget {{ background: transparent; border: none; }}
QLabel {{ background: transparent; }}
#Panel {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px; }}
#Toolbar {{ background: {PANEL}; border-bottom: 1px solid {BORDER}; }}
#StatusBar {{ background: {PANEL}; border-top: 1px solid {BORDER}; }}
#Separator {{ background: {BORDER}; max-height: 1px; min-height: 1px; border: none; }}
QLabel#AppName {{ font-size: 14px; font-weight: 600; }}
QLabel#AppSub {{ font-size: 12px; color: {MUTED}; }}
QLabel#PageTitle {{ font-size: 18px; font-weight: 600; }}
QLabel#PanelTitle {{ font-size: 13px; font-weight: 600; color: {TEXT}; }}
QLabel#Key {{ color: {MUTED}; }}
QLabel#Value {{ color: {TEXT}; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#Faint {{ color: {FAINT}; font-size: 12px; }}
QLabel#Strong {{ font-weight: 600; }}
QLabel#Percent {{ font-size: 16px; font-weight: 600; }}
QLabel#UpdateNote {{ color: {LEVEL_COLORS['info']}; font-size: 12px; }}
QLineEdit#Path {{ background: {FIELD}; border: 1px solid {BORDER_2}; border-radius: 6px; padding: 6px 8px;
                  color: {TEXT_2}; selection-background-color: {ACCENT}; }}
QTextBrowser {{ background: {FIELD}; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px; color: {TEXT_2}; }}
QCheckBox {{ spacing: 8px; color: {TEXT_2}; background: transparent; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border-radius: 4px; border: 1px solid {BORDER_2}; background: {FIELD}; }}
QCheckBox::indicator:hover {{ border-color: {MUTED}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QCheckBox:focus {{ color: {TEXT}; }}
QRadioButton {{ spacing: 8px; color: {TEXT_2}; background: transparent; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 1px solid {BORDER_2}; background: {FIELD}; }}
QRadioButton::indicator:hover {{ border-color: {MUTED}; }}
QRadioButton::indicator:checked {{ border: 1px solid {ACCENT}; background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 #FFFFFF, stop:0.32 #FFFFFF, stop:0.42 {ACCENT}, stop:1 {ACCENT}); }}
QRadioButton:focus {{ color: {TEXT}; }}
QListWidget#SettingsNav {{ background: transparent; border: none; outline: 0; }}
QListWidget#SettingsNav::item {{ padding: 8px 12px; margin: 1px 0; border-radius: 6px; color: {TEXT_2}; }}
QListWidget#SettingsNav::item:selected {{ background: {PANEL_3}; color: {TEXT}; }}
QListWidget#SettingsNav::item:hover:!selected {{ background: {PANEL_2}; }}
QLabel#Section {{ font-size: 11px; font-weight: 600; color: {FAINT}; letter-spacing: 0.6px; }}
QLabel#Big {{ font-size: 16px; font-weight: 600; }}
#Segmented {{ background: {FIELD}; border: 1px solid {BORDER_2}; border-radius: 8px; }}
QPushButton#Segment {{ background: transparent; border: none; border-radius: 6px; padding: 6px 10px; color: {MUTED}; font-weight: 500; }}
QPushButton#Segment:hover:!checked {{ color: {TEXT}; }}
QPushButton#Segment:checked {{ background: {PANEL_3}; color: {TEXT}; font-weight: 600; }}
QProgressBar {{ background: {PANEL_3}; border: none; border-radius: 3px; min-height: 6px; max-height: 6px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER_2}; border-radius: 3px; min-height: 36px; }}
QScrollBar::handle:vertical:hover {{ background: {FAINT}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
QToolTip {{ background: {PANEL_3}; color: {TEXT}; border: 1px solid {BORDER_2}; padding: 5px 7px; }}
QDialog {{ background: {PANEL}; }}
QMessageBox {{ background: {PANEL}; }}
QMessageBox QLabel {{ color: {TEXT}; }}
QMessageBox QPushButton {{ background: {PANEL_2}; border: 1px solid {BORDER_2}; border-radius: 6px; padding: 6px 14px; min-width: 64px; }}
QMessageBox QPushButton:default {{ background: {ACCENT}; border-color: {ACCENT}; color: white; }}
"""


def app_font() -> QFont:
    font = QFont()
    font.setFamilies(["SF Pro Text", "Segoe UI Variable Text", "Segoe UI", "Inter", "Helvetica Neue", "Arial"])
    font.setPixelSize(13)
    font.setHintingPreference(QFont.PreferNoHinting)
    return font


def status_pixmap(level: str, size: int = 16, dpr: float = 2.0) -> QPixmap:
    """A crisp vector status icon: check, info, warning or cross."""
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = float(size)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(LEVEL_COLORS[level]))
    if level == "warning":
        path = QPainterPath()
        path.addPolygon(QPolygonF([QPointF(s / 2, s * 0.06), QPointF(s * 0.97, s * 0.92), QPointF(s * 0.03, s * 0.92)]))
        path.closeSubpath()
        p.drawPath(path)
    else:
        p.drawEllipse(QRectF(0.5, 0.5, s - 1, s - 1))
    p.setPen(QPen(QColor("#111114"), max(1.4, s * 0.12), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    if level == "good":
        p.drawPolyline(QPolygonF([QPointF(s * 0.28, s * 0.52), QPointF(s * 0.44, s * 0.67), QPointF(s * 0.73, s * 0.36)]))
    elif level == "problem":
        p.drawLine(QPointF(s * 0.34, s * 0.34), QPointF(s * 0.66, s * 0.66))
        p.drawLine(QPointF(s * 0.66, s * 0.34), QPointF(s * 0.34, s * 0.66))
    elif level == "info":
        p.drawLine(QPointF(s / 2, s * 0.46), QPointF(s / 2, s * 0.72))
        p.drawPoint(QPointF(s / 2, s * 0.29))
    else:
        p.drawLine(QPointF(s / 2, s * 0.38), QPointF(s / 2, s * 0.62))
        p.drawPoint(QPointF(s / 2, s * 0.78))
    p.end()
    return pm


def icon_pixmap(size: int = 256) -> QPixmap:
    """App icon: a graphite tile with viewfinder corners and a blue play mark."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = float(size)
    tile = QRectF(s * 0.08, s * 0.08, s * 0.84, s * 0.84)
    grad = QLinearGradient(tile.topLeft(), tile.bottomLeft())
    grad.setColorAt(0.0, QColor("#2C2C32"))
    grad.setColorAt(1.0, QColor("#17171A"))
    path = QPainterPath()
    path.addRoundedRect(tile, s * 0.2, s * 0.2)
    p.fillPath(path, grad)
    p.setPen(QPen(QColor(255, 255, 255, 28), max(1.0, s * 0.006)))
    p.drawPath(path)

    p.setPen(QPen(QColor("#E4E4E7"), s * 0.045, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    a, b, arm = s * 0.27, s * 0.73, s * 0.11
    for x, y, dx, dy in ((a, a, 1, 1), (b, a, -1, 1), (a, b, 1, -1), (b, b, -1, -1)):
        p.drawLine(QPointF(x, y), QPointF(x + dx * arm, y))
        p.drawLine(QPointF(x, y), QPointF(x, y + dy * arm))

    tri_path = QPainterPath()
    tri_path.addPolygon(QPolygonF([QPointF(s * 0.43, s * 0.37), QPointF(s * 0.43, s * 0.63), QPointF(s * 0.65, s * 0.50)]))
    tri_path.closeSubpath()
    p.setBrush(QColor(ACCENT))
    p.setPen(QPen(QColor(ACCENT), s * 0.035, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(tri_path)
    p.end()
    return pm


def extra_stylesheet() -> str:
    """Rules that need generated images (the checkbox tick), written once to a temp folder."""
    folder = os.path.join(tempfile.gettempdir(), "crispclip-ui")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "check.png")
    pm = QPixmap(30, 30)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("white"), 3.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolyline(QPolygonF([QPointF(8, 15.5), QPointF(13, 20.5), QPointF(22.5, 9.5)]))
    p.end()
    pm.save(path, "PNG")
    url = path.replace("\\", "/")
    return f'QCheckBox::indicator:checked {{ image: url("{url}"); }}'
