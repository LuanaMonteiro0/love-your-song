"""Diálogo de ferramentas de áudio: velocidade, loop A–B e ReplayGain."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.util import format_time
from . import icons, theme

SPEED_OPTIONS: tuple[tuple[float, str], ...] = (
    (0.5, "0,5×"),
    (0.75, "0,75×"),
    (1.0, "1×"),
    (1.25, "1,25×"),
    (1.5, "1,5×"),
    (1.75, "1,75×"),
    (2.0, "2×"),
)


class AudioToolsDialog(QDialog):
    speedChanged = Signal(float)
    loopToggleRequested = Signal()
    replayGainToggled = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        speed: float = 1.0,
        loop_start_ms: int | None = None,
        loop_end_ms: int | None = None,
        replay_gain: bool = False,
        current_gain_db: float | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Áudio e efeitos")
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setStyleSheet(
            f"QDialog {{ background-color: {theme.SIDEBAR}; color: {theme.TEXT}; }}"
        )

        self._speed = float(speed)
        self._loop_start_ms = loop_start_ms
        self._loop_end_ms = loop_end_ms
        self._replay_gain = bool(replay_gain)
        self._current_gain_db = current_gain_db

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(12)

        title = QLabel("Áudio e efeitos", self)
        title.setFont(theme.fonts().display_font(19, 700))
        title.setStyleSheet(f"color: {theme.TEXT};")
        layout.addWidget(title)

        # Velocidade
        layout.addWidget(self._section_label("VELOCIDADE DE REPRODUÇÃO"))
        speed_row = QHBoxLayout()
        speed_row.setSpacing(6)
        self._speed_buttons: dict[float, QPushButton] = {}
        for value, label in SPEED_OPTIONS:
            btn = QPushButton(label, self)
            btn.setCheckable(True)
            btn.setChecked(abs(self._speed - value) < 0.01)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setFixedHeight(32)
            btn.setProperty("variant", "chip")
            btn.clicked.connect(lambda checked=False, v=value: self._on_speed(v))
            speed_row.addWidget(btn)
            self._speed_buttons[value] = btn
        speed_row.addStretch(1)
        layout.addLayout(speed_row)

        # Loop A-B
        layout.addWidget(self._section_label("REPETIR TRECHO (A–B)"))
        self._loop_label = QLabel("", self)
        self._loop_label.setWordWrap(True)
        self._loop_label.setFont(theme.fonts().ui_font(12, 400))
        self._loop_label.setStyleSheet(f"color: {theme.MUTED};")
        layout.addWidget(self._loop_label)

        loop_row = QHBoxLayout()
        self._loop_btn = QPushButton("", self)
        self._loop_btn.setCheckable(True)
        self._loop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._loop_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._loop_btn.setFixedHeight(34)
        self._loop_btn.setProperty("variant", "chip")
        self._loop_btn.setIcon(icons.icon("repeat-one", theme.TEXT_SOFT, 14))
        self._loop_btn.clicked.connect(self.loopToggleRequested.emit)
        loop_row.addWidget(self._loop_btn)
        loop_row.addStretch(1)
        layout.addLayout(loop_row)
        self._refresh_loop_ui()

        # ReplayGain
        layout.addWidget(self._section_label("NORMALIZAÇÃO DE VOLUME"))
        rg_row = QHBoxLayout()
        self._rg_btn = QPushButton("", self)
        self._rg_btn.setCheckable(True)
        self._rg_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._rg_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._rg_btn.setFixedHeight(34)
        self._rg_btn.setProperty("variant", "chip")
        self._rg_btn.setIcon(icons.icon("volume", theme.TEXT_SOFT, 14))
        self._rg_btn.clicked.connect(self._on_toggle_rg)
        rg_row.addWidget(self._rg_btn)
        rg_row.addStretch(1)
        layout.addLayout(rg_row)

        self._rg_hint = QLabel("", self)
        self._rg_hint.setWordWrap(True)
        self._rg_hint.setFont(theme.fonts().ui_font(11.5, 400))
        self._rg_hint.setStyleSheet(f"color: {theme.MUTED};")
        layout.addWidget(self._rg_hint)
        self._refresh_rg_ui()

        # Fechar
        layout.addSpacing(8)
        footer = QHBoxLayout()
        footer.addStretch(1)
        close_btn = QPushButton("Fechar", self)
        close_btn.setProperty("variant", "primary")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setFixedHeight(36)
        close_btn.setMinimumWidth(100)
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

    def _section_label(self, text: str) -> QLabel:
        label = QLabel(text, self)
        label.setFont(theme.fonts().ui_font(10, 700))
        label.setStyleSheet(f"color: {theme.FAINT}; margin-top: 4px;")
        return label

    def _on_speed(self, value: float) -> None:
        self._speed = value
        for key, btn in self._speed_buttons.items():
            btn.setChecked(abs(key - value) < 0.01)
        self.speedChanged.emit(value)

    def _on_toggle_rg(self) -> None:
        self._replay_gain = not self._replay_gain
        self._refresh_rg_ui()
        self.replayGainToggled.emit()

    def set_loop_state(self, start_ms: int | None, end_ms: int | None) -> None:
        self._loop_start_ms = start_ms
        self._loop_end_ms = end_ms
        self._refresh_loop_ui()

    def _refresh_loop_ui(self) -> None:
        if self._loop_start_ms is None:
            self._loop_label.setText(
                'Nenhum trecho marcado. Clique em "Marcar A" no início do trecho.'
            )
            self._loop_btn.setText("  Marcar A")
            self._loop_btn.setChecked(False)
        elif self._loop_end_ms is None:
            self._loop_label.setText(
                f"Ponto A em {format_time(self._loop_start_ms)}. Avance e marque o ponto B."
            )
            self._loop_btn.setText("  Marcar B")
            self._loop_btn.setChecked(True)
        else:
            self._loop_label.setText(
                f"Repetindo de {format_time(self._loop_start_ms)} até {format_time(self._loop_end_ms)}."
            )
            self._loop_btn.setText("  Desligar loop")
            self._loop_btn.setChecked(True)

    def _refresh_rg_ui(self) -> None:
        self._rg_btn.setChecked(self._replay_gain)
        self._rg_btn.setText(
            "  ReplayGain ativo" if self._replay_gain else "  ReplayGain desligado"
        )
        base = (
            "Usa a etiqueta ReplayGain do arquivo (quando existir) para igualar o volume "
            "entre músicas, sem aumentar acima do original."
        )
        if self._current_gain_db is not None:
            gain_text = f"{self._current_gain_db:+.1f} dB".replace(".", ",")
            base += f"\nFaixa atual: {gain_text}."
        self._rg_hint.setText(base)
