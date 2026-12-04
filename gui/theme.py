"""Design tokens and the app stylesheet.

A theme is two colors: a base (the window background) and an accent. Every
other token is mixed from the base and a foreground picked for contrast, so any
pair stays a coherent, neutral UI. The accent marks state only: the selected
row, a slider's value, the primary action, focus. Everything else is grays and
hairlines, so the keyboard's own light is the color on screen."""
import os
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

FONT_FAMILY = "Inter"
MONO_FAMILY = "JetBrains Mono"

# (id, name, base, accent)
PRESETS = (
    ("graphite", "Graphite", "#141517", "#4c8bf5"),
    ("carbon", "Carbon", "#0c0c0d", "#d9d9d9"),
    ("midnight-lemon", "Midnight Lemon", "#09090b", "#f0ec57"),
    ("zinc-blue", "Zinc Blue", "#09090b", "#3b82f6"),
    ("slate-emerald", "Slate Emerald", "#0b1120", "#10b981"),
    ("stone-orange", "Stone Orange", "#0c0a09", "#f97316"),
    ("neutral-rose", "Neutral Rose", "#0a0a0a", "#f43f5e"),
    ("graphite-violet", "Graphite Violet", "#111113", "#a78bfa"),
    ("paper-indigo", "Paper Indigo", "#f7f7f8", "#4f46e5"),
)
DEFAULT_PRESET = PRESETS[0]


def hex_rgb(h):
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(c)))) for c in rgb)


def mix(a, b, t):
    """Blend hex color a toward b by t (0..1)."""
    ra, rb = hex_rgb(a), hex_rgb(b)
    return rgb_hex(tuple(x + (y - x) * t for x, y in zip(ra, rb)))


def luminance(rgb):
    def ch(c):
        c /= 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a, b):
    la, lb = luminance(hex_rgb(a)), luminance(hex_rgb(b))
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def rgba(h, alpha):
    r, g, b = hex_rgb(h)
    return f"rgba({r}, {g}, {b}, {int(alpha * 255)})"


@dataclass(frozen=True)
class Theme:
    base: str
    accent: str

    @property
    def dark(self):
        return luminance(hex_rgb(self.base)) < 0.35

    def tokens(self):
        base, accent, dark = self.base, self.accent, self.dark
        fg = "#e8e8e9" if dark else "#18181b"
        on_accent = "#0b0b0c" if contrast(accent, "#0b0b0c") >= contrast(accent, "#fafafa") else "#fafafa"
        return {
            "bg": base,
            "canvas": mix(base, "#000000", 0.38) if dark else mix(base, fg, 0.06),
            "panel": mix(base, fg, 0.025 if dark else 0.0),
            "sidebar": mix(base, fg, 0.025 if dark else 0.0),
            "surface": mix(base, fg, 0.05 if dark else 0.0),
            "surface2": mix(base, fg, 0.085 if dark else 0.05),
            "surface3": mix(base, fg, 0.13 if dark else 0.09),
            "border": mix(base, fg, 0.10 if dark else 0.12),
            "border_strong": mix(base, fg, 0.18 if dark else 0.22),
            "fg": fg,
            "muted": mix(base, fg, 0.6 if dark else 0.58),
            "subtle": mix(base, fg, 0.4 if dark else 0.42),
            "accent": accent,
            "accent_fg": on_accent,
            "accent_hover": mix(accent, fg if dark else "#000000", 0.12),
            "accent_soft": rgba(accent, 0.16),
            "accent_line": rgba(accent, 0.5),
            "ring": rgba(accent, 0.7),
            "danger": "#e5484d",
            "warning": "#e2a336",
            "success": "#3dd68c" if dark else "#18a058",
            "info": "#6ea8fe",
            "case": mix(base, fg, 0.05 if dark else 0.08),
            "case_edge": mix(base, fg, 0.11 if dark else 0.16),
            "cap": mix(base, "#000000" if dark else fg, 0.35 if dark else 0.82),
            "cap_edge": mix(base, fg, 0.16),
            "shadow": "rgba(0, 0, 0, 140)" if dark else "rgba(0, 0, 0, 40)",
        }


def _chevron_file(color):
    """QSS can only show images from files: write the select chevron once per color."""
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    d = os.path.join(base, "keyboardrgb")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"chevron2-{color.lstrip('#')}.svg")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="none" '
                    f'stroke="{color}" stroke-width="1.25" stroke-linecap="square">'
                    f'<path d="M4.5 6.5L8 10l3.5-3.5"/></svg>')
    return path


