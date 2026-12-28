"""Barra lateral: marca, navegação, pastas da biblioteca e a dica do rodapé."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..core.util import shorten
from . import icons, theme
from .logo import LogoMark
from .widgets import IconButton


def _section_label(text: str, parent: QWidget | None = None) -> QLabel:
    label = QLabel(text, parent)
    font: QFont = theme.fonts().ui_font(9.5, 700)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.6)
    label.setFont(font)
    label.setStyleSheet(f"color: {theme.FAINT};")
    return label


class _SideItem(QAbstractButton):
    """Base dos itens da barra lateral (navegação e pastas)."""

    def __init__(
        self,
        text: str,
        icon_name: str,
        *,
        parent: QWidget | None = None,
        height: int = 42,
        icon_size: int = 18,
        font_size: float = 13.0,
    ) -> None:
        super().__init__(parent)
        self._text = text
        self._icon_name = icon_name
        self._icon_size = icon_size
        self._font_size = font_size
        self._count = ""
        self._hovered = False
        self._accent_role = "accent"
        self._tooltip_text = ""
        self.setCheckable(True)
        self.setFixedHeight(height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def set_text(self, text: str) -> None:
        self._text = text
        self.setToolTip(self._tooltip_text or text)
        self.update()

    def set_count(self, count: str) -> None:
        self._count = str(count)
        self.update()

    def set_tooltip_text(self, text: str) -> None:
        self._tooltip_text = text
        self.setToolTip(text)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(200, self.height())

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = QRectF(self.rect())
        active = self.isChecked()
        hovered = self._hovered and not active
        accent_hex = theme.MINT if self._accent_role == "mint" else theme.ACCENT
        accent = QColor(accent_hex)
        r, g, b = accent.red(), accent.green(), accent.blue()

        if active:
            gradient = QLinearGradient(rect.left(), 0, rect.right(), 0)
            gradient.setColorAt(0.0, QColor(r, g, b, 34))
            gradient.setColorAt(1.0, QColor(r, g, b, 7))
            painter.setPen(QPen(QColor(r, g, b, 62), 1.0))
            painter.setBrush(gradient)
            painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent)
            painter.drawRoundedRect(QRectF(rect.left() + 1.5, rect.center().y() - 9, 3.0, 18), 1.5, 1.5)
        elif hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 15))
            painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)

        icon_color = accent_hex if active else (theme.TEXT_SOFT if hovered else theme.MUTED)
        pixmap = icons.pixmap(self._icon_name, icon_color, self._icon_size)
        icon_x = 13.0
        painter.drawPixmap(
            QRectF(icon_x, (self.height() - self._icon_size) / 2.0, self._icon_size, self._icon_size),
            pixmap,
            QRectF(pixmap.rect()),
        )

        font = theme.fonts().ui_font(self._font_size, 700 if active else 600)
        painter.setFont(font)
        metrics = QFontMetricsF(font)
        text_color = QColor(theme.TEXT) if active else QColor(theme.TEXT_SOFT if hovered else "#A9B6CC")
        painter.setPen(text_color)
        left = icon_x + self._icon_size + 11.0
        right_reserved = 14.0
        if self._count:
            count_font = theme.fonts().mono_font(10.5, 500)
            count_metrics = QFontMetricsF(count_font)
            count_width = count_metrics.horizontalAdvance(self._count)
            painter.setFont(count_font)
            painter.setPen(accent if active else QColor(theme.FAINT))
            painter.drawText(
                QRectF(self.width() - count_width - 14, 0, count_width + 2, self.height()),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight),
                self._count,
            )
            right_reserved = count_width + 18.0
            painter.setFont(font)
        text_width = max(10.0, self.width() - left - right_reserved)
        elided = metrics.elidedText(self._text, Qt.TextElideMode.ElideRight, text_width)
        painter.drawText(
            QRectF(left, 0, text_width, self.height()),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            elided,
        )
        painter.end()


class SidebarNavButton(_SideItem):
    def __init__(self, key: str, text: str, icon_name: str, parent: QWidget | None = None) -> None:
        super().__init__(text, icon_name, parent=parent, height=42, icon_size=18, font_size=13.0)
        self.key = key


class FolderButton(_SideItem):
    removeRequested = Signal(str)

    def __init__(self, path: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, "folder", parent=parent, height=38, icon_size=16, font_size=12.5)
        self.path = path
        self._accent_role = "mint"

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        remove_action = menu.addAction(icons.icon("trash", theme.DANGER, 14), "Remover pasta da biblioteca")
        remove_action.triggered.connect(lambda: self.removeRequested.emit(self.path))
        menu.addSeparator()
        info = menu.addAction(icons.icon("folder", theme.MUTED, 14), "Os arquivos não são apagados")
        info.setEnabled(False)
        menu.exec(event.globalPos())
        event.accept()


class PlaylistButton(_SideItem):
    renameRequested = Signal(str)
    deleteRequested = Signal(str)

    def __init__(self, playlist_id: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, "playlist", parent=parent, height=38, icon_size=16, font_size=12.5)
        self.playlist_id = playlist_id
        self._accent_role = "accent"

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        rename_action = menu.addAction(icons.icon("edit", theme.TEXT_SOFT, 14), "Renomear playlist…")
        rename_action.triggered.connect(lambda: self.renameRequested.emit(self.playlist_id))
        delete_action = menu.addAction(icons.icon("trash", theme.DANGER, 14), "Excluir playlist")
        delete_action.triggered.connect(lambda: self.deleteRequested.emit(self.playlist_id))
        menu.addSeparator()
        info = menu.addAction(icons.icon("music", theme.MUTED, 14), "As músicas não são apagadas")
        info.setEnabled(False)
        menu.exec(event.globalPos())
        event.accept()


class Sidebar(QWidget):
    navigate = Signal(str)
    folderSelected = Signal(str)
    addFolderRequested = Signal()
    folderRemoveRequested = Signal(str)
    playlistSelected = Signal(str)
    playlistAddRequested = Signal()
    playlistRenameRequested = Signal(str)
    playlistDeleteRequested = Signal(str)
    settingsRequested = Signal()
    exportBackupRequested = Signal()
    importBackupRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(252)
        self._nav_buttons: dict[str, SidebarNavButton] = {}
        self._folder_buttons: list[FolderButton] = []
        self._playlist_buttons: list[PlaylistButton] = []
        self._active_nav = "now_playing"
        self._active_folder = ""
        self._active_playlist = ""
        self._folders: list[tuple[str, int]] = []
        self._playlists: list[tuple[str, str, int]] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 22, 16, 14)
        layout.setSpacing(0)

        # -- marca ----------------------------------------------------------
        brand = QHBoxLayout()
        brand.setContentsMargins(2, 0, 0, 0)
        brand.setSpacing(11)
        brand.addWidget(LogoMark(42, self), 0, Qt.AlignmentFlag.AlignVCenter)
        brand_text = QVBoxLayout()
        brand_text.setContentsMargins(0, 0, 0, 0)
        brand_text.setSpacing(0)
        name = QLabel(
            f'Love Your <span style="color: {theme.ACCENT};">Song</span>',
            self,
        )
        self._brand_name = name
        name.setFont(theme.fonts().display_font(17.5, 800))
        name.setStyleSheet(f"color: {theme.TEXT};")
        tagline = QLabel("seu player, sua letra", self)
        tagline.setFont(theme.fonts().ui_font(10.5, 500))
        tagline.setStyleSheet(f"color: {theme.MUTED};")
        brand_text.addWidget(name)
        brand_text.addWidget(tagline)
        brand.addLayout(brand_text)
        brand.addStretch(1)
        layout.addLayout(brand)
        layout.addSpacing(28)

        # -- navegação ------------------------------------------------------
        layout.addWidget(_section_label("NAVEGAÇÃO", self))
        layout.addSpacing(8)
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        nav_layout = QVBoxLayout()
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(4)
        for key, text, icon_name in (
            ("now_playing", "Tocando agora", "headphones"),
            ("library", "Biblioteca", "library"),
            ("albums", "Álbuns", "disc"),
            ("favorites", "Favoritas", "heart"),
            ("recents", "Recentes", "history"),
            ("most_played", "Mais tocadas", "flame"),
        ):
            button = SidebarNavButton(key, text, icon_name, self)
            button.clicked.connect(lambda checked=False, k=key: self._on_nav_clicked(k))
            self._nav_group.addButton(button)
            self._nav_buttons[key] = button
            nav_layout.addWidget(button)
        layout.addLayout(nav_layout)
        self._nav_buttons["now_playing"].setChecked(True)

        layout.addSpacing(22)

        # -- pastas + playlists (na mesma rolagem) --------------------------
        self._folders_scroll = QScrollArea(self)
        self._folders_scroll.setWidgetResizable(True)
        self._folders_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._folders_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._folders_scroll.setObjectName("foldersScroll")
        self._folders_scroll.setStyleSheet("QScrollArea#foldersScroll { background: transparent; border: none; }")
        self._folders_scroll.viewport().setObjectName("foldersViewport")
        self._folders_scroll.viewport().setStyleSheet("QWidget#foldersViewport { background: transparent; }")
        self._folders_host = QWidget(self._folders_scroll)
        self._folders_host.setObjectName("foldersHost")
        self._folders_host.setStyleSheet("QWidget#foldersHost { background: transparent; }")
        self._lists_layout = QVBoxLayout(self._folders_host)
        self._lists_layout.setContentsMargins(0, 0, 0, 0)
        self._lists_layout.setSpacing(0)

        folders_header = QHBoxLayout()
        folders_header.setContentsMargins(0, 0, 0, 0)
        folders_header.setSpacing(4)
        folders_header.addWidget(_section_label("PASTAS", self._folders_host))
        folders_header.addStretch(1)
        add_button = IconButton(
            self._folders_host,
            "plus",
            size=26,
            icon_size=15,
            color=theme.MUTED,
            tooltip="Adicionar pasta de músicas (Ctrl+O)",
        )
        add_button.clicked.connect(self.addFolderRequested.emit)
        folders_header.addWidget(add_button)
        self._lists_layout.addLayout(folders_header)
        self._lists_layout.addSpacing(6)

        self._folders_box = QWidget(self._folders_host)
        self._folders_box.setStyleSheet("background: transparent;")
        self._folders_layout = QVBoxLayout(self._folders_box)
        self._folders_layout.setContentsMargins(0, 0, 0, 0)
        self._folders_layout.setSpacing(3)
        self._lists_layout.addWidget(self._folders_box)
        self._lists_layout.addSpacing(20)

        playlists_header = QHBoxLayout()
        playlists_header.setContentsMargins(0, 0, 0, 0)
        playlists_header.setSpacing(4)
        playlists_header.addWidget(_section_label("PLAYLISTS", self._folders_host))
        playlists_header.addStretch(1)
        add_playlist_button = IconButton(
            self._folders_host,
            "plus",
            size=26,
            icon_size=15,
            color=theme.MUTED,
            tooltip="Criar nova playlist",
        )
        add_playlist_button.clicked.connect(self.playlistAddRequested.emit)
        playlists_header.addWidget(add_playlist_button)
        self._lists_layout.addLayout(playlists_header)
        self._lists_layout.addSpacing(6)

        self._playlists_box = QWidget(self._folders_host)
        self._playlists_box.setStyleSheet("background: transparent;")
        self._playlists_layout = QVBoxLayout(self._playlists_box)
        self._playlists_layout.setContentsMargins(0, 0, 0, 0)
        self._playlists_layout.setSpacing(3)
        self._lists_layout.addWidget(self._playlists_box)
        self._lists_layout.addStretch(1)

        self._folders_scroll.setWidget(self._folders_host)
        layout.addWidget(self._folders_scroll, 1)

        # -- acesso rápido às configurações e backup -----------------------
        settings_row = QHBoxLayout()
        settings_row.setContentsMargins(0, 0, 0, 0)
        settings_row.setSpacing(2)
        self._settings_button = _SideItem(
            "Configurações", "settings", parent=self, height=36, icon_size=16, font_size=12.0
        )
        self._settings_button.setCheckable(False)
        self._settings_button.setToolTip("Aparência, letras e menus (Ctrl+,)")
        self._settings_button.clicked.connect(self.settingsRequested.emit)
        settings_row.addWidget(self._settings_button, 1)

        self._export_backup_button = IconButton(
            self, "download", size=30, icon_size=15, color=theme.MUTED,
            tooltip="Exportar backup (JSON)",
        )
        self._export_backup_button.clicked.connect(self.exportBackupRequested.emit)
        settings_row.addWidget(self._export_backup_button)

        self._import_backup_button = IconButton(
            self, "upload", size=30, icon_size=15, color=theme.MUTED,
            tooltip="Importar backup (JSON)",
        )
        self._import_backup_button.clicked.connect(self.importBackupRequested.emit)
        settings_row.addWidget(self._import_backup_button)

        layout.addLayout(settings_row)
        layout.addSpacing(8)

        # -- dica + versão --------------------------------------------------
        tip = QFrame(self)
        self._tip_card = tip
        tip.setObjectName("tipCard")
        tip.setStyleSheet(
            f"QFrame#tipCard {{ background-color: {theme.hex_to_rgba(theme.SURFACE, 0.92)};"
            f" border: 1px solid {theme.BORDER}; border-radius: 14px; }}"
        )
        tip_layout = QHBoxLayout(tip)
        tip_layout.setContentsMargins(12, 10, 12, 11)
        tip_layout.setSpacing(9)
        tip_icon = QLabel(tip)
        self._tip_icon = tip_icon
        tip_icon.setPixmap(icons.pixmap("sparkle", theme.ACCENT, 15))
        tip_icon.setFixedSize(15, 18)
        tip_icon.setAlignment(Qt.AlignmentFlag.AlignTop)
        tip_layout.addWidget(tip_icon, 0, Qt.AlignmentFlag.AlignTop)
        tip_text = QLabel(
            f'<span style="color: {theme.TEXT_SOFT}; font-weight: 700;">Dica</span><br>'
            "Arraste um arquivo <b>.lrc</b> para a janela para associar à música atual.",
            tip,
        )
        self._tip_text = tip_text
        tip_text.setWordWrap(True)
        tip_text.setFont(theme.fonts().ui_font(11, 400))
        tip_text.setStyleSheet(f"color: {theme.MUTED};")
        tip_layout.addWidget(tip_text, 1)
        layout.addWidget(tip)
        layout.addSpacing(9)

        version = QLabel(f"Love Your Song {__version__}  ·  100% offline", self)
        self._version_label = version
        version.setFont(theme.fonts().ui_font(10, 500))
        version.setStyleSheet(f"color: {theme.FAINT};")
        version.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(version)

        self._rebuild_folders()
        self._rebuild_playlists()

    # -- API ---------------------------------------------------------------
    @property
    def settings_button(self) -> QAbstractButton:
        return self._settings_button

    def apply_appearance(self) -> None:
        """Atualiza cores derivadas do tema e acento sem recriar a barra lateral."""
        self._brand_name.setText(f'Love Your <span style="color: {theme.ACCENT};">Song</span>')
        self._tip_card.setStyleSheet(
            f"QFrame#tipCard {{ background-color: {theme.hex_to_rgba(theme.SURFACE, 0.92)};"
            f" border: 1px solid {theme.BORDER}; border-radius: 14px; }}"
        )
        self._tip_icon.setPixmap(icons.pixmap("sparkle", theme.ACCENT, 15))
        self._tip_text.setText(
            f'<span style="color: {theme.TEXT_SOFT}; font-weight: 700;">Dica</span><br>'
            "Arraste um arquivo <b>.lrc</b> para a janela para associar à música atual."
        )
        self._tip_text.setStyleSheet(f"color: {theme.MUTED};")
        self._version_label.setStyleSheet(f"color: {theme.FAINT};")
        for button in (
            *self._nav_buttons.values(),
            *self._folder_buttons,
            *self._playlist_buttons,
            self._settings_button,
        ):
            button.update()
        self.update()

    def set_active_nav(self, key: str) -> None:
        self._active_nav = key
        if key in self._nav_buttons:
            self._nav_buttons[key].setChecked(True)
        elif key == "library_folder":
            self._nav_buttons["library"].setChecked(True)
        else:
            # Playlist selecionada: nenhum botão de navegação fica marcado.
            self._nav_group.setExclusive(False)
            for button in self._nav_buttons.values():
                button.setChecked(False)
            self._nav_group.setExclusive(True)

    def current_nav(self) -> str:
        return self._active_nav

    def set_counts(
        self,
        library_count: int,
        favorites_count: int,
        album_count: int = 0,
        recents_count: int = 0,
        most_played_count: int = 0,
    ) -> None:
        self._nav_buttons["library"].set_count(str(library_count) if library_count else "")
        self._nav_buttons["albums"].set_count(str(album_count) if album_count else "")
        self._nav_buttons["favorites"].set_count(str(favorites_count) if favorites_count else "")
        self._nav_buttons["recents"].set_count(str(recents_count) if recents_count else "")
        self._nav_buttons["most_played"].set_count(str(most_played_count) if most_played_count else "")

    def set_folders(self, folders: list[tuple[str, int]]) -> None:
        self._folders = list(folders)
        self._rebuild_folders()

    def set_active_folder(self, folder: str | None) -> None:
        self._active_folder = folder or ""
        if self._active_folder:
            self._active_playlist = ""
            for button in self._playlist_buttons:
                button.setChecked(False)
        for button in self._folder_buttons:
            button.setChecked(button.path == self._active_folder)

    def set_playlists(self, playlists: list[tuple[str, str, int]]) -> None:
        self._playlists = list(playlists)
        valid_ids = {playlist_id for playlist_id, _, _ in self._playlists}
        if self._active_playlist not in valid_ids:
            self._active_playlist = ""
        self._rebuild_playlists()

    def set_active_playlist(self, playlist_id: str | None) -> None:
        self._active_playlist = playlist_id or ""
        if self._active_playlist:
            self._active_folder = ""
            for button in self._folder_buttons:
                button.setChecked(False)
        for button in self._playlist_buttons:
            button.setChecked(button.playlist_id == self._active_playlist)

    @staticmethod
    def _clear_layout(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # Sai da árvore na hora (sem "fantasma" até o deleteLater).
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _rebuild_folders(self) -> None:
        self._clear_layout(self._folders_layout)
        self._folder_buttons = []
        if not self._folders:
            hint = QLabel("Nenhuma pasta ainda.\nAdicione uma pasta com suas músicas.", self._folders_box)
            hint.setWordWrap(True)
            hint.setFont(theme.fonts().ui_font(11.5, 400))
            hint.setStyleSheet(f"color: {theme.FAINT}; padding: 6px 4px;")
            self._folders_layout.addWidget(hint)
            return
        for path, count in self._folders:
            name = Path(path).name or path
            label = shorten(name, 28)
            button = FolderButton(path, label, self._folders_box)
            button.set_count(str(count))
            button.set_tooltip_text(f"{path}\n{count} música(s)\nClique com o botão direito para remover da biblioteca")
            button.setChecked(path == self._active_folder)
            button.clicked.connect(lambda checked=False, p=path: self._on_folder_clicked(p))
            button.removeRequested.connect(self.folderRemoveRequested.emit)
            self._folders_layout.addWidget(button)
            self._folder_buttons.append(button)

    def _rebuild_playlists(self) -> None:
        self._clear_layout(self._playlists_layout)
        self._playlist_buttons = []
        if not self._playlists:
            hint = QLabel("Nenhuma playlist ainda.\nCrie uma no + acima.", self._playlists_box)
            hint.setWordWrap(True)
            hint.setFont(theme.fonts().ui_font(11.5, 400))
            hint.setStyleSheet(f"color: {theme.FAINT}; padding: 6px 4px;")
            self._playlists_layout.addWidget(hint)
            return
        for playlist_id, name, count in self._playlists:
            button = PlaylistButton(playlist_id, shorten(name, 28), self._playlists_box)
            button.set_count(str(count))
            button.set_tooltip_text(
                f"{name}\n{count} música(s)\nClique para abrir; botão direito para renomear ou excluir"
            )
            button.setChecked(playlist_id == self._active_playlist)
            button.clicked.connect(lambda checked=False, pid=playlist_id: self._on_playlist_clicked(pid))
            button.renameRequested.connect(self.playlistRenameRequested.emit)
            button.deleteRequested.connect(self.playlistDeleteRequested.emit)
            self._playlists_layout.addWidget(button)
            self._playlist_buttons.append(button)

    def _on_nav_clicked(self, key: str) -> None:
        self._active_nav = key
        self.navigate.emit(key)

    def _on_folder_clicked(self, path: str) -> None:
        if self._active_folder == path:
            self._active_folder = ""
            self.set_active_folder(None)
            self.folderSelected.emit("")
        else:
            self._active_folder = path
            self.set_active_folder(path)
            self.folderSelected.emit(path)

    def _on_playlist_clicked(self, playlist_id: str) -> None:
        self.set_active_playlist(playlist_id)
        self.playlistSelected.emit(playlist_id)

    # -- pintura -----------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        rect = QRectF(self.rect())
        gradient = QLinearGradient(0, 0, 0, self.height())
        if theme.SIDEBAR == "#0B1220":
            gradient.setColorAt(0.0, QColor("#0D1526"))
            gradient.setColorAt(0.55, QColor("#0B1220"))
            gradient.setColorAt(1.0, QColor("#080E19"))
        else:
            base = QColor(theme.SIDEBAR)
            gradient.setColorAt(0.0, base.lighter(108))
            gradient.setColorAt(0.55, base)
            gradient.setColorAt(1.0, base.darker(112))
        painter.fillRect(rect, gradient)
        painter.setPen(QPen(QColor(theme.BORDER), 1.0))
        painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())

        # Brilho quente bem discreto atrás da marca.
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QRadialGradient

        glow = QRadialGradient(QPointF(36, 40), 150)
        glow_color = QColor(theme.ACCENT)
        glow_color.setAlpha(26)
        glow.setColorAt(0.0, glow_color)
        glow_color.setAlpha(0)
        glow.setColorAt(1.0, glow_color)
        painter.fillRect(QRectF(0, 0, self.width(), 180), glow)
        painter.end()
