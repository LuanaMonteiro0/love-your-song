"""Tela "Tocando agora": capa grande, informações e o painel de letras."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.library import Track
from ..core.lrc import Lyrics
from ..core.util import format_time
from . import icons, theme
from .cover import CoverProvider, draw_cover
from .lyrics_view import LyricsView
from .widgets import ElidedLabel, IconButton


class CoverArt(QWidget):
    """Capa quadrada grande, com cantos arredondados e sombra suave."""

    def __init__(self, provider: CoverProvider, size: int = 320, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._provider = provider
        self._pixmap = None
        self._track: Track | None = None
        self._requested_size = int(size)
        self._cover_size = int(size) - 16
        self.setFixedSize(size, size)

    def set_track(self, track: Track | None) -> None:
        self._track = track
        self._pixmap = self._provider.cover(track, self._cover_size) if track is not None else None
        self.update()

    def set_size(self, size: int) -> None:
        """Redimensiona a capa para caber em janelas mais baixas."""
        size = max(140, min(320, int(size)))
        if size == self._requested_size:
            return
        self._requested_size = size
        self._cover_size = size - 16
        self.setFixedSize(size, size)
        if self._track is not None:
            self._pixmap = self._provider.cover(self._track, self._cover_size)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = QRectF(10, 6, self._cover_size, self._cover_size)
        if self._pixmap is not None:
            draw_cover(painter, rect, self._pixmap, radius=24.0, shadow=True, border=True)
        else:
            painter.setPen(QPen(QColor(theme.BORDER_STRONG), 1.0))
            painter.setBrush(QColor("#101A2B"))
            painter.drawRoundedRect(rect, 24, 24)
            pixmap = icons.pixmap("music", theme.FAINT, 56)
            painter.drawPixmap(
                QRectF(rect.center().x() - 28, rect.center().y() - 28, 56, 56), pixmap, QRectF(pixmap.rect())
            )
        painter.end()


class StatusPill(QLabel):
    """Selinho de estado da letra: sincronizada, sem sincronia ou ausente."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_state("SEM LETRA", "none")

    def set_state(self, text: str, kind: str) -> None:
        palette = {
            "synced": (theme.MINT_SOFT, "rgba(90, 216, 181, 0.13)", "rgba(90, 216, 181, 0.40)"),
            "plain": (theme.TEXT_SOFT, "rgba(201, 210, 227, 0.08)", "rgba(201, 210, 227, 0.22)"),
            "none": (theme.MUTED, "rgba(138, 153, 179, 0.09)", "rgba(138, 153, 179, 0.20)"),
        }[kind]
        foreground, background, border = palette
        self.setText(text)
        self.setStyleSheet(
            f"QLabel {{ color: {foreground}; background-color: {background}; border: 1px solid {border};"
            f" border-radius: 10px; padding: 3px 10px; font-size: 10px; font-weight: 700; }}"
        )


class OffsetControl(QWidget):
    """Ajuste fino do tempo da letra: − atrasa, + adianta (passos de 0,1 s)."""

    stepRequested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        minus = IconButton(self, "minus", size=28, icon_size=14, color=theme.MUTED, tooltip="Atrasar a letra em 0,1 s")
        plus = IconButton(self, "plus", size=28, icon_size=14, color=theme.MUTED, tooltip="Adiantar a letra em 0,1 s")
        minus.clicked.connect(lambda: self.stepRequested.emit(-100))
        plus.clicked.connect(lambda: self.stepRequested.emit(100))
        self._label = QLabel("0,0 s")
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._label.setFixedWidth(54)
        layout.addWidget(minus)
        layout.addWidget(self._label)
        layout.addWidget(plus)
        self.set_offset(0)

    def set_offset(self, offset_ms: int) -> None:
        seconds = offset_ms / 1000.0
        if abs(seconds) < 0.001:
            text = "0,0 s"
            color = theme.TEXT_SOFT
        elif seconds > 0:
            text = f"+{seconds:.1f} s".replace(".", ",")
            color = theme.ACCENT_HOVER
        else:
            text = f"−{abs(seconds):.1f} s".replace(".", ",")
            color = theme.ACCENT_HOVER
        self._label.setText(text)
        self._label.setStyleSheet(
            f"color: {color}; font-family: '{theme.fonts().mono}'; font-size: 11px; font-weight: 600;"
        )
        self._label.setToolTip(
            "A letra está adiantada em relação ao áudio." if offset_ms > 0
            else "A letra está atrasada em relação ao áudio." if offset_ms < 0
            else "Letra alinhada com o áudio."
        )


