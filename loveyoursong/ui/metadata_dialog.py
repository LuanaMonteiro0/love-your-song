"""Diálogo para editar os metadados (etiquetas) de uma faixa de áudio."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.library import (
    METADATA_SUPPORTED_HINT,
    MetadataFields,
    Track,
    is_metadata_editable,
)
from . import icons, theme
from .window_fit import fitted_size


def _field_label(text: str, parent: QWidget) -> QLabel:
    label = QLabel(text, parent)
    label.setFont(theme.fonts().ui_font(11.5, 700))
    label.setStyleSheet(f"color: {theme.MUTED};")
    return label


def _text_input(placeholder: str, value: str, parent: QWidget) -> QLineEdit:
    edit = QLineEdit(parent)
    edit.setObjectName("searchField")
    edit.setPlaceholderText(placeholder)
    edit.setText(value)
    edit.setFixedHeight(40)
    return edit


class EditMetadataDialog(QDialog):
    """Permite editar título, artista, álbum e número da faixa no próprio arquivo."""

    def __init__(self, track: Track, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._track = track
        self._editable = is_metadata_editable(track.path)

        self.setWindowTitle("Editar metadados")
        self.setModal(True)
        self.resize(fitted_size(self, 480, 460, min_width=360, min_height=340))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        heading = QLabel("Editar metadados", self)
        heading.setFont(theme.fonts().display_font(21, 700))
        heading.setStyleSheet(f"color: {theme.TEXT};")
        layout.addWidget(heading)

        layout.addWidget(_field_label("Título", self))
        initial_title = track.title.strip() or Path(track.path).stem
        self._title_edit = _text_input("Título da música", initial_title, self)
        layout.addWidget(self._title_edit)

        layout.addWidget(_field_label("Artista", self))
        self._artist_edit = _text_input("Artista ou banda", track.artist, self)
        layout.addWidget(self._artist_edit)

        layout.addWidget(_field_label("Álbum", self))
        self._album_edit = _text_input("Álbum", track.album, self)
        layout.addWidget(self._album_edit)

        layout.addWidget(_field_label("Nº da faixa", self))
        initial_track_no = str(track.track_no) if track.track_no > 0 else ""
        self._track_no_edit = _text_input("Ex.: 3", initial_track_no, self)
        self._track_no_edit.setMaxLength(3)
        self._track_no_edit.setValidator(QIntValidator(0, 999, self))
        layout.addWidget(self._track_no_edit)

        self._error = QLabel("", self)
        self._error.setWordWrap(True)
        self._error.setFont(theme.fonts().ui_font(12, 500))
        self._error.setStyleSheet(f"color: {theme.DANGER};")
        self._error.setVisible(False)
        layout.addWidget(self._error)

        if not self._editable:
            warning = QLabel(
                f"Este formato não suporta edição de metadados. {METADATA_SUPPORTED_HINT}",
                self,
            )
            warning.setWordWrap(True)
            warning.setFont(theme.fonts().ui_font(11.5, 500))
            warning.setStyleSheet(f"color: {theme.DANGER};")
            layout.addWidget(warning)

        hint = QLabel(
            "As alterações são gravadas nas etiquetas do próprio arquivo de áudio. "
            f"{METADATA_SUPPORTED_HINT}",
            self,
        )
        hint.setWordWrap(True)
        hint.setFont(theme.fonts().ui_font(11.5, 400))
        hint.setStyleSheet(f"color: {theme.MUTED};")
        layout.addWidget(hint)

        layout.addStretch(1)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 6, 0, 0)
        buttons.setSpacing(8)
        buttons.addStretch(1)

        self._cancel_button = QPushButton("Cancelar", self)
        self._cancel_button.setProperty("variant", "ghost")
        self._cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._cancel_button.setFixedHeight(38)
        self._cancel_button.clicked.connect(self.reject)
        buttons.addWidget(self._cancel_button)

        self._save_button = QPushButton("  Salvar", self)
        self._save_button.setProperty("variant", "primary")
        self._save_button.setIcon(icons.icon("check", theme.ACCENT_INK, 15))
        self._save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._save_button.setFixedHeight(38)
        self._save_button.setEnabled(self._editable)
        self._save_button.clicked.connect(self._on_save)
        buttons.addWidget(self._save_button)

        layout.addLayout(buttons)

        for field in (
            self._title_edit,
            self._artist_edit,
            self._album_edit,
            self._track_no_edit,
        ):
            field.textChanged.connect(self._clear_error)
            field.returnPressed.connect(self._on_save)

        self._title_edit.selectAll()
        self._title_edit.setFocus()

    def _clear_error(self) -> None:
        if self._error.isVisible():
            self._error.clear()
            self._error.setVisible(False)

    def _show_error(self, message: str) -> None:
        self._error.setText(message)
        self._error.setVisible(True)

    def fields(self) -> MetadataFields:
        raw_no = self._track_no_edit.text().strip()
        track_no = int(raw_no) if raw_no.isdigit() else 0
        return MetadataFields(
            title=self._title_edit.text().strip(),
            artist=self._artist_edit.text().strip(),
            album=self._album_edit.text().strip(),
            track_no=track_no,
        )

    def set_error(self, message: str) -> None:
        self._show_error(message)

    def _on_save(self) -> None:
        if not self._editable:
            self._show_error(
                f"Não é possível editar os metadados deste formato de arquivo. {METADATA_SUPPORTED_HINT}"
            )
            return
        title = self._title_edit.text().strip()
        if not title:
            self._show_error("Digite um título para a música.")
            self._title_edit.setFocus()
            return
        raw_no = self._track_no_edit.text().strip()
        if raw_no:
            if not raw_no.isdigit():
                self._show_error("Número da faixa inválido (use de 1 a 999).")
                self._track_no_edit.setFocus()
                return
            number = int(raw_no)
            if number < 1 or number > 999:
                self._show_error("Número da faixa inválido (use de 1 a 999).")
                self._track_no_edit.setFocus()
                return
        self.accept()
