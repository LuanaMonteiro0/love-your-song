"""Cartão de letra (1080×1350) para salvar como PNG ou copiar para a área de transferência."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QTextOption,
)
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.library import Track
from . import theme
from .cover import CoverProvider

POSTER_W = 1080
POSTER_H = 1350
_LAST_POSTER_DIR = ""


def render_lyric_poster(
    title: str,
    artist: str,
    snippet: str,
    cover_pixmap: QPixmap | None = None,
) -> QImage:
    """Renderiza um cartão 1080×1350 com capa, título, artista, trecho da letra e marca."""
    image = QImage(POSTER_W, POSTER_H, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#070B14"))

    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    # Fundo em gradiente noturno
    bg = QLinearGradient(0, 0, 0, POSTER_H)
    bg.setColorAt(0.0, QColor("#101B30"))
    bg.setColorAt(0.55, QColor("#0B1220"))
    bg.setColorAt(1.0, QColor("#070B14"))
    painter.fillRect(QRectF(0, 0, POSTER_W, POSTER_H), bg)

    # Brilho dourado suave no alto
    glow = QRadialGradient(POSTER_W / 2.0, 250.0, 520.0)
    accent = QColor(theme.ACCENT)
    glow_c = QColor(accent.red(), accent.green(), accent.blue(), 52)
    glow.setColorAt(0.0, glow_c)
    glow.setColorAt(1.0, QColor(9, 14, 25, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(glow)
    painter.drawEllipse(QRectF(POSTER_W / 2.0 - 520, 250 - 520, 1040, 1040))

    # Capa em quadrado arredondado
    cover_size = 320.0
    cover_left = (POSTER_W - cover_size) / 2.0
    cover_top = 88.0
    cover_rect = QRectF(cover_left, cover_top, cover_size, cover_size)
    clip = QPainterPath()
    clip.addRoundedRect(cover_rect, 36.0, 36.0)
    painter.save()
    painter.setClipPath(clip)
    painter.fillRect(cover_rect, QColor("#17243C"))
    if cover_pixmap is not None and not cover_pixmap.isNull():
        scaled = cover_pixmap.scaled(
            int(cover_size),
            int(cover_size),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        sx = (scaled.width() - cover_size) / 2.0
        sy = (scaled.height() - cover_size) / 2.0
        painter.drawPixmap(cover_rect, scaled, QRectF(sx, sy, cover_size, cover_size))
    else:
        note_font = QFont(theme.fonts().display, 84, QFont.Weight.Bold)
        painter.setFont(note_font)
        painter.setPen(QColor("#5F6F8C"))
        painter.drawText(cover_rect, Qt.AlignmentFlag.AlignCenter, "♪")
    painter.restore()

    border_c = QColor(accent.red(), accent.green(), accent.blue(), 136)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(border_c, 3.0))
    painter.drawRoundedRect(cover_rect, 36.0, 36.0)

    # Título e artista
    y = cover_top + cover_size + 42.0
    title_font = QFont(theme.fonts().display, 42, QFont.Weight.Bold)
    painter.setFont(title_font)
    painter.setPen(QColor("#F5F1E8"))
    opt = QTextOption(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
    opt.setWrapMode(QTextOption.WrapMode.WordWrap)
    title_rect = QRectF(70, y, POSTER_W - 140, 120)
    painter.drawText(title_rect, title, opt)
    title_metrics = painter.fontMetrics()
    used_title = title_metrics.boundingRect(
        title_rect.toRect(),
        int(Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap),
        title,
    )
    y += min(120.0, float(used_title.height())) + 10.0

    artist_font = QFont(theme.fonts().ui, 26, QFont.Weight.Normal)
    painter.setFont(artist_font)
    painter.setPen(QColor("#C9D2E3"))
    artist_rect = QRectF(70, y, POSTER_W - 140, 48)
    painter.drawText(artist_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, artist)
    y += 66.0

    # Linha divisória dourada
    div_c = QColor(accent.red(), accent.green(), accent.blue(), 153)
    painter.setPen(QPen(div_c, 3.0))
    painter.drawLine(int(POSTER_W / 2 - 90), int(y), int(POSTER_W / 2 + 90), int(y))
    y += 46.0

    # Trecho da letra
    lyric_rect = QRectF(90, y, POSTER_W - 180, POSTER_H - 135 - y)
    lyric_font = QFont(theme.fonts().display, 38, QFont.Weight.Bold)
    painter.setFont(lyric_font)
    painter.setPen(QColor("#F5F1E8"))
    lyric_opt = QTextOption(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
    lyric_opt.setWrapMode(QTextOption.WrapMode.WordWrap)
    painter.drawText(lyric_rect, snippet.strip(), lyric_opt)

    # Marca no rodapé
    brand_font = QFont(theme.fonts().display, 24, QFont.Weight.Bold)
    brand_font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 108)
    painter.setFont(brand_font)
    painter.setPen(accent)
    painter.drawText(
        QRectF(0, POSTER_H - 96, POSTER_W, 42),
        Qt.AlignmentFlag.AlignCenter,
        "Love Your Song",
    )
    foot_font = QFont(theme.fonts().ui, 16, QFont.Weight.Medium)
    foot_font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 112)
    painter.setFont(foot_font)
    painter.setPen(QColor("#8A99B3"))
    painter.drawText(
        QRectF(0, POSTER_H - 52, POSTER_W, 30),
        Qt.AlignmentFlag.AlignCenter,
        "SUA MÚSICA, SUAS LETRAS",
    )

    painter.end()
    return image


class LyricPosterDialog(QDialog):
    """Prévia do cartão de letra com botões para salvar PNG ou copiar imagem."""

    def __init__(
        self,
        track: Track,
        snippet: str,
        provider: CoverProvider,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Compartilhar letra como imagem")
        self.setModal(True)
        self.setStyleSheet(
            f"QDialog {{ background-color: {theme.SIDEBAR}; color: {theme.TEXT}; }}"
        )
        self._track = track
        cover = provider.cover(track, 320)
        self._image = render_lyric_poster(
            track.title or Path(track.path).stem,
            track.artist or "Artista desconhecido",
            snippet,
            cover,
        )
        self.saved_path = ""
        self.copied = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        preview = QLabel(self)
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        thumb = QPixmap.fromImage(
            self._image.scaled(
                360,
                450,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        preview.setPixmap(thumb)
        layout.addWidget(preview)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        copy_btn = QPushButton("Copiar imagem", self)
        copy_btn.setProperty("variant", "soft")
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.setFixedHeight(36)
        copy_btn.clicked.connect(self._copy_image)
        buttons.addWidget(copy_btn)

        save_btn = QPushButton("Salvar PNG…", self)
        save_btn.setProperty("variant", "primary")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setFixedHeight(36)
        save_btn.clicked.connect(self._save_image)
        buttons.addWidget(save_btn)

        close_btn = QPushButton("Fechar", self)
        close_btn.setProperty("variant", "location")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setFixedHeight(36)
        close_btn.clicked.connect(self.accept)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)

    def _copy_image(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setImage(self._image)
            self.copied = True
        self.accept()

    def _save_image(self) -> None:
        global _LAST_POSTER_DIR
        safe_title = "".join(
            c if c.isalnum() or c in " -_" else "_" for c in (self._track.title or "letra")
        ).strip()
        default_name = f"{safe_title or 'letra'} - Love Your Song.png"
        pictures_dir = Path.home() / "Pictures"
        if _LAST_POSTER_DIR and Path(_LAST_POSTER_DIR).is_dir():
            start_dir = Path(_LAST_POSTER_DIR)
        elif pictures_dir.is_dir():
            start_dir = pictures_dir
        else:
            start_dir = Path.home()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Escolher pasta e nome para salvar a imagem da letra",
            str(start_dir / default_name),
            "Imagem PNG (*.png)",
        )
        if not path:
            return
        target = Path(path)
        if target.suffix.casefold() != ".png":
            target = target.with_suffix(".png")
        if self._image.save(str(target), "PNG"):
            self.saved_path = str(target)
            _LAST_POSTER_DIR = str(target.parent)
        self.accept()
