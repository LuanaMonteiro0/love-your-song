"""Cores, fontes, folha de estilo global e detalhes nativos da janela.

A paleta é a mesma família visual do LRC Studio: azul-noite profundo, superfícies
em camadas, texto creme, dourado quente como acento e verde-menta para detalhes.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication, QWidget

# Paleta --------------------------------------------------------------------
BG = "#090E19"
BG_DEEP = "#060A12"
SIDEBAR = "#0B1220"
SURFACE = "#111A2B"
SURFACE_SOFT = "#0F1828"
SURFACE_HOVER = "#17243C"
FIELD = "#0B1220"
BORDER = "#1F2E46"
BORDER_STRONG = "#2E4262"
TEXT = "#F5F1E8"
TEXT_SOFT = "#C9D2E3"
MUTED = "#8A99B3"
FAINT = "#5F6F8C"
ACCENT = "#FFB454"
ACCENT_HOVER = "#FFC372"
ACCENT_PRESSED = "#E39A3B"
ACCENT_DEEP = "#F28B45"
ACCENT_INK = "#1B1305"
MINT = "#5AD8B5"
MINT_SOFT = "#8FE8CE"
DANGER = "#FF7B7B"
INFO = "#7DB7FF"

UI_FONT_CANDIDATES = (
    "Inter",
    "Segoe UI Variable Text",
    "Segoe UI",
    "Noto Sans",
    "Cantarell",
    "DejaVu Sans",
    "Arial",
)
DISPLAY_FONT_CANDIDATES = (
    "Inter",
    "Segoe UI Variable Display",
    "Segoe UI",
    "Noto Sans",
    "DejaVu Sans",
    "Arial",
)
LYRIC_FONT_CANDIDATES = (
    "Georgia",
    "Constantia",
    "Cambria",
    "Noto Serif",
    "DejaVu Serif",
    "Times New Roman",
)
MONO_FONT_CANDIDATES = (
    "Cascadia Mono",
    "JetBrains Mono",
    "Consolas",
    "DejaVu Sans Mono",
    "Courier New",
)


@dataclass(frozen=True)
class FontSet:
    ui: str
    display: str
    lyric: str
    mono: str

    def ui_font(self, size: float, weight: int = 400, *, italic: bool = False) -> QFont:
        return _make_font(self.ui, size, weight, italic)

    def display_font(self, size: float, weight: int = 700, *, italic: bool = False) -> QFont:
        return _make_font(self.display, size, weight, italic)

    def lyric_font(self, size: float, weight: int = 400, *, italic: bool = False) -> QFont:
        return _make_font(self.lyric, size, weight, italic)

    def mono_font(self, size: float, weight: int = 500) -> QFont:
        return _make_font(self.mono, size, weight, False)


def _make_font(family: str, size: float, weight: int, italic: bool) -> QFont:
    font = QFont(family)
    font.setPixelSize(max(1, int(round(size))))
    font.setWeight(QFont.Weight(weight))
    font.setItalic(italic)
    font.setHintingPreference(QFont.HintingPreference.PreferDefaultHinting)
    return font


_FONTS: FontSet | None = None


def fonts() -> FontSet:
    global _FONTS
    if _FONTS is None:
        _FONTS = FontSet(ui="Segoe UI", display="Segoe UI", lyric="Georgia", mono="Consolas")
    return _FONTS


def _pick_font(candidates: tuple[str, ...], available: set[str]) -> str:
    for name in candidates:
        if name in available:
            return name
    return candidates[-1]


def color(hex_value: str, alpha: int | None = None) -> QColor:
    result = QColor(hex_value)
    if alpha is not None:
        result.setAlpha(max(0, min(255, int(alpha))))
    return result


def _dark_palette() -> QPalette:
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BG))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Base, QColor(FIELD))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(SURFACE))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Button, QColor(SURFACE))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#1B2940"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(FAINT))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(ACCENT_INK))
    palette.setColor(QPalette.ColorRole.Link, QColor(ACCENT))
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(FAINT))
    return palette


def apply_theme(app: QApplication) -> FontSet:
    """Aplica o tema escuro e devolve o conjunto de fontes escolhido."""
    global _FONTS
    app.setStyle("Fusion")
    available = set(QFontDatabase.families())
    chosen = FontSet(
        ui=_pick_font(UI_FONT_CANDIDATES, available),
        display=_pick_font(DISPLAY_FONT_CANDIDATES, available),
        lyric=_pick_font(LYRIC_FONT_CANDIDATES, available),
        mono=_pick_font(MONO_FONT_CANDIDATES, available),
    )
    _FONTS = chosen

    font = QFont(chosen.ui)
    font.setPointSizeF(10)
    font.setHintingPreference(QFont.HintingPreference.PreferDefaultHinting)
    app.setFont(font)
    app.setPalette(_dark_palette())
    app.setStyleSheet(build_stylesheet(chosen))
    return chosen


def build_stylesheet(f: FontSet) -> str:
    return f"""
