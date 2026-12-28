"""Ajuste de janelas à área útil do monitor.

Com escala alta (por exemplo 150% em uma tela 1920x1080) o espaço lógico do
Qt encolhe. As janelas precisam escolher um tamanho inicial e um mínimo que
caibam nessa área, em vez de nascerem maiores que o monitor.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QSize
from PySide6.QtGui import QGuiApplication


def available_geometry(widget=None):
    screen = widget.screen() if widget is not None else None
    if screen is None:
        screen = QGuiApplication.primaryScreen()
    if screen is None:
        return None
    return screen.availableGeometry()


def fitted_size(
    widget,
    preferred_width: int,
    preferred_height: int,
    *,
    min_width: int = 0,
    min_height: int = 0,
    margin_x: int = 16,
    margin_y: int = 48,
) -> QSize:
    """Tamanho desejado limitado à área útil, preservando o mínimo utilizável."""
    available = available_geometry(widget)
    if available is None:
        return QSize(preferred_width, preferred_height)
    width = min(preferred_width, max(min_width, available.width() - margin_x))
    height = min(preferred_height, max(min_height, available.height() - margin_y))
    return QSize(width, height)


def center_window_on_screen(window) -> None:
    """Centraliza a janela e garante que moldura e conteúdo caibam no monitor."""
    available = available_geometry(window)
    if available is None:
        return
    frame = window.frameGeometry()
    frame_extra_w = max(0, frame.width() - window.width())
    frame_extra_h = max(0, frame.height() - window.height())
    max_width = max(320, available.width() - frame_extra_w)
    max_height = max(240, available.height() - frame_extra_h)
    if window.width() > max_width or window.height() > max_height:
        # Em telas menores que o mínimo configurado, reduz também o mínimo para
        # não deixar a janela sair da área visível do monitor.
        window.setMinimumSize(
            min(window.minimumWidth(), max_width),
            min(window.minimumHeight(), max_height),
        )
        window.resize(min(window.width(), max_width), min(window.height(), max_height))
        frame = window.frameGeometry()
        frame_extra_w = max(0, frame.width() - window.width())
        frame_extra_h = max(0, frame.height() - window.height())

    frame_w = window.width() + frame_extra_w
    frame_h = window.height() + frame_extra_h
    x = available.x() + max(0, (available.width() - frame_w) // 2)
    y = available.y() + max(0, (available.height() - frame_h) // 2)
    x = max(available.x(), min(x, available.x() + available.width() - frame_w))
    y = max(available.y(), min(y, available.y() + available.height() - frame_h))
    window.move(QPoint(x, y))
