"""Cores, fontes, folha de estilo global e detalhes nativos da janela.

A paleta é a mesma família visual do LRC Studio: azul-noite profundo, superfícies
em camadas, texto creme, dourado quente como acento e verde-menta para detalhes.
A aparência configurável (acento, letras e menus) fica em ``core.appearance`` e
é aplicada aqui, sem exigir reiniciar o app — exceto a escala geral da interface,
que o Qt só lê antes de criar a janela.
"""

from __future__ import annotations

import copy
import sys
from dataclasses import dataclass

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from ..core.appearance import DEFAULT_APPEARANCE, normalize_color, sanitize_appearance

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
_APPEARANCE: dict = copy.deepcopy(DEFAULT_APPEARANCE)
_AVAILABLE_FAMILIES: set[str] | None = None


def fonts() -> FontSet:
    global _FONTS
    if _FONTS is None:
        _FONTS = FontSet(ui="Segoe UI", display="Segoe UI", lyric="Georgia", mono="Consolas")
    return _FONTS


def appearance() -> dict:
    """Cópia da configuração de aparência ativa (segura para quem só lê)."""
    return dict(_APPEARANCE)


def appearance_value(key: str, default=None):
    return _APPEARANCE.get(key, default)


def color(hex_value: str, alpha: int | None = None) -> QColor:
    result = QColor(hex_value)
    if alpha is not None:
        result.setAlpha(max(0, min(255, int(alpha))))
    return result


def hex_to_rgba(hex_value: str, alpha: float | int) -> str:
    """Converte ``#RRGGBB`` em ``rgba(r, g, b, a)`` para folhas de estilo."""
    result = QColor(normalize_color(hex_value, "#000000"))
    if isinstance(alpha, float) and 0.0 <= alpha <= 1.0:
        alpha_value = alpha
    else:
        alpha_value = max(0.0, min(1.0, float(alpha) / 255.0))
    return (
        f"rgba({result.red()}, {result.green()}, {result.blue()}, {alpha_value:.3f})"
    )


def accent_rgb() -> tuple[int, int, int]:
    result = QColor(ACCENT)
    return result.red(), result.green(), result.blue()


def accent_rgba(alpha: float | int) -> str:
    return hex_to_rgba(ACCENT, alpha)


def _pick_font(candidates: tuple[str, ...], available: set[str]) -> str:
    for name in candidates:
        if name in available:
            return name
    return candidates[-1]


def available_families() -> set[str]:
    global _AVAILABLE_FAMILIES
    if _AVAILABLE_FAMILIES is None:
        try:
            _AVAILABLE_FAMILIES = set(QFontDatabase.families())
        except Exception:
            _AVAILABLE_FAMILIES = set()
    return _AVAILABLE_FAMILIES


def default_lyric_family() -> str:
    return _pick_font(LYRIC_FONT_CANDIDATES, available_families())


def resolve_lyric_family(settings: dict | None = None) -> str:
    data = settings or _APPEARANCE
    available = available_families()
    requested = str(data.get("lyrics_font", "") or "").strip()
    if requested and (not available or requested in available):
        return requested
    return default_lyric_family()


def _derive_accent(accent_hex: str) -> None:
    global ACCENT, ACCENT_HOVER, ACCENT_PRESSED, ACCENT_DEEP, ACCENT_INK
    accent = normalize_color(accent_hex, DEFAULT_APPEARANCE["accent"])
    ACCENT = accent
    if accent == "#FFB454":
        ACCENT_HOVER = "#FFC372"
        ACCENT_PRESSED = "#E39A3B"
        ACCENT_DEEP = "#F28B45"
        ACCENT_INK = "#1B1305"
        return
    base = QColor(accent)
    ACCENT_HOVER = base.lighter(112).name().upper()
    ACCENT_PRESSED = base.darker(118).name().upper()
    ACCENT_DEEP = base.darker(108).name().upper()
    luminance = 0.299 * base.red() + 0.587 * base.green() + 0.114 * base.blue()
    ACCENT_INK = "#1B1305" if luminance >= 140 else "#FFFFFF"


def _set_config_state(settings: dict | None) -> dict:
    global _APPEARANCE
    _APPEARANCE = sanitize_appearance(settings)
    _derive_accent(_APPEARANCE["accent"])
    return _APPEARANCE


def _build_font_set() -> FontSet:
    available = available_families()
    return FontSet(
        ui=_pick_font(UI_FONT_CANDIDATES, available),
        display=_pick_font(DISPLAY_FONT_CANDIDATES, available),
        lyric=resolve_lyric_family(_APPEARANCE),
        mono=_pick_font(MONO_FONT_CANDIDATES, available),
    )


def _apply_app(app: QApplication, chosen: FontSet) -> None:
    font = QFont(chosen.ui)
    font.setPointSizeF(10)
    font.setHintingPreference(QFont.HintingPreference.PreferDefaultHinting)
    app.setFont(font)
    app.setPalette(_dark_palette())
    app.setStyleSheet(build_stylesheet(chosen))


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