/* ---------- Base ---------- */
QMainWindow, QDialog {{
    background-color: {BG};
}}
QWidget {{
    color: {TEXT};
    font-family: "{f.ui}";
}}
QLabel {{
    background: transparent;
}}
QToolTip {{
    background-color: #1B2940;
    color: {TEXT};
    border: 1px solid #33486A;
    border-radius: 6px;
    padding: 6px 9px;
    font-size: 12px;
}}

/* ---------- Botões de texto ---------- */
QPushButton {{
    border: none;
    background: transparent;
    color: {TEXT};
    font-weight: 600;
    outline: none;
}}
QPushButton[variant="primary"] {{
    background-color: {ACCENT};
    border: 1px solid {ACCENT};
    color: {ACCENT_INK};
    border-radius: 11px;
    padding: 9px 16px;
    font-size: 12px;
    font-weight: 700;
}}
QPushButton[variant="primary"]:hover {{
    background-color: {ACCENT_HOVER};
    border: 1px solid {ACCENT_HOVER};
}}
QPushButton[variant="primary"]:pressed {{
    background-color: {ACCENT_PRESSED};
    border: 1px solid {ACCENT_PRESSED};
}}
QPushButton[variant="soft"] {{
    background-color: #182640;
    border: 1px solid #2A3E5E;
    color: {TEXT_SOFT};
    border-radius: 11px;
    padding: 8px 14px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton[variant="soft"]:hover {{
    background-color: #1E2F4E;
    border: 1px solid #3B537C;
    color: {TEXT};
}}
QPushButton[variant="soft"]:pressed {{
    background-color: #131F35;
    border: 1px solid #2A3E5E;
}}
QPushButton[variant="location"] {{
    background-color: rgba(8, 14, 26, 0.55);
    border: 1px solid rgba(255, 255, 255, 0.08);
    color: {MUTED};
    border-radius: 10px;
    padding: 6px 6px;
    font-size: 10.5px;
    font-weight: 600;
}}
QPushButton[variant="location"]:hover {{
    background-color: #182640;
    border: 1px solid #2A3E5E;
    color: {TEXT};
}}
QPushButton[variant="location"]:pressed {{
    background-color: #131F35;
    border: 1px solid #2A3E5E;
    color: {TEXT};
}}
QPushButton[variant="ghost"] {{
    color: {MUTED};
    border-radius: 9px;
    padding: 6px 10px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton[variant="ghost"]:hover {{
    color: {TEXT};
    background-color: #162238;
}}
QPushButton[variant="chip"] {{
    background-color: {FIELD};
    border: 1px solid {BORDER};
    color: {MUTED};
    border-radius: 16px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton[variant="chip"]:hover {{
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
}}
QPushButton[variant="chip"]:checked {{
    background-color: {ACCENT};
    border: 1px solid {ACCENT};
    color: {ACCENT_INK};
    font-weight: 700;
}}
QPushButton[variant="chip"]:checked:hover {{
    background-color: {ACCENT_HOVER};
    border: 1px solid {ACCENT_HOVER};
    color: {ACCENT_INK};
}}
QPushButton[variant="chipMint"] {{
    background-color: {FIELD};
    border: 1px solid {BORDER};
    color: {MUTED};
    border-radius: 16px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton[variant="chipMint"]:hover {{
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
}}
QPushButton[variant="chipMint"]:checked {{
    background-color: rgba(90, 216, 181, 0.16);
    border: 1px solid rgba(90, 216, 181, 0.55);
    color: {MINT_SOFT};
    font-weight: 700;
}}
QPushButton[variant="chipMint"]:checked:hover {{
    background-color: rgba(90, 216, 181, 0.24);
    border: 1px solid rgba(90, 216, 181, 0.70);
    color: {MINT_SOFT};
}}
QFrame#viewToggle {{
    background-color: {FIELD};
    border: 1px solid {BORDER};
    border-radius: 16px;
}}
QPushButton[variant="segment"] {{
    background-color: transparent;
    border: none;
    color: {MUTED};
    border-radius: 13px;
    padding: 5px 11px;
    font-size: 11.5px;
    font-weight: 600;
}}
QPushButton[variant="segment"]:hover {{
    color: {TEXT};
}}
QPushButton[variant="segment"]:checked {{
    background-color: #213250;
    color: {TEXT};
    font-weight: 700;
}}
QPushButton[variant="segment"]:checked:hover {{
    background-color: #283C5E;
    color: {TEXT};
}}
QPushButton#lyricsButton {{
    border-radius: 11px;
    padding: 7px 12px;
    font-size: 11.5px;
}}
QPushButton#lyricsButton[synced="true"] {{
    background-color: rgba(90, 216, 181, 0.12);
    border: 1px solid rgba(90, 216, 181, 0.42);
    color: #DFF8F0;
    font-weight: 700;
}}
QPushButton#lyricsButton[synced="true"]:hover {{
    background-color: rgba(90, 216, 181, 0.20);
    border: 1px solid rgba(90, 216, 181, 0.62);
}}
QPushButton[variant="favorite"] {{
    background-color: #17243A;
    border: 1px solid #2B3E5D;
    color: {TEXT_SOFT};
    border-radius: 11px;
    padding: 9px 14px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton[variant="favorite"]:hover {{
    background-color: #1E2F4E;
    border: 1px solid #3B537C;
    color: {TEXT};
}}
QPushButton[variant="favorite"]:checked {{
    background-color: rgba(255, 130, 115, 0.14);
    border: 1px solid rgba(255, 130, 115, 0.48);
    color: #FFA094;
    font-weight: 700;
}}
QPushButton[variant="favorite"]:checked:hover {{
    background-color: rgba(255, 130, 115, 0.22);
    border: 1px solid rgba(255, 130, 115, 0.62);
}}
QPushButton[variant="danger"] {{
    background-color: rgba(255, 123, 123, 0.12);
    border: 1px solid rgba(255, 123, 123, 0.35);
    color: {DANGER};
    border-radius: 11px;
    padding: 8px 14px;
    font-size: 12px;
    font-weight: 700;
}}
QPushButton[variant="danger"]:hover {{
    background-color: rgba(255, 123, 123, 0.2);
    border: 1px solid rgba(255, 123, 123, 0.5);
}}
QPushButton:disabled {{
    color: {FAINT};
}}

/* ---------- Campo de busca ---------- */
QLineEdit#searchField {{
    background-color: {FIELD};
    border: 1px solid {BORDER};
    border-radius: 12px;
    padding: 9px 12px;
    color: {TEXT};
    font-size: 13px;
    selection-background-color: {ACCENT};
    selection-color: {ACCENT_INK};
}}
QLineEdit#searchField:focus {{
    border-color: #A9763D;
    background-color: #0D1626;
}}

