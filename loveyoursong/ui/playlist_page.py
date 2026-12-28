"""Playlists: página da playlist, diálogos de nome e de escolha de músicas."""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import QPoint, QPointF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QRadialGradient
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.library import Track
from ..core.store import normalize_key
from ..core.util import format_total_time, normalize_text
from . import icons, theme
from .cover import CoverProvider
from .library_page import ColumnHeader, TrackDelegate, TrackListModel, TrackListView
from .window_fit import fitted_size
from .widgets import ElidedLabel, IconButton


class PlaylistEmptyState(QWidget):
    addTracksRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(8)
        layout.addStretch(2)

        badge = QFrame(self)
        self._badge = badge
        badge.setFixedSize(76, 76)
        badge.setStyleSheet(
            f"QFrame {{ background-color: {theme.SURFACE_SOFT}; border: 1px solid {theme.BORDER_STRONG};"
            " border-radius: 38px; }"
        )
        badge_layout = QVBoxLayout(badge)
        badge_layout.setContentsMargins(0, 0, 0, 0)
        icon_label = QLabel(badge)
        self._icon_label = icon_label
        icon_label.setPixmap(icons.pixmap("playlist", theme.ACCENT, 38))
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge_layout.addWidget(icon_label)
        layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(12)

        self._title = QLabel("Playlist vazia", self)
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title.setFont(theme.fonts().display_font(25, 700))
        self._title.setStyleSheet(f"color: {theme.TEXT};")
        layout.addWidget(self._title)

        self._subtitle = QLabel(
            "Adicione músicas da sua biblioteca para montar esta playlist.\n"
            "Você também pode clicar com o botão direito em uma música e escolher Adicionar à playlist.",
            self,
        )
        self._subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._subtitle.setWordWrap(True)
        self._subtitle.setFont(theme.fonts().ui_font(12.5, 400))
        self._subtitle.setStyleSheet(f"color: {theme.MUTED};")
        layout.addWidget(self._subtitle)
        layout.addSpacing(16)

        self._button = QPushButton("  Adicionar músicas", self)
        self._button.setProperty("variant", "primary")
        self._button.setIcon(icons.icon("plus", theme.ACCENT_INK, 16))
        self._button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._button.setFixedHeight(42)
        self._button.clicked.connect(self.addTracksRequested.emit)
        layout.addWidget(self._button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(3)

    def apply_appearance(self) -> None:
        self._badge.setStyleSheet(
            f"QFrame {{ background-color: {theme.SURFACE_SOFT}; border: 1px solid {theme.BORDER_STRONG};"
            " border-radius: 38px; }"
        )
        self._title.setStyleSheet(f"color: {theme.TEXT};")
        self._subtitle.setStyleSheet(f"color: {theme.MUTED};")
        self._icon_label.setPixmap(icons.pixmap("playlist", theme.ACCENT, 38))
        self._button.setIcon(icons.icon("plus", theme.ACCENT_INK, 16))
        self.update()

    def set_state(self, *, has_playlist: bool, stored_count: int) -> None:
        if not has_playlist:
            self._title.setText("Escolha uma playlist")
            self._subtitle.setText("Selecione uma playlist na barra lateral ou crie uma nova.")
            self._button.setVisible(False)
            return
        self._button.setVisible(True)
        if stored_count > 0:
            self._title.setText("Músicas não encontradas")
            self._subtitle.setText(
                "Os arquivos desta playlist não estão disponíveis no momento.\n"
                "Os caminhos continuam guardados; você também pode adicionar outras músicas."
            )
        else:
            self._title.setText("Playlist vazia")
            self._subtitle.setText(
                "Adicione músicas da sua biblioteca para montar esta playlist.\n"
                "Você também pode clicar com o botão direito em uma música e escolher Adicionar à playlist."
            )


class PlaylistPage(QWidget):
    playRequested = Signal(str)
    favoriteRequested = Signal(str)
    trackContextMenuRequested = Signal(str, QPoint)
    addTracksRequested = Signal()
    renameRequested = Signal()
    deleteRequested = Signal()
    playAllRequested = Signal()

    def __init__(self, provider: CoverProvider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._provider = provider
        self._playlist: dict | None = None
        self._all_tracks: list[Track] = []
        self._visible: list[Track] = []
        self._favorites: set[str] = set()
        self._lrc_states: dict[str, str] = {}
        self._search_text = ""
        self._active_key = ""
        self._loading = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._stack = QStackedWidget(self)
        self._stack.setObjectName("playlistStack")
        self._stack.setStyleSheet("QStackedWidget#playlistStack { background: transparent; border: none; }")
        root.addWidget(self._stack)

        self._empty = PlaylistEmptyState(self)
        self._empty.addTracksRequested.connect(self.addTracksRequested.emit)
        self._stack.addWidget(self._empty)

        content = QWidget(self)
        content.setObjectName("playlistContent")
        content.setStyleSheet("QWidget#playlistContent { background: transparent; }")
        self._content = content
        self._stack.addWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(36, 26, 28, 0)
        layout.setSpacing(0)

        # -- topo: título + busca + ações -----------------------------------
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)
        self._title = ElidedLabel(
            "Playlist", content, font=theme.fonts().display_font(28, 700), color=theme.TEXT
        )
        self._subtitle = ElidedLabel(
            "", content, font=theme.fonts().ui_font(12.5, 500), color=theme.MUTED
        )
        title_col.addWidget(self._title)
        title_col.addWidget(self._subtitle)
        top.addLayout(title_col, 1)

        self._search = QLineEdit(content)
        self._search.setObjectName("searchField")
        self._search.setPlaceholderText("Buscar na playlist…")
        self._search.setClearButtonEnabled(True)
        self._search.setFixedWidth(200)
        self._search.setFixedHeight(40)
        self._search.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._search.addAction(icons.icon("search", theme.MUTED, 16), QLineEdit.ActionPosition.LeadingPosition)
        self._search.textChanged.connect(self._on_search_changed)
        top.addWidget(self._search, 0, Qt.AlignmentFlag.AlignVCenter)

        self._add_button = QPushButton("  Adicionar músicas", content)
        self._add_button.setProperty("variant", "soft")
        self._add_button.setIcon(icons.icon("plus", theme.TEXT_SOFT, 15))
        self._add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._add_button.setFixedHeight(40)
        self._add_button.setToolTip("Escolher músicas da biblioteca para esta playlist")
        self._add_button.clicked.connect(self.addTracksRequested.emit)
        top.addWidget(self._add_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self._play_all_button = QPushButton("  Tocar tudo", content)
        self._play_all_button.setProperty("variant", "primary")
        self._play_all_button.setIcon(icons.icon("play", theme.ACCENT_INK, 14))
        self._play_all_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._play_all_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._play_all_button.setFixedHeight(40)
        self._play_all_button.setToolTip("Tocar a playlist na ordem atual")
        self._play_all_button.clicked.connect(self.playAllRequested.emit)
        top.addWidget(self._play_all_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self._rename_button = IconButton(
            content, "edit", size=36, icon_size=17, color=theme.MUTED, tooltip="Renomear playlist"
        )
        self._rename_button.clicked.connect(self.renameRequested.emit)
        top.addWidget(self._rename_button, 0, Qt.AlignmentFlag.AlignVCenter)

        self._delete_button = IconButton(
            content,
            "trash",
            size=36,
            icon_size=17,
            color=theme.MUTED,
            hover_color=theme.DANGER,
            tooltip="Excluir playlist (as músicas não são apagadas)",
        )
        self._delete_button.clicked.connect(self.deleteRequested.emit)
        top.addWidget(self._delete_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(top)
        layout.addSpacing(18)

        # -- cabeçalho + lista ----------------------------------------------
        self._header = ColumnHeader(content)
        layout.addWidget(self._header)
        layout.addSpacing(2)
        self._model = TrackListModel(self)
        self._delegate = TrackDelegate(provider, self)
        self._list = TrackListView(self._delegate, content)
        self._list.setModel(self._model)
        self._list.playRequested.connect(self._on_play_requested)
        self._list.favoriteRequested.connect(self._on_favorite_requested)
        self._list.contextRequested.connect(self._on_context_requested)
        self._list.verticalScrollBar().rangeChanged.connect(self._sync_header_width)
        layout.addWidget(self._list, 1)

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
        painter.fillRect(self.rect(), base)
        glow = QRadialGradient(QPointF(width * 0.88, height * 0.02), width * 0.52)
        glow.setColorAt(0.0, QColor(125, 183, 255, 18))
        glow.setColorAt(1.0, QColor(125, 183, 255, 0))
        painter.fillRect(self.rect(), glow)
        painter.end()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._sync_header_width()

    def _sync_header_width(self, *args) -> None:  # noqa: N802
        width = self._list.viewport().width()
        self._header.setFixedWidth(max(100, width))

    # -- API ---------------------------------------------------------------
    def current_playlist_id(self) -> str:
        return str(self._playlist.get("id", "")) if self._playlist else ""

    def set_playlist(
        self, playlist: dict | None, tracks: list[Track], *, keep_scroll: bool = False
    ) -> None:
        playlist_id = str(playlist.get("id", "")) if playlist else ""
        if playlist_id != self.current_playlist_id():
            self._search.blockSignals(True)
            self._search.clear()
            self._search.blockSignals(False)
            self._search_text = ""
            keep_scroll = False
        self._playlist = dict(playlist) if playlist else None
        self._all_tracks = list(tracks)
        self._empty.set_state(
            has_playlist=self._playlist is not None,
            stored_count=len(self._playlist.get("tracks", [])) if self._playlist else 0,
        )
        self._apply_filters(keep_scroll=keep_scroll)
        if self._playlist is not None:
            self._title.setText(str(self._playlist.get("name", "Playlist")))
        else:
            self._title.setText("Playlist")
        self._sync_header_width()

    def set_tracks(self, tracks: list[Track]) -> None:
        self._all_tracks = list(tracks)
        self._apply_filters(keep_scroll=True)

    def set_favorite_keys(self, keys: set[str]) -> None:
        self._favorites = set(keys)
        self._delegate.favorites = set(keys)
        self._apply_filters(keep_scroll=True)

    def set_lrc_states(self, states: dict[str, str]) -> None:
        self._lrc_states = dict(states)
        self._delegate.lrc_states = dict(states)
        self._apply_filters(keep_scroll=True)

    def set_active_track(self, path: str | None, playing: bool = False) -> None:
        self._active_key = normalize_key(path) if path else ""
        self._delegate.playing_key = self._active_key
        self._delegate.playing = bool(playing and self._active_key)
        if self._delegate.playing:
            if not self._anim_timer.isActive():
                self._anim_timer.start()
        else:
            self._anim_timer.stop()
        self._list.refresh()

    def visible_tracks(self) -> list[Track]:
        return list(self._visible)

    def visible_count(self) -> int:
        return len(self._visible)

    def scroll_to_top(self) -> None:
        self._list.scrollToTop()

    def apply_appearance(self) -> None:
        self._title.setStyleSheet(f"color: {theme.TEXT};")
        self._subtitle.setStyleSheet(f"color: {theme.MUTED};")
        self._add_button.setIcon(icons.icon("plus", theme.TEXT_SOFT, 15))
        self._play_all_button.setIcon(icons.icon("play", theme.ACCENT_INK, 14))
        self._empty.apply_appearance()
        self._list.refresh()
        self.update()

    # -- busca / filtros ---------------------------------------------------
    def _on_search_changed(self, text: str) -> None:
        self._search_text = text
        self._apply_filters()

    def _track_matches(self, track: Track) -> bool:
        query = normalize_text(self._search_text)
        if not query:
            return True
        blob = track.search_blob()
        return all(token in blob for token in query.split())

    def _apply_filters(self, *, keep_scroll: bool = False) -> None:
        scroll_value = (
            self._list.verticalScrollBar().value()
            if keep_scroll and self._stack.currentWidget() is self._content
            else 0
        )
        visible = [track for track in self._all_tracks if self._track_matches(track)]
        self._visible = visible
        self._model.set_tracks(visible)
        self._delegate.hover_row = -1
        if self._all_tracks:
            self._stack.setCurrentWidget(self._content)
        else:
            self._stack.setCurrentWidget(self._empty)
        self._update_header()
        if keep_scroll:
            self._list.verticalScrollBar().setValue(scroll_value)
        else:
            self._list.scrollToTop()
        self._sync_header_width()

    def _update_header(self) -> None:
        has_playlist = self._playlist is not None
        self._search.setEnabled(has_playlist)
        self._add_button.setEnabled(has_playlist)
        self._play_all_button.setEnabled(has_playlist and bool(self._all_tracks))
        self._rename_button.setEnabled(has_playlist)
        self._delete_button.setEnabled(has_playlist)
        if not has_playlist:
            self._subtitle.setText("")
            return
        total = len(self._all_tracks)
        visible = len(self._visible)
        total_ms = sum(track.duration_ms for track in self._all_tracks)
        if total == 0:
            stored = len(self._playlist.get("tracks", [])) if self._playlist else 0
            if stored > 0:
                self._subtitle.setText("Arquivos não encontrados no disco")
            else:
                self._subtitle.setText("Nenhuma música ainda")
            return
        parts: list[str] = []
        if visible != total:
            parts.append(f"{visible} de {total} músicas")
        else:
            parts.append(f"{total} música{'s' if total != 1 else ''}")
        if total_ms:
            parts.append(format_total_time(total_ms))
        if visible == total:
            parts.append("Botão direito para reordenar ou remover")
        self._subtitle.setText("  ·  ".join(parts))

    # -- eventos -----------------------------------------------------------
    def _on_play_requested(self, row: int) -> None:
        track = self._model.track(row)
        if track is not None:
            self.playRequested.emit(track.path)

    def _on_favorite_requested(self, row: int) -> None:
        track = self._model.track(row)
        if track is not None:
            self.favoriteRequested.emit(track.path)

    def _on_context_requested(self, row: int, global_pos: QPoint) -> None:
        track = self._model.track(row)
        if track is not None:
            self.trackContextMenuRequested.emit(track.path, global_pos)

    def _tick(self) -> None:
        self._delegate.phase += 0.055
        if self._delegate.playing:
            self._list.refresh()

    # -- atalhos para os testes -------------------------------------------
    @property
    def search_field(self) -> QLineEdit:
        return self._search

    @property
    def track_list(self) -> TrackListView:
        return self._list

    @property
    def delegate(self) -> TrackDelegate:
        return self._delegate


class PlaylistNameDialog(QDialog):
    """Diálogo de criação/renomeação com validação de nome vazio ou repetido."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        title: str = "Nova playlist",
        initial: str = "",
        confirm_text: str = "Criar playlist",
        existing_names: Iterable[str] = (),
        ignore_name: str = "",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setFixedWidth(430)
        self._existing = {
            normalize_text(name)
            for name in existing_names
            if normalize_text(name)
        }
        ignored = normalize_text(ignore_name)
        if ignored:
            self._existing.discard(ignored)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        heading = QLabel(title, self)
        heading.setFont(theme.fonts().display_font(20, 700))
        heading.setStyleSheet(f"color: {theme.TEXT};")
        layout.addWidget(heading)

        hint = QLabel("Escolha um nome curto para reconhecer a playlist na barra lateral.", self)
        hint.setWordWrap(True)
        hint.setFont(theme.fonts().ui_font(12, 400))
        hint.setStyleSheet(f"color: {theme.MUTED};")
        layout.addWidget(hint)
        layout.addSpacing(4)

        self._edit = QLineEdit(self)
        self._edit.setObjectName("searchField")
        self._edit.setPlaceholderText("Nome da playlist")
        self._edit.setMaxLength(80)
        self._edit.setText(initial)
        self._edit.selectAll()
        self._edit.textChanged.connect(self._validate)
        self._edit.returnPressed.connect(self._on_return)
        layout.addWidget(self._edit)

        self._error = QLabel("", self)
        self._error.setFont(theme.fonts().ui_font(11.5, 500))
        self._error.setStyleSheet(f"color: {theme.DANGER};")
        self._error.setFixedHeight(18)
        layout.addWidget(self._error)
        layout.addSpacing(4)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        buttons.addStretch(1)
        cancel = QPushButton("Cancelar", self)
        cancel.setProperty("variant", "ghost")
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        cancel.setFixedHeight(38)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self._confirm = QPushButton(confirm_text, self)
        self._confirm.setProperty("variant", "primary")
        self._confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        self._confirm.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._confirm.setFixedHeight(38)
        self._confirm.clicked.connect(self.accept)
        buttons.addWidget(self._confirm)
        layout.addLayout(buttons)

        self._validate(show_empty=False)

    def name(self) -> str:
        return " ".join(self._edit.text().strip().split())[:80]

    def _validate(self, *, show_empty: bool = True) -> None:
        name = self.name()
        error = ""
        if not name:
            if show_empty:
                error = "Digite um nome para a playlist."
        elif normalize_text(name) in self._existing:
            error = "Já existe uma playlist com esse nome."
        self._error.setText(error)
        self._confirm.setEnabled(bool(name) and not error)

    def _on_return(self) -> None:
        self._validate()
        if self._confirm.isEnabled():
            self.accept()


class PlaylistPickerDialog(QDialog):
    """Lista pesquisável com caixas de seleção para adicionar músicas à playlist."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        playlist_name: str,
        tracks: list[Track],
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Adicionar músicas")
        self.setModal(True)
        self.resize(fitted_size(self, 620, 660, min_width=360, min_height=340))
        self._tracks = list(tracks)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)

        heading = QLabel("Adicionar músicas", self)
        heading.setFont(theme.fonts().display_font(21, 700))
        heading.setStyleSheet(f"color: {theme.TEXT};")
        layout.addWidget(heading)

        subtitle = QLabel(f"Escolha as músicas para a playlist “{playlist_name}”.", self)
        subtitle.setWordWrap(True)
        subtitle.setFont(theme.fonts().ui_font(12.5, 500))
        subtitle.setStyleSheet(f"color: {theme.MUTED};")
        layout.addWidget(subtitle)

        self._search = QLineEdit(self)
        self._search.setObjectName("searchField")
        self._search.setPlaceholderText("Buscar música, artista, álbum…")
        self._search.setClearButtonEnabled(True)
        self._search.setFixedHeight(40)
        self._search.addAction(icons.icon("search", theme.MUTED, 16), QLineEdit.ActionPosition.LeadingPosition)
        self._search.textChanged.connect(self._filter_items)
        layout.addWidget(self._search)

        self._list = QListWidget(self)
        self._list.setUniformItemSizes(True)
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self._list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._list.setStyleSheet(
            f"QListWidget {{ background-color: {theme.FIELD}; border: 1px solid {theme.BORDER};"
            f" border-radius: 12px; padding: 6px; outline: none; color: {theme.TEXT_SOFT}; }}"
            "QListWidget::item { border-radius: 8px; padding: 7px 8px; }"
            "QListWidget::item:hover { background-color: #162238; color: #F5F1E8; }"
        )
        self._list.itemChanged.connect(self._update_count)
        layout.addWidget(self._list, 1)

        for track in self._tracks:
            item = QListWidgetItem(
                f"{track.title}  —  {track.artist or 'Artista desconhecido'}"
            )
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, track.path)
            item.setData(Qt.ItemDataRole.UserRole + 1, track.search_blob())
            item.setToolTip(
                f"{track.title}\n{track.artist or 'Artista desconhecido'}\n{track.album or 'Álbum não informado'}"
            )
            item.setSizeHint(QSize(0, 40))
            self._list.addItem(item)

        self._status = QLabel("", self)
        self._status.setFont(theme.fonts().ui_font(11.5, 500))
        self._status.setStyleSheet(f"color: {theme.FAINT};")
        layout.addWidget(self._status)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(8)
        buttons.addStretch(1)
        cancel = QPushButton("Cancelar", self)
        cancel.setProperty("variant", "ghost")
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        cancel.setFixedHeight(38)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self._confirm = QPushButton("  Adicionar", self)
        self._confirm.setProperty("variant", "primary")
        self._confirm.setIcon(icons.icon("plus", theme.ACCENT_INK, 15))
        self._confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        self._confirm.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._confirm.setFixedHeight(38)
        self._confirm.clicked.connect(self.accept)
        buttons.addWidget(self._confirm)
        layout.addLayout(buttons)

        self._update_count()
        if not self._tracks:
            self._search.setEnabled(False)

    def selected_paths(self) -> list[str]:
        paths: list[str] = []
        for row in range(self._list.count()):
            item = self._list.item(row)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                paths.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return paths

    def _filter_items(self, text: str) -> None:
        query = normalize_text(text)
        tokens = query.split()
        visible_count = 0
        for row in range(self._list.count()):
            item = self._list.item(row)
            if item is None:
                continue
            blob = str(item.data(Qt.ItemDataRole.UserRole + 1) or "")
            visible = all(token in blob for token in tokens)
            item.setHidden(not visible)
            if visible:
                visible_count += 1
        self._update_count(visible_count=visible_count)

    def _update_count(self, *args, visible_count: int | None = None) -> None:
        selected = len(self.selected_paths())
        if visible_count is None:
            visible_count = sum(
                1 for row in range(self._list.count())
                if (item := self._list.item(row)) is not None and not item.isHidden()
            )
        shown = visible_count
        total = self._list.count()
        if shown != total:
            self._status.setText(f"{shown} de {total} música(s) exibida(s)  ·  {selected} selecionada(s)")
        else:
            self._status.setText(f"{selected} de {total} música(s) selecionada(s)")
        self._confirm.setText(f"  Adicionar ({selected})" if selected else "  Adicionar")
        self._confirm.setEnabled(selected > 0)

    def accept(self) -> None:
        if self.selected_paths():
            super().accept()
