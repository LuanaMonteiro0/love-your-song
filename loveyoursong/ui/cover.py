"""Capas: embutidas no áudio, ``cover.jpg`` da pasta ou uma arte gerada com carinho.

Também desenha a capa com cantos arredondados/sombra e cria o fundo ambiente
desfocado a partir da própria capa (efeito de vidro fosco).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFontMetricsF,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)

from ..core.library import Track, find_folder_cover, read_cover_art
from ..core.util import normalize_text
from . import theme

# Paletas das capas geradas (topo, base, brilho).
_PALETTES: tuple[tuple[str, str, str], ...] = (
    ("#FF9D4D", "#4E2747", "#FFD082"),
    ("#47B79A", "#12304A", "#93F0D6"),
    ("#7D8CFF", "#211B4C", "#BCC4FF"),
    ("#F27E9A", "#42203E", "#FFB6C8"),
    ("#F0A54A", "#48261B", "#FFDE96"),
    ("#3F93AE", "#112036", "#86E4EF"),
    ("#BC79E8", "#291A44", "#E5B8FF"),
    ("#E0A45C", "#382134", "#FFE2AD"),
)

_STOPWORDS = {"de", "da", "do", "das", "dos", "e", "a", "o", "the", "of", "in", "to", "and", "la", "le", "les", "une", "un"}


def _crop_square(image: QImage, pixel_size: int) -> QPixmap:
    if image.isNull():
        return QPixmap()
    scaled = image.scaled(
        pixel_size,
        pixel_size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    x = max(0, (scaled.width() - pixel_size) // 2)
    y = max(0, (scaled.height() - pixel_size) // 2)
    cropped = scaled.copy(x, y, pixel_size, pixel_size)
    pixmap = QPixmap.fromImage(cropped)
    pixmap.setDevicePixelRatio(2.0)
    return pixmap


def _seed_for(track: Track) -> int:
    digest = hashlib.sha1(f"{track.title}|{track.artist}".encode("utf-8", "replace")).digest()
    return int.from_bytes(digest[:4], "big")


def _initials(title: str, artist: str = "") -> str:
    words = [word for word in (title or "").replace("-", " ").split() if word.strip()]
    significant = [word for word in words if normalize_text(word) not in _STOPWORDS] or words
    if not significant:
        significant = [artist.strip() or "♪"]
    if len(significant) == 1:
        return significant[0][0].upper()
    return (significant[0][0] + significant[1][0]).upper()


def make_generated_cover(track: Track, size: int) -> QPixmap:
    """Capa procedural determinística: degradê, brilho, vinil e as iniciais da música."""
    pixel = size * 2
    seed = _seed_for(track)
    palette = _PALETTES[seed % len(_PALETTES)]
    top, bottom, glow = (QColor(value) for value in palette)
    rng = seed

    image = QImage(pixel, pixel, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    rect = QRectF(0, 0, pixel, pixel)

    # Base em degradê inclinado, indo de um tom profundo a outro mais claro.
    deep = QColor(bottom).darker(185)
    base = QLinearGradient(0, 0, pixel, pixel)
    base.setColorAt(0.0, top)
    base.setColorAt(0.45, bottom)
    base.setColorAt(1.0, deep)
    painter.fillRect(rect, base)

    # Brilhos radiais suaves (dão profundidade de capa de disco).
    glow_color = QColor(glow)
    radial = QRadialGradient(QPointF(pixel * 0.80, pixel * 0.16), pixel * 0.78)
    radial.setColorAt(0.0, QColor(glow_color.red(), glow_color.green(), glow_color.blue(), 170))
    radial.setColorAt(0.55, QColor(glow_color.red(), glow_color.green(), glow_color.blue(), 28))
    radial.setColorAt(1.0, QColor(glow_color.red(), glow_color.green(), glow_color.blue(), 0))
    painter.fillRect(rect, radial)

    lower = QRadialGradient(QPointF(pixel * 0.12, pixel * 0.94), pixel * 0.62)
    lower.setColorAt(0.0, QColor(0, 0, 0, 120))
    lower.setColorAt(1.0, QColor(0, 0, 0, 0))
    painter.fillRect(rect, lower)

    # "Vinil": arcos concêntricos no canto superior direito.
    center = QPointF(pixel * 0.84, pixel * 0.20)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for index, radius in enumerate((0.13, 0.20, 0.27, 0.34)):
        painter.setPen(QPen(QColor(255, 255, 255, 26 if index % 2 == 0 else 16), pixel * 0.010))
        painter.drawEllipse(center, pixel * radius, pixel * radius)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, 40))
    painter.drawEllipse(center, pixel * 0.024, pixel * 0.024)

    # Iniciais grandes, em tipografia com serifa, ajustadas para nunca vazar da capa.
    initials = _initials(track.title, track.artist)
    font_size = pixel * 0.50
    font = theme.fonts().lyric_font(font_size, 700)
    metrics = QFontMetricsF(font)
    max_width = pixel * 0.80
    text_width = metrics.horizontalAdvance(initials)
    if text_width > max_width and text_width > 0:
        font_size *= max_width / text_width
        font = theme.fonts().lyric_font(font_size, 700)
        metrics = QFontMetricsF(font)
        text_width = metrics.horizontalAdvance(initials)
    painter.setFont(font)
    x = max(pixel * 0.08, min(pixel * 0.10, (pixel - text_width) / 2.0))
    baseline = pixel * 0.80
    painter.setPen(QColor(0, 0, 0, 70))
    painter.drawText(QPointF(x + pixel * 0.012, baseline + pixel * 0.016), initials)
    painter.setPen(QColor(245, 241, 232, 236))
    painter.drawText(QPointF(x, baseline), initials)

    # Fio de luz na base, com um pequeno ponto dourado.
    painter.setPen(QPen(QColor(255, 255, 255, 45), pixel * 0.006))
    painter.drawLine(QPointF(pixel * 0.10, pixel * 0.885), QPointF(pixel * 0.62, pixel * 0.885))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#FFD082"))
    painter.drawEllipse(QPointF(pixel * 0.67, pixel * 0.885), pixel * 0.018, pixel * 0.018)

    painter.end()
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(2.0)
    return pixmap


class CoverProvider:
    """Fornece capas quadradas (2x) e fundos desfocados com cache em memória."""

    def __init__(self) -> None:
        self._covers: dict[tuple[str, float, int], QPixmap] = {}
        self._backdrops: dict[tuple[str, float, int, int], QPixmap] = {}
        self._embedded: dict[str, bytes | None] = {}
        self._folder: dict[str, Path | None] = {}

    def clear(self) -> None:
        self._covers.clear()
        self._backdrops.clear()
        self._embedded.clear()
        self._folder.clear()

    def _embedded_cover(self, path: str) -> bytes | None:
        if path not in self._embedded:
            if len(self._embedded) > 256:
                self._embedded.clear()
            self._embedded[path] = read_cover_art(path)
        return self._embedded[path]

    def _folder_cover(self, folder: str) -> Path | None:
        if folder not in self._folder:
            if len(self._folder) > 128:
                self._folder.clear()
            self._folder[folder] = find_folder_cover(Path(folder) / "x")
        return self._folder[folder]

    def _source_pixmap(self, track: Track, size: int) -> QPixmap | None:
        pixel = size * 2
        data = self._embedded_cover(track.path)
        if data:
            image = QImage.fromData(data)
            if not image.isNull():
                pixmap = _crop_square(image, pixel)
                if not pixmap.isNull():
                    return pixmap
        folder_cover = self._folder_cover(track.folder)
        if folder_cover is not None:
            image = QImage(str(folder_cover))
            if not image.isNull():
                pixmap = _crop_square(image, pixel)
                if not pixmap.isNull():
                    return pixmap
        return None

    def cover(self, track: Track, size: int = 56) -> QPixmap:
        key = (track.path, track.mtime, size)
        cached = self._covers.get(key)
        if cached is not None:
            return cached
        pixmap = self._source_pixmap(track, size)
        if pixmap is None:
            pixmap = make_generated_cover(track, size)
        if len(self._covers) > 700:
            self._covers.clear()
        self._covers[key] = pixmap
        return pixmap

    def backdrop(self, track: Track, width: int, height: int) -> QPixmap | None:
        """Fundo ambiente: a capa bem reduzida e esticada de volta (borrão suave)."""
        width = max(64, int(width / 8) * 8)
        height = max(64, int(height / 8) * 8)
        key = (track.path, track.mtime, width, height)
        cached = self._backdrops.get(key)
        if cached is not None:
            return cached
        pixmap = self.cover(track, 128)
        if pixmap.isNull():
            return None
        small = pixmap.scaled(28, 28, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        # Duas passadas suavizam o suficiente para um degradê bonito, sem custo.
        medium = small.scaled(96, 96, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        big = medium.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        if len(self._backdrops) > 6:
            self._backdrops.clear()
        self._backdrops[key] = big
        return big


def rounded_path(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def draw_cover(
    painter: QPainter,
    rect: QRectF,
    pixmap: QPixmap,
    *,
    radius: float = 16.0,
    shadow: bool = False,
    border: bool = True,
    opacity: float = 1.0,
) -> None:
    """Desenha a capa recortada em cantos arredondados, com sombra opcional."""
    if pixmap.isNull() or rect.width() <= 0 or rect.height() <= 0:
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    if opacity < 1.0:
        painter.setOpacity(opacity)

    if shadow:
        # Sombra em camadas: barata e sem QGraphicsEffect (não pesa na rolagem).
        base_alpha = 34
        for index in range(7):
            grow = index * max(1.4, rect.width() * 0.012)
            offset = rect.width() * 0.022 + index * 1.1
            layer = rect.adjusted(-grow, -grow + offset, grow, grow + offset)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, max(2, int(base_alpha * (1 - index / 7) ** 2))))
            painter.drawRoundedRect(layer, radius + grow, radius + grow)

    clip = rounded_path(rect, radius)
    painter.save()
    painter.setClipPath(clip)
    # O pixmap tem densidade 2x; esticar para o retângulo lógico mantém a nitidez.
    painter.drawPixmap(rect, pixmap, QRectF(pixmap.rect()))
    painter.restore()

    if border:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
        painter.drawPath(rounded_path(rect.adjusted(0.5, 0.5, -0.5, -0.5), max(1.0, radius - 0.5)))
    painter.restore()


def draw_track_cover(painter: QPainter, rect: QRectF, provider: CoverProvider, track: Track, radius: float) -> None:
    size = max(8, int(round(rect.width())))
    draw_cover(painter, rect, provider.cover(track, size), radius=radius, border=True)


__all__ = [
    "CoverProvider",
    "draw_cover",
    "draw_track_cover",
    "make_generated_cover",
    "rounded_path",
]
