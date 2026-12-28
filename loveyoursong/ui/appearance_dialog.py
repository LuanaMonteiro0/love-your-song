"""Diálogo completo de aparência: escala, leitor de letras, menus e prévia ao vivo."""

from __future__ import annotations

import copy
import uuid

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.appearance import (
    ACCENT_PRESETS,
    DEFAULT_APPEARANCE,
    UI_SCALE_CHOICES,
    fit_ui_scale_to_screen,
    is_valid_hex_color,
    sanitize_appearance,
    suggest_ui_scale,
)
from ..core.util import normalize_text
from . import icons, theme
from .window_fit import center_window_on_screen, fitted_size


def _label(text: str, *, size: float = 11.5, weight: int = 500, color: str | None = None) -> QLabel:
    widget = QLabel(text)
    widget.setFont(theme.fonts().ui_font(size, weight))
    widget.setStyleSheet(f"color: {color or theme.MUTED};")
    widget.setWordWrap(True)
    return widget


def _section_label(text: str) -> QLabel:
    widget = QLabel(text)
    widget.setFont(theme.fonts().ui_font(9.5, 700))
    font = widget.font()
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
    widget.setFont(font)
    widget.setStyleSheet(f"color: {theme.FAINT};")
    return widget


def _card(parent: QWidget | None = None) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame(parent)
    frame.setObjectName("appearanceCard")
    frame.setStyleSheet(
        "QFrame#appearanceCard { background-color: rgba(17, 27, 45, 0.72);"
        f" border: 1px solid {theme.BORDER}; border-radius: 14px; }}"
    )
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(15, 13, 15, 14)
    layout.setSpacing(11)
    return frame, layout


class ColorField(QWidget):
    """Amostra clicável + campo hexadecimal editável para uma cor."""

    changed = Signal(str)

    def __init__(self, title: str, value: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.title = title
        self._value = sanitize_appearance({"accent": value})["accent"] if is_valid_hex_color(value) else "#FFB454"
        self._updating = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)
        outer.addWidget(_label(title, size=11, weight=600, color=theme.TEXT_SOFT))
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(7)
        self._swatch = QPushButton(self)
        self._swatch.setObjectName("colorSwatch")
        self._swatch.setFixedSize(36, 30)
        self._swatch.setCursor(Qt.CursorShape.PointingHandCursor)
        self._swatch.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._swatch.setToolTip(f"Escolher cor: {title}")
        self._swatch.clicked.connect(self._choose_color)
        self._edit = QLineEdit(self)
        self._edit.setObjectName("colorHex")
        self._edit.setMaxLength(7)
        self._edit.setFixedWidth(84)
        self._edit.setToolTip("Digite uma cor hexadecimal no formato #RRGGBB")
        self._edit.textChanged.connect(self._on_text_changed)
        row.addWidget(self._swatch)
        row.addWidget(self._edit)
        row.addStretch(1)
        outer.addLayout(row)
        self.setStyleSheet("QLabel { background: transparent; }")
        self.set_color(self._value, emit=False)

    # -- API ---------------------------------------------------------------
    def value(self) -> str:
        text = self._edit.text().strip()
        return text.upper() if is_valid_hex_color(text) else ""

    def is_valid(self) -> bool:
        return is_valid_hex_color(self._edit.text().strip())

    def set_color(self, value: str, *, emit: bool = False) -> None:
        color = sanitize_appearance({"accent": value})["accent"] if is_valid_hex_color(value) else self._value
        self._value = color
        self._updating = True
        try:
            self._edit.setText(color)
            self._edit.setProperty("invalid", False)
            theme.repolish(self._edit)
            self._paint_swatch(color)
        finally:
            self._updating = False
        if emit:
            self.changed.emit(color)

    # -- eventos -----------------------------------------------------------
    def _paint_swatch(self, color: str) -> None:
        self._swatch.setStyleSheet(
            f"QPushButton {{ background-color: {color}; border: 2px solid #40577A; border-radius: 8px; }}"
            f"QPushButton:hover {{ border: 2px solid {theme.TEXT}; }}"
        )

    def _paint_invalid_swatch(self) -> None:
        self._swatch.setStyleSheet(
            f"QPushButton {{ background-color: {theme.FIELD}; border: 2px dashed {theme.DANGER}; border-radius: 8px; }}"
        )

    def _on_text_changed(self, text: str) -> None:
        if self._updating:
            return
        valid = is_valid_hex_color(text.strip())
        self._edit.setProperty("invalid", not valid)
        theme.repolish(self._edit)
        if valid:
            self._value = text.strip().upper()
            self._paint_swatch(self._value)
            self.changed.emit(self._value)
        else:
            self._paint_invalid_swatch()

    def _choose_color(self) -> None:
        initial = QColor(self._value if is_valid_hex_color(self._value) else "#FFB454")
        chosen = QColorDialog.getColor(initial, self, f"Escolher cor — {self.title}")
        if chosen.isValid():
            self.set_color(chosen.name().upper(), emit=True)


