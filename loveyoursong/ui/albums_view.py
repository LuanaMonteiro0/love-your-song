"""Visualização de álbuns de uma pasta: grade de capas e página do álbum."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QListView,
    QPushButton,
    QSizePolicy,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from ..core.albums import AlbumGroup
from ..core.store import normalize_key
from ..core.util import format_total_time
from . import icons, theme
from .cover import CoverProvider, draw_track_cover

if TYPE_CHECKING:
    from ..core.library import Track
    from .library_page import ColumnHeader, TrackDelegate, TrackListModel, TrackListView


ALBUM_CELL_WIDTH = 184
ALBUM_CELL_HEIGHT = 246
EMPTY_HINT_FOLDER = (
    "Tente outra busca ou troque o filtro.\nAs músicas desta pasta continuam em Faixas."
)
EMPTY_HINT_LIBRARY = (
    "Tente outra busca ou troque o filtro.\nAs músicas continuam disponíveis em Biblioteca."
)


class AlbumListModel(QAbstractListModel):
    AlbumRole = Qt.ItemDataRole.UserRole + 21

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._albums: list[AlbumGroup] = []

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._albums)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._albums)):
            return None
        album = self._albums[index.row()]
        if role in (self.AlbumRole, Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.UserRole):
            return album
        if role == Qt.ItemDataRole.ToolTipRole:
            count = "1 faixa" if album.count == 1 else f"{album.count} faixas"
            duration = format_total_time(album.total_duration_ms) if album.total_duration_ms else ""
            meta = f"{count}  ·  {duration}" if duration else count
            return f"{album.title}\n{album.artist}\n{meta}"
        return None

    def set_albums(self, albums: list[AlbumGroup]) -> None:
        self.beginResetModel()
        self._albums = list(albums)
        self.endResetModel()

    def album(self, row: int) -> AlbumGroup | None:
        if 0 <= row < len(self._albums):
            return self._albums[row]
        return None

    def albums(self) -> list[AlbumGroup]:
        return list(self._albums)


class AlbumCardDelegate(QStyledItemDelegate):
    def __init__(self, provider: CoverProvider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.provider = provider
        self.hover_row = -1
        self.active_key = ""

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(ALBUM_CELL_WIDTH, ALBUM_CELL_HEIGHT)

    def paint(self, painter: QPainter, option, index: QModelIndex) -> None:  # noqa: N802
        album: AlbumGroup | None = index.data(AlbumListModel.AlbumRole)
        if not isinstance(album, AlbumGroup):
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        cell = QRectF(option.rect)
        card = cell.adjusted(6, 6, -6, -6)
        hovered = index.row() == self.hover_row
        active = bool(self.active_key) and any(
            normalize_key(track.path) == self.active_key for track in album.tracks
        )

        if active:
            gradient = QLinearGradient(card.topLeft(), card.bottomRight())
            gradient.setColorAt(0.0, QColor(255, 180, 84, 26))
            gradient.setColorAt(0.55, QColor(255, 180, 84, 10))
            gradient.setColorAt(1.0, QColor(12, 20, 35, 235))
            painter.setPen(QPen(QColor(255, 180, 84, 108), 1.2))
            painter.setBrush(gradient)
            painter.drawRoundedRect(card, 16, 16)
        elif hovered:
            painter.setPen(QPen(QColor(59, 83, 124, 235), 1.0))
            painter.setBrush(QColor("#15233B"))
            painter.drawRoundedRect(card, 16, 16)
        else:
            painter.setPen(QPen(QColor("#1E2F49"), 1.0))
            painter.setBrush(QColor("#0F1A2E"))
            painter.drawRoundedRect(card, 16, 16)

        cover_size = card.width() - 24.0
        cover_rect = QRectF(card.left() + 12.0, card.top() + 12.0, cover_size, cover_size)
        draw_track_cover(painter, cover_rect, self.provider, album.cover_track, radius=12.0)

        if active:
            badge = QPointF(cover_rect.right() - 15.0, cover_rect.top() + 15.0)
            painter.setPen(QPen(QColor(255, 180, 84, 128), 1.0))
            painter.setBrush(QColor(9, 14, 25, 225))
            painter.drawEllipse(badge, 11.0, 11.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.ACCENT))
            for offset, bar_height in ((-4.0, 6.0), (0.0, 10.0), (4.0, 7.0)):
                painter.drawRoundedRect(
                    QRectF(badge.x() + offset - 1.2, badge.y() - bar_height / 2.0, 2.4, bar_height),
                    1.2,
                    1.2,
                )

        if hovered:
            center = cover_rect.center()
            painter.setPen(QPen(QColor(255, 255, 255, 55), 1.0))
            painter.setBrush(QColor(7, 12, 22, 200))
            painter.drawEllipse(center, 21.0, 21.0)
            play = icons.pixmap("play", theme.ACCENT, 18)
            painter.drawPixmap(
                QRectF(center.x() - 9.0, center.y() - 9.0, 18.0, 18.0),
                play,
                QRectF(play.rect()),
            )

        left = card.left() + 12.0
        text_width = max(20.0, card.width() - 24.0)

        title_font = theme.fonts().ui_font(13.2, 700)
        title_metrics = QFontMetricsF(title_font)
        y = cover_rect.bottom() + 12.0
        painter.setFont(title_font)
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(
            QPointF(left, y + title_metrics.ascent()),
            title_metrics.elidedText(album.title, Qt.TextElideMode.ElideRight, text_width),
        )

        y += title_metrics.height() + 1.0
        artist_font = theme.fonts().ui_font(11.3, 500)
        artist_metrics = QFontMetricsF(artist_font)
        painter.setFont(artist_font)
        painter.setPen(QColor(theme.MUTED))
        painter.drawText(
            QPointF(left, y + artist_metrics.ascent()),
            artist_metrics.elidedText(album.artist, Qt.TextElideMode.ElideRight, text_width),
        )

        y += artist_metrics.height() + 4.0
        meta_font = theme.fonts().mono_font(10.5, 500)
        meta_metrics = QFontMetricsF(meta_font)
        painter.setFont(meta_font)
        painter.setPen(QColor(theme.FAINT))
        count_text = "1 faixa" if album.count == 1 else f"{album.count} faixas"
        duration_text = format_total_time(album.total_duration_ms) if album.total_duration_ms else "—"
        meta_rect = QRectF(left, y, text_width, meta_metrics.height())
        painter.drawText(
            meta_rect,
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            count_text,
        )
        painter.drawText(
            meta_rect,
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            duration_text,
        )
        painter.restore()


class AlbumGridView(QListView):
    albumActivated = Signal(str)

    def __init__(self, provider: CoverProvider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._model = AlbumListModel(self)
        self._delegate = AlbumCardDelegate(provider, self)
        self._empty_hint = EMPTY_HINT_FOLDER
        self.setModel(self._model)
        self.setItemDelegate(self._delegate)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setGridSize(QSize(ALBUM_CELL_WIDTH, ALBUM_CELL_HEIGHT))
        self.setSpacing(0)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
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

    def set_albums(self, albums: list[AlbumGroup]) -> None:
        self._model.set_albums(albums)
        self._delegate.hover_row = -1
        self.viewport().update()

    def set_empty_hint(self, hint: str) -> None:
        self._empty_hint = hint
        if self._model.rowCount() == 0:
            self.viewport().update()

    def albums(self) -> list[AlbumGroup]:
        return self._model.albums()

    def album_count(self) -> int:
        return self._model.rowCount()

    def album(self, row: int) -> AlbumGroup | None:
        return self._model.album(row)

    def set_active_track(self, path: str | None) -> None:
        key = normalize_key(path) if path else ""
        if key != self._delegate.active_key:
            self._delegate.active_key = key
            self.viewport().update()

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
            index = self.indexAt(event.position().toPoint())
            if index.isValid():
                album = self._model.album(index.row())
                if album is not None:
                    self.albumActivated.emit(album.key)
                    event.accept()
                    return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self._model.rowCount() != 0:
            return
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        width, height = self.viewport().width(), self.viewport().height()
        center_x, center_y = width / 2.0, max(150.0, height * 0.32)
        painter.setPen(QPen(QColor(theme.BORDER_STRONG), 1.2))
        painter.setBrush(QColor(17, 27, 45, 220))
        painter.drawEllipse(QPointF(center_x, center_y - 8), 34, 34)
        icon_pixmap = icons.pixmap("disc", theme.MUTED, 28)
        painter.drawPixmap(
            QRectF(center_x - 14, center_y - 22, 28, 28), icon_pixmap, QRectF(icon_pixmap.rect())
        )
        painter.setFont(theme.fonts().display_font(17, 700))
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(
            QRectF(20, center_y + 36, width - 40, 28),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter),
            "Nenhum álbum por aqui",
        )
        painter.setFont(theme.fonts().ui_font(12.5, 400))
        painter.setPen(QColor(theme.MUTED))
        painter.drawText(
            QRectF(20, center_y + 66, width - 40, 44),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap),
            self._empty_hint,
        )
        painter.end()


class AlbumCoverWidget(QWidget):
    def __init__(self, provider: CoverProvider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._provider = provider
        self._track: Track | None = None
        self.setFixedSize(118, 118)

    def set_track(self, track: Track | None) -> None:
        self._track = track
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._track is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        draw_track_cover(
            painter,
            QRectF(self.rect()).adjusted(1, 1, -1, -1),
            self._provider,
            self._track,
            radius=16.0,
        )
        painter.end()


class AlbumDetailView(QWidget):
    backRequested = Signal()
    playTrackRequested = Signal(str)
    playAlbumRequested = Signal()
    favoriteRequested = Signal(str)
    contextMenuRequested = Signal(str, QPoint)

    def __init__(self, provider: CoverProvider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # Import tardio para evitar ciclo com library_page, que importa este módulo.
        from .library_page import ColumnHeader, TrackDelegate, TrackListModel, TrackListView

        self._provider = provider
        self._album: AlbumGroup | None = None
        self._favorites: set[str] = set()
        self._lrc_states: dict[str, str] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        self._back_button = QPushButton("  Voltar aos álbuns", self)
        self._back_button.setProperty("variant", "ghost")
        self._back_button.setIcon(icons.icon("arrow-left", theme.MUTED, 14))
        self._back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._back_button.setFixedHeight(30)
        self._back_button.setToolTip("Voltar para a grade de álbuns")
        self._back_button.clicked.connect(self.backRequested.emit)
        top_row.addWidget(self._back_button)
        top_row.addStretch(1)
        root.addLayout(top_row)
        root.addSpacing(4)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(18)
        self._cover = AlbumCoverWidget(provider, self)
        header_row.addWidget(self._cover, 0, Qt.AlignmentFlag.AlignTop)

        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 2, 0, 0)
        info_col.setSpacing(2)
        self._overline = QLabel("ÁLBUM", self)
        overline_font = theme.fonts().ui_font(9.5, 700)
        overline_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.4)
        self._overline.setFont(overline_font)
        self._overline.setStyleSheet(f"color: {theme.ACCENT};")
        info_col.addWidget(self._overline)

        self._title_label = QLabel("", self)
        self._title_label.setFont(theme.fonts().display_font(23, 700))
        self._title_label.setStyleSheet(f"color: {theme.TEXT};")
        self._title_label.setWordWrap(True)
        self._title_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        info_col.addWidget(self._title_label)

        self._artist_label = QLabel("", self)
        self._artist_label.setFont(theme.fonts().ui_font(13, 500))
        self._artist_label.setStyleSheet(f"color: {theme.MUTED};")
        self._artist_label.setWordWrap(True)
        info_col.addWidget(self._artist_label)
        info_col.addSpacing(6)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(12)
        self._play_button = QPushButton("  Tocar álbum", self)
        self._play_button.setProperty("variant", "primary")
        self._play_button.setIcon(icons.icon("play", theme.ACCENT_INK, 14))
        self._play_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._play_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._play_button.setFixedHeight(36)
        self._play_button.clicked.connect(self.playAlbumRequested.emit)
        action_row.addWidget(self._play_button)
        self._meta_label = QLabel("", self)
        self._meta_label.setFont(theme.fonts().ui_font(11.5, 500))
        self._meta_label.setStyleSheet(f"color: {theme.FAINT};")
        action_row.addWidget(self._meta_label)
        action_row.addStretch(1)
        info_col.addLayout(action_row)
        info_col.addStretch(1)
        header_row.addLayout(info_col, 1)
        root.addLayout(header_row)
        root.addSpacing(14)

        self._header: ColumnHeader = ColumnHeader(self)
        root.addWidget(self._header)
        root.addSpacing(2)

        self._model: TrackListModel = TrackListModel(self)
        self._delegate: TrackDelegate = TrackDelegate(provider, self)
        self._list: TrackListView = TrackListView(self._delegate, self)
        self._list.setModel(self._model)
        self._list.playRequested.connect(self._on_play_row)
        self._list.favoriteRequested.connect(self._on_favorite_row)
        self._list.contextRequested.connect(self._on_context_row)
        self._list.verticalScrollBar().rangeChanged.connect(self._sync_header_width)
        root.addWidget(self._list, 1)
        self._sync_header_width()

    @property
    def album(self) -> AlbumGroup | None:
        return self._album

    @property
    def delegate(self) -> TrackDelegate:
        return self._delegate

    @property
    def track_list(self) -> TrackListView:
        return self._list

    @property
    def back_button(self) -> QPushButton:
        return self._back_button

    @property
    def play_button(self) -> QPushButton:
        return self._play_button

    def set_album(self, album: AlbumGroup | None, *, keep_scroll: bool = False) -> None:
        previous_key = self._album.key if self._album is not None else ""
        scroll = self._list.verticalScrollBar().value() if keep_scroll else 0
        self._album = album
        self._delegate.hover_row = -1
        if album is None:
            self._model.set_tracks([])
            self._title_label.setText("")
            self._artist_label.setText("")
            self._meta_label.setText("")
            self._cover.set_track(None)
            self._play_button.setEnabled(False)
        else:
            self._title_label.setText(album.title)
            self._artist_label.setText(album.artist)
            count = "1 faixa" if album.count == 1 else f"{album.count} faixas"
            parts = [count]
            if album.total_duration_ms:
                parts.append(format_total_time(album.total_duration_ms))
            self._meta_label.setText("  ·  ".join(parts))
            self._cover.set_track(album.cover_track)
            self._play_button.setEnabled(bool(album.tracks))
            self._model.set_tracks(list(album.tracks))
        if keep_scroll and previous_key == (album.key if album is not None else ""):
            self._list.verticalScrollBar().setValue(scroll)
        else:
            self._list.scrollToTop()
        self._list.refresh()
        self._sync_header_width()

    def set_favorite_keys(self, keys: set[str]) -> None:
        self._favorites = set(keys)
        self._delegate.favorites = set(keys)
        self._list.refresh()

    def set_lrc_states(self, states: dict[str, str]) -> None:
        self._lrc_states = dict(states)
        self._delegate.lrc_states = dict(states)
        self._list.refresh()

    def set_active_track(self, path: str | None, playing: bool = False) -> None:
        self._delegate.playing_key = normalize_key(path) if path else ""
        self._delegate.playing = bool(playing and self._delegate.playing_key)
        self._list.refresh()

    def refresh(self) -> None:
        self._list.refresh()

    def apply_appearance(self) -> None:
        self._overline.setStyleSheet(f"color: {theme.ACCENT};")
        self._title_label.setStyleSheet(f"color: {theme.TEXT};")
        self._artist_label.setStyleSheet(f"color: {theme.MUTED};")
        self._meta_label.setStyleSheet(f"color: {theme.FAINT};")
        self._play_button.setIcon(icons.icon("play", theme.ACCENT_INK, 14))
        self._list.refresh()
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._sync_header_width()

    def _sync_header_width(self, *args) -> None:  # noqa: N802
        width = self._list.viewport().width()
        self._header.setFixedWidth(max(100, width))

    def _on_play_row(self, row: int) -> None:
        track = self._model.track(row)
        if track is not None:
            self.playTrackRequested.emit(track.path)

    def _on_favorite_row(self, row: int) -> None:
        track = self._model.track(row)
        if track is not None:
            self.favoriteRequested.emit(track.path)

    def _on_context_row(self, row: int, global_pos: QPoint) -> None:
        track = self._model.track(row)
        if track is not None:
            self.contextMenuRequested.emit(track.path, global_pos)
