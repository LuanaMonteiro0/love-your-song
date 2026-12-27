"""Painel de letras do Love Your Song.

Desenhado inteiramente com QPainter para ter o visual que queremos:

* verso atual grande, claro e com um holofote quente atrás;
* versos passados esmaecidos e próximos versos em meia luz;
* rolagem suave (QVariantAnimation) que mantém o verso atual em destaque;
* preenchimento karaokê quando o ``.lrc`` tem tempos por palavra (``<mm:ss.xx>``);
* linha de progresso discreta sob o verso atual;
* "Introdução" com pontinhos pulsando antes do primeiro verso;
* clique em um verso sincronizado para pular a música até ele;
* roda do mouse rola manualmente e volta a acompanhar sozinha alguns segundos depois.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QWidget

from ..core.lrc import Lyrics, LyricLine
from . import theme

_SPACE_SPLIT_RE = re.compile(r"\S+")
_FOLLOW_RESUME_MS = 3600


@dataclass
class _Token:
    text: str
    width: float
    start_ms: int | None = None
    x: float = 0.0


@dataclass
class _Row:
    tokens: list[_Token] = field(default_factory=list)
    width: float = 0.0


@dataclass
class _LineLayout:
    index: int
    rows: list[_Row]
    top: float = 0.0
    height: float = 0.0
    width: float = 0.0


class LyricsView(QWidget):
    lineActivated = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMinimumHeight(200)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

        self._lyrics: Lyrics | None = None
        self._synced = False
        self._duration_ms = 0
        self._position_ms = 0
        self._offset_ms = 0
        self._active = -1
        self._hovered = -1

        self._lines: list[_LineLayout] = []
        self._layout_width = 0
        self._layout_height = 0
        self._font_size = 27.0
        self._line_height = 34.0
        self._ascent = 28.0
        self._row_gap = 8.0
        self._line_gap = 28.0
        self._content_bottom = 0.0
        self._max_scroll = 0.0
        self._scroll = 0.0

        self._layout_font: QFont = theme.fonts().lyric_font(27, 700)
        self._paint_font: QFont = theme.fonts().lyric_font(27, 400)

        self._manual = False
        self._follow_timer = QTimer(self)
        self._follow_timer.setSingleShot(True)
        self._follow_timer.timeout.connect(self._resume_following)

        self._scroll_anim = QVariantAnimation(self)
        self._scroll_anim.setDuration(460)
        self._scroll_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._scroll_anim.valueChanged.connect(self._on_scroll_animation)

        self._layer: QPixmap | None = None

    # -- API pública -------------------------------------------------------
    def set_lyrics(self, lyrics: Lyrics | None, *, duration_ms: int | None = None, offset_ms: int | None = None) -> None:
        self._lyrics = lyrics
        self._synced = bool(lyrics is not None and lyrics.synced and lyrics.timed_count > 0)
        if duration_ms is not None:
            self._duration_ms = max(0, int(duration_ms))
        if offset_ms is not None:
            self._offset_ms = int(offset_ms)
        self._manual = False
        self._follow_timer.stop()
        self._hovered = -1
        self._scroll_anim.stop()
        self._active = self._compute_active()
        self._rebuild_layout(force=True)
        self._scroll = self._target_scroll()
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()

    def set_duration(self, duration_ms: int) -> None:
        self._duration_ms = max(0, int(duration_ms))

    def set_offset_ms(self, offset_ms: int) -> None:
        offset_ms = int(offset_ms)
        if offset_ms == self._offset_ms:
            return
        self._offset_ms = offset_ms
        self._active = self._compute_active()
        if not self._manual:
            self._scroll_to_target(animated=True)
        self.update()

    def offset_ms(self) -> int:
        return self._offset_ms

    def set_position(self, position_ms: int) -> None:
        self._position_ms = max(0, int(position_ms))
        if self._lyrics is None:
            return
        active = self._compute_active()
        changed = active != self._active
        self._active = active
        if changed and not self._manual:
            self._scroll_to_target(animated=True)
        if changed or self._active >= 0 or self._intro_visible():
            self.update()

    def active_index(self) -> int:
        return self._active

    def scroll_to_active(self) -> None:
        self._manual = False
        self._follow_timer.stop()
        self._scroll_to_target(animated=True)

    def refresh_appearance(self) -> None:
        """Recalcula fonte, entrelinhas e cores sem perder a posição da letra."""
        self._layer = None
        self._rebuild_layout(force=True)
        if self._synced and not self._manual:
            self._scroll = self._target_scroll()
        else:
            self._scroll = self._clamp_scroll(self._scroll)
        self.update()

    # -- cálculo de estado -------------------------------------------------
    def _lookup_position(self) -> int:
        return max(0, self._position_ms + self._offset_ms)

    def _compute_active(self) -> int:
        if self._lyrics is None or not self._synced:
            return -1
        return self._lyrics.active_index(self._lookup_position())

    def _intro_visible(self) -> bool:
        if self._lyrics is None or not self._synced or self._active != -1 or not self._lines:
            return False
        first_start = self._lyrics.lines[0].start_ms if self._lyrics.lines else None
        return first_start is not None and self._lookup_position() < first_start

    def _target_scroll(self) -> float:
        if not self._lines:
            return 0.0
        if not self._synced:
            return 0.0
        if self._active < 0 or self._active >= len(self._lines):
            return 0.0
        line = self._lines[self._active]
        anchor = line.top + min(line.height, self._line_height) / 2.0
        target = anchor - self.height() * 0.42
        return max(0.0, min(self._max_scroll, target))

    # -- layout ------------------------------------------------------------
    def _pick_font_size(self, width: int) -> float:
        if width >= 860:
            return 29.0
        if width >= 700:
            return 27.0
        if width >= 540:
            return 24.0
        return 21.0

    def _rebuild_layout(self, *, force: bool = False) -> None:
        width = max(1, self.width())
        height = max(1, self.height())
        appearance = theme.appearance()
        size_percent = max(50, int(appearance.get("lyrics_size", 100)))
        font_size = max(12.0, self._pick_font_size(width) * size_percent / 100.0)
        if not force and width == self._layout_width and height == self._layout_height and font_size == self._font_size:
            return
        self._layout_width = width
        self._layout_height = height
        self._font_size = font_size
        f = theme.fonts()
        self._layout_font = f.lyric_font(font_size, 700)
        self._paint_font = f.lyric_font(font_size, 400)
        metrics = QFontMetricsF(self._layout_font)
        self._line_height = metrics.height()
        self._ascent = metrics.ascent()
        space_width = max(4.0, metrics.horizontalAdvance(" "))
        self._row_gap = max(4.0, font_size * 0.24)
        spacing_percent = max(50, int(appearance.get("lyrics_line_spacing", 100)))
        self._line_gap = max(14.0, font_size * 0.98 * spacing_percent / 100.0)

        lines: list[_LineLayout] = []
        if self._lyrics is not None and self._lyrics.lines:
            max_width = max(140.0, width - 88.0)
            top = self._top_padding()
            for index, lyric_line in enumerate(self._lyrics.lines):
                layout_line = self._layout_line(index, lyric_line, metrics, space_width, max_width)
                layout_line.top = top
                layout_line.height = (
                    len(layout_line.rows) * self._line_height + max(0, len(layout_line.rows) - 1) * self._row_gap
                )
                lines.append(layout_line)
                top += layout_line.height + self._line_gap

        self._lines = lines
        if lines:
            last = lines[-1]
            self._content_bottom = last.top + last.height
        else:
            self._content_bottom = 0.0
        bottom_pad = height * (0.42 if self._synced else 0.0) + (0.0 if self._synced else 30.0)
        self._max_scroll = max(0.0, self._content_bottom + bottom_pad - height)
        self._scroll = max(0.0, min(self._max_scroll, self._scroll))

    def _top_padding(self) -> float:
        if self._synced:
            return max(46.0, self.height() * 0.36)
        return 22.0

    def _layout_line(
        self,
        index: int,
        line: LyricLine,
        metrics: QFontMetricsF,
        space_width: float,
        max_width: float,
    ) -> _LineLayout:
        tokens: list[_Token] = []
        if line.has_word_timing:
            for word in line.words:
                for piece in _SPACE_SPLIT_RE.findall(word.text):
                    tokens.append(_Token(piece, metrics.horizontalAdvance(piece), word.start_ms))
        else:
            for piece in _SPACE_SPLIT_RE.findall(line.text):
                tokens.append(_Token(piece, metrics.horizontalAdvance(piece), None))
        if not tokens:
            tokens = [_Token(line.text, metrics.horizontalAdvance(line.text), line.start_ms)]

        rows: list[_Row] = []
        current = _Row()
        for token in tokens:
            candidate = token.width if not current.tokens else current.width + space_width + token.width
            if current.tokens and candidate > max_width:
                rows.append(current)
                current = _Row()
                candidate = token.width
            token.x = 0.0 if not current.tokens else current.width + space_width
            current.tokens.append(token)
            current.width = candidate
        if current.tokens:
            rows.append(current)

        widest = max((row.width for row in rows), default=0.0)
        return _LineLayout(index=index, rows=rows, width=widest)

    # -- rolagem -----------------------------------------------------------
    def _scroll_to_target(self, *, animated: bool) -> None:
        target = self._target_scroll()
        self._scroll_anim.stop()
        if not animated or abs(target - self._scroll) < 1.0:
            self._scroll = target
            self.update()
            return
        self._scroll_anim.setStartValue(float(self._scroll))
        self._scroll_anim.setEndValue(float(target))
        self._scroll_anim.start()

    def _on_scroll_animation(self, value: object) -> None:
        try:
            self._scroll = float(value)
        except (TypeError, ValueError):
            return
        self.update()

    def _resume_following(self) -> None:
        self._manual = False
        if self._synced:
            self._scroll_to_target(animated=True)

    def _clamp_scroll(self, value: float) -> float:
        return max(0.0, min(self._max_scroll, value))

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self._lyrics is None:
            return
        delta = event.angleDelta().y()
        if delta == 0:
            return
        step = -delta / 120.0 * max(52.0, self._line_height * 2.2)
        self._scroll_anim.stop()
        self._scroll = self._clamp_scroll(self._scroll + step)
        if self._synced:
            self._manual = True
            self._follow_timer.start(_FOLLOW_RESUME_MS)
        self.update()
        event.accept()

    # -- interação ---------------------------------------------------------
    def _line_at(self, view_y: float) -> int:
        content_y = view_y + self._scroll
        for layout in self._lines:
            if layout.top - 4 <= content_y <= layout.top + layout.height + 4:
                return layout.index
        return -1

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        hovered = self._line_at(event.position().y())
        if hovered >= 0 and self._synced and self._lyrics is not None:
            line = self._lyrics.lines[hovered]
            hovered = hovered if line.start_ms is not None else -1
        else:
            hovered = -1
        if hovered != self._hovered:
            self._hovered = hovered
            self.setCursor(Qt.CursorShape.PointingHandCursor if hovered >= 0 else Qt.CursorShape.ArrowCursor)
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hovered != -1:
            self._hovered = -1
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._hovered >= 0:
            index = self._hovered
            self.lineActivated.emit(index)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._layer = None
        was_manual = self._manual
        self._rebuild_layout()
        self._scroll_anim.stop()
        if not was_manual:
            self._scroll = self._target_scroll()
        else:
            self._scroll = self._clamp_scroll(self._scroll)
        self.update()

    # -- pintura -----------------------------------------------------------
    def _ensure_layer(self) -> QPixmap:
        dpr = max(1.0, self.devicePixelRatioF())
        width = max(1, int(round(self.width() * dpr)))
        height = max(1, int(round(self.height() * dpr)))
        if self._layer is None or self._layer.width() != width or self._layer.height() != height:
            self._layer = QPixmap(width, height)
            self._layer.setDevicePixelRatio(dpr)
        self._layer.fill(Qt.GlobalColor.transparent)
        return self._layer

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._lyrics is None or not self._lines:
            return
        layer = self._ensure_layer()
        layer_painter = QPainter(layer)
        layer_painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        layer_painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        layer_painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self._paint_content(layer_painter)

        # Máscara de fade suave no topo e na base (funciona sobre qualquer fundo).
        layer_painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        width = float(self.width())
        height = float(self.height())
        fade = QLinearGradient(0, 0, 0, height)
        top_fade = min(0.16, 54.0 / max(1.0, height))
        bottom_fade = min(0.20, 72.0 / max(1.0, height))
        fade.setColorAt(0.0, QColor(0, 0, 0, 0))
        fade.setColorAt(top_fade, QColor(0, 0, 0, 255))
        fade.setColorAt(max(top_fade, 1.0 - bottom_fade), QColor(0, 0, 0, 255))
        fade.setColorAt(1.0, QColor(0, 0, 0, 0))
        layer_painter.fillRect(QRectF(0, 0, width, height), fade)
        layer_painter.end()

        painter = QPainter(self)
        painter.drawPixmap(0, 0, layer)
        painter.end()

    def _paint_content(self, painter: QPainter) -> None:
        width = float(self.width())
        height = float(self.height())
        scroll = self._scroll
        lookup = self._lookup_position()

        if self._intro_visible():
            self._paint_intro(painter, width)

        for layout in self._lines:
            screen_top = layout.top - scroll
            if screen_top + layout.height < -30 or screen_top > height + 30:
                continue
            line = self._lyrics.lines[layout.index]
            is_active = self._synced and layout.index == self._active
            is_hovered = layout.index == self._hovered and not is_active
            self._paint_line(painter, layout, line, width, screen_top, is_active, is_hovered, lookup)

    def _paint_intro(self, painter: QPainter, width: float) -> None:
        if not self._lines:
            return
        y = self._lines[0].top - self._scroll - 46.0
        if y < -20 or y > self.height() + 20:
            return
        f = theme.fonts()
        label_font = f.ui_font(11.5, 700)
        label_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.8)
        painter.setFont(label_font)
        metrics = QFontMetricsF(label_font)
        label = "INTRODUÇÃO"
        label_width = metrics.horizontalAdvance(label)
        dots_width = 34.0
        icon_width = 18.0
        total = icon_width + label_width + dots_width + 8
        start_x = (width - total) / 2.0
        center_y = y

        icon = _icon_pixmap("audio-lines", theme.ACCENT, 14)
        if icon is not None:
            painter.setOpacity(0.82)
            painter.drawPixmap(QRectF(start_x, center_y - 7, 14, 14), icon, QRectF(icon.rect()))
            painter.setOpacity(1.0)
        painter.setPen(QColor(theme.ACCENT))
        painter.drawText(
            QPointF(start_x + icon_width + 4, center_y + metrics.ascent() / 2 - 2.5),
            label,
        )
        # Três pontinhos com brilho ondulando conforme a música toca.
        phase = self._position_ms / 260.0
        base_x = start_x + icon_width + label_width + 14
        for index in range(3):
            pulse = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(phase - index * 0.9))
            dot = QColor(theme.ACCENT)
            dot.setAlphaF(max(0.0, min(1.0, pulse)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(dot)
            painter.drawEllipse(QPointF(base_x + index * 9.5, center_y - 3.0), 2.3, 2.3)

    def _text_alpha(self, index: int) -> tuple[QColor, int]:
        """Cor base e opacidade para versos que não são o atual."""
        appearance = theme.appearance()
        plain = QColor(appearance["lyrics_plain_color"])
        past = QColor(appearance["lyrics_past_color"])
        next_color = QColor(appearance["lyrics_next_color"])
        other = QColor(appearance["lyrics_other_color"])
        if not self._synced:
            return plain, 226
        if self._active >= 0:
            if index < self._active:
                distance = self._active - index
                return past, 92 if distance == 1 else 58
            distance = index - self._active
            if distance == 1:
                return next_color, 176
            if distance == 2:
                return next_color, 142
            return other, 116
        # Antes do primeiro verso: o primeiro já se destaca de leve.
        return (next_color, 186) if index == 0 else (other, 132)

    def _paint_line(
        self,
        painter: QPainter,
        layout: _LineLayout,
        line: LyricLine,
        view_width: float,
        screen_top: float,
        is_active: bool,
        is_hovered: bool,
        lookup: int,
    ) -> None:
        rows_top = screen_top
        center_x = view_width / 2.0

        appearance = theme.appearance()

        # Holofote quente atrás do verso atual.
        if is_active:
            halo_w = min(view_width - 24.0, layout.width + 64.0)
            halo_rect = QRectF(center_x - halo_w / 2.0, rows_top - 10.0, halo_w, self._line_height + 20.0)
            halo = QColor(theme.ACCENT)
            halo.setAlpha(15)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawRoundedRect(halo_rect, 22.0, 22.0)

        if is_active:
            self._paint_active(painter, layout, line, center_x, rows_top, lookup)
        elif is_active is False:
            base, alpha = self._text_alpha(layout.index)
            if is_hovered:
                base = QColor(appearance["lyrics_active_color"])
                alpha = 236
            base.setAlpha(alpha)
            painter.setFont(self._paint_font)
            painter.setPen(base)
            for row_index, row in enumerate(layout.rows):
                baseline = rows_top + row_index * (self._line_height + self._row_gap) + self._ascent
                self._paint_row(painter, row, center_x, baseline)

        # Linha de progresso sob o verso atual.
        if is_active:
            self._paint_progress_underline(painter, layout, line, center_x, rows_top, lookup)

    def _paint_row(
        self,
        painter: QPainter,
        row: _Row,
        center_x: float,
        baseline: float,
        *,
        color: QColor | None = None,
        gradient: QLinearGradient | None = None,
        clip_right: float | None = None,
    ) -> None:
        row_left = center_x - row.width / 2.0
        if clip_right is not None and clip_right <= row_left:
            return
        painter.save()
        if clip_right is not None:
            painter.setClipRect(QRectF(row_left - 3, baseline - self._line_height, max(0.0, clip_right - row_left + 2), self._line_height * 1.8))
        if gradient is not None:
            painter.setPen(QPen(gradient, 1))
        elif color is not None:
            painter.setPen(color)
        for token in row.tokens:
            painter.drawText(QPointF(row_left + token.x, baseline), token.text)
        painter.restore()

    def _paint_active(
        self,
        painter: QPainter,
        layout: _LineLayout,
        line: LyricLine,
        center_x: float,
        rows_top: float,
        lookup: int,
    ) -> None:
        painter.setFont(self._layout_font)
        appearance = theme.appearance()
        if line.has_word_timing and line.words:
            # Letra karaokê: texto de base claro e preenchimento colorido da esquerda
            # para a direita, acompanhando o tempo de cada palavra.
            base = QColor(appearance["lyrics_active_color"])
            base.setAlpha(112)
            highlight = QColor(appearance["lyrics_highlight_color"])
            if highlight.name().upper() == "#FFBB62":
                gradient_start, gradient_mid, gradient_end = (
                    QColor("#FFD989"),
                    QColor("#FFBB62"),
                    QColor("#FF9F52"),
                )
            else:
                gradient_start = highlight.lighter(112)
                gradient_mid = highlight
                gradient_end = highlight.darker(112)
            line_end = self._lyrics.line_end_ms(layout.index, self._duration_ms) if self._lyrics else None
            if line_end is None:
                line_end = (line.start_ms or 0) + 6000
            flat = [token for row in layout.rows for token in row.tokens]
            spans: list[tuple[int, int]] = []
            for position, token in enumerate(flat):
                start = token.start_ms if token.start_ms is not None else (line.start_ms or 0)
                end = line_end
                for later in flat[position + 1 :]:
                    if later.start_ms is not None and later.start_ms > start:
                        end = min(end, later.start_ms)
                        break
                spans.append((start, max(start + 1, end)))

            cursor = 0
            for row_index, row in enumerate(layout.rows):
                baseline = rows_top + row_index * (self._line_height + self._row_gap) + self._ascent
                self._paint_row(painter, row, center_x, baseline, color=base)
                row_left = center_x - row.width / 2.0
                boundary: float | None = None
                for token in row.tokens:
                    start, end = spans[cursor]
                    cursor += 1
                    progress = (lookup - start) / float(end - start)
                    if progress <= 0.0:
                        boundary = row_left + token.x
                        break
                    if progress < 1.0:
                        boundary = row_left + token.x + token.width * progress
                        break
                    boundary = row_left + token.x + token.width
                if boundary is None:
                    boundary = row_left + row.width + 1.0
                if boundary > row_left + 0.5:
                    gradient = QLinearGradient(row_left, 0, row_left + max(1.0, row.width), 0)
                    gradient.setColorAt(0.0, gradient_start)
                    gradient.setColorAt(0.55, gradient_mid)
                    gradient.setColorAt(1.0, gradient_end)
                    self._paint_row(painter, row, center_x, baseline, gradient=gradient, clip_right=boundary)
        else:
            painter.setPen(QColor(appearance["lyrics_active_color"]))
            for row_index, row in enumerate(layout.rows):
                baseline = rows_top + row_index * (self._line_height + self._row_gap) + self._ascent
                self._paint_row(painter, row, center_x, baseline)

    def _paint_progress_underline(
        self,
        painter: QPainter,
        layout: _LineLayout,
        line: LyricLine,
        center_x: float,
        rows_top: float,
        lookup: int,
    ) -> None:
        start = line.start_ms
        if start is None:
            return
        end = self._lyrics.line_end_ms(layout.index, self._duration_ms) if self._lyrics else None
        if end is None or end <= start:
            return
        ratio = max(0.0, min(1.0, (lookup - start) / (end - start)))
        track_width = min(132.0, max(64.0, self.width() * 0.20))
        y = rows_top + layout.height + 9.0
        if y > self.height() + 8 or y < -8:
            return
        left = center_x - track_width / 2.0
        track = QRectF(left, y, track_width, 2.4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 24))
        painter.drawRoundedRect(track, 1.2, 1.2)
        if ratio > 0.0:
            fill = QRectF(left, y, max(2.4, track_width * ratio), 2.4)
            gradient = QLinearGradient(left, 0, left + track_width, 0)
            gradient.setColorAt(0.0, QColor(theme.ACCENT_HOVER))
            gradient.setColorAt(1.0, QColor(theme.ACCENT_DEEP))
            painter.setBrush(gradient)
            painter.drawRoundedRect(fill, 1.2, 1.2)


def _icon_pixmap(name: str, color_hex: str, size: int) -> QPixmap | None:
    from . import icons

    try:
        return icons.pixmap(name, color_hex, size)
    except KeyError:
        return None