class LabeledSlider(QWidget):
    """Controle deslizante com título e valor formatado ao lado."""

    changed = Signal(int)

    def __init__(
        self,
        title: str,
        low: int,
        high: int,
        value: int,
        *,
        suffix: str = "%",
        step: int = 5,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._suffix = suffix
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(_label(title, size=11.5, weight=600, color=theme.TEXT_SOFT))
        header.addStretch(1)
        self._value_label = QLabel(self)
        self._value_label.setFont(theme.fonts().mono_font(11.5, 600))
        self._value_label.setStyleSheet(f"color: {theme.ACCENT_HOVER};")
        self._value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self._value_label)
        outer.addLayout(header)
        self._slider = QSlider(Qt.Orientation.Horizontal, self)
        self._slider.setRange(low, high)
        self._slider.setSingleStep(step)
        self._slider.setPageStep(max(step, (high - low) // 5))
        self._slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self._slider.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._slider.valueChanged.connect(self._on_value_changed)
        outer.addWidget(self._slider)
        self.set_value(value, emit=False)

    def value(self) -> int:
        return int(self._slider.value())

    def set_value(self, value: int, *, emit: bool = False) -> None:
        self._slider.blockSignals(True)
        self._slider.setValue(int(value))
        self._slider.blockSignals(False)
        self._update_label()
        if emit:
            self.changed.emit(self.value())

    def _update_label(self) -> None:
        self._value_label.setText(f"{self.value()}{self._suffix}")

    def _on_value_changed(self, value: int) -> None:
        self._update_label()
        self.changed.emit(int(value))


class AppearancePreview(QWidget):
    """Prévia ao vivo do leitor de letras e dos menus com as cores escolhidas."""

    def __init__(self, settings: dict | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = sanitize_appearance(settings or theme.appearance())
        self.setMinimumSize(260, 380)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_settings(self, settings: dict) -> None:
        self._settings = sanitize_appearance(settings)
        self.update()

    def settings(self) -> dict:
        return dict(self._settings)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        width = float(self.width())
        height = float(self.height())
        painter.fillRect(QRectF(0, 0, width, height), QColor(0, 0, 0, 0))

        # Moldura interna refletindo o fundo e a borda escolhidos para o app.
        s = self._settings
        frame = QRectF(1, 1, width - 2, height - 2)
        bg = QLinearGradient(0, 0, 0, height)
        bg_base = QColor(s.get("app_bg", DEFAULT_APPEARANCE["app_bg"]))
        surface = QColor(s.get("app_surface", DEFAULT_APPEARANCE["app_surface"]))
        bg.setColorAt(0.0, surface if bg_base.name().upper() != "#090E19" else QColor("#0D182A"))
        bg.setColorAt(1.0, bg_base if bg_base.name().upper() != "#090E19" else QColor("#080E19"))
        painter.setPen(QPen(QColor(s.get("app_border", DEFAULT_APPEARANCE["app_border"])), 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(frame, 15, 15)

        margin = 14.0
        content_w = max(80.0, width - margin * 2)
        lyrics_top = 34.0
        lyrics_h = max(180.0, (height - lyrics_top) * 0.58)
        self._paint_lyrics(painter, QRectF(margin, lyrics_top, content_w, lyrics_h))
        menu_top = lyrics_top + lyrics_h + 28.0
        self._paint_menus(painter, menu_top, margin, content_w, height - menu_top - 12.0)
        painter.end()

    def _paint_lyrics(self, painter: QPainter, rect: QRectF) -> None:
        s = self._settings
        small_font = theme.fonts().ui_font(9.0, 700)
        small_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.4)
        painter.setFont(small_font)
        painter.setPen(QColor(theme.FAINT))
        painter.drawText(QRectF(rect.left() + 2, 10, rect.width(), 18), int(Qt.AlignmentFlag.AlignLeft), "LEITOR DE LETRAS")

        panel_color = QColor(s.get("lyrics_panel_color", "#080E1A"))
        panel_color.setAlphaF(max(0.0, min(1.0, int(s.get("lyrics_panel_opacity", 58)) / 100.0)))
        painter.setPen(QPen(QColor(255, 255, 255, 18), 1.0))
        painter.setBrush(panel_color)
        painter.drawRoundedRect(rect, 15, 15)

        family = theme.resolve_lyric_family(s)
        size = max(11.0, 18.0 * int(s.get("lyrics_size", 100)) / 100.0)
        active_font = QFont(family)
        active_font.setPixelSize(int(round(size)))
        active_font.setWeight(QFont.Weight(700))
        normal_font = QFont(family)
        normal_font.setPixelSize(int(round(size)))
        normal_font.setWeight(QFont.Weight(400))
        metrics = QFontMetricsF(normal_font)
        line_h = metrics.height()
        spacing = max(4.0, size * 0.55 * int(s.get("lyrics_line_spacing", 100)) / 100.0)
        lines = [
            ("A luz da manhã", "past", 92),
            ("encontra a sua voz", "active", 255),
            ("E o mundo fica", "next", 176),
            ("mais leve assim", "next", 142),
            ("Só nós dois", "other", 132),
        ]
        total_h = len(lines) * line_h + (len(lines) - 1) * spacing
        y = rect.top() + max(12.0, (rect.height() - total_h) / 2.0)
        painter.save()
        painter.setClipRect(rect.adjusted(6, 6, -6, -6))

        colors = {
            "past": (QColor(s["lyrics_past_color"]), 92),
            "next": (QColor(s["lyrics_next_color"]), 176),
            "other": (QColor(s["lyrics_other_color"]), 132),
        }
        highlight = QColor(s["lyrics_highlight_color"])
        active_color = QColor(s["lyrics_active_color"])
        if highlight.name().upper() == "#FFBB62":
            grad_start, grad_mid, grad_end = QColor("#FFD989"), QColor("#FFBB62"), QColor("#FF9F52")
        else:
            grad_start, grad_mid, grad_end = highlight.lighter(112), highlight, highlight.darker(112)

        for text, kind, _unused in lines:
            text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, max(24.0, rect.width() - 24.0))
            text_w = metrics.horizontalAdvance(text)
            x = rect.center().x() - text_w / 2.0
            baseline = y + metrics.ascent()
            if kind == "active":
                halo = QColor(theme.ACCENT)
                halo.setAlpha(15)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(halo)
                painter.drawRoundedRect(QRectF(x - 12, y - 2, text_w + 24, line_h + 4), 10, 10)
                painter.setFont(active_font)
                pending = QColor(active_color)
                pending.setAlpha(112)
                painter.setPen(pending)
                painter.drawText(QPointF(x, baseline), text)
                # Simula o preenchimento karaokê pela metade.
                painter.save()
                painter.setClipRect(QRectF(x, y, text_w * 0.56, line_h + 2), Qt.ClipOperation.IntersectClip)
                grad = QLinearGradient(x, 0, x + max(1.0, text_w), 0)
                grad.setColorAt(0.0, grad_start)
                grad.setColorAt(0.55, grad_mid)
                grad.setColorAt(1.0, grad_end)
                painter.setPen(QPen(grad, 1))
                painter.drawText(QPointF(x, baseline), text)
                painter.restore()
                # Linha de progresso sob o verso ativo.
                track_w = min(92.0, max(54.0, rect.width() * 0.32))
                track_x = rect.center().x() - track_w / 2.0
                ty = y + line_h + 3
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, 24))
                painter.drawRoundedRect(QRectF(track_x, ty, track_w, 2.4), 1.2, 1.2)
                fill = QLinearGradient(track_x, 0, track_x + track_w, 0)
                fill.setColorAt(0.0, QColor(theme.ACCENT_HOVER))
                fill.setColorAt(1.0, QColor(theme.ACCENT_DEEP))
                painter.setBrush(fill)
                painter.drawRoundedRect(QRectF(track_x, ty, track_w * 0.56, 2.4), 1.2, 1.2)
                y += line_h + spacing + 5
            else:
                base, alpha = colors.get(kind, (active_color, 255))
                base = QColor(base)
                base.setAlpha(alpha)
                painter.setFont(normal_font)
                painter.setPen(base)
                painter.drawText(QPointF(x, baseline), text)
                y += line_h + spacing
        painter.restore()

    def _paint_menus(self, painter: QPainter, top: float, left: float, width: float, available: float) -> None:
        s = self._settings
        small_font = theme.fonts().ui_font(9.0, 700)
        small_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.4)
        painter.setFont(small_font)
        painter.setPen(QColor(theme.FAINT))
        painter.drawText(QRectF(left + 2, top, width, 18), int(Qt.AlignmentFlag.AlignLeft), "MENUS")
        if available <= 52:
            return
        menu_font_size = int(s.get("menu_font_size", 12))
        font = QFont(theme.fonts().ui)
        font.setPixelSize(menu_font_size)
        metrics = QFontMetricsF(font)
        row_h = max(22.0, metrics.height() + 13.0)
        pad = 5.0
        items = [
            ("Tocar agora", False),
            ("Adicionar à playlist", True),
            ("Abrir local do arquivo", False),
        ]
        sep_h = 9.0
        card_h = min(available - 26.0, pad * 2 + len(items) * row_h + sep_h)
        card_rect = QRectF(left, top + 22.0, max(150.0, width), max(60.0, card_h))
        painter.setPen(QPen(QColor(s.get("menu_border", theme.BORDER_STRONG)), 1.0))
        painter.setBrush(QColor(s.get("menu_bg", theme.SURFACE)))
        painter.drawRoundedRect(card_rect, 10, 10)
        painter.setFont(font)
        y = card_rect.top() + pad
        painter.save()
        painter.setClipRect(card_rect.adjusted(1, 1, -1, -1))
        for index, (text, hovered) in enumerate(items):
            row_rect = QRectF(card_rect.left() + pad, y, card_rect.width() - pad * 2, row_h)
            if hovered:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(s.get("menu_hover_bg", theme.SURFACE_HOVER)))
                painter.drawRoundedRect(row_rect, 6, 6)
            painter.setPen(QColor(s.get("menu_hover_text" if hovered else "menu_text", theme.TEXT_SOFT)))
            painter.drawText(
                row_rect.adjusted(10, 0, -10, 0),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                metrics.elidedText(text, Qt.TextElideMode.ElideRight, max(20.0, row_rect.width() - 20.0)),
            )
            y += row_h
            if index == 1:
                painter.setPen(QPen(QColor(s.get("menu_separator", theme.BORDER)), 1.0))
                line_y = y + sep_h / 2.0
                painter.drawLine(QPointF(card_rect.left() + 10, line_y), QPointF(card_rect.right() - 10, line_y))
                y += sep_h
        painter.restore()


