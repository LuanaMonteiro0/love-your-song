"""Diálogo do timer para dormir."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import theme

SLEEP_PRESETS: tuple[int, ...] = (5, 10, 15, 30, 45, 60)


class SleepTimerDialog(QDialog):
    minutesSelected = Signal(int)
    endOfTrackSelected = Signal()
    cancelTimerRequested = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        status_text: str = "",
        active: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Timer para dormir")
        self.setModal(True)
        self.setMinimumWidth(360)
        self.setStyleSheet(
            f"QDialog {{ background-color: {theme.SIDEBAR}; color: {theme.TEXT}; }}"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)

        title = QLabel("Timer para dormir", self)
        title.setFont(theme.fonts().display_font(18, 700))
        title.setStyleSheet(f"color: {theme.TEXT};")
        layout.addWidget(title)

        desc = QLabel(
            status_text
            if status_text
            else "Escolha em quanto tempo a música deve pausar suavemente.",
            self,
        )
        desc.setWordWrap(True)
        desc.setFont(theme.fonts().ui_font(12, 400))
        desc.setStyleSheet(f"color: {theme.ACCENT_HOVER if active else theme.MUTED};")
        layout.addWidget(desc)

        grid = QGridLayout()
        grid.setSpacing(8)
        for index, minutes in enumerate(SLEEP_PRESETS):
            btn = QPushButton(f"{minutes} min", self)
            btn.setProperty("variant", "chip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(36)
            btn.clicked.connect(lambda checked=False, m=minutes: self._pick_minutes(m))
            grid.addWidget(btn, index // 3, index % 3)
        layout.addLayout(grid)

        eot_btn = QPushButton("Pausar no fim desta faixa", self)
        eot_btn.setProperty("variant", "soft")
        eot_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        eot_btn.setFixedHeight(36)
        eot_btn.clicked.connect(self._pick_end_of_track)
        layout.addWidget(eot_btn)

        footer = QHBoxLayout()
        if active:
            off_btn = QPushButton("Desligar timer", self)
            off_btn.setProperty("variant", "location")
            off_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            off_btn.setFixedHeight(34)
            off_btn.clicked.connect(self._cancel_timer)
            footer.addWidget(off_btn)
        footer.addStretch(1)
        close_btn = QPushButton("Fechar", self)
        close_btn.setProperty("variant", "primary")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setFixedHeight(34)
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

    def _pick_minutes(self, minutes: int) -> None:
        self.minutesSelected.emit(minutes)
        self.accept()

    def _pick_end_of_track(self) -> None:
        self.endOfTrackSelected.emit()
        self.accept()

    def _cancel_timer(self) -> None:
        self.cancelTimerRequested.emit()
        self.accept()
