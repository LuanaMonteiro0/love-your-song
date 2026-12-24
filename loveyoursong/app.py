"""Ponto de entrada gráfico do Love Your Song."""

from __future__ import annotations

import sys


def _set_windows_app_id() -> None:
    """Agrupa a janela sob um AppUserModelID próprio (ícone certo na barra de tarefas)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LoveYourSong.Player.1")
    except Exception:
        pass


def create_app(argv: list[str] | None = None):
    """Cria (ou reaproveita) o QApplication já com tema, fontes e ícone."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from . import __app_name__, __version__
    from .ui import theme
    from .ui.logo import make_app_icon

    if QApplication.instance() is None:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    app = QApplication.instance() or QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationDisplayName(__app_name__)
    app.setOrganizationName("LoveYourSong")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("love-your-song")
    theme.apply_theme(app)
    app.setWindowIcon(make_app_icon())
    return app


def _center_on_screen(window) -> None:
    from PySide6.QtGui import QGuiApplication

    screen = window.screen() or QGuiApplication.primaryScreen()
    if screen is None:
        return
    available = screen.availableGeometry()
    frame = window.frameGeometry()
    frame.moveCenter(available.center())
    window.move(frame.topLeft())


def main(argv: list[str] | None = None) -> int:
    _set_windows_app_id()
    app = create_app(argv)
    from .core.store import Store
    from .ui.main_window import MainWindow

    store = Store()
    window = MainWindow(store)
    window.show()
    _center_on_screen(window)
    return int(app.exec())
