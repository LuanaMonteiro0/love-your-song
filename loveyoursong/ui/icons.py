"""Ícones em SVG inline (traço arredondado), renderizados nítidos em 2x.

Nenhum arquivo de imagem é necessário; o tema escuro/claro só troca a cor.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_STROKE_ICONS: dict[str, str] = {
    "play": '<path d="M7 4.8v14.4a.9.9 0 0 0 1.37.77l11.6-7.2a.9.9 0 0 0 0-1.54L8.37 4.03A.9.9 0 0 0 7 4.8z" fill="{color}" stroke="none"/>',
    "pause": (
        '<rect x="6" y="4.5" width="4.4" height="15" rx="1.5" fill="{color}" stroke="none"/>'
        '<rect x="13.6" y="4.5" width="4.4" height="15" rx="1.5" fill="{color}" stroke="none"/>'
    ),
    "previous": (
        '<rect x="4.5" y="5" width="2.4" height="14" rx="1.2" fill="{color}" stroke="none"/>'
        '<path d="M19.5 5.6v12.8a.9.9 0 0 1-1.38.76L8.6 12.76a.9.9 0 0 1 0-1.52l9.52-6.4a.9.9 0 0 1 1.38.76z" fill="{color}" stroke="none"/>'
    ),
    "next": (
        '<rect x="17.1" y="5" width="2.4" height="14" rx="1.2" fill="{color}" stroke="none"/>'
        '<path d="M4.5 5.6v12.8a.9.9 0 0 0 1.38.76l9.52-6.4a.9.9 0 0 0 0-1.52l-9.52-6.4a.9.9 0 0 0-1.38.76z" fill="{color}" stroke="none"/>'
    ),
    "shuffle": (
        '<polyline points="16 3 21 3 21 8"/>'
        '<line x1="4" y1="20" x2="21" y2="3"/>'
        '<polyline points="21 16 21 21 16 21"/>'
        '<line x1="15" y1="15" x2="21" y2="21"/>'
        '<line x1="4" y1="4" x2="9" y2="9"/>'
    ),
    "repeat": (
        '<polyline points="17 1 21 5 17 9"/>'
        '<path d="M3 11V9a4 4 0 0 1 4-4h14"/>'
        '<polyline points="7 23 3 19 7 15"/>'
        '<path d="M21 13v2a4 4 0 0 1-4 4H3"/>'
    ),
    "repeat-one": (
        '<polyline points="17 1 21 5 17 9"/>'
        '<path d="M3 11V9a4 4 0 0 1 4-4h14"/>'
        '<polyline points="7 23 3 19 7 15"/>'
        '<path d="M21 13v2a4 4 0 0 1-4 4H3"/>'
        '<path d="M11 10h1.5v4" stroke-width="2.2"/>'
    ),
    "heart": '<path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/>',
    "heart-filled": '<path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z" fill="{color}" stroke="{color}"/>',
    "volume": (
        '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" fill="{color}" stroke="{color}"/>'
        '<path d="M15.54 8.46a5 5 0 0 1 0 7.07"/>'
        '<path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>'
    ),
    "volume-low": (
        '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" fill="{color}" stroke="{color}"/>'
        '<path d="M15.54 8.46a5 5 0 0 1 0 7.07"/>'
    ),
    "volume-mute": (
        '<polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5" fill="{color}" stroke="{color}"/>'
        '<line x1="23" y1="9" x2="17" y2="15"/>'
        '<line x1="17" y1="9" x2="23" y2="15"/>'
    ),
    "headphones": (
        '<path d="M3 18v-6a9 9 0 0 1 18 0v6"/>'
        '<path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3z"/>'
        '<path d="M3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"/>'
    ),
    "library": (
        '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/>'
        '<path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>'
        '<line x1="9" y1="7" x2="16" y2="7"/><line x1="9" y1="11" x2="15" y2="11"/>'
    ),
    "folder": (
        '<path d="M3 7a2 2 0 0 1 2-2h4.2l2 2H19a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
    ),
    "copy": (
        '<rect x="9" y="9" width="12" height="12" rx="2.2"/>'
        '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>'
    ),
    "folder-plus": (
        '<path d="M3 7a2 2 0 0 1 2-2h4.2l2 2H19a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
        '<line x1="12" y1="11" x2="12" y2="16"/><line x1="9.5" y1="13.5" x2="14.5" y2="13.5"/>'
    ),
    "search": '<circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
    "plus": '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    "minus": '<line x1="5" y1="12" x2="19" y2="12"/>',
    "x": '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    "check": '<polyline points="20 6 9 17 4 12"/>',
    "link": (
        '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>'
        '<path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>'
    ),
    "lyrics": (
        '<path d="M4 6h16"/><path d="M4 11h11"/><path d="M4 16h14"/><path d="M4 20h8"/>'
    ),
    "music": (
        '<path d="M9 18V5l11-2v13"/>'
        '<circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>'
    ),
    "audio-lines": (
        '<line x1="4" y1="9" x2="4" y2="15"/><line x1="8" y1="5" x2="8" y2="19"/>'
        '<line x1="12" y1="8" x2="12" y2="16"/><line x1="16" y1="4" x2="16" y2="20"/>'
        '<line x1="20" y1="10" x2="20" y2="14"/>'
    ),
    "clock": '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15.5 14"/>',
    "trash": (
        '<polyline points="3 6 5 6 21 6"/>'
        '<path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>'
        '<path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/>'
    ),
    "alert": '<circle cx="12" cy="12" r="9"/><line x1="12" y1="7.5" x2="12" y2="12.5"/><line x1="12.01" y1="16.2" x2="12.01" y2="16.2"/>',
    "sparkle": (
        '<path d="M12 3l1.9 5.3L19 10l-5.1 1.7L12 17l-1.9-5.3L5 10l5.1-1.7z"/>'
        '<path d="M19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z"/>'
    ),
    "disc": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.6"/><path d="M12 3a9 9 0 0 1 9 9" opacity="0.35"/>',
    "more": '<circle cx="5" cy="12" r="1.4" fill="{color}" stroke="none"/><circle cx="12" cy="12" r="1.4" fill="{color}" stroke="none"/><circle cx="19" cy="12" r="1.4" fill="{color}" stroke="none"/>',
    "download": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>'
    ),
    "upload": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>'
    ),
    "expand": (
        '<polyline points="15 3 21 3 21 9"/><polyline points="9 21 3 21 3 15"/>'
        '<line x1="21" y1="3" x2="14" y2="10"/><line x1="3" y1="21" x2="10" y2="14"/>'
    ),
    "minimize": (
        '<polyline points="4 14 10 14 10 20"/><polyline points="20 10 14 10 14 4"/>'
        '<line x1="14" y1="10" x2="21" y2="3"/><line x1="3" y1="21" x2="10" y2="14"/>'
    ),
    "sun": (
        '<circle cx="12" cy="12" r="4"/>'
        '<line x1="12" y1="2" x2="12" y2="4"/><line x1="12" y1="20" x2="12" y2="22"/>'
        '<line x1="4.93" y1="4.93" x2="6.34" y2="6.34"/><line x1="17.66" y1="17.66" x2="19.07" y2="19.07"/>'
        '<line x1="2" y1="12" x2="4" y2="12"/><line x1="20" y1="12" x2="22" y2="12"/>'
        '<line x1="4.93" y1="19.07" x2="6.34" y2="17.66"/><line x1="17.66" y1="6.34" x2="19.07" y2="4.93"/>'
    ),
    "grip": (
        '<circle cx="9" cy="6" r="1.2" fill="{color}" stroke="none"/>'
        '<circle cx="15" cy="6" r="1.2" fill="{color}" stroke="none"/>'
        '<circle cx="9" cy="12" r="1.2" fill="{color}" stroke="none"/>'
        '<circle cx="15" cy="12" r="1.2" fill="{color}" stroke="none"/>'
        '<circle cx="9" cy="18" r="1.2" fill="{color}" stroke="none"/>'
        '<circle cx="15" cy="18" r="1.2" fill="{color}" stroke="none"/>'
    ),
    "image": (
        '<rect x="3" y="3" width="18" height="18" rx="2.2"/>'
        '<circle cx="8.5" cy="8.5" r="1.6"/>'
        '<polyline points="21 15 16 10 5 21"/>'
    ),
    "history": (
        '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/>'
        '<polyline points="3 3 3 8 8 8"/>'
        '<polyline points="12 7 12 12 15.5 14"/>'
    ),
    "flame": (
        '<path d="M12 2c.5 3.5-2 5-2 8a4 4 0 0 0 8 0c0-2-1-4-3-6 0 2-1.5 3-1.5 3S12 4.5 12 2z"/>'
        '<path d="M12 22a7 7 0 0 1-7-7c0-3 2-5.5 4-7.5"/>'
    ),
    "sort": (
        '<line x1="4" y1="6" x2="14" y2="6"/><line x1="4" y1="12" x2="11" y2="12"/>'
        '<line x1="4" y1="18" x2="8" y2="18"/>'
        '<polyline points="15 15 18 18 21 15"/><line x1="18" y1="6" x2="18" y2="18"/>'
    ),
    "queue": (
        '<line x1="4" y1="6" x2="20" y2="6"/><line x1="4" y1="12" x2="14" y2="12"/>'
        '<line x1="4" y1="18" x2="14" y2="18"/>'
        '<polygon points="17 12 22 15 17 18" fill="{color}" stroke="none"/>'
    ),
    "check-square": (
        '<rect x="3" y="3" width="18" height="18" rx="3"/>'
        '<polyline points="8.5 12.5 11 15 16 9.5"/>'
    ),
    "arrow-right": '<line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/>',
    "arrow-left": '<line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/>',
    "chevron-up": '<polyline points="18 15 12 9 6 15"/>',
    "chevron-down": '<polyline points="6 9 12 15 18 9"/>',
    "list": '<line x1="8" y1="6" x2="21" y2="6"/><line x1="8" y1="12" x2="21" y2="12"/><line x1="8" y1="18" x2="21" y2="18"/><circle cx="4" cy="6" r="1" fill="{color}"/><circle cx="4" cy="12" r="1" fill="{color}"/><circle cx="4" cy="18" r="1" fill="{color}"/>',
    "grid": (
        '<rect x="3" y="3" width="7.5" height="7.5" rx="1.6"/>'
        '<rect x="13.5" y="3" width="7.5" height="7.5" rx="1.6"/>'
        '<rect x="3" y="13.5" width="7.5" height="7.5" rx="1.6"/>'
        '<rect x="13.5" y="13.5" width="7.5" height="7.5" rx="1.6"/>'
    ),
    "playlist": (
        '<line x1="4" y1="6" x2="14" y2="6"/><line x1="4" y1="11" x2="11" y2="11"/>'
        '<line x1="4" y1="16" x2="8" y2="16"/><path d="M15 18V7l5-1v10"/>'
        '<circle cx="13" cy="19" r="2"/><circle cx="18" cy="17" r="2"/>'
    ),
    "edit": (
        '<path d="M12 20h9"/>'
        '<path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z"/>'
    ),
    "tag": (
        '<path d="M20.59 13.41l-7.17 7.17a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/>'
        '<line x1="7" y1="7" x2="7.01" y2="7"/>'
    ),
    "external": (
        '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>'
        '<polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>'
    ),
    "settings": (
        '<circle cx="12" cy="12" r="3"/>'
        '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>'
    ),
}

# Ícones preenchidos de forma diferente (coração cheio etc.) usam o mesmo corpo acima.


def _svg_source(name: str, color_hex: str, size: int) -> bytes:
    try:
        body = _STROKE_ICONS[name]
    except KeyError as exc:
        raise KeyError(f"Ícone desconhecido: {name}") from exc
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color_hex}" stroke-width="1.9" '
        f'stroke-linecap="round" stroke-linejoin="round">{body.format(color=color_hex)}</svg>'
    ).encode("utf-8")


@lru_cache(maxsize=512)
def pixmap(name: str, color_hex: str = "#F5F1E8", size: int = 20) -> QPixmap:
    """QPixmap lógico de ``size`` px, renderizado em 2x para telas de alta densidade."""
    renderer = QSvgRenderer(QByteArray(_svg_source(name, color_hex, size)))
    scale = 2
    result = QPixmap(size * scale, size * scale)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, size * scale, size * scale))
    painter.end()
    result.setDevicePixelRatio(float(scale))
    return result


@lru_cache(maxsize=512)
def icon(name: str, color_hex: str = "#F5F1E8", size: int = 20) -> QIcon:
    return QIcon(pixmap(name, color_hex, size))


def available_icons() -> tuple[str, ...]:
    return tuple(sorted(_STROKE_ICONS))
