"""Diálogo da fila de reprodução: tocar, remover ou reordenar (arrastar ou setas)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.library import Track
from ..core.util import format_time
from . import icons, theme
from .widgets import IconButton


class _QueueListWidget(QListWidget):
    """Lista que aceita arrastar para reordenar e emite a nova ordem de caminhos."""

    reordered = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setStyleSheet(
            f"QListWidget {{ background-color: {theme.SURFACE}; border: 1px solid {theme.BORDER};"
            f" border-radius: 14px; padding: 6px; outline: none; }}"
            f"QListWidget::item {{ padding: 4px; border-radius: 10px; }}"
            f"QListWidget::item:selected {{ background-color: {theme.accent_rgba(0.18)}; }}"
        )

    def dropEvent(self, event) -> None:  # noqa: N802
        super().dropEvent(event)
        paths = [
            str(self.item(i).data(Qt.ItemDataRole.UserRole))
            for i in range(self.count())
            if self.item(i) is not None and self.item(i).data(Qt.ItemDataRole.UserRole)
        ]
        # Adia a reconstrução para fora do dropEvent interno do Qt.
        QTimer.singleShot(0, lambda order=paths: self.reordered.emit(order))


class QueueDialog(QDialog):
    jumpRequested = Signal(str)
    removeRequested = Signal(str)
    moveRequested = Signal(str, int)
    reordered = Signal(list)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        tracks: list[Track] | None = None,
        current_path: str = "",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Fila de reprodução")
        self.setModal(False)
        self.resize(520, 560)
        self.setStyleSheet(
            f"QDialog {{ background-color: {theme.SIDEBAR}; color: {theme.TEXT}; }}"
        )
        self._current_path = current_path

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Fila de reprodução", self)
        title.setFont(theme.fonts().display_font(19, 700))
        title.setStyleSheet(f"color: {theme.TEXT};")
        self._subtitle = QLabel("", self)
        self._subtitle.setFont(theme.fonts().ui_font(11.5, 400))
        self._subtitle.setStyleSheet(f"color: {theme.MUTED};")
        title_col.addWidget(title)
        title_col.addWidget(self._subtitle)
        header.addLayout(title_col, 1)
        layout.addLayout(header)

        self._list = _QueueListWidget(self)
        self._list.itemDoubleClicked.connect(self._on_double_click)
        self._list.reordered.connect(self.reordered.emit)
        layout.addWidget(self._list, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        close_btn = QPushButton("Fechar", self)
        close_btn.setProperty("variant", "primary")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setFixedHeight(34)
        close_btn.setMinimumWidth(96)
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

        self.set_queue(tracks or [], current_path=current_path)

    def set_queue(self, tracks: list[Track], *, current_path: str = "") -> None:
        self._current_path = current_path
        count = len(tracks)
        noun = "música" if count == 1 else "músicas"
        self._subtitle.setText(f"{count} {noun} · arraste ou use as setas para reordenar")
        self._list.clear()

        for index, track in enumerate(tracks):
            is_current = track.path == current_path
            item = QListWidgetItem(self._list)
            item.setData(Qt.ItemDataRole.UserRole, track.path)
            row = QWidget(self._list)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(6, 4, 6, 4)
            row_layout.setSpacing(8)

            grip = QLabel(row)
            grip.setPixmap(icons.pixmap("grip", theme.FAINT, 15))
            grip.setFixedSize(16, 16)
            row_layout.addWidget(grip)

            num = QLabel(f"{index + 1}", row)
            num.setFixedWidth(24)
            num.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            num.setFont(theme.fonts().mono_font(10.5, 600))
            num.setStyleSheet(f"color: {theme.ACCENT if is_current else theme.FAINT};")
            row_layout.addWidget(num)

            text_col = QVBoxLayout()
            text_col.setContentsMargins(0, 0, 0, 0)
            text_col.setSpacing(1)
            t_lbl = QLabel(track.title or Path(track.path).stem, row)
            t_lbl.setFont(theme.fonts().ui_font(12.5, 700 if is_current else 600))
            t_lbl.setStyleSheet(f"color: {theme.ACCENT if is_current else theme.TEXT};")
            meta = track.artist or "Artista desconhecido"
            if track.duration_ms > 0:
                meta = f"{meta} · {format_time(track.duration_ms)}"
            a_lbl = QLabel(meta, row)
            a_lbl.setFont(theme.fonts().ui_font(10.5, 400))
            a_lbl.setStyleSheet(f"color: {theme.MUTED};")
            text_col.addWidget(t_lbl)
            text_col.addWidget(a_lbl)
            row_layout.addLayout(text_col, 1)

            if is_current:
                pill = QLabel("Tocando", row)
                pill.setFont(theme.fonts().ui_font(9.5, 700))
                pill.setStyleSheet(
                    f"color: {theme.ACCENT}; background-color: {theme.accent_rgba(0.14)};"
                    f" border-radius: 8px; padding: 2px 8px;"
                )
                row_layout.addWidget(pill)
            else:
                play_btn = IconButton(
                    row, "play", size=26, icon_size=13, color=theme.TEXT_SOFT, tooltip="Tocar agora"
                )
                play_btn.clicked.connect(lambda checked=False, p=track.path: self.jumpRequested.emit(p))
                row_layout.addWidget(play_btn)

            up_btn = IconButton(
                row, "chevron-up", size=24, icon_size=13, color=theme.MUTED, tooltip="Mover para cima"
            )
            up_btn.setEnabled(index > 0)
            up_btn.clicked.connect(lambda checked=False, p=track.path: self.moveRequested.emit(p, -1))
            row_layout.addWidget(up_btn)

            down_btn = IconButton(
                row, "chevron-down", size=24, icon_size=13, color=theme.MUTED, tooltip="Mover para baixo"
            )
            down_btn.setEnabled(index < count - 1)
            down_btn.clicked.connect(lambda checked=False, p=track.path: self.moveRequested.emit(p, 1))
            row_layout.addWidget(down_btn)

            rem_btn = IconButton(
                row, "x", size=24, icon_size=13, color=theme.MUTED if not is_current else theme.FAINT,
                tooltip="Remover da fila",
            )
            rem_btn.setEnabled(not is_current)
            rem_btn.clicked.connect(lambda checked=False, p=track.path: self.removeRequested.emit(p))
            row_layout.addWidget(rem_btn)

            hint = row.sizeHint()
            item.setSizeHint(QSize(max(200, hint.width()), max(54, hint.height())))
            self._list.addItem(item)
            self._list.setItemWidget(item, row)

    def _on_double_click(self, item: QListWidgetItem) -> None:
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self.jumpRequested.emit(str(path))
