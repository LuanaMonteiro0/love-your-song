"""Botões, sliders e avisos flutuantes desenhados com QPainter."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QAbstractButton, QGraphicsOpacityEffect, QWidget

from . import icons, theme


class ElidedLabel(QWidget):
    """Rótulo de uma linha que corta com reticências e mostra o texto completo no tooltip."""

    clicked = Signal()

    def __init__(
        self,
        text: str = "",
        parent: QWidget | None = None,
        *,
        font=None,
        color: str = theme.TEXT,
        align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    ) -> None:
        super().__init__(parent)
        self._text = text
        self._color = QColor(color)
        self._align = align
        self._font = font or theme.fonts().ui_font(13, 500)
        self.setSizePolicy(self.sizePolicy().Policy.Expanding, self.sizePolicy().Policy.Fixed)
        self._apply_height()

    def _apply_height(self) -> None:
        metrics = QFontMetricsF(self._font)
        height = int(metrics.height() + 3)
        self.setFixedHeight(height)
        self.setMinimumWidth(20)

    def setText(self, text: str) -> None:  # noqa: N802
        self._text = text or ""
        self.setToolTip(self._text)
        self.update()

    def text(self) -> str:
        return self._text

    def set_font(self, font) -> None:  # type: ignore[override]
        self._font = font
        self._apply_height()
        self.updateGeometry()
        self.update()

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def sizeHint(self):  # noqa: N802
        metrics = QFontMetricsF(self._font)
        return QSize(int(min(420.0, metrics.horizontalAdvance(self._text) + 8)), int(metrics.height() + 3))

    def minimumSizeHint(self):  # noqa: N802
        return QSize(20, int(QFontMetricsF(self._font).height() + 3))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setFont(self._font)
        painter.setPen(self._color)
        metrics = QFontMetricsF(self._font)
        elided = metrics.elidedText(self._text, Qt.TextElideMode.ElideRight, max(8.0, self.width() - 2))
        painter.drawText(QRectF(0, 0, self.width(), self.height()), int(self._align), elided)
        painter.end()


class IconButton(QAbstractButton):
    """Botão de ícone com brilho suave ao passar o mouse e estado ativo opcional."""

    def __init__(
        self,
        parent: QWidget | None = None,
        icon_name: str = "play",
        *,
        size: int = 36,
        icon_size: int = 20,
        color: str = theme.MUTED,
        hover_color: str = theme.TEXT,
        active_color: str | None = None,
        hover_bg: bool = True,
        active_bg: bool = False,
        tooltip: str = "",
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._icon_size = icon_size
        self._color = color
        self._hover_color = hover_color
        self._active_color = theme.ACCENT if active_color is None else active_color
        self._active_is_default = active_color is None or active_color == theme.ACCENT
        self._hover_bg = hover_bg
        self._active_bg = active_bg
        self._hovered = False
        self._active = False
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        if tooltip:
            self.setToolTip(tooltip)

    # -- API ---------------------------------------------------------------
    def set_icon_name(self, name: str) -> None:
        if name != self._icon_name:
            self._icon_name = name
            self.update()

    def set_active(self, active: bool) -> None:
        active = bool(active)
        if active != self._active:
            self._active = active
            self.update()

    def is_active(self) -> bool:
        return self._active

    def set_colors(
        self,
        *,
        color: str | None = None,
        hover_color: str | None = None,
        active_color: str | None = None,
    ) -> None:
        if color is not None:
            self._color = color
        if hover_color is not None:
            self._hover_color = hover_color
        if active_color is not None:
            self._active_color = active_color
            self._active_is_default = active_color == theme.ACCENT
        self.update()

    # -- eventos -----------------------------------------------------------
    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        enabled = self.isEnabled()
        hovered = self._hovered and enabled
        down = self.isDown() and enabled

        if self._hover_bg and (hovered or down):
            if self._active_bg and self._active:
                background = QColor(theme.ACCENT)
                background.setAlpha(42)
            else:
                background = QColor(255, 255, 255, 26 if down else 16)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(background)
            painter.drawEllipse(rect.adjusted(3, 3, -3, -3))

        if not enabled:
            color = theme.FAINT
            alpha = 130
        elif self._active:
            color = theme.ACCENT if self._active_is_default else self._active_color
            alpha = 255
        elif hovered or down:
            color = self._hover_color
            alpha = 255
        else:
            color = self._color
            alpha = 255

        pixmap = icons.pixmap(self._icon_name, color, self._icon_size)
        target = QRectF(
            (rect.width() - self._icon_size) / 2,
            (rect.height() - self._icon_size) / 2,
            self._icon_size,
            self._icon_size,
        )
        painter.setOpacity(alpha / 255)
        painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
        painter.end()


class PlayButton(QAbstractButton):
    """Botão principal: círculo dourado com play/pause em tinta escura."""

    def __init__(self, parent: QWidget | None = None, size: int = 52) -> None:
        super().__init__(parent)
        self._size = size
        self._playing = False
        self._hovered = False
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setToolTip("Tocar (Espaço)")

    def set_playing(self, playing: bool) -> None:
        playing = bool(playing)
        if playing != self._playing:
            self._playing = playing
            self.setToolTip("Pausar (Espaço)" if playing else "Tocar (Espaço)")
            self.update()

    def is_playing(self) -> bool:
        return self._playing

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        enabled = self.isEnabled()
        hovered = self._hovered and enabled
        down = self.isDown() and enabled

        circle = rect.adjusted(4, 3, -4, -5)
        if down:
            circle = circle.adjusted(1, 1, -1, -1)
        else:
            circle = circle.adjusted(-1, -1, 1, 1)

        # Sombra quente sob o círculo.
        if enabled:
            shadow_color = QColor(theme.ACCENT_DEEP)
            for index in range(5):
                grow = index * 1.5
                shadow = circle.adjusted(-grow, -grow + 4 + index, grow, grow + 4 + index)
                painter.setPen(Qt.PenStyle.NoPen)
                shadow_color.setAlpha(max(3, 26 - index * 5))
                painter.setBrush(shadow_color)
                painter.drawEllipse(shadow)

        if not enabled:
            gradient = QLinearGradient(circle.topLeft(), circle.bottomRight())
            gradient.setColorAt(0.0, QColor("#263550"))
            gradient.setColorAt(1.0, QColor("#1B2840"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(gradient)
            painter.drawEllipse(circle)
            painter.setBrush(QColor("#6E7E99"))
            painter.drawRoundedRect(QRectF(circle.center().x() - 7, circle.center().y() - 8, 4.4, 16), 1.6, 1.6)
            painter.drawRoundedRect(QRectF(circle.center().x() + 2.6, circle.center().y() - 8, 4.4, 16), 1.6, 1.6)
            painter.end()
            return

        gradient = QLinearGradient(circle.topLeft(), circle.bottomRight())
        if theme.ACCENT == "#FFB454":
            if down:
                gradient.setColorAt(0.0, QColor("#F3A548"))
                gradient.setColorAt(1.0, QColor("#E08A38"))
            elif hovered:
                gradient.setColorAt(0.0, QColor("#FFD07C"))
                gradient.setColorAt(0.55, QColor("#FFBC60"))
                gradient.setColorAt(1.0, QColor("#FF8B5C"))
            else:
                gradient.setColorAt(0.0, QColor("#FFC56A"))
                gradient.setColorAt(0.55, QColor("#FFAE4A"))
                gradient.setColorAt(1.0, QColor("#FF8758"))
        else:
            accent = QColor(theme.ACCENT)
            if down:
                pressed = QColor(theme.ACCENT_PRESSED)
                gradient.setColorAt(0.0, pressed)
                gradient.setColorAt(1.0, pressed.darker(112))
            elif hovered:
                gradient.setColorAt(0.0, accent.lighter(113))
                gradient.setColorAt(0.55, QColor(theme.ACCENT_HOVER))
                gradient.setColorAt(1.0, QColor(theme.ACCENT_DEEP))
            else:
                gradient.setColorAt(0.0, accent.lighter(108))
                gradient.setColorAt(0.55, accent)
                gradient.setColorAt(1.0, QColor(theme.ACCENT_DEEP))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(circle)

        # Brilho de vidro no topo.
        painter.save()
        clip = QPainterPath()
        clip.addEllipse(circle)
        painter.setClipPath(clip)
        gloss = QLinearGradient(0, circle.top(), 0, circle.center().y() + 4)
        gloss.setColorAt(0.0, QColor(255, 255, 255, 92))
        gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(QRectF(circle.left(), circle.top(), circle.width(), circle.height() / 2 + 6), gloss)
        painter.restore()

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 70), 1.0))
        painter.drawEllipse(circle.adjusted(0.5, 0.5, -0.5, -0.5))

        icon_name = "pause" if self._playing else "play"
        icon_size = 21
        pixmap = icons.pixmap(icon_name, theme.ACCENT_INK, icon_size)
        shift = 0.0 if self._playing else 1.5
        target = QRectF(
            circle.center().x() - icon_size / 2 + shift,
            circle.center().y() - icon_size / 2,
            icon_size,
            icon_size,
        )
        painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
        painter.end()


class GrooveSlider(QWidget):
    """Barra deslizante fina e elegante.

    * ``live=True`` (volume): emite ``valueChanged`` enquanto arrasta.
    * ``live=False`` (progresso): emite ``scrubbing`` durante o arrasto (para o
      relógio acompanhar) e ``valueChanged`` ao soltar (para buscar no áudio).
    """

    valueChanged = Signal(int)
    scrubbing = Signal(int)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        live: bool = False,
        maximum: int = 100,
        track_height: int = 4,
        thumb_radius: float = 6.0,
        widget_height: int = 26,
    ) -> None:
        super().__init__(parent)
        self._live = live
        self._maximum = max(1, int(maximum))
        self._value = 0
        self._track_height = track_height
        self._thumb_radius = thumb_radius
        self._dragging = False
        self._hovered = False
        self.setFixedHeight(widget_height)
        self.setMinimumWidth(80)
        self.setSizePolicy(self.sizePolicy().horizontalPolicy(), self.sizePolicy().verticalPolicy())
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    # -- API ---------------------------------------------------------------
    def value(self) -> int:
        return self._value

    def maximum(self) -> int:
        return self._maximum

    def set_maximum(self, maximum: int) -> None:
        self._maximum = max(1, int(maximum))
        self._value = max(0, min(self._maximum, self._value))
        self.update()

    def set_value(self, value: int) -> None:
        """Atualiza sem emitir sinais (usado pela reprodução)."""
        if self._dragging:
            return
        clamped = max(0, min(self._maximum, int(value)))
        if clamped != self._value:
            self._value = clamped
            self.update()

    def is_dragging(self) -> bool:
        return self._dragging

    def _set_from_x(self, x: float) -> int:
        ratio = (x - self._margin()) / max(1.0, self.width() - 2 * self._margin())
        ratio = max(0.0, min(1.0, ratio))
        return int(round(ratio * self._maximum))

    def _margin(self) -> float:
        return self._thumb_radius + 1

    # -- eventos -----------------------------------------------------------
    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            value = self._set_from_x(event.position().x())
            self._value = value
            self.scrubbing.emit(value)
            if self._live:
                self.valueChanged.emit(value)
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging:
            value = self._set_from_x(event.position().x())
            if value != self._value:
                self._value = value
                self.scrubbing.emit(value)
                if self._live:
                    self.valueChanged.emit(value)
                self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            value = self._set_from_x(event.position().x())
            self._value = value
            self.scrubbing.emit(value)
            if not self._live:
                self.valueChanged.emit(value)
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        enabled = self.isEnabled()
        width = float(self.width())
        center_y = self.height() / 2.0
        interactive = self._hovered or self._dragging

        track_h = float(self._track_height) + (1.5 if interactive else 0.0)
        left = self._margin()
        right = width - self._margin()
        track = QRectF(left, center_y - track_h / 2.0, max(1.0, right - left), track_h)
        radius = track_h / 2.0

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#22304A") if enabled else QColor("#1A2539"))
        painter.drawRoundedRect(track, radius, radius)

        ratio = 0.0 if self._maximum <= 0 else max(0.0, min(1.0, self._value / self._maximum))
        fill_width = track.width() * ratio
        if fill_width > 0.5:
            fill = QRectF(track.left(), track.top(), max(track_h, fill_width), track.height())
            gradient = QLinearGradient(track.left(), 0, track.right(), 0)
            if enabled:
                gradient.setColorAt(0.0, QColor(theme.ACCENT_HOVER))
                gradient.setColorAt(0.6, QColor(theme.ACCENT))
                gradient.setColorAt(1.0, QColor(theme.ACCENT_DEEP))
            else:
                gradient.setColorAt(0.0, QColor("#3D4D68"))
                gradient.setColorAt(1.0, QColor("#33435C"))
            painter.setBrush(gradient)
            painter.drawRoundedRect(fill, radius, radius)

        thumb_radius = self._thumb_radius + (0.8 if interactive else 0.0)
        thumb_x = left + (right - left) * ratio
        if enabled:
            if interactive:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 180, 84, 48))
                painter.drawEllipse(QPointF(thumb_x, center_y), thumb_radius + 4.5, thumb_radius + 4.5)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#FFF7E8"))
            painter.drawEllipse(QPointF(thumb_x, center_y), thumb_radius, thumb_radius)
        painter.end()


class Toast(QWidget):
    """Aviso flutuante temporário no rodapé da área de conteúdo."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setVisible(False)
        self._text = ""
        self._kind = "info"
        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(0.0)
        self.setGraphicsEffect(self._effect)
        self._animation = QPropertyAnimation(self._effect, b"opacity", self)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.finished.connect(self._on_animation_finished)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)
        self._hiding = False

    def show_message(self, text: str, kind: str = "info", duration_ms: int = 2800) -> None:
        self._text = text
        self._kind = kind if kind in ("info", "success", "error") else "info"
        self._hiding = False
        font = theme.fonts().ui_font(12.5, 600)
        metrics = QFontMetricsF(font)
        text_width = min(560.0, metrics.horizontalAdvance(text) + 4)
        self.setFixedSize(int(text_width + 30 + 22 + 22), 46)
        self.reposition()
        self.raise_()
        self.show()
        self._animation.stop()
        self._animation.setDuration(180)
        self._animation.setStartValue(self._effect.opacity())
        self._animation.setEndValue(1.0)
        self._animation.start()
        self._hide_timer.start(max(800, int(duration_ms)))
        self.update()

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        x = max(12, (parent.width() - self.width()) // 2)
        y = max(12, parent.height() - self.height() - 20)
        self.move(x, y)

    def _fade_out(self) -> None:
        self._hiding = True
        self._animation.stop()
        self._animation.setDuration(260)
        self._animation.setStartValue(self._effect.opacity())
        self._animation.setEndValue(0.0)
        self._animation.start()

    def _on_animation_finished(self) -> None:
        if self._hiding:
            self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        painter.fillPath(path, QColor(20, 32, 52, 244))

        accent = {"success": theme.MINT, "error": theme.DANGER, "info": theme.ACCENT}[self._kind]
        icon_name = {"success": "check", "error": "alert", "info": "sparkle"}[self._kind]
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(accent), 1.0))

        # Bolinha do ícone à esquerda.
        painter.setPen(Qt.PenStyle.NoPen)
        tint = QColor(accent)
        tint.setAlpha(36)
        painter.setBrush(tint)
        painter.drawEllipse(QPointF(rect.left() + 25, rect.center().y()), 14, 14)
        icon_pixmap = icons.pixmap(icon_name, accent, 15)
        painter.drawPixmap(
            QRectF(rect.left() + 25 - 7.5, rect.center().y() - 7.5, 15, 15),
            icon_pixmap,
            QRectF(icon_pixmap.rect()),
        )

        font = theme.fonts().ui_font(12.5, 600)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT))
        text_rect = QRectF(rect.left() + 48, rect.top(), rect.width() - 60, rect.height())
        painter.drawText(text_rect, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), self._text)
        painter.end()
