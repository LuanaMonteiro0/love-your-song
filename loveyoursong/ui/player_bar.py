"""Barra de reprodução fixa no rodapé da janela."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from ..core.library import Track
from ..core.util import format_time
from . import icons, theme
from .cover import CoverProvider, draw_cover
from .widgets import ElidedLabel, GrooveSlider, IconButton, PlayButton


class ThumbCover(QWidget):
    clicked = Signal()

    def __init__(self, provider: CoverProvider, size: int = 56, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._provider = provider
        self._size = size
        self._pixmap = None
        self._has_track = False
        self.setFixedSize(size, size)

    def set_track(self, track: Track | None) -> None:
        self._pixmap = self._provider.cover(track, self._size) if track is not None else None
        self._has_track = track is not None
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if self._has_track else Qt.CursorShape.ArrowCursor
        )
        self.setToolTip("Abrir Tocando agora" if self._has_track else "")
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if (
            self._has_track
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = QRectF(0, 0, self._size, self._size)
        if self._pixmap is not None:
            draw_cover(painter, rect, self._pixmap, radius=11.0, shadow=False, border=True)
        else:
            painter.setPen(QPen(QColor(theme.BORDER), 1.0))
            painter.setBrush(QColor("#111B2D"))
            painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 11, 11)
            pixmap = icons.pixmap("music", theme.FAINT, 22)
            painter.drawPixmap(QRectF((self._size - 22) / 2, (self._size - 22) / 2, 22, 22), pixmap, QRectF(pixmap.rect()))
        painter.end()


class PlayerBar(QWidget):
    playPauseRequested = Signal()
    previousRequested = Signal()
    nextRequested = Signal()
    shuffleToggled = Signal()
    repeatRequested = Signal()
    seekRequested = Signal(int)
    volumeChanged = Signal(int)
    muteToggled = Signal()
    favoriteToggled = Signal()
    lyricsRequested = Signal()
    nowPlayingRequested = Signal()
    queueRequested = Signal()
    audioToolsRequested = Signal()

    def __init__(self, provider: CoverProvider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(102)
        self._provider = provider
        self._track: Track | None = None
        self._duration_ms = 0
        self._muted = False
        self._volume = 85
        self._favorite = False

        outer = QHBoxLayout(self)
        outer.setContentsMargins(22, 12, 22, 14)
        outer.setSpacing(14)

        # -- esquerda: capa + título/artista -------------------------------
        left = QWidget(self)
        left.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        left.setMinimumWidth(190)
        left_layout = QHBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(12)
        self._thumb = ThumbCover(provider, 57, left)
        left_layout.addWidget(self._thumb, 0, Qt.AlignmentFlag.AlignVCenter)
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        text_col.addStretch(1)
        self._title = ElidedLabel("Escolha uma música", left, font=theme.fonts().ui_font(13.5, 600), color=theme.TEXT)
        self._artist = ElidedLabel("Sua biblioteca está esperando", left, font=theme.fonts().ui_font(11.5, 500), color=theme.MUTED)
        text_col.addWidget(self._title)
        text_col.addWidget(self._artist)
        text_col.addStretch(1)
        left_layout.addLayout(text_col, 1)
        self._favorite_button = IconButton(
            left, "heart", size=30, icon_size=17, color=theme.MUTED,
            hover_color="#FFB3A8", active_color="#FF9A8B", tooltip="Favoritar (F)",
        )
        self._favorite_button.clicked.connect(self.favoriteToggled.emit)
        left_layout.addWidget(self._favorite_button, 0, Qt.AlignmentFlag.AlignVCenter)
        outer.addWidget(left, 1)

        # -- centro: controles + progresso ---------------------------------
        center = QWidget(self)
        self._center_desired_width = 500
        self._center_min_width = 220
        self._center_width = self._center_desired_width
        center.setFixedWidth(self._center_desired_width)
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(2)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(4)
        controls.addStretch(1)
        self._shuffle = IconButton(center, "shuffle", size=34, icon_size=17, color=theme.MUTED, tooltip="Modo aleatório (S)")
        self._previous = IconButton(center, "previous", size=36, icon_size=22, color=theme.TEXT_SOFT, tooltip="Faixa anterior (Ctrl+←)")
        self._play = PlayButton(center, 50)
        self._next = IconButton(center, "next", size=36, icon_size=22, color=theme.TEXT_SOFT, tooltip="Próxima faixa (Ctrl+→)")
        self._repeat = IconButton(center, "repeat", size=34, icon_size=17, color=theme.MUTED, tooltip="Repetir: desligado")
        controls.addWidget(self._shuffle)
        controls.addWidget(self._previous)
        controls.addWidget(self._play)
        controls.addWidget(self._next)
        controls.addWidget(self._repeat)
        controls.addStretch(1)
        center_layout.addLayout(controls)

        progress = QHBoxLayout()
        progress.setContentsMargins(4, 0, 4, 0)
        progress.setSpacing(10)
        mono = theme.fonts().mono_font(11.5, 500)
        self._elapsed = QLabel("0:00", center)
        self._elapsed.setFont(mono)
        self._elapsed.setStyleSheet(f"color: {theme.MUTED};")
        self._elapsed.setFixedWidth(34)
        self._elapsed.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._seek = GrooveSlider(center, live=False, maximum=1000, track_height=4, thumb_radius=6.0, widget_height=22)
        self._total = QLabel("0:00", center)
        self._total.setFont(mono)
        self._total.setStyleSheet(f"color: {theme.MUTED};")
        self._total.setFixedWidth(34)
        self._total.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        progress.addWidget(self._elapsed)
        progress.addWidget(self._seek, 1)
        progress.addWidget(self._total)
        center_layout.addLayout(progress)
        outer.addWidget(center, 0)

        # -- direita: letra + volume ---------------------------------------
        right = QWidget(self)
        right.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        right_layout = QHBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(6)
        right_layout.addStretch(1)

        self._lyrics_button = QPushButton("  Sem letra", right)
        self._lyrics_button.setObjectName("lyricsButton")
        self._lyrics_button.setProperty("variant", "soft")
        self._lyrics_button.setProperty("synced", "false")
        self._lyrics_button.setIcon(icons.icon("lyrics", theme.MUTED, 15))
        self._lyrics_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lyrics_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._lyrics_button.setFixedHeight(34)
        self._lyrics_button.setMinimumWidth(112)
        self._lyrics_button.setToolTip("Abrir a letra da música atual")
        self._lyrics_button.clicked.connect(self.lyricsRequested.emit)
        right_layout.addWidget(self._lyrics_button)

        self._queue_button = IconButton(
            right, "queue", size=32, icon_size=17, color=theme.MUTED, tooltip="Fila de reprodução"
        )
        self._queue_button.clicked.connect(self.queueRequested.emit)
        right_layout.addWidget(self._queue_button)

        self._audio_tools_button = IconButton(
            right, "audio-lines", size=32, icon_size=17, color=theme.MUTED, tooltip="Áudio e efeitos (velocidade, loop A–B, ReplayGain)"
        )
        self._audio_tools_button.clicked.connect(self.audioToolsRequested.emit)
        right_layout.addWidget(self._audio_tools_button)

        self._mute = IconButton(right, "volume", size=32, icon_size=18, color=theme.MUTED, tooltip="Silenciar (M)")
        right_layout.addWidget(self._mute)
        self._volume_slider = GrooveSlider(right, live=True, maximum=100, track_height=4, thumb_radius=5.5, widget_height=24)
        self._volume_slider.setFixedWidth(88)
        right_layout.addWidget(self._volume_slider)
        outer.addWidget(right, 1)

        self._left = left
        self._center = center
        self._right = right
        self._update_center_width()

        # -- ligações ------------------------------------------------------
        self._play.clicked.connect(self.playPauseRequested.emit)
        self._previous.clicked.connect(self.previousRequested.emit)
        self._next.clicked.connect(self.nextRequested.emit)
        self._shuffle.clicked.connect(self.shuffleToggled.emit)
        self._repeat.clicked.connect(self.repeatRequested.emit)
        self._seek.valueChanged.connect(self._on_seek_committed)
        self._seek.scrubbing.connect(self._on_seek_scrubbing)
        self._volume_slider.valueChanged.connect(self.volumeChanged.emit)
        self._mute.clicked.connect(self.muteToggled.emit)
        self._lyrics_button.clicked.connect(self.lyricsRequested.emit)
        self._thumb.clicked.connect(self._request_now_playing)
        self._title.clicked.connect(self._request_now_playing)

        self._apply_enabled(False)
        self.set_volume(85)
        self.set_repeat("off")

    # -- atualização de estado --------------------------------------------
    def apply_appearance(self) -> None:
        self._title.set_color(theme.TEXT)
        self._artist.set_color(theme.MUTED)
        self._update_volume_icon()
        self.update()

    def _update_center_width(self) -> None:
        """Encolhe a coluna central em janelas estreitas/escaladas para não sobrepor os lados."""
        if not hasattr(self, "_center"):
            return
        layout = self.layout()
        if layout is None:
            return
        margins = layout.contentsMargins()
        spacing = layout.spacing()
        available = self.width() - margins.left() - margins.right() - spacing * 2
        left_min = max(self._left.minimumWidth(), self._left.minimumSizeHint().width())
        right_min = max(self._right.minimumWidth(), self._right.minimumSizeHint().width())
        width = max(self._center_min_width, available - left_min - right_min)
        width = min(self._center_desired_width, width)
        if width == self._center_width:
            return
        self._center_width = width
        self._center.setFixedWidth(width)
        layout.activate()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_center_width()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._update_center_width()

    def _request_now_playing(self) -> None:
        if self._track is not None:
            self.nowPlayingRequested.emit()

    def _apply_enabled(self, enabled: bool) -> None:
        for widget in (self._play, self._previous, self._next, self._seek, self._lyrics_button, self._shuffle, self._repeat):
            widget.setEnabled(enabled)
        self._favorite_button.setEnabled(enabled)
        if not enabled:
            self.set_favorite(False)
            self._mute.setEnabled(True)
            self._mute.set_icon_name("volume")
            self._volume_slider.setEnabled(True)

    def set_track(self, track: Track | None) -> None:
        self._track = track
        self._thumb.set_track(track)
        if track is None:
            self._title.setText("Escolha uma música")
            self._artist.setText("Sua biblioteca está esperando")
            self._title.setCursor(Qt.CursorShape.ArrowCursor)
            self._duration_ms = 0
            self._seek.set_maximum(1000)
            self._seek.set_value(0)
            self._elapsed.setText("0:00")
            self._total.setText("0:00")
            self._play.set_playing(False)
            self._apply_enabled(False)
            return
        self._title.setText(track.title)
        self._title.setCursor(Qt.CursorShape.PointingHandCursor)
        self._title.setToolTip(f"{track.title} — Abrir Tocando agora")
        self._artist.setText(track.artist or "Artista desconhecido")
        self._duration_ms = max(0, track.duration_ms)
        self._seek.set_maximum(max(1, self._duration_ms or 1000))
        self._seek.set_value(0)
        self._elapsed.setText("0:00")
        self._total.setText(format_time(self._duration_ms) if self._duration_ms else "0:00")
        self._apply_enabled(True)

    def set_playing(self, playing: bool) -> None:
        self._play.set_playing(playing)

    def set_duration(self, duration_ms: int) -> None:
        duration_ms = max(0, int(duration_ms))
        if duration_ms <= 0:
            return
        self._duration_ms = duration_ms
        self._seek.set_maximum(duration_ms)
        self._total.setText(format_time(duration_ms))

    def set_position(self, position_ms: int) -> None:
        if self._seek.is_dragging():
            return
        self._seek.set_value(position_ms)
        self._elapsed.setText(format_time(position_ms))

    def _on_seek_scrubbing(self, value_ms: int) -> None:
        self._elapsed.setText(format_time(value_ms))

    def _on_seek_committed(self, value_ms: int) -> None:
        if self._track is not None:
            self._elapsed.setText(format_time(value_ms))
            self.seekRequested.emit(int(value_ms))

    def set_volume(self, percent: int) -> None:
        self._volume = max(0, min(100, int(percent)))
        if not self._muted:
            self._volume_slider.set_value(self._volume)
        self._update_volume_icon()

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        if not self._muted:
            self._volume_slider.set_value(self._volume)
        self._update_volume_icon()

    def is_muted(self) -> bool:
        return self._muted

    def _update_volume_icon(self) -> None:
        if self._muted or self._volume == 0:
            name = "volume-mute"
        elif self._volume < 50:
            name = "volume-low"
        else:
            name = "volume"
        self._mute.set_icon_name(name)
        self._mute.setToolTip("Reativar som (M)" if self._muted else "Silenciar (M)")

    def set_shuffle(self, enabled: bool) -> None:
        self._shuffle.set_active(enabled)
        self._shuffle.setToolTip("Modo aleatório ligado (S)" if enabled else "Modo aleatório (S)")

    def set_repeat(self, mode: str) -> None:
        if mode == "one":
            self._repeat.set_icon_name("repeat-one")
            self._repeat.set_active(True)
            self._repeat.setToolTip("Repetir: uma música (R)")
        elif mode == "all":
            self._repeat.set_icon_name("repeat")
            self._repeat.set_active(True)
            self._repeat.setToolTip("Repetir: toda a fila (R)")
        else:
            self._repeat.set_icon_name("repeat")
            self._repeat.set_active(False)
            self._repeat.setToolTip("Repetir: desligado (R)")

    def set_favorite(self, favorite: bool) -> None:
        self._favorite = bool(favorite)
        self._favorite_button.set_active(self._favorite)
        self._favorite_button.set_icon_name("heart-filled" if self._favorite else "heart")
        self._favorite_button.setToolTip("Remover das favoritas (F)" if self._favorite else "Favoritar (F)")

    def set_lyrics_state(self, kind: str) -> None:
        """``synced`` (LRC sincronizada), ``plain`` (sem sincronia) ou ``none``."""
        if kind == "synced":
            self._lyrics_button.setText("  Letra LRC")
            self._lyrics_button.setIcon(icons.icon("lyrics", theme.MINT, 15))
            self._lyrics_button.setProperty("synced", "true")
            self._lyrics_button.setToolTip("Letra sincronizada — abrir o painel de letras")
        elif kind == "plain":
            self._lyrics_button.setText("  Letra")
            self._lyrics_button.setIcon(icons.icon("lyrics", theme.TEXT_SOFT, 15))
            self._lyrics_button.setProperty("synced", "false")
            self._lyrics_button.setToolTip("Letra sem sincronia — abrir o painel de letras (Ctrl+L para associar um .lrc)")
        else:
            self._lyrics_button.setText("  Sem letra")
            self._lyrics_button.setIcon(icons.icon("lyrics", theme.MUTED, 15))
            self._lyrics_button.setProperty("synced", "false")
            self._lyrics_button.setToolTip("Esta música ainda não tem letra — clique para associar um .lrc")
        theme.repolish(self._lyrics_button)

    # -- pintura -----------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        gradient = QLinearGradient(0, 0, 0, self.height())
        if theme.SIDEBAR == "#0B1220":
            gradient.setColorAt(0.0, QColor("#0D1627"))
            gradient.setColorAt(1.0, QColor("#0A111F"))
        else:
            base = QColor(theme.SIDEBAR)
            gradient.setColorAt(0.0, base.lighter(108))
            gradient.setColorAt(1.0, base.darker(108))
        painter.fillRect(rect, gradient)
        border = QColor(theme.BORDER)
        border.setAlpha(230)
        painter.setPen(QPen(border, 1.0))
        painter.drawLine(0, 0, self.width(), 0)
        # Fio de destaque bem discreto no topo, só na área central.
        line = QLinearGradient(0, 0, self.width(), 0)
        accent = QColor(theme.ACCENT)
        accent.setAlpha(0)
        line.setColorAt(0.0, accent)
        accent.setAlpha(42)
        line.setColorAt(0.5, accent)
        accent.setAlpha(0)
        line.setColorAt(1.0, accent)
        painter.setPen(QPen(line, 1.0))
        painter.drawLine(0, 1, self.width(), 1)
        painter.end()
