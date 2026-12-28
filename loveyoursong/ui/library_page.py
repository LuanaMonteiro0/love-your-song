"""Biblioteca: cabeçalho, busca, filtros e a lista de faixas desenhada sob medida."""

from __future__ import annotations

import math
import os
from pathlib import Path

from PySide6.QtCore import (
    QAbstractListModel,
    QEasingCurve,
    QModelIndex,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QPushButton,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from ..core.albums import AlbumGroup, group_tracks_by_album
from ..core.appearance import is_valid_hex_color
from ..core.library import Track
from ..core.sorting import DEFAULT_SORT_MODE, SORT_MODES, normalize_sort_mode, sort_tracks
from ..core.store import normalize_key
from ..core.util import format_time, format_total_time, natural_key, normalize_text
from . import icons, theme
from .albums_view import (
    EMPTY_HINT_FOLDER,
    EMPTY_HINT_LIBRARY,
    AlbumDetailView,
    AlbumGridView,
)
from .cover import CoverProvider, draw_track_cover
from .widgets import ElidedLabel

TrackRole = Qt.ItemDataRole.UserRole + 1
ROW_HEIGHT = 66

# Posições (relativas à esquerda da linha) compartilhadas entre o delegate e o cabeçalho.
INDEX_CENTER_X = 30.0
COVER_X = 48.0
COVER_SIZE = 46.0
TEXT_X = 108.0
HEART_MARGIN = 24.0
DURATION_RIGHT_MARGIN = 46.0
DURATION_WIDTH = 42.0
LYRIC_WIDTH = 62.0
LYRIC_RIGHT_MARGIN = 100.0
ALBUM_WIDTH = 150.0
ALBUM_GAP = 18.0
ALBUM_MIN_ROW_WIDTH = 720.0


def row_columns(width: float) -> dict:
    """Mesma geometria para o cabeçalho e para cada linha, conforme a largura."""
    album_shown = width >= ALBUM_MIN_ROW_WIDTH
    lyric_right = width - LYRIC_RIGHT_MARGIN
    lyric_left = lyric_right - LYRIC_WIDTH
    album_left = lyric_left - ALBUM_GAP - ALBUM_WIDTH
    text_right = (album_left - 16.0) if album_shown else (lyric_left - 16.0)
    return {
        "album_shown": album_shown,
        "album_left": album_left,
        "album_width": ALBUM_WIDTH,
        "text_x": TEXT_X,
        "text_right": text_right,
        "lyric_left": lyric_left,
        "lyric_width": LYRIC_WIDTH,
        "duration_right": width - DURATION_RIGHT_MARGIN,
        "heart_x": width - HEART_MARGIN,
    }


def heart_rect_for_row(row_rect: QRect) -> QRectF:
    return QRectF(row_rect.right() - HEART_MARGIN - 16, row_rect.center().y() - 16, 32, 32)


class TrackListModel(QAbstractListModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._tracks: list[Track] = []
        self.tag_labels: dict[str, list[str]] = {}

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._tracks)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._tracks)):
            return None
        if role in (TrackRole, Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.UserRole):
            return self._tracks[index.row()]
        if role == Qt.ItemDataRole.ToolTipRole:
            track = self._tracks[index.row()]
            tip = f"{track.title}\n{track.artist or 'Artista desconhecido'}"
            labels = self.tag_labels.get(normalize_key(track.path))
            if labels:
                tip += "\nTags: " + ", ".join(labels)
            return tip
        return None

    def set_tracks(self, tracks: list[Track]) -> None:
        self.beginResetModel()
        self._tracks = list(tracks)
        self.endResetModel()

    def track(self, row: int) -> Track | None:
        if 0 <= row < len(self._tracks):
            return self._tracks[row]
        return None

    def tracks(self) -> list[Track]:
        return list(self._tracks)


