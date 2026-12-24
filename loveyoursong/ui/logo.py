"""Marca do Love Your Song: um coração com um play vazado, na família do LRC Studio."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget


def _heart_path() -> QPainterPath:
    """Coração em uma grade de 44 x 44 unidades."""
    path = QPainterPath()
    path.moveTo(22.0, 35.6)
    path.cubicTo(19.2, 33.0, 7.8, 25.2, 7.8, 17.2)
    path.cubicTo(7.8, 12.1, 11.6, 8.8, 15.5, 8.8)
    path.cubicTo(18.5, 8.8, 20.9, 10.5, 22.0, 13.1)
    path.cubicTo(23.1, 10.5, 25.5, 8.8, 28.5, 8.8)
    path.cubicTo(32.4, 8.8, 36.2, 12.1, 36.2, 17.2)
    path.cubicTo(36.2, 25.2, 24.8, 33.0, 22.0, 35.6)
    path.closeSubpath()
    return path


def _play_cutout() -> QPainterPath:
    path = QPainterPath()
    path.moveTo(19.6, 16.9)
    path.lineTo(19.6, 25.7)
    path.quadTo(19.6, 26.5, 20.3, 26.1)
    path.lineTo(27.2, 21.9)
    path.quadTo(27.9, 21.5, 27.2, 21.1)
    path.lineTo(20.3, 16.5)
    path.quadTo(19.6, 16.1, 19.6, 16.9)
    path.closeSubpath()
    return path


def paint_logo(painter: QPainter, target: QRectF) -> None:
    """Desenha a marca dentro de ``target`` (quadrado), escalando a grade de 44 unidades."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    scale = min(target.width(), target.height()) / 44.0
    painter.translate(target.x(), target.y())
    painter.scale(scale, scale)

    tile = QPainterPath()
    tile.addRoundedRect(QRectF(0, 0, 44, 44), 13.5, 13.5)

    gradient = QLinearGradient(0, 0, 44, 44)
    gradient.setColorAt(0.0, QColor("#FFC96E"))
    gradient.setColorAt(0.52, QColor("#FFAD4A"))
    gradient.setColorAt(1.0, QColor("#FF7A5C"))
    painter.fillPath(tile, gradient)

    painter.save()
    painter.setClipPath(tile)

    # Brilho suave no topo, para a placa parecer de vidro.
    gloss = QLinearGradient(0, 0, 0, 25)
    gloss.setColorAt(0.0, QColor(255, 255, 255, 82))
    gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.fillRect(QRectF(0, 0, 44, 25), gloss)

    # Halo quente no canto inferior esquerdo.
    glow = QRadialGradient(QPointF(7, 40), 24)
    glow.setColorAt(0.0, QColor(255, 255, 255, 40))
    glow.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.fillRect(QRectF(0, 16, 44, 28), glow)

    # Coração em tinta escura com o play vazado (mostra o degradê da placa).
    heart = _heart_path().subtracted(_play_cutout())
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#1B1305"))
    painter.drawPath(heart)

    # Ponto menta com aro escuro, assinatura herdada do LRC Studio.
    painter.setPen(QPen(QColor(27, 19, 5, 70), 1.4))
    painter.setBrush(QColor("#7FE9CD"))
    painter.drawEllipse(QPointF(35.4, 35.4), 2.35, 2.35)
    painter.restore()

    # Contorno interno discreto.
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(255, 255, 255, 52), 1.0))
    painter.drawPath(tile)
    painter.restore()


class LogoMark(QWidget):
    """Marca exibida no cabeçalho/sidebar."""

    def __init__(self, size: int = 42, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAccessibleName("Love Your Song")

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        paint_logo(painter, QRectF(0, 0, self.width(), self.height()))
        painter.end()


def render_logo_pixmap(size: int) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    paint_logo(painter, QRectF(0, 0, size, size))
    painter.end()
    return pixmap


def make_app_icon() -> QIcon:
    result = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        result.addPixmap(render_logo_pixmap(size))
    return result
