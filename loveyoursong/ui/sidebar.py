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
        self._accent = theme.ACCENT
        self._active_bg = (255, 180, 84)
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
        r, g, b = self._active_bg

        if active:
            gradient = QLinearGradient(rect.left(), 0, rect.right(), 0)
            gradient.setColorAt(0.0, QColor(r, g, b, 34))
            gradient.setColorAt(1.0, QColor(r, g, b, 7))
            painter.setPen(QPen(QColor(r, g, b, 62), 1.0))
            painter.setBrush(gradient)
            painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(self._accent))
            painter.drawRoundedRect(QRectF(rect.left() + 1.5, rect.center().y() - 9, 3.0, 18), 1.5, 1.5)
        elif hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 15))
            painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)

        icon_color = self._accent if active else (theme.TEXT_SOFT if hovered else theme.MUTED)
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
            painter.setPen(QColor(self._accent if active else theme.FAINT))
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
        self._accent = theme.MINT
        self._active_bg = (90, 216, 181)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        remove_action = menu.addAction(icons.icon("trash", theme.DANGER, 14), "Remover pasta da biblioteca")
        remove_action.triggered.connect(lambda: self.removeRequested.emit(self.path))
        menu.addSeparator()
        info = menu.addAction(icons.icon("folder", theme.MUTED, 14), "Os arquivos não são apagados")
        info.setEnabled(False)
        menu.exec(event.globalPos())
        event.accept()