def apply_theme(app: QApplication, settings: dict | None = None) -> FontSet:
    """Aplica o tema e a aparência; devolve o conjunto de fontes escolhido."""
    global _FONTS
    _set_config_state(settings if settings is not None else _APPEARANCE)
    app.setStyle("Fusion")
    chosen = _build_font_set()
    _FONTS = chosen
    _apply_app(app, chosen)
    return chosen


def configure(settings: dict, app: QApplication | None = None) -> dict:
    """Atualiza a aparência em tempo real (sem precisar reiniciar o app)."""
    global _FONTS
    active = _set_config_state(settings)
    if app is None:
        app = QApplication.instance()
    if app is not None:
        chosen = _build_font_set()
        _FONTS = chosen
        _apply_app(app, chosen)
    return dict(active)


def build_stylesheet(f: FontSet, settings: dict | None = None) -> str:
    m = sanitize_appearance(settings if settings is not None else _APPEARANCE)
    menu_font = int(m["menu_font_size"])
    menu_padding = max(4, round(menu_font * 0.50))
    menu_item_v = max(4, round(menu_font * 0.58))
    menu_item_right = max(14, round(menu_font * 1.85))
    menu_item_left = max(8, round(menu_font * 0.80))
    menu_radius = max(4, round(menu_font * 0.42))
    menu_sep_margin = max(3, round(menu_font * 0.42))
    menu_sep_side = max(4, round(menu_font * 0.55))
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
    background-color: {m['menu_bg']};
    color: {m['menu_text']};
    border: 1px solid {m['menu_border']};
    border-radius: 6px;
    padding: 6px 9px;
    font-size: {max(10, menu_font - 1)}px;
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
    border-color: {ACCENT_PRESSED};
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

/* ---------- Aparência (diálogo de configurações) ---------- */
QListWidget#appearanceNav {{
    background-color: {SURFACE_SOFT};
    border: 1px solid {BORDER};
    border-radius: 14px;
    padding: 6px;
    outline: none;
    color: {TEXT_SOFT};
    font-size: 13px;
}}
QListWidget#appearanceNav::item {{
    padding: 11px 12px;
    border-radius: 9px;
    margin: 2px 0;
}}
QListWidget#appearanceNav::item:hover:!selected {{
    background-color: #162238;
    color: {TEXT};
}}
QListWidget#appearanceNav::item:selected {{
    background-color: {accent_rgba(0.18)};
    color: {TEXT};
    font-weight: 700;
}}
QLineEdit#colorHex {{
    background-color: {FIELD};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 8px;
    color: {TEXT};
    font-family: "{f.mono}";
    font-size: 12px;
    selection-background-color: {ACCENT};
    selection-color: {ACCENT_INK};
}}
QLineEdit#colorHex:focus {{
    border-color: {ACCENT};
}}
QLineEdit#colorHex[invalid="true"] {{
    border-color: {DANGER};
}}
QComboBox {{
    background-color: {FIELD};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 7px 10px;
    color: {TEXT};
    font-size: 12px;
    min-height: 20px;
}}
QComboBox:hover {{
    border-color: {BORDER_STRONG};
}}
QComboBox:focus, QComboBox:on {{
    border-color: {ACCENT};
}}
QComboBox QAbstractItemView {{
    background-color: {SURFACE};
    border: 1px solid {BORDER_STRONG};
    color: {TEXT_SOFT};
    selection-background-color: {ACCENT};
    selection-color: {ACCENT_INK};
    outline: none;
    padding: 4px;
}}
QSlider::groove:horizontal {{
    height: 5px;
    background: #22304A;
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {ACCENT};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 16px;
    height: 16px;
    margin: -6px 0;
    border-radius: 8px;
    background: #FFF7E8;
    border: 1px solid {ACCENT_DEEP};
}}
QSlider::handle:horizontal:hover {{
    background: #FFFFFF;
    border: 1px solid {ACCENT};
}}
QScrollArea#appearanceScroll {{
    background: transparent;
    border: none;
}}

/* ---------- Menus ---------- */
QMenu {{
    background-color: {m['menu_bg']};
    border: 1px solid {m['menu_border']};
    border-radius: 10px;
    padding: {menu_padding}px;
}}
QMenu::item {{
    color: {m['menu_text']};
    padding: {menu_item_v}px {menu_item_right}px {menu_item_v}px {menu_item_left}px;
    border-radius: {menu_radius}px;
    font-size: {menu_font}px;
}}
QMenu::item:selected {{
    background-color: {m['menu_hover_bg']};
    color: {m['menu_hover_text']};
}}
QMenu::item:disabled {{
    color: {FAINT};
}}
QMenu::separator {{
    height: 1px;
    background: {m['menu_separator']};
    margin: {menu_sep_margin}px {menu_sep_side}px;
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