class TrackDelegate(QStyledItemDelegate):
    def __init__(self, provider: CoverProvider, parent=None) -> None:
        super().__init__(parent)
        self.provider = provider
        self.favorites: set[str] = set()
        self.selected_keys: set[str] = set()
        self.selection_mode = False
        self.lrc_states: dict[str, str] = {}
        self.tag_labels: dict[str, list[str]] = {}
        self.tag_items: dict[str, list[tuple[str, str]]] = {}
        self.playing_key = ""
        self.playing = False
        self.phase = 0.0
        self.hover_row = -1

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(240, ROW_HEIGHT)

    # -- pintura -----------------------------------------------------------
    def paint(self, painter: QPainter, option, index: QModelIndex) -> None:  # noqa: N802
        track: Track | None = index.data(TrackRole)
        if track is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        row = option.rect
        width = float(row.width())
        height = float(row.height())
        cols = row_columns(width)
        key = normalize_key(track.path)
        is_playing_row = bool(self.playing_key) and key == self.playing_key
        is_hovered = index.row() == self.hover_row
        is_favorite = key in self.favorites
        is_selected = self.selection_mode and key in self.selected_keys

        card = QRectF(row.left() + 5, row.top() + 4, width - 10, height - 8)
        if is_selected:
            accent = QColor(theme.ACCENT)
            painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 140), 1.4))
            painter.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 38))
            painter.drawRoundedRect(card, 14, 14)
        elif is_playing_row:
            gradient = QLinearGradient(card.left(), 0, card.right(), 0)
            gradient.setColorAt(0.0, QColor(255, 180, 84, 30))
            gradient.setColorAt(0.55, QColor(255, 180, 84, 11))
            gradient.setColorAt(1.0, QColor(255, 180, 84, 6))
            painter.setPen(QPen(QColor(255, 180, 84, 56), 1.0))
            painter.setBrush(gradient)
            painter.drawRoundedRect(card, 14, 14)
        elif is_hovered:
            painter.setPen(QPen(QColor(255, 255, 255, 14), 1.0))
            painter.setBrush(QColor(20, 33, 56, 235))
            painter.drawRoundedRect(card, 14, 14)

        center_y = float(row.center().y())
        left = float(row.left())

        # -- coluna do índice / equalizador ---------------------------------
        index_cx = left + INDEX_CENTER_X
        if is_playing_row:
            self._paint_equalizer(painter, index_cx, center_y)
        elif is_hovered:
            pixmap = icons.pixmap("play", theme.ACCENT_HOVER, 14)
            painter.drawPixmap(
                QRectF(index_cx - 7, center_y - 7, 14, 14), pixmap, QRectF(pixmap.rect())
            )
        else:
            number_font = theme.fonts().mono_font(11, 500)
            painter.setFont(number_font)
            painter.setPen(QColor(theme.FAINT))
            painter.drawText(
                QRectF(left + 10, center_y - 10, 40, 20),
                int(Qt.AlignmentFlag.AlignCenter),
                f"{index.row() + 1:02d}" if index.row() < 99 else str(index.row() + 1),
            )

        # -- capa ------------------------------------------------------------
        cover_rect = QRectF(left + COVER_X, center_y - COVER_SIZE / 2, COVER_SIZE, COVER_SIZE)
        draw_track_cover(painter, cover_rect, self.provider, track, radius=10.0)

        # -- título e artista ------------------------------------------------
        text_x = left + cols["text_x"]
        text_width = max(20.0, cols["text_right"] - cols["text_x"])
        title_font = theme.fonts().ui_font(13.5, 700 if is_playing_row else 600)
        artist_font = theme.fonts().ui_font(11.5, 500)
        title_metrics = QFontMetricsF(title_font)
        artist_metrics = QFontMetricsF(artist_font)
        block_height = title_metrics.height() + 1.0 + artist_metrics.height()
        block_top = center_y - block_height / 2.0

        title_color = QColor("#FFD089") if is_playing_row else QColor(theme.TEXT)
        painter.setFont(title_font)
        painter.setPen(title_color)
        title_text = title_metrics.elidedText(track.title, Qt.TextElideMode.ElideRight, text_width)
        painter.drawText(
            QPointF(text_x, block_top + title_metrics.ascent()),
            title_text,
        )

        artist_name = track.artist or "Artista desconhecido"
        painter.setFont(artist_font)
        painter.setPen(QColor("#D6B589") if is_playing_row else QColor(theme.MUTED))
        artist_baseline = block_top + title_metrics.height() + 1.0 + artist_metrics.ascent()
        tags = self.tag_items.get(key) or ()
        if tags:
            tag_font = theme.fonts().ui_font(9.5, 600)
            tag_metrics = QFontMetricsF(tag_font)
            pill_h = 16.0
            pill_gap = 5.0
            # Limita a largura de tags para preservar legibilidade do artista.
            max_tags_w = min(text_width * 0.56, 220.0)
            artist_max_w = max(48.0, text_width - max_tags_w - 8.0)
            natural_artist_w = artist_metrics.horizontalAdvance(artist_name)
            artist_draw_w = min(natural_artist_w, artist_max_w)
            artist_text = artist_metrics.elidedText(artist_name, Qt.TextElideMode.ElideRight, artist_max_w)
            painter.drawText(QPointF(text_x, artist_baseline), artist_text)

            chip_x = text_x + artist_draw_w + 8.0
            chip_y = block_top + title_metrics.height() + 1.0 + (artist_metrics.height() - pill_h) / 2.0
            right_limit = text_x + text_width
            shown = 0
            for idx, (tag_name, tag_color_hex) in enumerate(tags):
                remaining = len(tags) - idx
                base_hex = tag_color_hex or theme.ACCENT
                base_color = QColor(base_hex)
                pill_fill = QColor(base_color.red(), base_color.green(), base_color.blue(), 30)
                pill_border = QColor(base_color.red(), base_color.green(), base_color.blue(), 86)
                pill_text_color = QColor(theme.ACCENT_HOVER) if not tag_color_hex else base_color.lighter(118)
                label = tag_metrics.elidedText(tag_name, Qt.TextElideMode.ElideRight, 92.0)
                pill_w = tag_metrics.horizontalAdvance(label) + 12.0
                if chip_x + pill_w > right_limit:
                    if remaining > 0 and shown > 0:
                        overflow_label = f"+{remaining}"
                        ov_w = tag_metrics.horizontalAdvance(overflow_label) + 10.0
                        if chip_x + ov_w <= right_limit:
                            ov_rect = QRectF(chip_x, chip_y, ov_w, pill_h)
                            ov_accent = QColor(theme.ACCENT)
                            painter.setPen(QPen(QColor(ov_accent.red(), ov_accent.green(), ov_accent.blue(), 86), 1.0))
                            painter.setBrush(QColor(ov_accent.red(), ov_accent.green(), ov_accent.blue(), 30))
                            painter.drawRoundedRect(ov_rect, pill_h / 2, pill_h / 2)
                            painter.setFont(tag_font)
                            painter.setPen(QColor(theme.ACCENT_HOVER))
                            painter.drawText(ov_rect, int(Qt.AlignmentFlag.AlignCenter), overflow_label)
                    break
                pill_rect = QRectF(chip_x, chip_y, pill_w, pill_h)
                painter.setPen(QPen(pill_border, 1.0))
                painter.setBrush(pill_fill)
                painter.drawRoundedRect(pill_rect, pill_h / 2, pill_h / 2)
                painter.setFont(tag_font)
                painter.setPen(pill_text_color)
                painter.drawText(pill_rect, int(Qt.AlignmentFlag.AlignCenter), label)
                chip_x += pill_w + pill_gap
                shown += 1
        else:
            artist_text = artist_metrics.elidedText(artist_name, Qt.TextElideMode.ElideRight, text_width)
            painter.drawText(QPointF(text_x, artist_baseline), artist_text)

        # -- álbum -----------------------------------------------------------
        if cols["album_shown"]:
            album_font = theme.fonts().ui_font(11.5, 500)
            album_metrics = QFontMetricsF(album_font)
            painter.setFont(album_font)
            painter.setPen(QColor(theme.MUTED))
            album_text = album_metrics.elidedText(
                track.album or "—", Qt.TextElideMode.ElideRight, cols["album_width"]
            )
            painter.drawText(
                QRectF(left + cols["album_left"], center_y - 10, cols["album_width"], 20),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                album_text,
            )

        # -- selo de letra ---------------------------------------------------
        state = self.lrc_states.get(key)
        if state:
            pill = QRectF(left + cols["lyric_left"], center_y - 11, cols["lyric_width"], 22)
            if state == "synced":
                fill = QColor(90, 216, 181, 30)
                border = QColor(90, 216, 181, 104)
                text_color = QColor(theme.MINT_SOFT)
                label = "LRC"
            else:
                fill = QColor(255, 255, 255, 15)
                border = QColor(255, 255, 255, 38)
                text_color = QColor(theme.MUTED)
                label = "LETRA"
            painter.setPen(QPen(border, 1.0))
            painter.setBrush(fill)
            painter.drawRoundedRect(pill, 11, 11)
            pill_font = theme.fonts().ui_font(9.5, 700)
            pill_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.7)
            painter.setFont(pill_font)
            painter.setPen(text_color)
            painter.drawText(pill, int(Qt.AlignmentFlag.AlignCenter), label)

        # -- duração ---------------------------------------------------------
        duration_font = theme.fonts().mono_font(11.5, 500)
        painter.setFont(duration_font)
        painter.setPen(QColor(theme.MUTED if not is_playing_row else theme.TEXT_SOFT))
        duration_text = format_time(track.duration_ms) if track.duration_ms else "—"
        painter.drawText(
            QRectF(left + cols["duration_right"] - DURATION_WIDTH, center_y - 10, DURATION_WIDTH, 20),
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            duration_text,
        )

        # -- coração ---------------------------------------------------------
        heart_center = QPointF(left + cols["heart_x"], center_y)
        if is_favorite or is_hovered:
            heart_icon = icons.pixmap(
                "heart-filled" if is_favorite else "heart",
                "#FF9A8B" if is_favorite else theme.MUTED,
                17,
            )
            painter.setOpacity(1.0 if is_favorite else 0.75)
            painter.drawPixmap(
                QRectF(heart_center.x() - 8.5, heart_center.y() - 8.5, 17, 17),
                heart_icon,
                QRectF(heart_icon.rect()),
            )
        painter.restore()

    def _paint_equalizer(self, painter: QPainter, center_x: float, center_y: float) -> None:
        bar_width = 3.0
        gap = 2.6
        count = 4
        total = count * bar_width + (count - 1) * gap
        start_x = center_x - total / 2.0
        if self.playing:
            heights = [
                5.0 + 10.0 * abs(math.sin(self.phase * 3.4 + index * 0.95)) for index in range(count)
            ]
        else:
            heights = [9.0, 16.0, 7.0, 12.0]
        painter.setPen(Qt.PenStyle.NoPen)
        for index, bar_height in enumerate(heights):
            gradient = QLinearGradient(0, center_y - bar_height / 2, 0, center_y + bar_height / 2)
            gradient.setColorAt(0.0, QColor(theme.ACCENT_HOVER))
            gradient.setColorAt(1.0, QColor(theme.ACCENT_DEEP))
            painter.setBrush(gradient)
            painter.drawRoundedRect(
                QRectF(start_x + index * (bar_width + gap), center_y - bar_height / 2, bar_width, bar_height),
                bar_width / 2,
                bar_width / 2,
            )