class AppearanceDialog(QDialog):
    """Janela de configuração de aparência e tags com navegação, controles e prévia."""

    SECTION_KEYS = ("interface", "lyrics", "menus", "tags")

    def __init__(
        self,
        parent: QWidget | None = None,
        settings: dict | None = None,
        tags: list[dict] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("appearanceDialog")
        self.setWindowTitle("Aparência e acessibilidade")
        self.setModal(True)
        self.setMinimumSize(720, 480)
        self.resize(fitted_size(self, 1040, 720, min_width=720, min_height=480))
        self._loading = False
        self._current = sanitize_appearance(settings if settings is not None else theme.appearance())
        self._result = copy.deepcopy(self._current)
        self._tags: list[dict] = self._sanitize_tag_list(tags or [])
        self._new_tag_color = theme.ACCENT
        self._color_fields: dict[str, ColorField] = {}
        self._sliders: dict[str, LabeledSlider] = {}

        self._work_area = self._system_work_area()
        self._suggested_scale = suggest_ui_scale(self._logical_screen_width())

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 20)
        root.setSpacing(14)

        # -- cabeçalho ------------------------------------------------------
        header = QVBoxLayout()
        header.setContentsMargins(2, 0, 2, 0)
        header.setSpacing(3)
        eyebrow = _section_label("CONFIGURAÇÕES")
        eyebrow.setStyleSheet(f"color: {theme.ACCENT};")
        header.addWidget(eyebrow)
        title = QLabel("Aparência")
        title.setFont(theme.fonts().display_font(27, 700))
        title.setStyleSheet(f"color: {theme.TEXT};")
        header.addWidget(title)
        subtitle = _label(
            "Ajuste escala, letras e menus para ler com conforto — inclusive em monitores 4K.",
            size=12.5,
            color=theme.MUTED,
        )
        header.addWidget(subtitle)
        root.addLayout(header)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(16)

        self._nav = QListWidget(self)
        self._nav.setObjectName("appearanceNav")
        self._nav.setFixedWidth(178)
        self._nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._nav.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for label, key in (
            ("Interface", "interface"),
            ("Leitor de letras", "lyrics"),
            ("Menus", "menus"),
            ("Tags", "tags"),
        ):
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            self._nav.addItem(item)
        body.addWidget(self._nav)

        self._stack = QStackedWidget(self)
        self._stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._stack.addWidget(self._build_interface_page())
        self._stack.addWidget(self._build_lyrics_page())
        self._stack.addWidget(self._build_menus_page())
        self._stack.addWidget(self._build_tags_page())
        body.addWidget(self._stack, 1)

        preview_card = QFrame(self)
        preview_card.setObjectName("previewCard")
        preview_card.setFixedWidth(302)
        preview_card.setStyleSheet(
            "QFrame#previewCard { background-color: rgba(15, 24, 40, 0.92);"
            f" border: 1px solid {theme.BORDER}; border-radius: 18px; }}"
        )
        preview_layout = QVBoxLayout(preview_card)
        preview_layout.setContentsMargins(13, 13, 13, 12)
        preview_layout.setSpacing(8)
        preview_layout.addWidget(_section_label("PRÉ-VISUALIZAÇÃO"))
        self._preview = AppearancePreview(self._current, preview_card)
        preview_layout.addWidget(self._preview, 1)
        preview_layout.addWidget(
            _label(
                "Letras e menus são atualizados na hora ao aplicar. A escala geral entra ao reiniciar.",
                size=10.5,
                color=theme.FAINT,
            )
        )
        body.addWidget(preview_card)
        root.addLayout(body, 1)

        # -- rodapé ---------------------------------------------------------
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 2, 0, 0)
        footer.setSpacing(10)
        reset_button = QPushButton("Restaurar padrão", self)
        reset_button.setProperty("variant", "soft")
        reset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        reset_button.clicked.connect(self.restore_defaults)
        footer.addWidget(reset_button)
        footer.addStretch(1)
        cancel_button = QPushButton("Cancelar", self)
        cancel_button.setProperty("variant", "soft")
        cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        cancel_button.clicked.connect(self.reject)
        footer.addWidget(cancel_button)
        apply_button = QPushButton("Aplicar", self)
        apply_button.setProperty("variant", "primary")
        apply_button.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_button.setDefault(True)
        apply_button.setAutoDefault(False)
        apply_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        apply_button.clicked.connect(self._on_apply)
        footer.addWidget(apply_button)
        root.addLayout(footer)

        self._nav.currentRowChanged.connect(self._stack.setCurrentIndex)
        self._nav.setCurrentRow(0)
        self.set_settings(self._current)

    # -- construção das páginas -------------------------------------------
    def _scroll_page(self, content: QWidget) -> QScrollArea:
        scroll = QScrollArea(self)
        scroll.setObjectName("appearanceScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea#appearanceScroll { background: transparent; border: none; }"
            "QScrollArea#appearanceScroll > QWidget > QWidget { background: transparent; }"
        )
        scroll.setWidget(content)
        return scroll

    def _system_work_area(self) -> tuple[float, float] | None:
        try:
            from ..app import _windows_logical_work_area

            area = _windows_logical_work_area()
            if area is not None:
                return area
        except Exception:
            pass
        screen = self.screen()
        if screen is None:
            try:
                from PySide6.QtGui import QGuiApplication

                screen = QGuiApplication.primaryScreen()
            except Exception:
                screen = None
        if screen is None:
            return None
        try:
            avail = screen.availableGeometry()
            return float(avail.width()), float(avail.height())
        except Exception:
            return None

    def _logical_screen_width(self) -> float:
        if self._work_area is not None:
            return self._work_area[0]
        return 0.0

    def _update_scale_hint(self) -> None:
        if not hasattr(self, "_scale_hint"):
            return
        detected = int(round(self._logical_screen_width()))
        if self._work_area is not None:
            avail_w, avail_h = self._work_area
        else:
            avail_w, avail_h = None, None
        selected = int(self._current.get("ui_scale", 0) or 0)
        desired = selected if selected > 0 else self._suggested_scale
        effective = fit_ui_scale_to_screen(desired, avail_w, avail_h)
        if detected > 0:
            base = f"Monitor detectado: {detected} px lógicos · sugestão para esta tela: {self._suggested_scale}%."
        else:
            base = "Dica: em monitores 4K, experimente 150% ou 200%."
        if selected > 0 and effective < selected:
            base += f" Nesta tela, {selected}% é limitado a {effective}% para a janela caber inteira."
        self._scale_hint.setText(base)

    def _build_interface_page(self) -> QScrollArea:
        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 10, 6)
        layout.setSpacing(14)
        layout.addWidget(_section_label("TELA E CONFORTO VISUAL"))

        card, card_layout = _card(content)
        card_layout.addWidget(_label("Escala da interface", size=13, weight=700, color=theme.TEXT))
        self._scale_combo = QComboBox(card)
        self._scale_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self._scale_combo.setToolTip("Escolha o tamanho geral da interface")
        self._scale_combo.addItem(
            f"Automático — {self._suggested_scale}% nesta tela", 0
        )
        for scale in UI_SCALE_CHOICES[1:]:
            suffix = " — padrão" if scale == 100 else ""
            self._scale_combo.addItem(f"{scale}%{suffix}", scale)
        self._scale_combo.currentIndexChanged.connect(self._on_scale_changed)
        card_layout.addWidget(self._scale_combo)
        card_layout.addWidget(
            _label(
                "Aumenta proporcionalmente textos, ícones, espaçamentos e botões. "
                "Em monitores 4K, 150% ou 200% costuma resolver a leitura. "
                "Essa escala é aplicada quando o aplicativo é reiniciado.",
                size=11.5,
                color=theme.MUTED,
            )
        )
        self._scale_hint = _label("", size=10.5, color=theme.FAINT)
        card_layout.addWidget(self._scale_hint)
        self._update_scale_hint()
        layout.addWidget(card)

        accent_card, accent_layout = _card(content)
        accent_layout.addWidget(_label("Cor de destaque", size=13, weight=700, color=theme.TEXT))
        accent_layout.addWidget(
            _label(
                "Usada em botões principais, destaques, barra de reprodução e no brilho do leitor de letras.",
                size=11,
                color=theme.MUTED,
            )
        )
        presets_row = QHBoxLayout()
        presets_row.setContentsMargins(0, 1, 0, 1)
        presets_row.setSpacing(9)
        for name, color_hex in ACCENT_PRESETS:
            button = QPushButton(accent_card)
            button.setFixedSize(34, 34)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setToolTip(name)
            button.setStyleSheet(
                f"QPushButton {{ background-color: {color_hex}; border: 2px solid #3D5478; border-radius: 17px; }}"
                "QPushButton:hover { border: 2px solid #FFFFFF; }"
                "QPushButton:pressed { border: 2px solid #0A101C; }"
            )
            button.clicked.connect(
                lambda checked=False, value=color_hex: self._color_fields["accent"].set_color(value, emit=True)
            )
            presets_row.addWidget(button)
        presets_row.addStretch(1)
        accent_layout.addLayout(presets_row)
        accent_field = ColorField("Cor personalizada", self._current["accent"], accent_card)
        accent_field.changed.connect(lambda value: self._on_color_changed("accent", value))
        self._color_fields["accent"] = accent_field
        accent_layout.addWidget(accent_field)
        layout.addWidget(accent_card)

        app_colors_card, app_colors_layout = _card(content)
        app_colors_layout.addWidget(_label("Cores gerais do app", size=13, weight=700, color=theme.TEXT))
        app_colors_layout.addWidget(
            _label(
                "Personalize fundos, superfícies, bordas, textos e destaques de todo o aplicativo.",
                size=11,
                color=theme.MUTED,
            )
        )
        app_grid = QGridLayout()
        app_grid.setContentsMargins(0, 1, 0, 0)
        app_grid.setHorizontalSpacing(14)
        app_grid.setVerticalSpacing(10)
        app_color_specs = (
            ("app_bg", "Fundo principal"),
            ("app_sidebar_bg", "Barra lateral e player"),
            ("app_surface", "Cartões e superfícies"),
            ("app_field_bg", "Campos e filtros"),
            ("app_border", "Bordas e linhas"),
            ("app_text", "Texto principal"),
            ("app_text_soft", "Texto suave"),
            ("app_muted", "Texto secundário"),
            ("app_faint", "Texto discreto"),
            ("app_mint", "Destaque LRC / menta"),
            ("app_danger", "Alerta / erro"),
        )
        for index, (key, title) in enumerate(app_color_specs):
            field = ColorField(title, self._current[key], app_colors_card)
            field.changed.connect(lambda value, k=key: self._on_color_changed(k, value))
            self._color_fields[key] = field
            app_grid.addWidget(field, index // 2, index % 2)
        app_grid.setColumnStretch(0, 1)
        app_grid.setColumnStretch(1, 1)
        app_colors_layout.addLayout(app_grid)
        layout.addWidget(app_colors_card)
        layout.addStretch(1)
        return self._scroll_page(content)

    def _build_lyrics_page(self) -> QScrollArea:
        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 10, 6)
        layout.setSpacing(14)
        layout.addWidget(_section_label("LEITOR DE LETRAS"))

        font_card, font_layout = _card(content)
        font_layout.addWidget(_label("Fonte e tamanho", size=13, weight=700, color=theme.TEXT))
        font_row = QHBoxLayout()
        font_row.setContentsMargins(0, 0, 0, 0)
        font_row.setSpacing(10)
        font_row.addWidget(_label("Fonte das letras", size=11.5, weight=600, color=theme.TEXT_SOFT))
        font_row.addStretch(1)
        self._lyrics_font_combo = QComboBox(font_card)
        self._lyrics_font_combo.setMinimumWidth(206)
        self._lyrics_font_combo.setMaxVisibleItems(16)
        self._lyrics_font_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lyrics_font_combo.addItem(f"Padrão do app ({theme.default_lyric_family()})", "")
        try:
            families = sorted(QFontDatabase.families(), key=lambda name: name.casefold())
        except Exception:
            families = []
        for family in families:
            if family != theme.default_lyric_family():
                self._lyrics_font_combo.addItem(family, family)
        current_family = self._current.get("lyrics_font", "")
        if current_family and self._lyrics_font_combo.findData(current_family) < 0:
            self._lyrics_font_combo.addItem(current_family, current_family)
        self._lyrics_font_combo.currentIndexChanged.connect(self._on_lyrics_font_changed)
        font_row.addWidget(self._lyrics_font_combo)
        font_layout.addLayout(font_row)

        for key, title, low, high, suffix, step in (
            ("lyrics_size", "Tamanho da letra", 70, 180, "%", 5),
            ("lyrics_line_spacing", "Espaçamento entre linhas", 70, 170, "%", 5),
            ("lyrics_panel_opacity", "Opacidade do fundo do painel", 0, 100, "%", 5),
        ):
            slider = LabeledSlider(
                title, low, high, int(self._current[key]), suffix=suffix, step=step, parent=font_card
            )
            slider.changed.connect(lambda value, k=key: self._on_slider_changed(k, value))
            self._sliders[key] = slider
            font_layout.addWidget(slider)
        font_layout.addWidget(
            _label(
                "O tamanho da letra também adapta a quebra de linha e a rolagem automática do leitor.",
                size=10.5,
                color=theme.FAINT,
            )
        )
        layout.addWidget(font_card)

        colors_card, colors_layout = _card(content)
        colors_layout.addWidget(_label("Cores das letras", size=13, weight=700, color=theme.TEXT))
        colors_layout.addWidget(
            _label(
                "Escolha as cores para o verso atual, karaokê, próximos versos, versos anteriores e letras sem sincronia.",
                size=11,
                color=theme.MUTED,
            )
        )
        grid = QGridLayout()
        grid.setContentsMargins(0, 1, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        lyrics_color_specs = (
            ("lyrics_active_color", "Verso ativo"),
            ("lyrics_highlight_color", "Destaque karaokê"),
            ("lyrics_next_color", "Próximo verso"),
            ("lyrics_past_color", "Versos anteriores"),
            ("lyrics_other_color", "Demais versos"),
            ("lyrics_plain_color", "Letra sem sincronia"),
            ("lyrics_panel_color", "Fundo do painel"),
        )
        for index, (key, title) in enumerate(lyrics_color_specs):
            field = ColorField(title, self._current[key], colors_card)
            field.changed.connect(lambda value, k=key: self._on_color_changed(k, value))
            self._color_fields[key] = field
            grid.addWidget(field, index // 2, index % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        colors_layout.addLayout(grid)
        layout.addWidget(colors_card)
        layout.addStretch(1)
        return self._scroll_page(content)

    def _build_menus_page(self) -> QScrollArea:
        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 10, 6)
        layout.setSpacing(14)
        layout.addWidget(_section_label("MENUS"))

        size_card, size_layout = _card(content)
        size_layout.addWidget(_label("Fonte dos menus", size=13, weight=700, color=theme.TEXT))
        menu_size = LabeledSlider(
            "Tamanho da fonte dos menus",
            9,
            22,
            int(self._current["menu_font_size"]),
            suffix=" px",
            step=1,
            parent=size_card,
        )
        menu_size.changed.connect(lambda value: self._on_slider_changed("menu_font_size", value))
        self._sliders["menu_font_size"] = menu_size
        size_layout.addWidget(menu_size)
        size_layout.addWidget(
            _label(
                "Vale para menus de contexto, menus de playlist, seletores e dicas do aplicativo. "
                "O espaçamento interno acompanha o tamanho escolhido.",
                size=11,
                color=theme.MUTED,
            )
        )
        layout.addWidget(size_card)

        colors_card, colors_layout = _card(content)
        colors_layout.addWidget(_label("Cores dos menus", size=13, weight=700, color=theme.TEXT))
        colors_layout.addWidget(
            _label(
                "Personalize o fundo, o texto e o realce do item sob o cursor.",
                size=11,
                color=theme.MUTED,
            )
        )
        grid = QGridLayout()
        grid.setContentsMargins(0, 1, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        menu_color_specs = (
            ("menu_bg", "Fundo"),
            ("menu_text", "Texto"),
            ("menu_hover_bg", "Fundo em destaque"),
            ("menu_hover_text", "Texto em destaque"),
            ("menu_border", "Borda"),
            ("menu_separator", "Separador"),
        )
        for index, (key, title) in enumerate(menu_color_specs):
            field = ColorField(title, self._current[key], colors_card)
            field.changed.connect(lambda value, k=key: self._on_color_changed(k, value))
            self._color_fields[key] = field
            grid.addWidget(field, index // 2, index % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        colors_layout.addLayout(grid)
        layout.addWidget(colors_card)
        layout.addStretch(1)
        return self._scroll_page(content)

    def _build_tags_page(self) -> QScrollArea:
        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 10, 6)
        layout.setSpacing(14)
        layout.addWidget(_section_label("TAGS DE MÚSICAS"))

        create_card, create_layout = _card(content)
        create_layout.addWidget(_label("Nova tag", size=13, weight=700, color=theme.TEXT))
        create_layout.addWidget(
            _label(
                "Crie tags para organizar e filtrar suas músicas. "
                "Depois de criadas, associe-as clicando com o botão direito em qualquer faixa.",
                size=11.5,
                color=theme.MUTED,
            )
        )
        row = QHBoxLayout()
        row.setContentsMargins(0, 2, 0, 0)
        row.setSpacing(8)
        self._tag_input = QLineEdit(create_card)
        self._tag_input.setObjectName("tagNameInput")
        self._tag_input.setMaxLength(40)
        self._tag_input.setPlaceholderText("Ex.: Relax, Treino, Viagem…")
        self._tag_input.setFixedHeight(36)
        self._tag_input.installEventFilter(self)
        row.addWidget(self._tag_input, 1)
        self._new_tag_color_button = QPushButton(create_card)
        self._new_tag_color_button.setObjectName("newTagColorButton")
        self._new_tag_color_button.setFixedSize(36, 36)
        self._new_tag_color_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_tag_color_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._new_tag_color_button.setToolTip("Escolher cor da nova tag")
        self._new_tag_color_button.clicked.connect(self._choose_new_tag_color)
        self._paint_tag_swatch(self._new_tag_color_button, self._new_tag_color, radius=10)
        row.addWidget(self._new_tag_color_button)
        self._add_tag_button = QPushButton("Criar tag", create_card)
        self._add_tag_button.setObjectName("createTagButton")
        self._add_tag_button.setProperty("variant", "primary")
        self._add_tag_button.setAutoDefault(False)
        self._add_tag_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_tag_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._add_tag_button.setFixedHeight(36)
        self._add_tag_button.clicked.connect(self._on_add_tag_clicked)
        row.addWidget(self._add_tag_button)
        create_layout.addLayout(row)

        self._tag_feedback = _label("", size=10.5, color=theme.DANGER)
        self._tag_feedback.setVisible(False)
        create_layout.addWidget(self._tag_feedback)
        layout.addWidget(create_card)

        list_card, list_layout = _card(content)
        list_layout.addWidget(_label("Tags criadas", size=13, weight=700, color=theme.TEXT))
        self._tags_list_host = QWidget(list_card)
        self._tags_list_host.setStyleSheet("background: transparent;")
        self._tags_list_layout = QVBoxLayout(self._tags_list_host)
        self._tags_list_layout.setContentsMargins(0, 0, 0, 0)
        self._tags_list_layout.setSpacing(6)
        list_layout.addWidget(self._tags_list_host)
        layout.addWidget(list_card)
        layout.addStretch(1)
        self._rebuild_tags_list()
        return self._scroll_page(content)

    def _rebuild_tags_list(self) -> None:
        while self._tags_list_layout.count():
            item = self._tags_list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        if not self._tags:
            empty = _label(
                "Nenhuma tag criada ainda. Use o campo acima para criar a primeira.",
                size=11.5,
                color=theme.FAINT,
            )
            self._tags_list_layout.addWidget(empty)
            return
        for tag in self._tags:
            row_frame = QFrame(self._tags_list_host)
            row_frame.setStyleSheet(
                f"QFrame {{ background-color: rgba(11, 18, 32, 0.72);"
                f" border: 1px solid {theme.BORDER}; border-radius: 10px; }}"
            )
            row_layout = QHBoxLayout(row_frame)
            row_layout.setContentsMargins(12, 7, 8, 7)
            row_layout.setSpacing(8)
            tag_color = tag.get("color") or theme.ACCENT
            icon_label = QLabel(row_frame)
            icon_label.setPixmap(icons.pixmap("tag", tag_color, 14))
            icon_label.setFixedSize(16, 16)
            icon_label.setStyleSheet("border: none; background: transparent;")
            row_layout.addWidget(icon_label)
            name_label = QLabel(tag["name"], row_frame)
            name_label.setFont(theme.fonts().ui_font(12, 600))
            name_label.setStyleSheet(f"color: {theme.TEXT}; border: none; background: transparent;")
            row_layout.addWidget(name_label, 1)
            color_button = QPushButton(row_frame)
            color_button.setFixedSize(28, 28)
            color_button.setCursor(Qt.CursorShape.PointingHandCursor)
            color_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            color_button.setToolTip(f"Alterar cor da tag “{tag['name']}” ({tag_color})")
            self._paint_tag_swatch(color_button, tag_color, radius=8)
            color_button.clicked.connect(
                lambda checked=False, tid=tag["id"], current=tag_color: self._choose_tag_color(tid, current)
            )
            row_layout.addWidget(color_button)
            remove_button = QPushButton("Excluir", row_frame)
            remove_button.setProperty("variant", "soft")
            remove_button.setCursor(Qt.CursorShape.PointingHandCursor)
            remove_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            remove_button.setFixedHeight(28)
            remove_button.setToolTip(f"Excluir a tag “{tag['name']}”")
            remove_button.clicked.connect(
                lambda checked=False, tid=tag["id"]: self.remove_tag(tid)
            )
            row_layout.addWidget(remove_button)
            self._tags_list_layout.addWidget(row_frame)

    def _show_tag_feedback(self, message: str, *, error: bool = True) -> None:
        self._tag_feedback.setStyleSheet(f"color: {theme.DANGER if error else theme.MINT_SOFT};")
        self._tag_feedback.setText(message)
        self._tag_feedback.setVisible(bool(message))

    @staticmethod
    def _sanitize_tag_list(tags: list[dict]) -> list[dict]:
        cleaned: list[dict] = []
        for item in tags:
            if not isinstance(item, dict) or not item.get("id") or not item.get("name"):
                continue
            entry: dict = {"id": str(item["id"]), "name": str(item["name"])}
            raw_color = str(item.get("color", "") or "").strip().upper()
            if is_valid_hex_color(raw_color):
                entry["color"] = raw_color
            cleaned.append(entry)
        return cleaned

    @staticmethod
    def _paint_tag_swatch(button: QPushButton, color_hex: str, *, radius: int = 8) -> None:
        button.setStyleSheet(
            f"QPushButton {{ background-color: {color_hex}; border: 2px solid #40577A; border-radius: {radius}px; }}"
            f"QPushButton:hover {{ border: 2px solid {theme.TEXT}; }}"
        )

    def _choose_new_tag_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._new_tag_color), self, "Escolher cor da nova tag")
        if chosen.isValid():
            self._new_tag_color = chosen.name().upper()
            self._paint_tag_swatch(self._new_tag_color_button, self._new_tag_color, radius=10)

    def _choose_tag_color(self, tag_id: str, current_color: str) -> None:
        chosen = QColorDialog.getColor(QColor(current_color), self, "Escolher cor da tag")
        if chosen.isValid():
            self.set_tag_color(tag_id, chosen.name().upper())

    def _on_add_tag_clicked(self) -> None:
        if self.add_tag(self._tag_input.text(), color=self._new_tag_color) is not None:
            self._tag_input.clear()
            self._tag_input.setFocus()

    def tags(self) -> list[dict]:
        return copy.deepcopy(self._tags)

    def set_tags(self, tags: list[dict]) -> None:
        self._tags = self._sanitize_tag_list(tags or [])
        self._rebuild_tags_list()

    def set_tag_color(self, tag_id: str, color: str) -> bool:
        candidate = str(color or "").strip().upper()
        for tag in self._tags:
            if tag["id"] == tag_id:
                if is_valid_hex_color(candidate):
                    tag["color"] = candidate
                else:
                    tag.pop("color", None)
                self._rebuild_tags_list()
                self._show_tag_feedback("Cor da tag atualizada. Clique em Aplicar para salvar.", error=False)
                return True
        return False

    def add_tag(self, name: str, color: str = "") -> dict | None:
        cleaned = " ".join(str(name).strip().split())[:40]
        if not cleaned:
            self._show_tag_feedback("Digite um nome para a tag.")
            return None
        key = normalize_text(cleaned)
        if any(normalize_text(item["name"]) == key for item in self._tags):
            self._show_tag_feedback("Já existe uma tag com esse nome.")
            return None
        tag: dict = {"id": uuid.uuid4().hex, "name": cleaned}
        candidate = str(color or "").strip().upper()
        if is_valid_hex_color(candidate):
            tag["color"] = candidate
        self._tags.append(tag)
        self._rebuild_tags_list()
        self._show_tag_feedback(f"Tag “{cleaned}” adicionada. Clique em Aplicar para salvar.", error=False)
        return copy.deepcopy(tag)

    def remove_tag(self, tag_id: str) -> bool:
        before = len(self._tags)
        self._tags = [item for item in self._tags if item["id"] != tag_id]
        if len(self._tags) == before:
            return False
        self._rebuild_tags_list()
        self._show_tag_feedback("Tag removida. Clique em Aplicar para salvar.", error=False)
        return True

    # -- estado ------------------------------------------------------------
    def settings(self) -> dict:
        return sanitize_appearance(self._current)

    def set_settings(self, settings: dict) -> None:
        data = sanitize_appearance(settings)
        self._loading = True
        try:
            self._current = copy.deepcopy(data)
            scale_index = self._scale_combo.findData(int(data["ui_scale"]))
            self._scale_combo.setCurrentIndex(max(0, scale_index))
            font_index = self._lyrics_font_combo.findData(str(data.get("lyrics_font", "")))
            self._lyrics_font_combo.setCurrentIndex(max(0, font_index))
            for key, slider in self._sliders.items():
                slider.set_value(int(data[key]), emit=False)
            for key, field in self._color_fields.items():
                field.set_color(data[key], emit=False)
            self._preview.set_settings(self._current)
            self._update_scale_hint()
        finally:
            self._loading = False

    def restore_defaults(self) -> None:
        self.set_settings(DEFAULT_APPEARANCE)

    def select_section(self, section: str | int) -> None:
        if isinstance(section, int):
            index = max(0, min(self._nav.count() - 1, section))
        else:
            index = self.SECTION_KEYS.index(section) if section in self.SECTION_KEYS else 0
        self._nav.setCurrentRow(index)
        self._stack.setCurrentIndex(index)

    def current_section(self) -> str:
        return self.SECTION_KEYS[max(0, min(len(self.SECTION_KEYS) - 1, self._stack.currentIndex()))]

    def color_field(self, key: str) -> ColorField:
        return self._color_fields[key]

    def slider(self, key: str) -> LabeledSlider:
        return self._sliders[key]

    # -- eventos dos controles --------------------------------------------
    def _refresh_preview(self) -> None:
        if not self._loading:
            self._preview.set_settings(self._current)

    def _on_scale_changed(self, _index: int) -> None:
        if self._loading:
            return
        value = self._scale_combo.currentData()
        self._current["ui_scale"] = int(value) if value is not None else 0
        self._update_scale_hint()
        self._refresh_preview()

    def _on_lyrics_font_changed(self, _index: int) -> None:
        if self._loading:
            return
        self._current["lyrics_font"] = str(self._lyrics_font_combo.currentData() or "")
        self._refresh_preview()

    def _on_slider_changed(self, key: str, value: int) -> None:
        if self._loading:
            return
        self._current[key] = int(value)
        self._refresh_preview()

    def _on_color_changed(self, key: str, value: str) -> None:
        if self._loading:
            return
        if is_valid_hex_color(value):
            self._current[key] = value.upper()
            self._refresh_preview()

    def _on_apply(self) -> None:
        invalid = [field.title for field in self._color_fields.values() if not field.is_valid()]
        if invalid:
            QMessageBox.warning(
                self,
                "Cor inválida",
                "Use o formato hexadecimal #RRGGBB em: " + ", ".join(invalid) + ".",
            )
            return
        self._result = self.settings()
        self.accept()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if (
            watched is getattr(self, "_tag_input", None)
            and event.type() == QEvent.Type.KeyPress
            and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        ):
            self._on_add_tag_clicked()
            return True
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        center_window_on_screen(self)
        theme.apply_dark_title_bar(self)
