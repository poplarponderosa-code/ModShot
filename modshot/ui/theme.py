"""Light and dark themes (one stylesheet, two palettes)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette

DARK = {
    "bg": "#121417", "bar": "#181b1f", "panel": "#1b1e23", "card": "#22262c",
    "card_open": "#282d34", "border": "#343a43", "text": "#eceef1", "muted": "#a3aab5",
    "accent": "#5cc496", "accent_text": "#0d1f17", "accent_soft": "rgba(92,196,150,0.16)",
    "stage": "#0d0f11", "input": "#16191d", "off": "#4a515c", "warn": "#f2c14e",
    "danger": "#f08a7a", "hover": "#2c3138",
}
LIGHT = {
    "bg": "#eef0f3", "bar": "#f8f9fa", "panel": "#ffffff", "card": "#f6f7f9",
    "card_open": "#eef6f1", "border": "#d9dde3", "text": "#17191d", "muted": "#535a64",
    "accent": "#1d7a52", "accent_text": "#ffffff", "accent_soft": "rgba(29,122,82,0.10)",
    "stage": "#dfe3e8", "input": "#ffffff", "off": "#9aa1ab", "warn": "#9a6700",
    "danger": "#b42318", "hover": "#e9ecf0",
}


def system_is_dark() -> bool:
    try:
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:  # Qt older than 6.5
        return False


def palette_for(mode: str) -> dict:
    if mode == "dark":
        return DARK
    if mode == "light":
        return LIGHT
    return DARK if system_is_dark() else LIGHT


def effective(mode: str) -> str:
    """"light" or "dark" (for "system", whatever Windows uses)."""
    return "dark" if palette_for(mode) is DARK else "light"


def apply(mode: str) -> dict:
    """Use a theme everywhere: the stylesheet, its arrow images and every icon."""
    from PySide6.QtWidgets import QApplication

    from ..core.settings import cache_dir
    from . import icons
    c = palette_for(mode)
    tag = effective(mode)
    try:
        arrows = icons.write_arrow_images(cache_dir() / "icons", c["muted"], tag)
    except OSError:
        arrows = None
    icons.retheme(c["text"], c["muted"])
    app = QApplication.instance()
    if app is not None:
        app.setPalette(palette(c))
        app.setStyleSheet(stylesheet(c, arrows))
    return c


def palette(c: dict) -> QPalette:
    """For what the stylesheet doesn't cover (text boxes, tabs): without it they follow
    Windows' light or dark setting even when ModShot's is the other one."""
    p = QPalette(QColor(c["panel"]), QColor(c["bg"]))
    for role, key in ((QPalette.Base, "input"), (QPalette.AlternateBase, "card"), (QPalette.Text, "text"),
                      (QPalette.WindowText, "text"), (QPalette.ButtonText, "text"), (QPalette.ToolTipBase, "panel"),
                      (QPalette.ToolTipText, "text"), (QPalette.PlaceholderText, "muted"),
                      (QPalette.Highlight, "accent"), (QPalette.HighlightedText, "accent_text")):
        p.setColor(role, QColor(c[key]))
    return p


def stylesheet(c: dict, arrows: dict | None = None) -> str:
    arrow_rules = ""
    if arrows:
        arrow_rules = f"""
