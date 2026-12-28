"""Configuração de aparência: escala da interface, letras e menus.

Os valores ficam num único dicionário dentro do ``store.json``. Tudo aqui é
puro Python (sem Qt), para validar e normalizar com facilidade antes de aplicar
o tema.
"""

from __future__ import annotations

import copy
import re
from typing import Any

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

# 0 = automático (calculado pela largura útil da tela na inicialização).
UI_SCALE_CHOICES: tuple[int, ...] = (0, 90, 100, 110, 125, 150, 175, 200)
_EXPLICIT_SCALES: tuple[int, ...] = UI_SCALE_CHOICES[1:]

# Tamanho lógico mínimo em que a janela principal continua utilizável. A escala
# escolhida só é aplicada se esse mínimo (mais a moldura nativa) couber na tela.
MIN_LAYOUT_WIDTH = 1152
MIN_LAYOUT_HEIGHT = 560

DEFAULT_APPEARANCE: dict[str, Any] = {
    "ui_scale": 0,
    "accent": "#FFB454",
    "app_bg": "#090E19",
    "app_sidebar_bg": "#0B1220",
    "app_surface": "#111A2B",
    "app_field_bg": "#0B1220",
    "app_border": "#1F2E46",
    "app_text": "#F5F1E8",
    "app_text_soft": "#C9D2E3",
    "app_muted": "#8A99B3",
    "app_faint": "#5F6F8C",
    "app_mint": "#5AD8B5",
    "app_danger": "#FF7B7B",
    "lyrics_font": "",
    "lyrics_size": 100,
    "lyrics_line_spacing": 100,
    "lyrics_active_color": "#FFF8EA",
    "lyrics_highlight_color": "#FFBB62",
    "lyrics_next_color": "#D8E1F0",
    "lyrics_past_color": "#A8B7D0",
    "lyrics_other_color": "#CED8EA",
    "lyrics_plain_color": "#E8EEF8",
    "lyrics_panel_color": "#080E1A",
    "lyrics_panel_opacity": 58,
    "menu_font_size": 12,
    "menu_bg": "#111B2D",
    "menu_text": "#C9D2E3",
    "menu_hover_bg": "#1C2D4A",
    "menu_hover_text": "#F5F1E8",
    "menu_border": "#2E4262",
    "menu_separator": "#1F2E46",
}

COLOR_KEYS: tuple[str, ...] = (
    "accent",
    "app_bg",
    "app_sidebar_bg",
    "app_surface",
    "app_field_bg",
    "app_border",
    "app_text",
    "app_text_soft",
    "app_muted",
    "app_faint",
    "app_mint",
    "app_danger",
    "lyrics_active_color",
    "lyrics_highlight_color",
    "lyrics_next_color",
    "lyrics_past_color",
    "lyrics_other_color",
    "lyrics_plain_color",
    "lyrics_panel_color",
    "menu_bg",
    "menu_text",
    "menu_hover_bg",
    "menu_hover_text",
    "menu_border",
    "menu_separator",
)

INT_RANGES: dict[str, tuple[int, int]] = {
    "lyrics_size": (70, 180),
    "lyrics_line_spacing": (70, 170),
    "lyrics_panel_opacity": (0, 100),
    "menu_font_size": (9, 22),
}

ACCENT_PRESETS: tuple[tuple[str, str], ...] = (
    ("Dourado", "#FFB454"),
    ("Menta", "#5AD8B5"),
    ("Azul", "#7DB7FF"),
    ("Rosa", "#FF8FAB"),
    ("Lilás", "#B8A2FF"),
    ("Coral", "#FF8B6B"),
)


def is_valid_hex_color(value: object) -> bool:
    return isinstance(value, str) and bool(_HEX_RE.match(value.strip()))


def normalize_color(value: object, default: str) -> str:
    if is_valid_hex_color(value):
        return str(value).strip().upper()
    return default


def _bounded_int(value: object, low: int, high: int, default: int) -> int:
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def _nearest_ui_scale(value: object) -> int:
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0
    if number == 0:
        return 0
    # Aceita apenas valores conhecidos; escolhe o mais próximo se vier outro.
    return min(_EXPLICIT_SCALES, key=lambda choice: (abs(choice - number), choice))


def sanitize_appearance(raw: object) -> dict[str, Any]:
    """Devolve uma configuração completa, com tipos e limites sempre válidos."""
    data = copy.deepcopy(DEFAULT_APPEARANCE)
    source = raw if isinstance(raw, dict) else {}
    data["ui_scale"] = _nearest_ui_scale(source.get("ui_scale", data["ui_scale"]))
    for key in COLOR_KEYS:
        if key in source:
            data[key] = normalize_color(source.get(key), DEFAULT_APPEARANCE[key])
    font = source.get("lyrics_font", "")
    data["lyrics_font"] = font.strip()[:80] if isinstance(font, str) else ""
    for key, (low, high) in INT_RANGES.items():
        data[key] = _bounded_int(
            source.get(key, DEFAULT_APPEARANCE[key]),
            low,
            high,
            int(DEFAULT_APPEARANCE[key]),
        )
    return data


def ui_scale_factor(scale: object) -> float:
    """Converte 100/125/... em fator 1.0/1.25; zero (automático) vale 1.0."""
    choice = _nearest_ui_scale(scale)
    return (choice or 100) / 100.0


def suggest_ui_scale(logical_width: float) -> int:
    """Sugere uma escala para telas grandes sem deixar o layout gigante demais.

    A referência é uma área útil de ~1920 px lógicos: em um monitor 4K a 100%
    do Windows (3840 px lógicos) a sugestão fica em 200%; com escala do
    Windows em 150% (2560 px lógicos) fica em 125%.
    """
    try:
        width = float(logical_width)
    except (TypeError, ValueError):
        return 100
    if width <= 0:
        return 100
    factor = width / 1920.0
    if factor <= 1.05:
        return 100
    return min(_EXPLICIT_SCALES, key=lambda choice: (abs(choice / 100.0 - factor), choice))


def fit_ui_scale_to_screen(
    scale: object,
    logical_width: float | None,
    logical_height: float | None = None,
) -> int:
    """Limita a escala pedida para que a janela mínima caiba na área útil.

    ``logical_width``/``logical_height`` são a área útil do monitor em pixels
    lógicos do sistema, antes da escala escolhida no aplicativo. Em uma tela
    1920x1080, por exemplo, 200% deixaria só 960x540 lógicos e a janela
    mínima não caberia; nesse caso o aplicativo usa a maior opção que cabe
    (150%), mantendo todo o conteúdo dentro do monitor.
    """
    normalized = _nearest_ui_scale(scale) or 100
    try:
        width = float(logical_width) if logical_width is not None else 0.0
    except (TypeError, ValueError):
        width = 0.0
    if width <= 0:
        return normalized
    max_factor = (width - 16.0) / float(MIN_LAYOUT_WIDTH)
    try:
        height = float(logical_height) if logical_height is not None else 0.0
    except (TypeError, ValueError):
        height = 0.0
    if height > 0:
        # Reserva ~40 px lógicos para a barra de título/moldura nativa.
        max_factor = min(max_factor, height / float(MIN_LAYOUT_HEIGHT + 40))
    fitting = [choice for choice in _EXPLICIT_SCALES if choice / 100.0 <= max_factor + 1e-9]
    if not fitting:
        return min(normalized, _EXPLICIT_SCALES[0])
    largest = max(fitting)
    return normalized if normalized <= largest else largest
