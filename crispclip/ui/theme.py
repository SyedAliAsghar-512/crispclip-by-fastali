"""Colors, fonts and the app stylesheet."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

BG = "#0B0F17"
SURFACE = "#121826"
SURFACE_2 = "#182033"
SURFACE_3 = "#1F2940"
BORDER = "#26314A"
TEXT = "#EAF0FA"
MUTED = "#93A0B8"
FAINT = "#5F6B82"
ACCENT = "#7C5CFF"
ACCENT_2 = "#22D3EE"

LEVEL_COLORS = {
    "good": "#22C55E",
    "info": "#60A5FA",
    "warning": "#F5A524",
    "problem": "#F04A5C",
}
LEVEL_GLYPHS = {"good": "✓", "info": "i", "warning": "!", "problem": "✕"}
LEVEL_NAMES = {"good": "Good", "info": "Note", "warning": "Warning", "problem": "Problem"}

def alpha(hex_color: str, a: int) -> str:
    """A stylesheet color with transparency (Qt reads 8-digit hex as #AARRGGBB, so avoid it)."""
    c = QColor(hex_color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {a})"


GRADIENT = f"qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT}, stop:1 {ACCENT_2})"
GRADIENT_HOVER = "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8F74FF, stop:1 #4FE0F3)"

STYLESHEET = f"""
QWidget {{ color: {TEXT}; font-size: 13px; }}
#Root {{ background: {BG}; }}
QScrollArea, QScrollArea > QWidget > QWidget, QStackedWidget {{ background: transparent; border: none; }}
QLabel {{ background: transparent; }}
#Card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 16px; }}
#SubCard {{ background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 12px; }}
#Header {{ background: {BG}; border-bottom: 1px solid {BORDER}; }}
#Footer {{ background: {BG}; border-top: 1px solid {BORDER}; }}
QLabel#H1 {{ font-size: 30px; font-weight: 800; }}
QLabel#H2 {{ font-size: 18px; font-weight: 700; }}
QLabel#H3 {{ font-size: 14px; font-weight: 700; }}
QLabel#Brand {{ font-size: 17px; font-weight: 800; }}
QLabel#BrandSub {{ font-size: 12px; color: {MUTED}; font-weight: 600; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#Faint {{ color: {FAINT}; font-size: 12px; }}
QLabel#Eyebrow {{ color: {MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1px; }}
QLabel#StatValue {{ font-size: 20px; font-weight: 800; }}
QLabel#Credit {{ color: {TEXT}; font-size: 12px; font-weight: 600; }}
QLabel#Chip {{ background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 13px;
               padding: 4px 12px; color: {MUTED}; font-size: 12px; font-weight: 600; }}
QPushButton {{ font-size: 13px; }}
QPushButton#Primary {{ background: {GRADIENT}; color: white; border: none; border-radius: 12px;
                       padding: 15px 22px; font-size: 16px; font-weight: 800; }}
QPushButton#Primary:hover {{ background: {GRADIENT_HOVER}; }}
QPushButton#Primary:disabled {{ background: {SURFACE_3}; color: {FAINT}; }}
QPushButton#Secondary {{ background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 10px;
                         padding: 9px 16px; font-weight: 600; }}
QPushButton#Secondary:hover {{ border-color: {ACCENT}; background: {SURFACE_3}; }}
QPushButton#Danger {{ background: transparent; border: 1px solid #5A2A33; color: #FF8A98;
                      border-radius: 10px; padding: 9px 18px; font-weight: 600; }}
QPushButton#Danger:hover {{ background: #2A1519; }}
QPushButton#Link {{ background: transparent; border: none; color: {ACCENT_2}; font-weight: 600; padding: 4px; }}
QPushButton#Link:hover {{ color: #67E8F9; }}
QProgressBar {{ background: {SURFACE_3}; border: none; border-radius: 7px; min-height: 14px; max-height: 14px; }}
QProgressBar::chunk {{ border-radius: 7px; background: {GRADIENT}; }}
QCheckBox {{ spacing: 10px; color: {MUTED}; background: transparent; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {BORDER}; background: {SURFACE_2}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; min-height: 40px; }}
QScrollBar::handle:vertical:hover {{ background: {FAINT}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
QToolTip {{ background: {SURFACE_3}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px; }}
QMessageBox {{ background: {SURFACE}; }}
QMessageBox QLabel {{ color: {TEXT}; }}
"""


def app_font() -> QFont:
    font = QFont()
    font.setFamilies(["SF Pro Text", "Segoe UI Variable Text", "Segoe UI", "Inter", "Helvetica Neue", "Arial"])
    font.setPixelSize(13)
    font.setHintingPreference(QFont.PreferNoHinting)
    return font


def icon_pixmap(size: int = 256) -> QPixmap:
    """The app icon: a violet-to-cyan tile with a play mark and a crisp 'HD' badge."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = float(size)
    tile = QRectF(s * 0.06, s * 0.06, s * 0.88, s * 0.88)
    grad = QLinearGradient(tile.topLeft(), tile.bottomRight())
    grad.setColorAt(0.0, QColor(ACCENT))
    grad.setColorAt(1.0, QColor(ACCENT_2))
    path = QPainterPath()
    path.addRoundedRect(tile, s * 0.22, s * 0.22)
    p.fillPath(path, QBrush(grad))
    p.save()
    p.setClipPath(path)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 40))
    p.drawEllipse(QPointF(s * 0.30, s * 0.24), s * 0.30, s * 0.18)
    p.restore()
    tri = QPolygonF([QPointF(s * 0.36, s * 0.28), QPointF(s * 0.36, s * 0.72), QPointF(s * 0.74, s * 0.50)])
    tri_path = QPainterPath()
    tri_path.addPolygon(tri)
    tri_path.closeSubpath()
    p.setBrush(QColor("white"))
    p.setPen(QPen(QColor("white"), s * 0.05, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(tri_path)
    badge = QRectF(s * 0.56, s * 0.64, s * 0.32, s * 0.20)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(BG))
    p.drawRoundedRect(badge, s * 0.06, s * 0.06)
    font = QFont()
    font.setFamilies(["SF Pro Display", "Segoe UI", "Arial"])
    font.setBold(True)
    font.setPixelSize(max(6, int(s * 0.13)))
    p.setFont(font)
    p.setPen(QColor("white"))
    p.drawText(badge, Qt.AlignCenter, "HD")
    p.end()
    return pm