/* ---------- Diálogos ---------- */
QMessageBox {{
    background-color: {SURFACE};
}}
QMessageBox QLabel {{
    color: {TEXT};
    font-size: 13px;
}}
QMessageBox QPushButton {{
    background-color: #1B2A44;
    color: {TEXT};
    border-radius: 9px;
    padding: 8px 18px;
    min-width: 76px;
    font-size: 12px;
}}
QMessageBox QPushButton:hover {{
    background-color: #24375A;
}}
QMessageBox QPushButton:default {{
    background-color: {ACCENT};
    color: {ACCENT_INK};
    font-weight: 700;
}}

/* ---------- Menus ---------- */
QMenu {{
    background-color: #111B2D;
    border: 1px solid {BORDER_STRONG};
    border-radius: 10px;
    padding: 6px;
}}
QMenu::item {{
    color: {TEXT_SOFT};
    padding: 7px 22px 7px 12px;
    border-radius: 6px;
    font-size: 12px;
}}
QMenu::item:selected {{
    background-color: #1C2D4A;
    color: {TEXT};
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER};
    margin: 5px 8px;
}}

/* ---------- Barras de rolagem ---------- */
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px 2px 2px 0;
}}
QScrollBar::handle:vertical {{
    background: #2A3B58;
    border-radius: 4px;
    min-height: 32px;
}}
QScrollBar::handle:vertical:hover {{
    background: #3E557C;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    height: 0px;
}}
"""


def repolish(widget: QWidget) -> None:
    """Reavalia o estilo de um widget depois de mudar uma propriedade dinâmica."""
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def apply_dark_title_bar(window: QWidget) -> None:
    """Pede ao Windows 10/11 a barra de título escura combinando com o app."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        hwnd = wintypes.HWND(int(window.winId()))
        dwmapi = ctypes.windll.dwmapi
        enabled = ctypes.c_int(1)
        for attribute in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (20h/19h)
            result = dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(enabled), ctypes.sizeof(enabled))
            if result == 0:
                break
        # Windows 11: pinta a barra com o azul-noite do app (ignorado no Windows 10).
        caption = ctypes.c_int(0x0022120B)  # COLORREF 0x00BBGGRR -> #0B1222
        text = ctypes.c_int(0x00E8F1F5)
        dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption), ctypes.sizeof(caption))
        dwmapi.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(text), ctypes.sizeof(text))
    except Exception:
        pass