def build_qss(t):
    """The application stylesheet, formatted from theme tokens."""
    return f"""
* {{
    font-family: "{FONT_FAMILY}";
    font-size: 13px;
    color: {t['fg']};
    outline: 0;
}}
QMainWindow, QDialog, #Central {{ background: {t['bg']}; }}
QWidget#Sidebar {{ background: {t['sidebar']}; border-right: 1px solid {t['border']}; }}
QWidget#Inspector {{ background: {t['panel']}; border-left: 1px solid {t['border']}; }}
QWidget#Header {{ background: {t['bg']}; border-bottom: 1px solid {t['border']}; }}
QWidget#StatusBar {{ background: {t['panel']}; border-top: 1px solid {t['border']}; }}
QWidget#SidebarList, QWidget#Content, QWidget#InspectorBody {{ background: transparent; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}

QSplitter::handle {{ background: transparent; }}
QSplitter::handle:hover {{ background: {t['border_strong']}; }}
QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-size: 15px; font-weight: 600; }}
QLabel[role="h2"] {{ font-size: 13px; font-weight: 600; }}
QLabel[role="brand"] {{ font-size: 13px; font-weight: 600; }}
QLabel[role="muted"] {{ color: {t['muted']}; }}
QLabel[role="small"] {{ color: {t['muted']}; font-size: 12px; }}
QLabel[role="eyebrow"] {{ color: {t['muted']}; font-size: 12px; }}
QLabel[role="section"] {{
    color: {t['subtle']}; font-size: 11px; font-weight: 600; letter-spacing: 0.4px;
}}
QLabel[role="value"] {{ color: {t['muted']}; font-family: "{MONO_FAMILY}"; font-size: 12px; }}
QLabel[role="kbd"] {{
    font-family: "{MONO_FAMILY}"; font-size: 11px; color: {t['muted']};
    border: 1px solid {t['border_strong']}; border-radius: 3px; padding: 0 4px;
}}
QLabel[role="code"] {{
    font-family: "{MONO_FAMILY}"; font-size: 12px; color: {t['fg']};
    background: {t['canvas']}; border: 1px solid {t['border']};
    border-radius: 4px; padding: 8px 10px;
}}

QFrame[role="card"] {{
    background: {t['panel']}; border: 1px solid {t['border']}; border-radius: 6px;
}}
QFrame[role="separator"] {{ background: {t['border']}; max-height: 1px; min-height: 1px; border: none; }}

QPushButton {{
    background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 5px;
    padding: 0 10px; min-height: 26px; font-weight: 500;
}}
QPushButton:hover {{ background: {t['surface2']}; border-color: {t['border_strong']}; }}
QPushButton:pressed {{ background: {t['surface3']}; }}
QPushButton:checked {{ background: {t['surface3']}; border-color: {t['border_strong']}; }}
QPushButton:focus {{ border: 1px solid {t['ring']}; }}
QPushButton:disabled {{ color: {t['subtle']}; background: {t['surface']}; }}
QPushButton[variant="primary"] {{
    background: {t['accent']}; color: {t['accent_fg']}; border: 1px solid {t['accent']};
}}
QPushButton[variant="primary"]:hover {{ background: {t['accent_hover']}; border-color: {t['accent_hover']}; }}
QPushButton[variant="primary"]:disabled {{ background: {t['surface2']}; color: {t['subtle']}; border-color: {t['border']}; }}
QPushButton[variant="ghost"], QPushButton[variant="glass"] {{
    background: transparent; border: 1px solid transparent;
}}
QPushButton[variant="ghost"]:hover, QPushButton[variant="glass"]:hover {{ background: {t['surface2']}; }}
QPushButton[variant="ghost"]:checked, QPushButton[variant="glass"]:checked {{
    background: {t['surface3']}; border-color: transparent;
}}
QPushButton[variant="danger"] {{ color: {t['danger']}; }}
QPushButton[variant="danger"]:hover {{ background: {rgba(t['danger'], 0.12)}; border-color: {rgba(t['danger'], 0.4)}; }}
QPushButton[size="sm"] {{ min-height: 24px; padding: 0 8px; font-size: 12px; }}
QPushButton[variant="live"] {{ padding: 0 10px 0 6px; }}
QPushButton[variant="live"]:checked {{
    background: {rgba(t['success'], 0.12)}; border-color: {rgba(t['success'], 0.55)};
}}
QPushButton[variant="live"]:checked:hover {{ background: {rgba(t['success'], 0.18)}; }}
QPushButton[size="xs"] {{ min-height: 18px; max-height: 18px; padding: 0 6px; font-size: 12px; border-radius: 3px; }}
QPushButton[size="icon"] {{ min-height: 26px; max-height: 26px; min-width: 26px; max-width: 26px; padding: 0; }}
QPushButton::menu-indicator {{ width: 0; image: none; }}

QLineEdit {{
    background: {t['canvas']}; border: 1px solid {t['border']}; border-radius: 5px;
    padding: 0 8px; min-height: 26px; selection-background-color: {t['accent']};
    selection-color: {t['accent_fg']};
}}
QLineEdit:focus {{ border: 1px solid {t['ring']}; }}
QLineEdit[role="value"] {{
    font-family: "{MONO_FAMILY}"; font-size: 12px; min-height: 22px; max-height: 22px;
    padding: 0 5px; border-radius: 4px; background: transparent; border-color: transparent;
    color: {t['muted']};
}}
QLineEdit[role="value"]:hover {{ border-color: {t['border']}; }}
QLineEdit[role="value"]:focus {{ border-color: {t['ring']}; color: {t['fg']}; background: {t['canvas']}; }}
QLineEdit[role="search"] {{ padding-left: 26px; }}

QComboBox {{
    background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 5px;
    padding: 0 26px 0 8px; min-height: 26px;
}}
QComboBox:hover {{ background: {t['surface2']}; border-color: {t['border_strong']}; }}
QComboBox:focus {{ border: 1px solid {t['ring']}; }}
QComboBox::drop-down {{ border: none; width: 24px; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url({t['chevron']}); width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{
    background: {t['surface']}; border: 1px solid {t['border_strong']}; border-radius: 6px;
    padding: 3px; selection-background-color: {t['accent_soft']}; selection-color: {t['fg']};
}}
QComboBox QAbstractItemView::item {{ min-height: 24px; padding: 0 6px; border-radius: 4px; }}

QMenu {{
    background: {t['surface']}; border: 1px solid {t['border_strong']}; border-radius: 6px; padding: 4px;
}}
QMenu::item {{ padding: 5px 24px 5px 8px; border-radius: 4px; }}
QMenu::item:selected {{ background: {t['accent_soft']}; }}
QMenu::item:disabled {{ color: {t['subtle']}; }}
QMenu::separator {{ height: 1px; background: {t['border']}; margin: 4px 2px; }}
QMenu::icon {{ padding-left: 6px; }}
QMenu::indicator {{ width: 14px; height: 14px; left: 6px; }}

QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t['border']}; border-radius: 2px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {t['border_strong']}; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t['border']}; border-radius: 2px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: none; border: none; width: 0; height: 0;
}}

QToolTip {{
    background: {t['surface']}; color: {t['fg']}; border: 1px solid {t['border_strong']};
    padding: 5px 7px; border-radius: 4px;
}}
QPlainTextEdit {{
    background: {t['canvas']}; border: 1px solid {t['border']}; border-radius: 5px;
    font-family: "{MONO_FAMILY}"; font-size: 12px; padding: 6px;
}}
"""