class TrackListView(QListView):
    playRequested = Signal(int)
    favoriteRequested = Signal(int)
    contextRequested = Signal(int, QPoint)

    def __init__(self, delegate: TrackDelegate, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._delegate = delegate
        self.setItemDelegate(delegate)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setUniformItemSizes(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFrameShape(QListView.Shape.NoFrame)
        self.setStyleSheet(
            "QListView { background: transparent; border: none; outline: none; }"
            "QListView::item { border: none; }"
        )
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)

    def refresh(self) -> None:
        self.viewport().update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        row = self.indexAt(event.position().toPoint()).row()
        if row != self._delegate.hover_row:
            self._delegate.hover_row = row
            self.viewport().update()
        self.setCursor(Qt.CursorShape.PointingHandCursor if row >= 0 else Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._delegate.hover_row != -1:
            self._delegate.hover_row = -1
            self.viewport().update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            position = event.position().toPoint()
            index = self.indexAt(position)
            if index.isValid():
                rect = self.visualRect(index)
                if heart_rect_for_row(rect).contains(QPointF(position)):
                    self.favoriteRequested.emit(index.row())
                else:
                    self.playRequested.emit(index.row())
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        index = self.indexAt(event.pos())
        if index.isValid():
            self.contextRequested.emit(index.row(), event.globalPos())
            event.accept()
            return
        super().contextMenuEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        model = self.model()
        if model is not None and model.rowCount() == 0:
            painter = QPainter(self.viewport())
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            width, height = self.viewport().width(), self.viewport().height()
            center_x, center_y = width / 2.0, max(150.0, height * 0.36)
            painter.setPen(QPen(QColor(theme.BORDER_STRONG), 1.2))
            painter.setBrush(QColor(17, 27, 45, 220))
            painter.drawEllipse(QPointF(center_x, center_y - 8), 34, 34)
            icon_pixmap = icons.pixmap("search", theme.MUTED, 26)
            painter.drawPixmap(
                QRectF(center_x - 13, center_y - 21, 26, 26), icon_pixmap, QRectF(icon_pixmap.rect())
            )
            title_font = theme.fonts().display_font(17, 700)
            painter.setFont(title_font)
            painter.setPen(QColor(theme.TEXT))
            painter.drawText(
                QRectF(20, center_y + 36, width - 40, 28),
                int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
                "Nada por aqui",
            )
            hint_font = theme.fonts().ui_font(12.5, 400)
            painter.setFont(hint_font)
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(
                QRectF(20, center_y + 66, width - 40, 44),
                int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap),
                "Tente outra busca ou troque o filtro.\nA música que você procura pode estar em outra pasta.",
            )
            painter.end()


class ColumnHeader(QWidget):
    """Cabeçalho discreto alinhado às colunas da lista."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(30)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        width = float(self.width())
        cols = row_columns(width)
        font: QFont = theme.fonts().ui_font(9.5, 700)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.3)
        painter.setFont(font)
        painter.setPen(QColor(theme.FAINT))
        baseline = self.height() / 2.0 + 3.5
        painter.drawText(QPointF(cols["text_x"], baseline), "TÍTULO / ARTISTA")
        if cols["album_shown"]:
            painter.drawText(QPointF(cols["album_left"], baseline), "ÁLBUM")
        painter.drawText(
            QRectF(cols["lyric_left"], 0, cols["lyric_width"], self.height()),
            int(Qt.AlignmentFlag.AlignCenter),
            "LETRA",
        )
        clock = icons.pixmap("clock", theme.FAINT, 12)
        painter.drawPixmap(
            QRectF(cols["duration_right"] - DURATION_WIDTH / 2 - 6, self.height() / 2 - 6, 12, 12),
            clock,
            QRectF(clock.rect()),
        )
        heart = icons.pixmap("heart", theme.FAINT, 12)
        painter.drawPixmap(
            QRectF(cols["heart_x"] - 6, self.height() / 2 - 6, 12, 12), heart, QRectF(heart.rect())
        )
        painter.end()


class LibraryArt(QWidget):
    """Ilustração da biblioteca vazia: capas em leque com um disco de vinil."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(210, 164)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        center = QPointF(105, 84)

        glow = QRadialGradient(center, 96)
        glow.setColorAt(0.0, QColor(255, 180, 84, 46))
        glow.setColorAt(0.6, QColor(255, 180, 84, 12))
        glow.setColorAt(1.0, QColor(255, 180, 84, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(center, 96, 96)

        # Disco de vinil saindo por trás das capas.
        disc_center = QPointF(146, 70)
        painter.setBrush(QColor("#0E182A"))
        painter.setPen(QPen(QColor("#2A3D5E"), 1.2))
        painter.drawEllipse(disc_center, 48, 48)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for radius in (41, 34, 27):
            painter.setPen(QPen(QColor(255, 255, 255, 14), 1.0))
            painter.drawEllipse(disc_center, radius, radius)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFB454"))
        painter.drawEllipse(disc_center, 15, 15)
        painter.setBrush(QColor("#1B1305"))
        painter.drawEllipse(disc_center, 4.5, 4.5)

        # Carta de trás (verde-menta).
        painter.save()
        painter.translate(84, 90)
        painter.rotate(9)
        back = QRectF(-46, -56, 92, 112)
        gradient_back = QLinearGradient(back.topLeft(), back.bottomRight())
        gradient_back.setColorAt(0.0, QColor("#2E9E8B"))
        gradient_back.setColorAt(1.0, QColor("#17424F"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 70))
        painter.drawRoundedRect(back.translated(3, 5), 14, 14)
        painter.setBrush(gradient_back)
        painter.drawRoundedRect(back, 14, 14)
        painter.restore()

        # Carta da frente (dourada) com nota musical.
        painter.save()
        painter.translate(96, 86)
        painter.rotate(-7)
        front = QRectF(-46, -56, 92, 112)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 80))
        painter.drawRoundedRect(front.translated(4, 6), 15, 15)
        gradient_front = QLinearGradient(front.topLeft(), front.bottomRight())
        gradient_front.setColorAt(0.0, QColor("#FFC96E"))
        gradient_front.setColorAt(0.55, QColor("#FFAD4A"))
        gradient_front.setColorAt(1.0, QColor("#FF7A5C"))
        painter.setBrush(gradient_front)
        painter.drawRoundedRect(front, 15, 15)
        gloss = QLinearGradient(0, front.top(), 0, front.top() + 46)
        gloss.setColorAt(0.0, QColor(255, 255, 255, 70))
        gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setBrush(gloss)
        painter.drawRoundedRect(QRectF(-46, -56, 92, 46), 15, 15)

        note = icons.pixmap("music", "#1B1305", 36)
        painter.drawPixmap(QRectF(-18, -34, 36, 36), note, QRectF(note.rect()))
        painter.setBrush(QColor(27, 19, 5, 190))
        painter.drawRoundedRect(QRectF(-24, 24, 48, 5), 2.5, 2.5)
        painter.setBrush(QColor(27, 19, 5, 110))
        painter.drawRoundedRect(QRectF(-18, 34, 36, 4), 2, 2)
        painter.restore()

        # Brilho e estrelinhas.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFE0A8"))
        for x, y, radius in ((38, 38, 2.4), (166, 132, 2.0), (52, 128, 1.7)):
            painter.drawEllipse(QPointF(x, y), radius, radius)
        painter.setBrush(QColor(255, 255, 255, 90))
        painter.drawEllipse(QPointF(44, 48), 1.3, 1.3)
        painter.end()


class LibraryEmptyState(QWidget):
    addFolderRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._is_loading = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(8)
        layout.addStretch(2)
        self._art = LibraryArt(self)
        layout.addWidget(self._art, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(8)
        self._title = QLabel("Sua biblioteca está vazia", self)
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title.setFont(theme.fonts().display_font(25, 700))
        self._title.setStyleSheet(f"color: {theme.TEXT};")
        layout.addWidget(self._title)
        self._subtitle = QLabel(
            "Adicione a pasta onde estão suas músicas. O Love Your Song lê MP3, FLAC, WAV, ALAC, MP4, M4A,\n"
            "OGG e mais — e encontra sozinho os arquivos .lrc com o mesmo nome do áudio.",
            self,
        )
        self._subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._subtitle.setFont(theme.fonts().ui_font(12.5, 400))
        self._subtitle.setStyleSheet(f"color: {theme.MUTED};")
        layout.addWidget(self._subtitle)
        layout.addSpacing(16)
        self._button = QPushButton("  Adicionar pasta de músicas", self)
        self._button.setProperty("variant", "primary")
        self._button.setIcon(icons.icon("folder-plus", theme.ACCENT_INK, 16))
        self._button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._button.setFixedHeight(42)
        self._button.clicked.connect(self.addFolderRequested.emit)
        layout.addWidget(self._button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(6)
        self._hint = QLabel("Dica: você também pode arrastar uma pasta para dentro da janela.", self)
        self._hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint.setFont(theme.fonts().ui_font(11.5, 400))
        self._hint.setStyleSheet(f"color: {theme.FAINT};")
        layout.addWidget(self._hint)
        layout.addStretch(3)

    def apply_appearance(self) -> None:
        self._title.setStyleSheet(f"color: {theme.TEXT};")
        self._subtitle.setStyleSheet(f"color: {theme.MUTED};")
        self._hint.setStyleSheet(f"color: {theme.FAINT};")
        self._button.setIcon(icons.icon("folder-plus", theme.ACCENT_INK, 16))
        self.update()

    @staticmethod
    def _loading_text(done: int = 0, total: int = 0) -> str:
        if total > 0:
            return f"Lendo etiquetas, capas e durações… {done} de {total} músicas."
        return "Lendo etiquetas, capas e durações. Já já tudo aparece aqui."

    def set_loading(self, loading: bool) -> None:
        self._is_loading = bool(loading)
        if loading:
            self._title.setText("Analisando sua biblioteca…")
            self._subtitle.setText(self._loading_text())
            self._button.setVisible(False)
            self._hint.setVisible(False)
        else:
            self._title.setText("Sua biblioteca está vazia")
            self._subtitle.setText(
                "Adicione a pasta onde estão suas músicas. O Love Your Song lê MP3, FLAC, WAV, ALAC, MP4, M4A,\n"
                "OGG e mais — e encontra sozinho os arquivos .lrc com o mesmo nome do áudio."
            )
            self._button.setVisible(True)
            self._hint.setVisible(True)

    def set_progress(self, done: int, total: int) -> None:
        if self._is_loading:
            self._subtitle.setText(self._loading_text(done, total))


class _TagFilterCombo(QComboBox):
    """QComboBox com seta SVG nítida no lugar do triângulo CSS do Qt."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._arrow_color = theme.MUTED

    def set_arrow_color(self, color: str) -> None:
        self._arrow_color = color
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        size = 13
        pixmap = icons.pixmap("chevron-down", self._arrow_color, size)
        x = self.width() - size - 11
        y = (self.height() - size) / 2.0
        painter.drawPixmap(QRectF(x, y, size, size), pixmap, QRectF(pixmap.rect()))
        painter.end()


class LibraryPage(QWidget):
    playRequested = Signal(str)
    playContextRequested = Signal(str, list)
    favoriteRequested = Signal(str)
    contextMenuRequested = Signal(str, QPoint)
    addFolderRequested = Signal()
    filterChanged = Signal(str)
    tagFilterChanged = Signal(str)
    sortModeChanged = Signal(str)
    folderCleared = Signal()
    bulkFavoriteRequested = Signal(list)
    bulkPlayNextRequested = Signal(list)
    bulkAddToPlaylistRequested = Signal(list, QPoint)

    def __init__(self, provider: CoverProvider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._provider = provider
        self._all_tracks: list[Track] = []
        self._visible: list[Track] = []
        self._favorites: set[str] = set()
        self._lrc_states: dict[str, str] = {}
        self._tags: list[dict] = []
        self._track_tags: dict[str, set[str]] = {}
        self._tag_filter = ""
        self._mode = "all"
        self._collection_mode = "library"  # "library" | "recents" | "most_played"
        self._sort_mode = DEFAULT_SORT_MODE
        self._recent_keys: list[str] = []
        self._play_counts: dict[str, int] = {}
        self._selection_mode = False
        self._selected_keys: set[str] = set()
        self._folder: str | None = None
        self._search_text = ""
        self._active_key = ""
        self._loading = False
        self._scan_done = 0
        self._scan_total = 0
        self._view_mode = "tracks"
        self._global_albums = False
        self._open_album_key = ""
        self._albums: list[AlbumGroup] = []
        self._album_index: dict[str, AlbumGroup] = {}
        self._album_grid_scroll = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._stack = QStackedWidget(self)
        self._stack.setObjectName("libraryStack")
        self._stack.setStyleSheet("QStackedWidget#libraryStack { background: transparent; border: none; }")
        root.addWidget(self._stack)

        self._empty = LibraryEmptyState(self)
        self._empty.addFolderRequested.connect(self.addFolderRequested.emit)
        self._stack.addWidget(self._empty)

        content = QWidget(self)
        content.setObjectName("libraryContent")
        content.setStyleSheet("QWidget#libraryContent { background: transparent; }")
        self._content = content
        self._stack.addWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(36, 26, 28, 0)
        layout.setSpacing(0)

        # -- topo: título + busca + adicionar pasta --------------------------
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(12)
        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)
        self._title = QLabel("Biblioteca", content)
        self._title.setFont(theme.fonts().display_font(28, 700))
        self._title.setStyleSheet(f"color: {theme.TEXT};")
        self._subtitle = QLabel("", content)
        self._subtitle.setFont(theme.fonts().ui_font(12.5, 500))
        self._subtitle.setStyleSheet(f"color: {theme.MUTED};")
        title_col.addWidget(self._title)
        title_col.addWidget(self._subtitle)
        top.addLayout(title_col, 1)

        self._search = QLineEdit(content)
        self._search.setObjectName("searchField")
        self._search.setPlaceholderText("Buscar música, artista, álbum…")
        self._search.setClearButtonEnabled(True)
        self._search.setFixedWidth(290)
        self._search.setFixedHeight(40)
        # Só recebe foco com clique ou Ctrl+F; nunca rouba o Espaço (tocar/pausar) ao abrir.
        self._search.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._search.addAction(icons.icon("search", theme.MUTED, 16), QLineEdit.ActionPosition.LeadingPosition)
        self._search.textChanged.connect(self._on_search_changed)
        top.addWidget(self._search, 0, Qt.AlignmentFlag.AlignVCenter)

        self._add_button = QPushButton("  Adicionar pasta", content)
        self._add_button.setProperty("variant", "primary")
        self._add_button.setIcon(icons.icon("folder-plus", theme.ACCENT_INK, 15))
        self._add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._add_button.setFixedHeight(40)
        self._add_button.setToolTip("Escolher uma pasta com músicas (Ctrl+O)")
        self._add_button.clicked.connect(self.addFolderRequested.emit)
        top.addWidget(self._add_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(top)
        layout.addSpacing(18)

        # -- filtros ---------------------------------------------------------
        chips = QHBoxLayout()
        chips.setContentsMargins(0, 0, 0, 0)
        chips.setSpacing(8)
        self._chip_group = QButtonGroup(self)
        self._chip_group.setExclusive(True)
        self._chips: dict[str, QPushButton] = {}
        for mode, label in (("all", "Tudo"), ("favorites", "Favoritas"), ("with", "Com letra"), ("without", "Sem letra")):
            chip = QPushButton(label, content)
            chip.setProperty("variant", "chip")
            chip.setCheckable(True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            chip.setFixedHeight(32)
            chip.clicked.connect(lambda checked=False, m=mode: self.set_filter_mode(m))
            self._chip_group.addButton(chip)
            self._chips[mode] = chip
            chips.addWidget(chip)
        self._chips["all"].setChecked(True)
        self._tag_combo = _TagFilterCombo(content)
        self._tag_combo.setObjectName("tagFilterCombo")
        self._tag_combo.setFixedHeight(32)
        self._tag_combo.setMinimumWidth(148)
        self._tag_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tag_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._tag_combo.setToolTip("Filtrar músicas por tag")
        self._tag_combo.setVisible(False)
        self._tag_combo.currentIndexChanged.connect(self._on_tag_combo_changed)
        chips.addWidget(self._tag_combo)
        self._sort_combo = _TagFilterCombo(content)
        self._sort_combo.setObjectName("sortModeCombo")
        self._sort_combo.setFixedHeight(32)
        self._sort_combo.setMinimumWidth(164)
        self._sort_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sort_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._sort_combo.setToolTip("Ordenar músicas")
        for key, label in SORT_MODES:
            self._sort_combo.addItem(icons.icon("sort", theme.MUTED, 12), label, key)
        self._sort_combo.currentIndexChanged.connect(self._on_sort_combo_changed)
        chips.addWidget(self._sort_combo)

        self._select_button = QPushButton("  Selecionar", content)
        self._select_button.setProperty("variant", "chip")
        self._select_button.setCheckable(True)
        self._select_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._select_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._select_button.setFixedHeight(32)
        self._select_button.setIcon(icons.icon("check-square", theme.MUTED, 13))
        self._select_button.setToolTip("Selecionar várias músicas de uma vez")
        self._select_button.clicked.connect(lambda: self.set_selection_mode(not self._selection_mode))
        chips.addWidget(self._select_button)

        self._filter_hint = QLabel("", content)
        self._filter_hint.setFont(theme.fonts().ui_font(11, 500))
        self._filter_hint.setStyleSheet(f"color: {theme.FAINT};")
        chips.addWidget(self._filter_hint)
        chips.addStretch(1)
        layout.addLayout(chips)

        # Barra de ações da seleção múltipla
        self._selection_bar = QFrame(content)
        self._selection_bar.setObjectName("selectionBar")
        self._selection_bar.setStyleSheet(
            f"QFrame#selectionBar {{ background-color: {theme.accent_rgba(0.12)};"
            f" border: 1px solid {theme.accent_rgba(0.35)}; border-radius: 12px; }}"
        )
        sel_layout = QHBoxLayout(self._selection_bar)
        sel_layout.setContentsMargins(12, 6, 12, 6)
        sel_layout.setSpacing(8)
        self._selection_label = QLabel("0 selecionadas", self._selection_bar)
        self._selection_label.setFont(theme.fonts().ui_font(12, 700))
        self._selection_label.setStyleSheet(f"color: {theme.ACCENT_HOVER};")
        sel_layout.addWidget(self._selection_label)
        sel_layout.addStretch(1)

        sel_fav = QPushButton("  Favoritar", self._selection_bar)
        sel_fav.setProperty("variant", "soft")
        sel_fav.setIcon(icons.icon("heart", theme.TEXT_SOFT, 13))
        sel_fav.setCursor(Qt.CursorShape.PointingHandCursor)
        sel_fav.setFixedHeight(30)
        sel_fav.clicked.connect(self._on_bulk_favorite)
        sel_layout.addWidget(sel_fav)

        sel_next = QPushButton("  Tocar em seguida", self._selection_bar)
        sel_next.setProperty("variant", "soft")
        sel_next.setIcon(icons.icon("queue", theme.TEXT_SOFT, 13))
        sel_next.setCursor(Qt.CursorShape.PointingHandCursor)
        sel_next.setFixedHeight(30)
        sel_next.clicked.connect(self._on_bulk_play_next)
        sel_layout.addWidget(sel_next)

        self._sel_pl_btn = QPushButton("  Adicionar à playlist", self._selection_bar)
        self._sel_pl_btn.setProperty("variant", "soft")
        self._sel_pl_btn.setIcon(icons.icon("playlist", theme.TEXT_SOFT, 13))
        self._sel_pl_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sel_pl_btn.setFixedHeight(30)
        self._sel_pl_btn.clicked.connect(self._on_bulk_playlist)
        sel_layout.addWidget(self._sel_pl_btn)

        sel_cancel = QPushButton("Cancelar", self._selection_bar)
        sel_cancel.setProperty("variant", "location")
        sel_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        sel_cancel.setFixedHeight(30)
        sel_cancel.clicked.connect(lambda: self.set_selection_mode(False))
        sel_layout.addWidget(sel_cancel)
        self._selection_bar.setVisible(False)
        layout.addWidget(self._selection_bar)
        self._style_sort_combo()

        # Barra da pasta: chip da pasta + alternância Faixas / Álbuns.
        self._folder_bar = QWidget(content)
        folder_bar_layout = QHBoxLayout(self._folder_bar)
        folder_bar_layout.setContentsMargins(0, 8, 0, 0)
        folder_bar_layout.setSpacing(8)
        self._folder_chip = QPushButton("Pasta", self._folder_bar)
        self._folder_chip.setProperty("variant", "chipMint")
        self._folder_chip.setCheckable(True)
        self._folder_chip.setChecked(True)
        self._folder_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self._folder_chip.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._folder_chip.setFixedHeight(32)
        self._folder_chip.setIcon(icons.icon("folder", theme.MINT_SOFT, 13))
        self._folder_chip.setVisible(False)
        self._folder_chip.setToolTip("Filtro por pasta — clique para mostrar todas")
        self._folder_chip.clicked.connect(self._clear_folder_filter)
        folder_bar_layout.addWidget(self._folder_chip)

        self._view_toggle = QFrame(self._folder_bar)
        self._view_toggle.setObjectName("viewToggle")
        self._view_toggle.setFixedHeight(32)
        toggle_layout = QHBoxLayout(self._view_toggle)
        toggle_layout.setContentsMargins(2, 2, 2, 2)
        toggle_layout.setSpacing(0)
        self._view_group = QButtonGroup(self)
        self._view_group.setExclusive(True)
        self._view_tracks_button = QPushButton("Faixas", self._view_toggle)
        self._view_albums_button = QPushButton("Álbuns", self._view_toggle)
        for button, icon_name, tooltip in (
            (self._view_tracks_button, "list", "Ver as músicas da pasta em lista"),
            (self._view_albums_button, "grid", "Agrupar as músicas da pasta por álbum"),
        ):
            button.setProperty("variant", "segment")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setFixedHeight(28)
            button.setToolTip(tooltip)
            button.setIcon(icons.icon(icon_name, theme.MUTED, 13))
            self._view_group.addButton(button)
            toggle_layout.addWidget(button)
        self._view_tracks_button.setChecked(True)
        self._view_tracks_button.clicked.connect(lambda checked=False: self.set_view_mode("tracks"))
        self._view_albums_button.clicked.connect(lambda checked=False: self.set_view_mode("albums"))
        self._view_toggle.setVisible(False)
        folder_bar_layout.addWidget(self._view_toggle, 0, Qt.AlignmentFlag.AlignVCenter)
        folder_bar_layout.addStretch(1)
        self._folder_bar.setVisible(False)
        layout.addWidget(self._folder_bar)
        layout.addSpacing(12)

        # -- páginas internas: faixas, grade de álbuns e detalhe do álbum ---
        self._view_stack = QStackedWidget(content)
        self._view_stack.setObjectName("libraryViewStack")
        self._view_stack.setStyleSheet(
            "QStackedWidget#libraryViewStack { background: transparent; border: none; }"
        )
        layout.addWidget(self._view_stack, 1)

        self._tracks_view = QWidget(self._view_stack)
        tracks_layout = QVBoxLayout(self._tracks_view)
        tracks_layout.setContentsMargins(0, 0, 0, 0)
        tracks_layout.setSpacing(0)
        self._header = ColumnHeader(self._tracks_view)
        tracks_layout.addWidget(self._header)
        tracks_layout.addSpacing(2)
        self._model = TrackListModel(self)
        self._delegate = TrackDelegate(provider, self)
        self._list = TrackListView(self._delegate, self._tracks_view)
        self._list.setModel(self._model)
        self._list.playRequested.connect(self._on_play_requested)
        self._list.favoriteRequested.connect(self._on_favorite_requested)
        self._list.contextRequested.connect(self._on_context_requested)
        self._list.verticalScrollBar().rangeChanged.connect(self._sync_header_width)
        tracks_layout.addWidget(self._list, 1)
        self._view_stack.addWidget(self._tracks_view)

        self._album_grid = AlbumGridView(provider, self._view_stack)
        self._album_grid.albumActivated.connect(self.open_album)
        self._view_stack.addWidget(self._album_grid)

        self._album_detail = AlbumDetailView(provider, self._view_stack)
        self._album_detail.backRequested.connect(self.close_album)
        self._album_detail.playTrackRequested.connect(self._on_album_track_play)
        self._album_detail.playAlbumRequested.connect(self._on_album_play_all)
        self._album_detail.favoriteRequested.connect(self.favoriteRequested.emit)
        self._album_detail.contextMenuRequested.connect(self.contextMenuRequested.emit)
        self._view_stack.addWidget(self._album_detail)
        self._view_stack.setCurrentWidget(self._tracks_view)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(55)
        self._anim_timer.timeout.connect(self._tick)

        self._sync_header_width()

    # -- fundo -------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        width, height = float(self.width()), float(self.height())
        base = QLinearGradient(0, 0, width, height)
        if theme.BG == "#090E19":
            base.setColorAt(0.0, QColor("#0C1526"))
            base.setColorAt(0.5, QColor("#0A111E"))
            base.setColorAt(1.0, QColor("#070C15"))
        else:
            bg = QColor(theme.BG)
            base.setColorAt(0.0, bg.lighter(115))
            base.setColorAt(0.5, bg)
            base.setColorAt(1.0, QColor(theme.BG_DEEP))
        painter.fillRect(QRectF(0, 0, width, height), base)
        accent = QColor(theme.ACCENT)
        glow = QRadialGradient(QPointF(width * 0.88, height * 0.02), width * 0.52)
        glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 20))
        glow.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        painter.fillRect(QRectF(0, 0, width, height), glow)
        painter.end()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._sync_header_width()

    def _sync_header_width(self, *args) -> None:  # noqa: N802
        width = self._list.viewport().width()
        self._header.setFixedWidth(max(100, width))

    # -- API ---------------------------------------------------------------
    def set_tracks(self, tracks: list[Track]) -> None:
        self._all_tracks = list(tracks)
        self._rebuild_tag_combo()
        self._apply_filters()

    def set_tags(self, tags: list[dict]) -> None:
        cleaned: list[dict] = []
        for item in tags:
            if not isinstance(item, dict) or not item.get("id") or not item.get("name"):
                continue
            entry: dict = {"id": str(item["id"]), "name": str(item["name"])}
            raw_color = str(item.get("color", "") or "").strip().upper()
            if is_valid_hex_color(raw_color):
                entry["color"] = raw_color
            cleaned.append(entry)
        self._tags = cleaned
        valid_ids = {item["id"] for item in self._tags}
        reset = False
        if self._tag_filter and self._tag_filter not in valid_ids:
            self._tag_filter = ""
            reset = True
        self._sync_tag_display()
        self._rebuild_tag_combo()
        self._apply_filters(keep_scroll=not reset)

    def set_track_tags(self, track_tags: dict[str, set[str]]) -> None:
        self._track_tags = {key: set(ids) for key, ids in track_tags.items()}
        self._sync_tag_display()
        self._rebuild_tag_combo()
        self._apply_filters(keep_scroll=True)

    def _sync_tag_display(self) -> None:
        labels: dict[str, list[str]] = {}
        items: dict[str, list[tuple[str, str]]] = {}
        ordered = [(item["id"], item["name"], item.get("color", "")) for item in self._tags]
        for key, ids in self._track_tags.items():
            matched = [(name, color) for tag_id, name, color in ordered if tag_id in ids]
            if matched:
                items[key] = matched
                labels[key] = [name for name, _color in matched]
        self._delegate.tag_labels = labels
        self._delegate.tag_items = items
        self._model.tag_labels = labels
        self._list.refresh()

    def set_tag_filter(self, tag_id: str | None) -> None:
        target = tag_id or ""
        valid_ids = {item["id"] for item in self._tags}
        if target and target not in valid_ids:
            target = ""
        self._tag_filter = target
        index = self._tag_combo.findData(target)
        self._tag_combo.blockSignals(True)
        self._tag_combo.setCurrentIndex(max(0, index))
        self._tag_combo.blockSignals(False)
        self._style_tag_combo()
        self._apply_filters()
        self.tagFilterChanged.emit(target)

    def current_tag_filter(self) -> str:
        return self._tag_filter

    def _style_tag_combo(self) -> None:
        active_color = ""
        if self._tag_filter:
            selected = next(
                (item for item in self._tags if item["id"] == self._tag_filter),
                None,
            )
            active_color = (selected.get("color", "") if selected else "") or theme.ACCENT
        if active_color:
            bg = theme.hex_to_rgba(active_color, 0.16)
            border = theme.hex_to_rgba(active_color, 0.55)
            hover_border = theme.hex_to_rgba(active_color, 0.78)
            base = QColor(active_color)
            fg = base.lighter(120).name().upper() if active_color != theme.ACCENT else theme.ACCENT_HOVER
            weight = 700
        else:
            bg = theme.FIELD
            border = theme.BORDER
            hover_border = theme.BORDER_STRONG
            fg = theme.MUTED
            weight = 600
        self._tag_combo.set_arrow_color(fg)
        self._tag_combo.setStyleSheet(
            f"QComboBox#tagFilterCombo {{"
            f" background-color: {bg}; border: 1px solid {border}; color: {fg};"
            f" border-radius: 16px; padding: 0px 26px 0px 12px;"
            f" font-size: 12px; font-weight: {weight}; min-height: 30px; max-height: 30px; }}"
            f"QComboBox#tagFilterCombo:hover {{"
            f" color: {theme.TEXT if not active_color else fg}; border-color: {hover_border}; }}"
            f"QComboBox#tagFilterCombo:on {{"
            f" border-color: {active_color or theme.ACCENT}; }}"
            f"QComboBox#tagFilterCombo::drop-down {{"
            f" subcontrol-origin: padding; subcontrol-position: center right;"
            f" width: 24px; border: none; background: transparent; }}"
            f"QComboBox#tagFilterCombo::down-arrow {{"
            f" image: none; width: 0px; height: 0px; border: none; }}"
            f"QComboBox#tagFilterCombo QAbstractItemView {{"
            f" background-color: {theme.SURFACE}; border: 1px solid {theme.BORDER_STRONG};"
            f" border-radius: 10px; color: {theme.TEXT_SOFT}; padding: 4px; outline: none;"
            f" selection-background-color: {theme.SURFACE_HOVER}; selection-color: {theme.TEXT}; }}"
        )

    def _rebuild_tag_combo(self) -> None:
        if not self._tags:
            self._tag_combo.blockSignals(True)
            self._tag_combo.clear()
            self._tag_combo.blockSignals(False)
            self._tag_combo.setVisible(False)
            return
        counts: dict[str, int] = {}
        for track in self._all_tracks:
            key = normalize_key(track.path)
            for tag_id in self._track_tags.get(key, ()):
                counts[tag_id] = counts.get(tag_id, 0) + 1
        self._tag_combo.blockSignals(True)
        try:
            self._tag_combo.clear()
            self._tag_combo.addItem(icons.icon("tag", theme.MUTED, 12), "Todas as tags", "")
            for tag in self._tags:
                tag_id = tag["id"]
                count = counts.get(tag_id, 0)
                label = f"{tag['name']}  {count}" if count else tag["name"]
                tag_color = tag.get("color", "") or theme.ACCENT
                self._tag_combo.addItem(icons.icon("tag", tag_color, 12), label, tag_id)
            index = self._tag_combo.findData(self._tag_filter)
            self._tag_combo.setCurrentIndex(max(0, index))
        finally:
            self._tag_combo.blockSignals(False)
        self._style_tag_combo()
        self._tag_combo.setVisible(True)

    def _on_tag_combo_changed(self, _index: int) -> None:
        value = str(self._tag_combo.currentData() or "")
        if value == self._tag_filter:
            return
        self._tag_filter = value
        self._style_tag_combo()
        self._apply_filters()
        self.tagFilterChanged.emit(value)

    def _style_sort_combo(self) -> None:
        self._sort_combo.set_arrow_color(theme.MUTED)
        self._sort_combo.setStyleSheet(
            f"QComboBox#sortModeCombo {{"
            f" background-color: {theme.FIELD}; border: 1px solid {theme.BORDER}; color: {theme.MUTED};"
            f" border-radius: 16px; padding: 0px 26px 0px 12px;"
            f" font-size: 12px; font-weight: 600; min-height: 30px; max-height: 30px; }}"
            f"QComboBox#sortModeCombo:hover {{ color: {theme.TEXT}; border-color: {theme.BORDER_STRONG}; }}"
            f"QComboBox#sortModeCombo::drop-down {{"
            f" subcontrol-origin: padding; subcontrol-position: center right;"
            f" width: 24px; border: none; background: transparent; }}"
            f"QComboBox#sortModeCombo::down-arrow {{ image: none; width: 0px; height: 0px; border: none; }}"
            f"QComboBox#sortModeCombo QAbstractItemView {{"
            f" background-color: {theme.SURFACE}; border: 1px solid {theme.BORDER_STRONG};"
            f" border-radius: 10px; color: {theme.TEXT_SOFT}; padding: 4px; outline: none;"
            f" selection-background-color: {theme.SURFACE_HOVER}; selection-color: {theme.TEXT}; }}"
        )

    def _on_sort_combo_changed(self, _index: int) -> None:
        value = normalize_sort_mode(str(self._sort_combo.currentData() or DEFAULT_SORT_MODE))
        if value == self._sort_mode:
            return
        self._sort_mode = value
        self._apply_filters()
        self.sortModeChanged.emit(value)

    def set_sort_mode(self, mode: str) -> None:
        normalized = normalize_sort_mode(mode)
        self._sort_mode = normalized
        idx = self._sort_combo.findData(normalized)
        self._sort_combo.blockSignals(True)
        self._sort_combo.setCurrentIndex(max(0, idx))
        self._sort_combo.blockSignals(False)
        self._apply_filters()

    def current_sort_mode(self) -> str:
        return self._sort_mode

    def set_collection_mode(self, mode: str) -> None:
        if mode not in ("library", "recents", "most_played"):
            mode = "library"
        self._collection_mode = mode
        if mode != "library":
            self._folder = None
            self._global_albums = False
            self._view_mode = "tracks"
            self._open_album_key = ""
            self._folder_chip.setVisible(False)
            self._view_toggle.setVisible(False)
            self._folder_bar.setVisible(False)
        self._sort_combo.setVisible(mode == "library")
        self._apply_filters()

    def current_collection_mode(self) -> str:
        return self._collection_mode

    def set_history(self, recent_keys: list[str], play_counts: dict[str, int]) -> None:
        self._recent_keys = list(recent_keys)
        self._play_counts = dict(play_counts)
        if self._collection_mode != "library":
            self._apply_filters(keep_scroll=True)

    def set_selection_mode(self, enabled: bool) -> None:
        enabled = bool(enabled)
        self._selection_mode = enabled
        self._delegate.selection_mode = enabled
        self._select_button.setChecked(enabled)
        if not enabled:
            self._selected_keys.clear()
            self._delegate.selected_keys.clear()
        self._update_selection_bar()
        self._list.refresh()

    def _update_selection_bar(self) -> None:
        count = len(self._selected_keys)
        self._selection_bar.setVisible(self._selection_mode)
        noun = "selecionada" if count == 1 else "selecionadas"
        self._selection_label.setText(f"{count} {noun}")

    def _selected_paths(self) -> list[str]:
        return [t.path for t in self._visible if normalize_key(t.path) in self._selected_keys]

    def _on_bulk_favorite(self) -> None:
        paths = self._selected_paths()
        if paths:
            self.bulkFavoriteRequested.emit(paths)
        self.set_selection_mode(False)

    def _on_bulk_play_next(self) -> None:
        paths = self._selected_paths()
        if paths:
            self.bulkPlayNextRequested.emit(paths)
        self.set_selection_mode(False)

    def _on_bulk_playlist(self) -> None:
        paths = self._selected_paths()
        if not paths:
            return
        pos = self._sel_pl_btn.mapToGlobal(QPoint(0, self._sel_pl_btn.height() + 4))
        self.bulkAddToPlaylistRequested.emit(paths, pos)
        self.set_selection_mode(False)

    def set_favorite_keys(self, keys: set[str]) -> None:
        self._favorites = set(keys)
        self._delegate.favorites = set(keys)
        self._album_detail.set_favorite_keys(keys)
        self._apply_filters(keep_scroll=True)

    def set_lrc_states(self, states: dict[str, str]) -> None:
        self._lrc_states = dict(states)
        self._delegate.lrc_states = dict(states)
        self._album_detail.set_lrc_states(states)
        self._apply_filters(keep_scroll=True)

    def set_active_track(self, path: str | None, playing: bool = False) -> None:
        self._active_key = normalize_key(path) if path else ""
        self._delegate.playing_key = self._active_key
        self._delegate.playing = bool(playing and self._active_key)
        self._album_detail.set_active_track(path, playing)
        self._album_grid.set_active_track(path)
        if self._delegate.playing:
            if not self._anim_timer.isActive():
                self._anim_timer.start()
        else:
            self._anim_timer.stop()
        self._list.refresh()
        self._album_detail.refresh()

    def set_filter_mode(self, mode: str) -> None:
        if mode not in self._chips:
            return
        self._mode = mode
        for key, chip in self._chips.items():
            chip.setChecked(key == mode)
        self._apply_filters()
        self.filterChanged.emit(mode)

    def set_view_mode(self, mode: str) -> None:
        if mode not in ("tracks", "albums"):
            return
        if mode == "albums" and not (self._folder or self._global_albums):
            return
        if mode == "tracks":
            self._global_albums = False
        self._view_mode = mode
        self._open_album_key = ""
        self._album_detail.set_album(None)
        self._sync_view_toggle()
        self._apply_filters()

    def set_global_albums_mode(self, enabled: bool) -> None:
        """Exibe a grade com os álbuns de toda a biblioteca (ou encerra essa visão)."""
        if enabled:
            self._folder = None
            self._global_albums = True
            self._view_mode = "albums"
            self._open_album_key = ""
            self._album_detail.set_album(None)
            self._album_grid_scroll = 0
            self._folder_chip.setVisible(False)
            self._view_toggle.setVisible(False)
            self._folder_bar.setVisible(False)
            self._album_grid.set_empty_hint(EMPTY_HINT_LIBRARY)
            self._sync_view_toggle()
            self._apply_filters()
            return
        if not self._global_albums:
            return
        self._global_albums = False
        self._open_album_key = ""
        self._album_detail.set_album(None)
        self._album_grid_scroll = 0
        if not self._folder:
            self._view_mode = "tracks"
            self._album_grid.set_empty_hint(EMPTY_HINT_FOLDER)
        self._sync_view_toggle()
        self._apply_filters()

    def is_global_albums_mode(self) -> bool:
        return self._global_albums and self._view_mode == "albums" and not self._folder

    def _album_mode_active(self) -> bool:
        return self._view_mode == "albums" and (bool(self._folder) or self._global_albums)

    def current_view_mode(self) -> str:
        return self._view_mode

    def _sync_view_toggle(self) -> None:
        tracks = self._view_mode == "tracks"
        self._view_tracks_button.setChecked(tracks)
        self._view_albums_button.setChecked(not tracks)
        self._view_tracks_button.setIcon(
            icons.icon("list", theme.TEXT if tracks else theme.MUTED, 13)
        )
        self._view_albums_button.setIcon(
            icons.icon("grid", theme.TEXT if not tracks else theme.MUTED, 13)
        )

    def set_folder_filter(self, folder: str | None) -> None:
        new_folder = folder or None
        changed = new_folder != self._folder or self._global_albums
        self._global_albums = False
        self._folder = new_folder
        if self._folder:
            self._folder_chip.setText(f"  {Path(self._folder).name}")
            self._folder_chip.setVisible(True)
            self._folder_chip.setToolTip(f"{self._folder}\nClique para mostrar todas as músicas")
            self._view_toggle.setVisible(True)
            self._folder_bar.setVisible(True)
            self._album_grid.set_empty_hint(EMPTY_HINT_FOLDER)
            if changed:
                self._view_mode = "tracks"
                self._open_album_key = ""
                self._album_detail.set_album(None)
                self._album_grid_scroll = 0
        else:
            self._folder_chip.setVisible(False)
            self._view_toggle.setVisible(False)
            self._folder_bar.setVisible(False)
            self._album_grid.set_empty_hint(EMPTY_HINT_FOLDER)
            self._view_mode = "tracks"
            self._open_album_key = ""
            self._album_detail.set_album(None)
            self._album_grid_scroll = 0
        self._sync_view_toggle()
        self._apply_filters()

    def current_folder_filter(self) -> str | None:
        return self._folder

    def clear_search(self) -> None:
        self._search.clear()

    def focus_search(self) -> None:
        self._search.setFocus()
        self._search.selectAll()

    def apply_appearance(self) -> None:
        self._title.setStyleSheet(f"color: {theme.TEXT};")
        self._subtitle.setStyleSheet(f"color: {theme.MUTED};")
        self._filter_hint.setStyleSheet(f"color: {theme.FAINT};")
        self._add_button.setIcon(icons.icon("folder-plus", theme.ACCENT_INK, 15))
        self._folder_chip.setIcon(icons.icon("folder", theme.MINT_SOFT, 13))
        self._empty.apply_appearance()
        self._album_detail.apply_appearance()
        self._rebuild_tag_combo()
        self._sync_view_toggle()
        self._list.refresh()
        self._album_grid.update()
        self.update()

    def _scan_progress_text(self) -> str:
        if self._scan_total > 0:
            return (
                f"Analisando sua biblioteca… {self._scan_done} de {self._scan_total} músicas"
            )
        return "Analisando suas músicas…"

    def set_loading(self, loading: bool) -> None:
        self._loading = bool(loading)
        self._scan_done = 0
        self._scan_total = 0
        self._empty.set_loading(self._loading)
        if self._loading and not self._all_tracks:
            self._stack.setCurrentWidget(self._empty)
        self._update_header()

    def set_scan_progress(self, done: int, total: int) -> None:
        if not self._loading:
            return
        self._scan_done = max(0, int(done))
        self._scan_total = max(0, int(total))
        self._subtitle.setText(self._scan_progress_text())
        if not self._all_tracks:
            self._empty.set_progress(self._scan_done, self._scan_total)

    def visible_tracks(self) -> list[Track]:
        return list(self._visible)

    def albums(self) -> list[AlbumGroup]:
        return list(self._albums)

    def current_album_key(self) -> str:
        return self._open_album_key

    def open_album(self, key: str) -> bool:
        album = self._album_index.get(key)
        if album is None:
            return False
        self._open_album_key = key
        self._album_grid_scroll = self._album_grid.verticalScrollBar().value()
        self._album_detail.set_album(album)
        self._view_stack.setCurrentWidget(self._album_detail)
        self._update_header()
        return True

    def close_album(self) -> None:
        if not self._open_album_key:
            if self._album_mode_active():
                self._view_stack.setCurrentWidget(self._album_grid)
            return
        self._open_album_key = ""
        self._album_detail.set_album(None)
        if self._album_mode_active():
            self._view_stack.setCurrentWidget(self._album_grid)
            self._album_grid.verticalScrollBar().setValue(self._album_grid_scroll)
        self._update_header()

    def playback_context(self, path: str) -> list[str]:
        """Faixas que formam a fila ao tocar ``path`` a partir da página atual."""
        key = normalize_key(path)
        album = (
            self._album_detail.album
            if self._album_mode_active() and self._open_album_key
            else None
        )
        if album is not None and any(normalize_key(track.path) == key for track in album.tracks):
            return [track.path for track in album.tracks]
        context = [track.path for track in self._visible]
        if key in {normalize_key(item) for item in context}:
            return context
        return []

    def scroll_to_top(self) -> None:
        if self._album_mode_active() and self._open_album_key:
            self._album_detail.track_list.scrollToTop()
        elif self._album_mode_active():
            self._album_grid.scrollToTop()
        else:
            self._list.scrollToTop()

    # -- filtros -----------------------------------------------------------
    def _on_search_changed(self, text: str) -> None:
        self._search_text = text
        self._apply_filters()

    def _clear_folder_filter(self) -> None:
        self.set_folder_filter(None)
        self.folderCleared.emit()

    def _track_matches(self, track: Track) -> bool:
        key = normalize_key(track.path)
        if self._folder and not _is_under(track.path, self._folder):
            return False
        if self._mode == "favorites" and key not in self._favorites:
            return False
        if self._mode == "with" and key not in self._lrc_states:
            return False
        if self._mode == "without" and key in self._lrc_states:
            return False
        if self._tag_filter and self._tag_filter not in self._track_tags.get(key, ()):
            return False
        query = normalize_text(self._search_text)
        if query:
            blob = track.search_blob()
            for token in query.split():
                if token not in blob:
                    return False
        return True

    def _apply_filters(self, *, keep_scroll: bool = False) -> None:
        scroll_value = self._list.verticalScrollBar().value() if keep_scroll else 0
        grid_scroll = self._album_grid.verticalScrollBar().value() if keep_scroll else 0
        if self._collection_mode == "recents":
            by_key = {normalize_key(t.path): t for t in self._all_tracks}
            ordered = [by_key[k] for k in self._recent_keys if k in by_key]
            visible = [track for track in ordered if self._track_matches(track)]
        elif self._collection_mode == "most_played":
            played = [
                t for t in self._all_tracks
                if self._play_counts.get(normalize_key(t.path), 0) > 0 and self._track_matches(t)
            ]
            played.sort(
                key=lambda t: (
                    -self._play_counts.get(normalize_key(t.path), 0),
                    natural_key(t.title or t.stem),
                )
            )
            visible = played
        else:
            filtered = [track for track in self._all_tracks if self._track_matches(track)]
            visible = sort_tracks(filtered, self._sort_mode)
        self._visible = visible
        self._model.set_tracks(visible)
        self._delegate.hover_row = -1
        album_mode = self._album_mode_active()
        if album_mode:
            self._albums = group_tracks_by_album(visible)
            self._album_index = {album.key: album for album in self._albums}
            self._album_grid.set_albums(self._albums)
            if keep_scroll:
                self._album_grid.verticalScrollBar().setValue(grid_scroll)
            else:
                self._album_grid.scrollToTop()
            album = self._album_index.get(self._open_album_key) if self._open_album_key else None
            if self._open_album_key and album is None:
                self._open_album_key = ""
            self._album_detail.set_album(album, keep_scroll=keep_scroll)
        else:
            self._albums = []
            self._album_index = {}
            self._album_grid.set_albums([])
            self._album_detail.set_album(None)
        if self._all_tracks:
            self._stack.setCurrentWidget(self._content)
            if album_mode:
                if self._open_album_key and self._open_album_key in self._album_index:
                    self._view_stack.setCurrentWidget(self._album_detail)
                else:
                    self._view_stack.setCurrentWidget(self._album_grid)
            else:
                self._view_stack.setCurrentWidget(self._tracks_view)
        else:
            self._stack.setCurrentWidget(self._empty)
        self._update_header()
        if keep_scroll:
            self._list.verticalScrollBar().setValue(scroll_value)
        else:
            self._list.scrollToTop()
        self._sync_header_width()

    def _update_header(self) -> None:
        total = len(self._all_tracks)
        visible = len(self._visible)
        with_lyrics = sum(1 for t in self._all_tracks if normalize_key(t.path) in self._lrc_states)
        favorites = sum(1 for t in self._all_tracks if normalize_key(t.path) in self._favorites)
        total_ms = sum(t.duration_ms for t in self._all_tracks)
        titles = {
            "all": "Biblioteca",
            "favorites": "Favoritas",
            "with": "Com letra",
            "without": "Sem letra",
        }
        album_mode = self._album_mode_active()
        if self._collection_mode == "recents":
            self._title.setText("Recentes")
        elif self._collection_mode == "most_played":
            self._title.setText("Mais tocadas")
        else:
            self._title.setText("Álbuns" if album_mode else titles.get(self._mode, "Biblioteca"))
        if self._loading:
            self._subtitle.setText(self._scan_progress_text())
            if total == 0:
                return
        elif total == 0:
            self._subtitle.setText("Nenhuma música adicionada ainda")
            return
        elif album_mode:
            album_count = len(self._albums)
            parts = ["1 álbum" if album_count == 1 else f"{album_count} álbuns"]
            if visible != total:
                parts.append(f"{visible} de {total} músicas")
            else:
                parts.append(f"{total} músicas")
                if total_ms:
                    parts.append(format_total_time(total_ms))
        elif visible != total:
            parts = [f"{visible} de {total} músicas"]
        else:
            parts = [f"{total} músicas"]
            if total_ms:
                parts.append(format_total_time(total_ms))
        if not self._loading:
            parts.append(f"{with_lyrics} com letra")
            self._subtitle.setText("  ·  ".join(parts))

        # Contagens discretas nos chips.
        self._chips["all"].setText(f"Tudo  {total}")
        self._chips["favorites"].setText(f"Favoritas  {favorites}" if favorites else "Favoritas")
        self._chips["with"].setText(f"Com letra  {with_lyrics}" if with_lyrics else "Com letra")
        self._chips["without"].setText(f"Sem letra  {total - with_lyrics}" if with_lyrics else "Sem letra")
        if self._mode == "favorites" and favorites == 0:
            self._filter_hint.setText("Toque no coração de uma música para guardá-la aqui.")
        elif self._tag_filter:
            tag_name = next(
                (item["name"] for item in self._tags if item["id"] == self._tag_filter),
                "",
            )
            self._filter_hint.setText(f"Tag: {tag_name}" if tag_name else "")
        else:
            self._filter_hint.setText("")

    # -- eventos da lista --------------------------------------------------
    def _on_play_requested(self, row: int) -> None:
        track = self._model.track(row)
        if track is None:
            return
        if self._selection_mode:
            key = normalize_key(track.path)
            if key in self._selected_keys:
                self._selected_keys.remove(key)
            else:
                self._selected_keys.add(key)
            self._delegate.selected_keys = set(self._selected_keys)
            self._update_selection_bar()
            self._list.refresh()
            return
        self.playRequested.emit(track.path)

    def _on_favorite_requested(self, row: int) -> None:
        track = self._model.track(row)
        if track is not None:
            self.favoriteRequested.emit(track.path)

    def _on_context_requested(self, row: int, global_pos: QPoint) -> None:
        track = self._model.track(row)
        if track is not None:
            self.contextMenuRequested.emit(track.path, global_pos)

    def _on_album_track_play(self, path: str) -> None:
        album = self._album_detail.album
        if album is not None:
            self.playContextRequested.emit(path, [track.path for track in album.tracks])
        else:
            self.playRequested.emit(path)

    def _on_album_play_all(self) -> None:
        album = self._album_detail.album
        if album is not None and album.tracks:
            self.playContextRequested.emit(
                album.tracks[0].path, [track.path for track in album.tracks]
            )

    def _tick(self) -> None:
        self._delegate.phase += 0.055
        self._album_detail.delegate.phase = self._delegate.phase
        if self._delegate.playing:
            self._list.refresh()
            self._album_detail.refresh()

    # -- atalhos para os testes / janela -----------------------------------
    @property
    def search_field(self) -> QLineEdit:
        return self._search

    @property
    def tag_filter_combo(self) -> QComboBox:
        return self._tag_combo

    @property
    def track_list(self) -> TrackListView:
        return self._list

    @property
    def delegate(self) -> TrackDelegate:
        return self._delegate

    @property
    def album_grid(self) -> AlbumGridView:
        return self._album_grid

    @property
    def album_detail(self) -> AlbumDetailView:
        return self._album_detail

    def visible_count(self) -> int:
        return len(self._visible)


def _is_under(path: str, folder: str) -> bool:
    try:
        candidate = os.path.normcase(os.path.abspath(path))
        root = os.path.normcase(os.path.abspath(folder))
        return os.path.commonpath([candidate, root]) == root
    except ValueError:
        return False