QComboBox::down-arrow {{ image: url("{arrows['chevron-down']}"); width: 12px; height: 12px; }}
QComboBox::down-arrow:on {{ image: url("{arrows['chevron-up']}"); }}
"""
    return arrow_rules + f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif; font-size: 10pt; color: {c['text']}; }}
QMainWindow, QDialog {{ background: {c['bg']}; }}
QWidget#HeaderBar {{ background: {c['bar']}; border-bottom: 1px solid {c['border']}; }}
QFrame#NameBar {{ background: {c['panel']}; border-bottom: 1px solid {c['border']}; }}
QLabel#AppName {{ font-size: 11.5pt; font-weight: 600; }}
QWidget#SidePanel, QScrollArea#SideScroll, QWidget#SideInner {{ background: {c['panel']}; }}
QScrollArea#SideScroll {{ border: none; border-right: 1px solid {c['border']}; }}
QWidget#Stage {{ background: {c['stage']}; }}
QLabel[muted="true"] {{ color: {c['muted']}; font-size: 9pt; }}
QLabel[section="true"] {{ color: {c['muted']}; font-size: 8.5pt; font-weight: 600; letter-spacing: 1px; }}
QLabel[warn="true"] {{ color: {c['warn']}; font-size: 9pt; }}
QLabel[ok="true"] {{ color: {c['accent']}; font-size: 9pt; }}
QLabel[stop="true"] {{ color: {c['danger']}; font-size: 9pt; }}
QLabel#CheckMark {{ font-size: 10pt; font-weight: 700; }}
QLabel[fieldlabel="true"] {{ font-weight: 600; }}

QPushButton#TabButton {{ background: transparent; border: none; border-bottom: 2px solid transparent;
    padding: 0 16px; color: {c['muted']}; min-height: 48px; font-weight: 600; }}
QPushButton#TabButton:checked {{ color: {c['text']}; border-bottom: 2px solid {c['accent']}; }}
QPushButton#TabButton:hover {{ color: {c['text']}; }}

QPushButton {{ background: {c['input']}; border: 1px solid {c['border']}; border-radius: 7px;
    padding: 6px 12px; }}
QPushButton:hover {{ background: {c['hover']}; }}
QPushButton:checked {{ background: {c['accent_soft']}; border-color: {c['accent']}; font-weight: 600; }}
QPushButton:disabled {{ color: {c['muted']}; }}
QPushButton#Primary {{ background: {c['accent']}; color: {c['accent_text']}; border: none;
    font-weight: 600; font-size: 11pt; padding: 10px 14px; }}
QPushButton#Primary:hover {{ background: {c['accent']}; }}
QPushButton#IconButton {{ background: transparent; border: none; padding: 6px; border-radius: 7px; }}
QPushButton#IconButton:hover {{ background: {c['hover']}; }}
QPushButton#Chip {{ border-radius: 12px; padding: 4px 12px; min-height: 18px; }}
QPushButton#LinkButton {{ background: transparent; border: none; color: {c['muted']}; padding: 4px 0;
    text-align: left; }}
QPushButton#LinkButton:hover {{ color: {c['text']}; }}

QLineEdit, QSpinBox, QComboBox {{ background: {c['input']}; border: 1px solid {c['border']};
    border-radius: 7px; padding: 6px 8px; selection-background-color: {c['accent']}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {c['accent']}; }}
QLineEdit#NameField {{ font-size: 11.5pt; padding: 8px 10px; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; border: 1px solid {c['border']};
    selection-background-color: {c['accent_soft']}; selection-color: {c['text']}; outline: none; }}
QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; border: none;
    width: 26px; }}
QToolButton#IconTool {{ background: transparent; border: 1px solid transparent; border-radius: 7px; padding: 4px; }}
QToolButton#IconTool:hover {{ background: {c['hover']}; }}
QToolButton#IconTool:checked {{ background: {c['accent_soft']}; border-color: {c['accent']}; }}
QToolButton#ThumbTile {{ background: transparent; border: none; border-radius: 6px; padding: 0; }}
QToolButton#ThumbTile:hover {{ background: {c['hover']}; }}
QToolButton#ThumbTile:checked {{ background: {c['accent_soft']}; }}
QToolButton#ShotTile {{ background: transparent; border: 3px solid transparent; border-radius: 8px; padding: 0; }}
QToolButton#ShotTile:hover {{ background: {c['hover']}; }}
QToolButton#ShotTile:checked {{ border-color: {c['accent']}; }}
QSpinBox#PosBox {{ padding: 4px 6px; }}
QComboBox {{ combobox-popup: 0; }}

QFrame#StepCard {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 10px; }}
QFrame#StepCard[open="true"] {{ background: {c['card_open']}; border-color: {c['accent']}; }}
QPushButton#StatCard {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 10px;
    padding: 0; text-align: left; }}
QPushButton#StatCard:hover {{ border-color: {c['muted']}; }}
QPushButton#StatCard:checked {{ background: {c['accent_soft']}; border: 1px solid {c['accent']}; }}
QFrame#ExportCard {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 10px; }}
QToolButton#StepHeader {{ background: transparent; border: none; text-align: left; padding: 0; }}
QFrame#Popup {{ background: {c['panel']}; border: 1px solid {c['border']}; }}
QScrollArea#PopupScroll, QWidget#PopupInner {{ background: transparent; border: none; }}
QLabel#StepTitle {{ font-weight: 600; font-size: 10.5pt; }}
QFrame#TourCard {{ background: {c['card_open']}; border: 2px solid {c['accent']}; border-radius: 12px; }}
QLabel#TourCount {{ color: {c['accent']}; font-weight: 700; font-size: 8.5pt; }}
QPushButton#UseCard {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 10px;
    padding: 0; text-align: left; }}
QPushButton#UseCard:hover {{ border-color: {c['accent']}; }}
QPushButton#UseCard:checked {{ background: {c['accent_soft']}; border: 2px solid {c['accent']}; font-weight: normal; }}
QLabel#StepSummary {{ color: {c['muted']}; font-size: 9pt; }}
QLabel#Badge {{ background: {c['accent_soft']}; color: {c['accent']}; border-radius: 13px;
    font-weight: 700; min-width: 26px; max-width: 26px; min-height: 26px; max-height: 26px; }}

QSlider:horizontal {{ min-height: 22px; }}
QSlider::groove:horizontal {{ height: 4px; background: {c['border']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {c['accent']}; width: 16px; height: 16px; margin: -6px 0;
    border-radius: 8px; }}

QListWidget {{ background: {c['input']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 4px; }}
QListWidget::item {{ border-radius: 6px; padding: 2px; color: {c['muted']}; }}
QListWidget::item:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
QListWidget::item:hover {{ background: {c['hover']}; }}

QListView#Shots, QTreeView#Shots {{ background: {c['input']}; border: 1px solid {c['border']};
    border-radius: 8px; padding: 4px; outline: none; }}
QTreeView#Shots::item {{ border: none; padding: 0 8px; }}
QTreeView#Shots::item:hover {{ background: {c['hover']}; }}
QTreeView#Shots::item:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
QTreeView#Shots QHeaderView {{ background: {c['input']}; border: none; }}
QTreeView#Shots QHeaderView::section {{ background: {c['input']}; color: {c['muted']}; border: none;
    border-bottom: 1px solid {c['border']}; padding: 6px 8px; font-weight: 600; }}
QTreeView#Shots QHeaderView::section:hover {{ color: {c['text']}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QSplitter::handle {{ background: {c['border']}; }}
QSplitter::handle:hover {{ background: {c['accent']}; }}
QProgressBar {{ background: {c['border']}; border: none; border-radius: 4px; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 4px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; }}
QToolTip {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']}; }}
QMenu {{ background: {c['panel']}; border: 1px solid {c['border']}; }}
QMenu::item:selected {{ background: {c['accent_soft']}; }}
"""