class LyricsArt(QWidget):
    """Ilustração do estado vazio de letras: uma página de letras com um selo musical."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(132, 126)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        center = QPointF(66, 62)

        accent = QColor(theme.ACCENT)
        glow = QRadialGradient(center, 62)
        glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 44))
        glow.setColorAt(0.65, QColor(accent.red(), accent.green(), accent.blue(), 12))
        glow.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(center, 62, 62)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 16), 1.0))
        painter.drawEllipse(center, 50, 50)
        painter.setPen(QPen(QColor(255, 255, 255, 11), 1.0))
        painter.drawEllipse(center, 59, 59)

        # Folha de letras levemente inclinada.
        painter.save()
        painter.translate(64, 62)
        painter.rotate(-6)
        page = QRectF(-27, -35, 54, 70)
        painter.setPen(QPen(QColor("#3A5378"), 1.2))
        painter.setBrush(QColor("#15233A"))
        painter.drawRoundedRect(page, 8, 8)

        line_specs = ((18.0, theme.ACCENT, 3.2), (24.0, "#C9D2E3", 3.0), (19.0, "#C9D2E3", 3.0),
                      (22.0, "#8A99B3", 3.0), (13.0, "#8A99B3", 3.0))
        y = -19.0
        for width, color, height in line_specs:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(QRectF(-17, y, width, height), height / 2, height / 2)
            y += 10.5
        painter.restore()

        # Selo redondo com a nota musical.
        badge_center = QPointF(99, 92)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 60))
        painter.drawEllipse(QPointF(badge_center.x(), badge_center.y() + 3), 20, 20)
        gradient = QLinearGradient(badge_center.x() - 18, badge_center.y() - 18, badge_center.x() + 18, badge_center.y() + 18)
        gradient.setColorAt(0.0, QColor(theme.ACCENT_HOVER))
        gradient.setColorAt(1.0, QColor(theme.ACCENT_DEEP))
        painter.setBrush(gradient)
        painter.drawEllipse(badge_center, 18, 18)
        note = icons.pixmap("music", theme.ACCENT_INK, 19)
        painter.drawPixmap(QRectF(badge_center.x() - 9.5, badge_center.y() - 9.5, 19, 19), note, QRectF(note.rect()))

        # Brilho de vidro no selo.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 70), 1.0))
        painter.drawEllipse(badge_center, 17.5, 17.5)
        painter.end()


class EmptyLyrics(QWidget):
    associateRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 10, 24, 24)
        layout.setSpacing(6)
        layout.addStretch(1)
        art = LyricsArt(self)
        layout.addWidget(art, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(12)
        title = QLabel("Essa música ainda não tem letra", self)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setWordWrap(True)
        title.setFont(theme.fonts().display_font(20, 700))
        title.setStyleSheet(f"color: {theme.TEXT};")
        layout.addWidget(title)
        subtitle = QLabel(
            "Coloque um arquivo .lrc com o mesmo nome do áudio na mesma pasta,\n"
            "ou associe um arquivo .lrc do seu computador.",
            self,
        )
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setWordWrap(True)
        subtitle.setFont(theme.fonts().ui_font(12.5, 400))
        subtitle.setStyleSheet(f"color: {theme.MUTED}; line-height: 150%;")
        layout.addWidget(subtitle)
        layout.addSpacing(16)
        self._button = QPushButton("  Associar arquivo .lrc", self)
        self._button.setProperty("variant", "primary")
        self._button.setIcon(icons.icon("link", theme.ACCENT_INK, 15))
        self._button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._button.setFixedHeight(38)
        self._button.clicked.connect(self.associateRequested.emit)
        layout.addWidget(self._button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(2)

    def apply_appearance(self) -> None:
        self._button.setIcon(icons.icon("link", theme.ACCENT_INK, 15))
        self.update()


class EmptyTrackPage(QWidget):
    """Estado inicial: nenhuma música escolhida ainda."""

    openLibraryRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(8)
        layout.addStretch(2)

        from .logo import render_logo_pixmap

        logo = QLabel(self)
        logo.setPixmap(render_logo_pixmap(92))
        logo.setFixedSize(92, 92)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(logo, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(14)

        title = QLabel("Nada tocando ainda", self)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setWordWrap(True)
        title.setFont(theme.fonts().display_font(26, 700))
        title.setStyleSheet(f"color: {theme.TEXT};")
        layout.addWidget(title)

        subtitle = QLabel("Escolha uma música na biblioteca para começar.\nA letra aparece aqui, verso por verso.", self)
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setWordWrap(True)
        subtitle.setFont(theme.fonts().ui_font(13, 400))
        subtitle.setStyleSheet(f"color: {theme.MUTED};")
        layout.addWidget(subtitle)
        layout.addSpacing(18)

        self._button = QPushButton("  Abrir biblioteca", self)
        self._button.setProperty("variant", "primary")
        self._button.setIcon(icons.icon("library", theme.ACCENT_INK, 16))
        self._button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._button.setFixedHeight(40)
        self._button.clicked.connect(self.openLibraryRequested.emit)
        layout.addWidget(self._button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(3)

    def apply_appearance(self) -> None:
        self._button.setIcon(icons.icon("library", theme.ACCENT_INK, 16))
        self.update()


class NowPlayingPage(QWidget):
    associateRequested = Signal()
    removeLyricsRequested = Signal()
    favoriteToggled = Signal()
    addToPlaylistRequested = Signal(QPoint)
    editMetadataRequested = Signal()
    tagsMenuRequested = Signal(QPoint)
    offsetStepRequested = Signal(int)
    lineActivated = Signal(int)
    openLibraryRequested = Signal()
    openLocationRequested = Signal()
    copyLocationRequested = Signal()
    locationMenuRequested = Signal(QPoint)
    stageModeToggled = Signal(bool)
    sleepTimerRequested = Signal()
    shareLyricRequested = Signal()
    handsFreeToggled = Signal()

    def __init__(self, provider: CoverProvider, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._provider = provider
        self._track: Track | None = None
        self._duration_ms = 0
        self._offset_ms = 0
        self._tag_names: list[str] = []
        self._tag_items: list[tuple[str, str]] = []
        self._stage_mode = False
        self._hands_free = False
        self._sleep_active = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._stack = QStackedWidget(self)
        self._stack.setObjectName("nowStack")
        self._stack.setStyleSheet("QStackedWidget#nowStack { background: transparent; border: none; }")
        outer.addWidget(self._stack)

        self._empty_track = EmptyTrackPage(self)
        self._empty_track.openLibraryRequested.connect(self.openLibraryRequested.emit)
        self._stack.addWidget(self._empty_track)

        content = QWidget(self)
        content.setObjectName("nowContent")
        content.setStyleSheet("QWidget#nowContent { background: transparent; }")
        self._content = content
        self._stack.addWidget(content)
        layout = QHBoxLayout(content)
        layout.setContentsMargins(42, 26, 34, 18)
        layout.setSpacing(34)

        # -- coluna esquerda: capa + informações ---------------------------
        left = QWidget(content)
        left.setFixedWidth(320)
        self._left = left
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        self._cover = CoverArt(provider, 320, left)
        left_layout.addWidget(self._cover)
        left_layout.addSpacing(14)

        self._title_label = QLabel("", left)
        self._title_label.setWordWrap(True)
        self._title_label.setFont(theme.fonts().display_font(25, 700))
        self._title_label.setStyleSheet(f"color: {theme.TEXT};")
        self._title_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        left_layout.addWidget(self._title_label)
        left_layout.addSpacing(6)

        self._artist_label = ElidedLabel("", left, font=theme.fonts().ui_font(15, 600), color="#FFCF8B")
        left_layout.addWidget(self._artist_label)
        left_layout.addSpacing(4)

        self._album_label = ElidedLabel("", left, font=theme.fonts().ui_font(12.5, 500), color=theme.MUTED)
        left_layout.addWidget(self._album_label)
        left_layout.addSpacing(14)

        chips = QHBoxLayout()
        chips.setContentsMargins(0, 0, 0, 0)
        chips.setSpacing(8)
        self._format_pill = QLabel("", left)
        self._format_pill.setFont(theme.fonts().ui_font(10.5, 600))
        self._format_pill.setStyleSheet(
            f"color: {theme.TEXT_SOFT}; background-color: rgba(23, 36, 58, 0.9);"
            f" border: 1px solid {theme.BORDER_STRONG}; border-radius: 10px; padding: 4px 10px;"
        )
        chips.addWidget(self._format_pill)
        chips.addStretch(1)
        self._tags_button = QPushButton("  Tags", left)
        self._tags_button.setObjectName("nowTagsButton")
        self._tags_button.setProperty("variant", "soft")
        self._tags_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tags_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._tags_button.setFixedHeight(36)
        self._tags_button.setIcon(icons.icon("tag", theme.TEXT_SOFT, 13))
        self._tags_button.setToolTip("Associar ou remover tags desta música")
        self._tags_button.clicked.connect(self._emit_tags_menu)
        chips.addWidget(self._tags_button)
        left_layout.addLayout(chips)

        self._tags_row = QWidget(left)
        self._tags_row.setObjectName("nowTagsRow")
        self._tags_row.setStyleSheet("QWidget#nowTagsRow { background: transparent; }")
        self._tags_layout = QHBoxLayout(self._tags_row)
        self._tags_layout.setContentsMargins(0, 8, 0, 0)
        self._tags_layout.setSpacing(6)
        self._tags_row.setVisible(False)
        left_layout.addWidget(self._tags_row)
        left_layout.addSpacing(12)

        track_actions = QHBoxLayout()
        track_actions.setContentsMargins(0, 0, 0, 0)
        track_actions.setSpacing(8)
        self._fav_button = QPushButton("  Favoritar", left)
        self._fav_button.setProperty("variant", "favorite")
        self._fav_button.setCheckable(True)
        self._fav_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._fav_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._fav_button.setFixedHeight(38)
        self._fav_button.setIcon(icons.icon("heart", theme.TEXT_SOFT, 15))
        self._fav_button.setToolTip("Marcar como favorita (F)")
        self._fav_button.clicked.connect(self.favoriteToggled.emit)
        track_actions.addWidget(self._fav_button)

        self._playlist_button = QPushButton("  Adicionar à playlist", left)
        self._playlist_button.setProperty("variant", "soft")
        self._playlist_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._playlist_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._playlist_button.setFixedHeight(38)
        self._playlist_button.setIcon(icons.icon("playlist", theme.TEXT_SOFT, 15))
        self._playlist_button.setToolTip("Adicionar a música atual a uma playlist")
        self._playlist_button.clicked.connect(self._emit_add_to_playlist)
        track_actions.addWidget(self._playlist_button)
        track_actions.addStretch(1)
        left_layout.addLayout(track_actions)
        left_layout.addSpacing(8)

        self._edit_metadata_button = QPushButton("  Editar metadados", left)
        self._edit_metadata_button.setObjectName("nowEditMetadataButton")
        self._edit_metadata_button.setProperty("variant", "location")
        self._edit_metadata_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._edit_metadata_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._edit_metadata_button.setFixedHeight(34)
        self._edit_metadata_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._edit_metadata_button.setIcon(icons.icon("edit", theme.TEXT_SOFT, 13))
        self._edit_metadata_button.setToolTip("Editar título, artista, álbum e número da faixa")
        self._edit_metadata_button.clicked.connect(self.editMetadataRequested.emit)
        left_layout.addWidget(self._edit_metadata_button)
        left_layout.addSpacing(8)

        location_actions = QHBoxLayout()
        location_actions.setContentsMargins(0, 0, 0, 0)
        location_actions.setSpacing(8)
        self._open_location_button = QPushButton("  Abrir local do arquivo", left)
        self._open_location_button.setProperty("variant", "location")
        self._open_location_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._open_location_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._open_location_button.setFixedHeight(34)
        self._open_location_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._open_location_button.setIcon(icons.icon("folder", theme.TEXT_SOFT, 13))
        self._open_location_button.clicked.connect(self.openLocationRequested.emit)
        location_actions.addWidget(self._open_location_button)
        self._copy_location_button = QPushButton("  Copiar local do arquivo", left)
        self._copy_location_button.setProperty("variant", "location")
        self._copy_location_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy_location_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._copy_location_button.setFixedHeight(34)
        self._copy_location_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._copy_location_button.setIcon(icons.icon("copy", theme.TEXT_SOFT, 13))
        self._copy_location_button.clicked.connect(self.copyLocationRequested.emit)
        location_actions.addWidget(self._copy_location_button)
        left_layout.addLayout(location_actions)
        left_layout.addStretch(1)

        layout.addWidget(left, 0, Qt.AlignmentFlag.AlignTop)

        for widget in (
            self,
            self._content,
            left,
            self._cover,
            self._title_label,
            self._artist_label,
            self._album_label,
            self._format_pill,
        ):
            self._bind_location_context(widget)

        # -- coluna direita: painel de letras ------------------------------
        self._lyrics_card = QFrame(content)
        self._lyrics_card.setObjectName("lyricsPanel")
        self._lyrics_card.setStyleSheet(
            "QFrame#lyricsPanel { background-color: rgba(8, 14, 26, 0.58); border: 1px solid rgba(255, 255, 255, 0.07);"
            " border-radius: 24px; }"
        )
        card_layout = QVBoxLayout(self._lyrics_card)
        card_layout.setContentsMargins(20, 16, 18, 12)
        card_layout.setSpacing(4)

        header = QHBoxLayout()
        header.setContentsMargins(6, 0, 2, 0)
        header.setSpacing(8)

        eyebrow = QLabel("LETRA", self._lyrics_card)
        eyebrow_font: QFont = theme.fonts().ui_font(11, 700)
        eyebrow_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.6)
        eyebrow.setFont(eyebrow_font)
        eyebrow.setStyleSheet(f"color: {theme.MUTED};")
        header.addWidget(eyebrow)

        self._status_pill = StatusPill(self._lyrics_card)
        header.addWidget(self._status_pill)
        header.addStretch(1)

        self._offset_control = OffsetControl(self._lyrics_card)
        self._offset_control.stepRequested.connect(self.offsetStepRequested.emit)
        header.addWidget(self._offset_control)

        self._associate_button = QPushButton("  Associar .lrc", self._lyrics_card)
        self._associate_button.setProperty("variant", "soft")
        self._associate_button.setIcon(icons.icon("link", theme.TEXT_SOFT, 14))
        self._associate_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._associate_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._associate_button.setToolTip("Escolher um arquivo .lrc para esta música (Ctrl+L)")
        self._associate_button.clicked.connect(self.associateRequested.emit)
        header.addWidget(self._associate_button)

        self._remove_button = IconButton(
            self._lyrics_card, "x", size=30, icon_size=15, color=theme.MUTED, tooltip="Desvincular letra desta música"
        )
        self._remove_button.clicked.connect(self.removeLyricsRequested.emit)
        self._remove_button.setVisible(False)
        header.addWidget(self._remove_button)

        self._poster_button = IconButton(
            self._lyrics_card, "image", size=30, icon_size=15, color=theme.MUTED,
            tooltip="Compartilhar trecho da letra como imagem",
        )
        self._poster_button.clicked.connect(self.shareLyricRequested.emit)
        self._poster_button.setVisible(False)
        header.addWidget(self._poster_button)

        self._sleep_button = IconButton(
            self._lyrics_card, "clock", size=30, icon_size=15, color=theme.MUTED,
            tooltip="Timer para dormir",
        )
        self._sleep_button.clicked.connect(self.sleepTimerRequested.emit)
        header.addWidget(self._sleep_button)

        self._handsfree_button = IconButton(
            self._lyrics_card, "sun", size=30, icon_size=15, color=theme.MUTED,
            tooltip="Modo handsfree (manter tela acesa)",
        )
        self._handsfree_button.clicked.connect(self.handsFreeToggled.emit)
        header.addWidget(self._handsfree_button)

        self._stage_button = IconButton(
            self._lyrics_card, "expand", size=30, icon_size=15, color=theme.MUTED,
            tooltip="Modo palco (expandir letra em tela cheia)",
        )
        self._stage_button.clicked.connect(lambda: self.set_stage_mode(not self._stage_mode, emit=True))
        header.addWidget(self._stage_button)

        card_layout.addLayout(header)
        card_layout.addSpacing(2)

        self._lyrics_stack = QStackedWidget(self._lyrics_card)
        self._lyrics_stack.setObjectName("lyricsStack")
        self._lyrics_stack.setStyleSheet("QStackedWidget#lyricsStack { background: transparent; border: none; }")
        self._lyrics_view = LyricsView(self._lyrics_stack)
        self._lyrics_view.lineActivated.connect(self.lineActivated.emit)
        self._empty_lyrics = EmptyLyrics(self._lyrics_stack)
        self._empty_lyrics.associateRequested.connect(self.associateRequested.emit)
        self._lyrics_stack.addWidget(self._lyrics_view)
        self._lyrics_stack.addWidget(self._empty_lyrics)
        card_layout.addWidget(self._lyrics_stack, 1)

        layout.addWidget(self._lyrics_card, 1)
        self._stack.setCurrentWidget(self._empty_track)
        self.apply_appearance()

    def apply_appearance(self, settings: dict | None = None) -> None:
        """Aplica cores/tamanhos das letras sem recriar a tela Tocando agora."""
        active = settings or theme.appearance()
        panel = QColor(active.get("lyrics_panel_color", "#080E1A"))
        try:
            opacity = max(0, min(100, int(active.get("lyrics_panel_opacity", 58)))) / 100.0
        except (TypeError, ValueError):
            opacity = 0.58
        self._lyrics_card.setStyleSheet(
            f"QFrame#lyricsPanel {{ background-color: rgba({panel.red()}, {panel.green()}, {panel.blue()}, {opacity:.3f});"
            " border: 1px solid rgba(255, 255, 255, 0.07); border-radius: 24px; }"
        )
        self._artist_label.set_color(theme.ACCENT_HOVER)
        self._title_label.setStyleSheet(f"color: {theme.TEXT};")
        self._tags_button.setIcon(icons.icon("tag", theme.TEXT_SOFT, 13))
        self._edit_metadata_button.setIcon(icons.icon("edit", theme.TEXT_SOFT, 13))
        self._rebuild_tag_pills()
        self._empty_track.apply_appearance()
        self._empty_lyrics.apply_appearance()
        self._offset_control.set_offset(self._offset_ms)
        self._lyrics_view.refresh_appearance()
        self.update()

    def _emit_add_to_playlist(self) -> None:
        pos = self._playlist_button.mapToGlobal(QPoint(0, self._playlist_button.height() + 4))
        self.addToPlaylistRequested.emit(pos)

    def _emit_tags_menu(self) -> None:
        pos = self._tags_button.mapToGlobal(QPoint(0, self._tags_button.height() + 4))
        self.tagsMenuRequested.emit(pos)

    def tag_names(self) -> list[str]:
        return list(self._tag_names)

    def set_tags(self, items: list) -> None:
        normalized: list[tuple[str, str]] = []
        for item in items:
            if isinstance(item, dict):
                name = str(item.get("name", "") or "").strip()
                color = str(item.get("color", "") or "").strip().upper()
            elif isinstance(item, (tuple, list)) and len(item) >= 2:
                name = str(item[0] or "").strip()
                color = str(item[1] or "").strip().upper()
            else:
                name = str(item or "").strip()
                color = ""
            if name:
                normalized.append((name, color))
        self._tag_items = normalized
        self._tag_names = [name for name, _color in normalized]
        self._rebuild_tag_pills()

    def _rebuild_tag_pills(self) -> None:
        while self._tags_layout.count():
            item = self._tags_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        if not self._tag_items:
            self._tags_row.setVisible(False)
            self._tags_button.setToolTip("Associar ou remover tags desta música")
            return
        max_shown = 3
        visible = self._tag_items[:max_shown]
        overflow = len(self._tag_items) - len(visible)
        full_tip = "Tags: " + ", ".join(self._tag_names)
        for name, custom_color in visible:
            base_hex = custom_color or theme.ACCENT
            base = QColor(base_hex)
            bg = theme.hex_to_rgba(base_hex, 0.14)
            border = theme.hex_to_rgba(base_hex, 0.42)
            fg = base.lighter(118).name().upper() if custom_color else theme.ACCENT_HOVER
            pill = QLabel(name, self._tags_row)
            pill.setFont(theme.fonts().ui_font(10, 600))
            pill.setToolTip(full_tip)
            pill.setStyleSheet(
                f"QLabel {{ color: {fg}; background-color: {bg};"
                f" border: 1px solid {border}; border-radius: 9px; padding: 2px 8px; }}"
            )
            self._tags_layout.addWidget(pill)
        if overflow > 0:
            bg = theme.accent_rgba(0.14)
            border = theme.accent_rgba(0.40)
            fg = theme.ACCENT_HOVER
            more = QLabel(f"+{overflow}", self._tags_row)
            more.setFont(theme.fonts().ui_font(10, 600))
            more.setToolTip(full_tip)
            more.setStyleSheet(
                f"QLabel {{ color: {fg}; background-color: {bg};"
                f" border: 1px solid {border}; border-radius: 9px; padding: 2px 7px; }}"
            )
            self._tags_layout.addWidget(more)
        self._tags_layout.addStretch(1)
        self._tags_row.setToolTip(full_tip)
        self._tags_row.setVisible(True)
        self._tags_button.setToolTip(f"{full_tip}\nClique para editar as tags")

    def _bind_location_context(self, widget: QWidget) -> None:
        widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        widget.customContextMenuRequested.connect(
            lambda pos, source=widget: self._request_location_menu(source.mapToGlobal(pos))
        )

    def _request_location_menu(self, global_pos: QPoint) -> None:
        if self._track is not None:
            self.locationMenuRequested.emit(global_pos)

    # -- API ---------------------------------------------------------------
    @property
    def lyrics_view(self) -> LyricsView:
        return self._lyrics_view

    @property
    def empty_lyrics(self) -> EmptyLyrics:
        return self._empty_lyrics

    def set_track(self, track: Track | None) -> None:
        self._track = track
        if track is None:
            self._stack.setCurrentWidget(self._empty_track)
            self._cover.set_track(None)
            self.set_tags([])
            return
        self._cover.set_track(track)
        self._title_label.setText(track.title)
        self._title_label.setToolTip(track.title)
        self._artist_label.setText(track.artist or "Artista desconhecido")
        album_text = track.album or "Álbum não informado"
        self._album_label.setText(album_text)
        self._format_pill.setText(track.format_label)
        self._format_pill.setVisible(bool(track.format_label))
        self._open_location_button.setToolTip(
            f"Abrir o local do arquivo e selecioná-lo no Explorador:\n{track.path}"
        )
        self._copy_location_button.setToolTip(
            f"Copiar o caminho completo do arquivo:\n{track.path}"
        )
        self._fav_button.blockSignals(True)
        self._fav_button.setChecked(False)
        self._fav_button.setText("  Favoritar")
        self._fav_button.setIcon(icons.icon("heart", theme.TEXT_SOFT, 15))
        self._fav_button.blockSignals(False)
        self._stack.setCurrentWidget(self._content)
        self._fit_cover()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_cover()

    def _fit_cover(self) -> None:
        """Encolhe a capa em janelas baixas para não espremer os textos e botões."""
        if not hasattr(self, "_cover") or not hasattr(self, "_left"):
            return
        content_height = self._content.height()
        if content_height < 200:
            content_height = self.height()
        if content_height < 200:
            self._cover.set_size(320)
            return
        margins = self._content.layout().contentsMargins()
        available = content_height - margins.top() - margins.bottom()
        non_cover = max(0, self._left.minimumSizeHint().height() - self._cover.height())
        target = max(140, min(320, available - non_cover))
        self._cover.set_size(target)

    def set_favorite(self, favorite: bool) -> None:
        self._fav_button.blockSignals(True)
        self._fav_button.setChecked(favorite)
        self._fav_button.setText("  Favorita" if favorite else "  Favoritar")
        self._fav_button.setIcon(
            icons.icon("heart-filled" if favorite else "heart", "#FF9A8B" if favorite else theme.TEXT_SOFT, 15)
        )
        self._fav_button.blockSignals(False)

    def set_duration(self, duration_ms: int) -> None:
        self._duration_ms = max(0, int(duration_ms))
        self._lyrics_view.set_duration(self._duration_ms)

    def set_lyrics(self, lyrics: Lyrics | None, *, offset_ms: int = 0, can_remove: bool = True) -> None:
        self._offset_ms = int(offset_ms)
        has_lyrics = bool(lyrics is not None and lyrics.lines)
        if not has_lyrics:
            self._status_pill.set_state("SEM LETRA", "none")
            self._offset_control.setVisible(False)
            self._remove_button.setVisible(False)
            self._poster_button.setVisible(False)
            self._lyrics_stack.setCurrentWidget(self._empty_lyrics)
            self._lyrics_view.set_lyrics(None, duration_ms=self._duration_ms, offset_ms=offset_ms)
            return
        synced = bool(lyrics.synced and lyrics.timed_count > 0)
        if synced:
            self._status_pill.set_state("SINCRONIZADA", "synced")
        else:
            self._status_pill.set_state("SEM SINCRONIA", "plain")
        self._offset_control.setVisible(synced)
        self._offset_control.set_offset(self._offset_ms)
        self._remove_button.setVisible(bool(can_remove))
        self._poster_button.setVisible(True)
        self._lyrics_stack.setCurrentWidget(self._lyrics_view)
        self._lyrics_view.set_lyrics(lyrics, duration_ms=self._duration_ms, offset_ms=self._offset_ms)

    def is_stage_mode(self) -> bool:
        return self._stage_mode

    def set_stage_mode(self, enabled: bool, *, emit: bool = False) -> None:
        enabled = bool(enabled)
        if enabled == self._stage_mode:
            return
        self._stage_mode = enabled
        self._left.setVisible(not enabled)
        self._stage_button.set_icon_name("minimize" if enabled else "expand")
        self._stage_button.set_active(enabled)
        self._stage_button.setToolTip(
            "Sair do modo palco (Esc)" if enabled else "Modo palco (expandir letra em tela cheia)"
        )
        if emit:
            self.stageModeToggled.emit(enabled)

    def set_hands_free(self, enabled: bool) -> None:
        self._hands_free = bool(enabled)
        self._handsfree_button.set_active(self._hands_free)
        self._handsfree_button.setToolTip(
            "Modo handsfree ativo — tela sempre acesa"
            if self._hands_free
            else "Modo handsfree (manter tela acesa)"
        )

    def set_sleep_timer_state(self, active: bool, tooltip: str = "") -> None:
        self._sleep_active = bool(active)
        self._sleep_button.set_active(self._sleep_active)
        self._sleep_button.setToolTip(tooltip or ("Timer para dormir ativo" if active else "Timer para dormir"))

    def set_offset_ms(self, offset_ms: int) -> None:
        self._offset_ms = int(offset_ms)
        self._offset_control.set_offset(self._offset_ms)
        self._lyrics_view.set_offset_ms(self._offset_ms)

    def set_position(self, position_ms: int) -> None:
        self._lyrics_view.set_position(position_ms)

    def lyrics_view_offset(self) -> int:
        return self._offset_ms

    # -- pintura do fundo ambiente -----------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        width, height = float(self.width()), float(self.height())
        rect = QRectF(0, 0, width, height)

        base = QLinearGradient(0, 0, width, height)
        base.setColorAt(0.0, QColor("#0C1526"))
        base.setColorAt(0.55, QColor("#090F1C"))
        base.setColorAt(1.0, QColor("#070B14"))
        painter.fillRect(rect, base)

        track = self._track
        if track is not None:
            backdrop = self._provider.backdrop(track, self.width(), self.height())
            if backdrop is not None:
                painter.setOpacity(0.62)
                painter.drawPixmap(QRectF(0, 0, width, height), backdrop, QRectF(backdrop.rect()))
                painter.setOpacity(1.0)

            # Véu escuro: mais forte à esquerda (onde ficam capa e texto) e embaixo.
            veil = QLinearGradient(0, 0, width, 0)
            veil.setColorAt(0.0, QColor(7, 12, 22, 238))
            veil.setColorAt(0.36, QColor(7, 12, 22, 196))
            veil.setColorAt(0.70, QColor(7, 12, 22, 150))
            veil.setColorAt(1.0, QColor(7, 12, 22, 188))
            painter.fillRect(rect, veil)

            vertical = QLinearGradient(0, 0, 0, height)
            vertical.setColorAt(0.0, QColor(6, 10, 19, 96))
            vertical.setColorAt(0.30, QColor(6, 10, 19, 0))
            vertical.setColorAt(0.72, QColor(6, 10, 19, 60))
            vertical.setColorAt(1.0, QColor(6, 10, 19, 220))
            painter.fillRect(rect, vertical)

            # Brilho discreto do acento no canto superior direito.
            accent = QColor(theme.ACCENT)
            warm = QRadialGradient(QPointF(width * 0.86, height * 0.04), width * 0.55)
            warm.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 30))
            warm.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            painter.fillRect(rect, warm)
        painter.end()