class ThemeManager(QObject):
    """Holds the active theme; custom-painted widgets read `tokens` at paint
    time and repaint on `changed`."""

    changed = Signal()
    _instance = None

    def __init__(self):
        super().__init__()
        self.theme = Theme(DEFAULT_PRESET[2], DEFAULT_PRESET[3])
        self.tokens = self.theme.tokens()

    @classmethod
    def get(cls):
        if cls._instance is None:
            cls._instance = ThemeManager()
        return cls._instance

    def apply(self, base, accent):
        self.theme = Theme(base, accent)
        self.tokens = t = self.theme.tokens()
        app = QApplication.instance()
        pal = QPalette()
        pal.setColor(QPalette.Window, QColor(t["bg"]))
        pal.setColor(QPalette.WindowText, QColor(t["fg"]))
        pal.setColor(QPalette.Base, QColor(t["canvas"]))
        pal.setColor(QPalette.AlternateBase, QColor(t["surface"]))
        pal.setColor(QPalette.Text, QColor(t["fg"]))
        pal.setColor(QPalette.Button, QColor(t["surface"]))
        pal.setColor(QPalette.ButtonText, QColor(t["fg"]))
        pal.setColor(QPalette.Highlight, QColor(t["accent"]))
        pal.setColor(QPalette.HighlightedText, QColor(t["accent_fg"]))
        pal.setColor(QPalette.ToolTipBase, QColor(t["surface"]))
        pal.setColor(QPalette.ToolTipText, QColor(t["fg"]))
        pal.setColor(QPalette.PlaceholderText, QColor(t["subtle"]))
        app.setPalette(pal)
        app.setStyleSheet(build_qss({**t, "chevron": _chevron_file(t["muted"])}))
        self.changed.emit()


def tokens():
    return ThemeManager.get().tokens


def qcolor(name, alpha=None):
    c = QColor(tokens()[name]) if not tokens()[name].startswith("rgba") else _parse_rgba(tokens()[name])
    if alpha is not None:
        c.setAlphaF(alpha)
    return c


def _parse_rgba(s):
    r, g, b, a = (int(x) for x in s[s.index("(") + 1:s.index(")")].split(","))
    return QColor(r, g, b, a)


def app_font(px=13, weight=QFont.Normal):
    f = QFont(FONT_FAMILY)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def mono_font(px=12):
    f = QFont(MONO_FAMILY)
    f.setPixelSize(px)
    return f