class Sidebar(QWidget):
    navigate = Signal(str)
    folderSelected = Signal(str)
    addFolderRequested = Signal()
    folderRemoveRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(252)
        self._nav_buttons: dict[str, SidebarNavButton] = {}
        self._folder_buttons: list[FolderButton] = []
        self._active_nav = "now_playing"
        self._active_folder = ""
        self._folders: list[tuple[str, int]] = []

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
            'Love Your <span style="color: #FFB454;">Song</span>',
            self,
        )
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
            ("favorites", "Favoritas", "heart"),
        ):
            button = SidebarNavButton(key, text, icon_name, self)
            button.clicked.connect(lambda checked=False, k=key: self._on_nav_clicked(k))
            self._nav_group.addButton(button)
            self._nav_buttons[key] = button
            nav_layout.addWidget(button)
        layout.addLayout(nav_layout)
        self._nav_buttons["now_playing"].setChecked(True)

        layout.addSpacing(22)

        # -- pastas ---------------------------------------------------------
        folders_header = QHBoxLayout()
        folders_header.setContentsMargins(0, 0, 0, 0)
        folders_header.setSpacing(4)
        folders_header.addWidget(_section_label("PASTAS", self))
        folders_header.addStretch(1)
        add_button = IconButton(
            self, "plus", size=26, icon_size=15, color=theme.MUTED, tooltip="Adicionar pasta de músicas (Ctrl+O)"
        )
        add_button.clicked.connect(self.addFolderRequested.emit)
        folders_header.addWidget(add_button)
        layout.addLayout(folders_header)
        layout.addSpacing(6)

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
        self._folders_layout = QVBoxLayout(self._folders_host)
        self._folders_layout.setContentsMargins(0, 0, 0, 0)
        self._folders_layout.setSpacing(3)
        self._folders_layout.addStretch(1)
        self._folders_scroll.setWidget(self._folders_host)
        layout.addWidget(self._folders_scroll, 1)

        # -- dica + versão --------------------------------------------------
        tip = QFrame(self)
        tip.setObjectName("tipCard")
        tip.setStyleSheet(
            "QFrame#tipCard { background-color: rgba(16, 27, 46, 0.92); border: 1px solid #1E2F4A; border-radius: 14px; }"
        )
        tip_layout = QHBoxLayout(tip)
        tip_layout.setContentsMargins(12, 10, 12, 11)
        tip_layout.setSpacing(9)
        tip_icon = QLabel(tip)
        tip_icon.setPixmap(icons.pixmap("sparkle", theme.ACCENT, 15))
        tip_icon.setFixedSize(15, 18)
        tip_icon.setAlignment(Qt.AlignmentFlag.AlignTop)
        tip_layout.addWidget(tip_icon, 0, Qt.AlignmentFlag.AlignTop)
        tip_text = QLabel(
            '<span style="color: #D8E0EE; font-weight: 700;">Dica</span><br>'
            "Arraste um arquivo <b>.lrc</b> para a janela para associar à música atual.",
            tip,
        )
        tip_text.setWordWrap(True)
        tip_text.setFont(theme.fonts().ui_font(11, 400))
        tip_text.setStyleSheet(f"color: {theme.MUTED};")
        tip_layout.addWidget(tip_text, 1)
        layout.addWidget(tip)
        layout.addSpacing(9)

        version = QLabel("Love Your Song 1.0  ·  100% offline", self)
        version.setFont(theme.fonts().ui_font(10, 500))
        version.setStyleSheet(f"color: {theme.FAINT};")
        version.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(version)

        self._rebuild_folders()

    # -- API ---------------------------------------------------------------
    def set_active_nav(self, key: str) -> None:
        self._active_nav = key
        if key in self._nav_buttons:
            self._nav_buttons[key].setChecked(True)
        elif key == "library_folder":
            self._nav_buttons["library"].setChecked(True)

    def current_nav(self) -> str:
        return self._active_nav

    def set_counts(self, library_count: int, favorites_count: int) -> None:
        self._nav_buttons["library"].set_count(str(library_count) if library_count else "")
        self._nav_buttons["favorites"].set_count(str(favorites_count) if favorites_count else "")

    def set_folders(self, folders: list[tuple[str, int]]) -> None:
        self._folders = list(folders)
        self._rebuild_folders()

    def set_active_folder(self, folder: str | None) -> None:
        self._active_folder = folder or ""
        for button in self._folder_buttons:
            button.setChecked(button.path == self._active_folder)

    def _rebuild_folders(self) -> None:
        while self._folders_layout.count() > 1:
            item = self._folders_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # Sai da árvore na hora (sem "fantasma" até o deleteLater).
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._folder_buttons = []
        if not self._folders:
            hint = QLabel("Nenhuma pasta ainda.\nAdicione uma pasta com suas músicas.", self._folders_host)
            hint.setWordWrap(True)
            hint.setFont(theme.fonts().ui_font(11.5, 400))
            hint.setStyleSheet(f"color: {theme.FAINT}; padding: 6px 4px;")
            self._folders_layout.insertWidget(0, hint)
            return
        for index, (path, count) in enumerate(self._folders):
            name = Path(path).name or path
            label = shorten(name, 28)
            button = FolderButton(path, label, self._folders_host)
            button.set_count(str(count))
            button.set_tooltip_text(f"{path}\n{count} música(s)\nClique com o botão direito para remover da biblioteca")
            button.setChecked(path == self._active_folder)
            button.clicked.connect(lambda checked=False, p=path: self._on_folder_clicked(p))
            button.removeRequested.connect(self.folderRemoveRequested.emit)
            self._folders_layout.insertWidget(index, button)
            self._folder_buttons.append(button)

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

    # -- pintura -----------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        rect = QRectF(self.rect())
        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0.0, QColor("#0D1526"))
        gradient.setColorAt(0.55, QColor("#0B1220"))
        gradient.setColorAt(1.0, QColor("#080E19"))
        painter.fillRect(rect, gradient)
        painter.setPen(QPen(QColor(23, 35, 58, 255), 1.0))
        painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())

        # Brilho quente bem discreto atrás da marca.
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QRadialGradient

        glow = QRadialGradient(QPointF(36, 40), 150)
        glow.setColorAt(0.0, QColor(255, 170, 80, 26))
        glow.setColorAt(1.0, QColor(255, 170, 80, 0))
        painter.fillRect(QRectF(0, 0, self.width(), 180), glow)
        painter.end()
