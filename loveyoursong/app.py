"""Ponto de entrada gráfico do Love Your Song."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterable

SERVER_NAME = "LoveYourSong.Open.v1"


def _set_windows_app_id() -> None:
    """Agrupa a janela sob um AppUserModelID próprio (ícone certo na barra de tarefas)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LoveYourSong.Player.1")
    except Exception:
        pass


def parse_open_paths(args: Iterable[str]) -> list[str]:
    """Extrai arquivos/pastas existentes dos argumentos (ignora opções do Qt)."""
    paths: list[str] = []
    seen: set[str] = set()
    for raw in args or []:
        if raw is None:
            continue
        text = str(raw).strip()
        if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
            text = text[1:-1]
        if not text or text.startswith("-"):
            continue
        candidate = os.path.normpath(os.path.abspath(os.path.expanduser(text)))
        if not os.path.exists(candidate):
            continue
        key = os.path.normcase(candidate)
        if key in seen:
            continue
        seen.add(key)
        paths.append(candidate)
    return paths


def _windows_logical_work_area() -> tuple[float, float] | None:
    """Área útil do monitor principal (sem barra de tarefas), em px lógicos."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # por monitor
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        user32 = ctypes.windll.user32
        rect = wintypes.RECT()
        try:
            ok = user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)  # SPI_GETWORKAREA
        except Exception:
            ok = 0
        if ok and rect.right > rect.left and rect.bottom > rect.top:
            physical_width = int(rect.right - rect.left)
            physical_height = int(rect.bottom - rect.top)
        else:
            physical_width = int(user32.GetSystemMetrics(0))
            physical_height = int(user32.GetSystemMetrics(1))
        if physical_width <= 0 or physical_height <= 0:
            return None
        try:
            dpi = int(user32.GetDpiForSystem())
        except Exception:
            dpi = 96
            try:
                hdc = user32.GetDC(0)
                dpi = int(ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)) or 96  # LOGPIXELSX
                user32.ReleaseDC(0, hdc)
            except Exception:
                pass
        scale = 96.0 / max(1, dpi)
        return physical_width * scale, physical_height * scale
    except Exception:
        return None


def _windows_logical_width() -> float | None:
    """Largura útil aproximada do monitor principal, em pixels lógicos."""
    area = _windows_logical_work_area()
    return area[0] if area is not None else None


def resolve_startup_ui_scale(appearance: dict, logical_width: float | None = None) -> int:
    """Resolve a escala desejada (percentual) antes de criar o QApplication."""
    from .core.appearance import sanitize_appearance, suggest_ui_scale

    data = sanitize_appearance(appearance)
    configured = int(data.get("ui_scale", 0))
    if configured > 0:
        return configured
    if logical_width is None:
        logical_width = _windows_logical_width()
    if not logical_width or logical_width <= 0:
        return 100
    return int(suggest_ui_scale(logical_width))


def configure_startup_scale(
    appearance: dict,
    logical_width: float | None = None,
    logical_height: float | None = None,
) -> int:
    """Grava ``QT_SCALE_FACTOR`` antes do Qt nascer (a escala exige reiniciar)."""
    from .core.appearance import fit_ui_scale_to_screen

    if logical_width is None:
        area = _windows_logical_work_area()
        if area is not None:
            logical_width, logical_height = area
    desired = resolve_startup_ui_scale(appearance, logical_width)
    scale = fit_ui_scale_to_screen(desired, logical_width, logical_height)
    if scale == 100:
        os.environ.pop("QT_SCALE_FACTOR", None)
    else:
        factor = f"{scale / 100.0:.2f}".rstrip("0").rstrip(".")
        os.environ["QT_SCALE_FACTOR"] = factor
    return scale


def create_app(argv: list[str] | None = None, appearance: dict | None = None):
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
    theme.apply_theme(app, appearance)
    app.setWindowIcon(make_app_icon())
    return app


def _center_on_screen(window) -> None:
    from .ui.window_fit import center_window_on_screen

    center_window_on_screen(window)


def _send_open_request(paths: list[str]) -> bool:
    """Se já houver uma instância aberta, envia os caminhos para ela e retorna True."""
    try:
        from PySide6.QtNetwork import QLocalSocket
    except Exception:
        return False
    socket = QLocalSocket()
    socket.connectToServer(SERVER_NAME)
    if not socket.waitForConnected(350):
        return False
    try:
        payload = json.dumps(list(paths), ensure_ascii=False).encode("utf-8")
        socket.write(payload)
        socket.flush()
        socket.waitForBytesWritten(1000)
        socket.disconnectFromServer()
    except Exception:
        pass
    return True


class _OpenRequestServer:
    """Escuta pedidos de "Abrir com" de outras instâncias do app."""

    def __init__(self, window) -> None:
        from PySide6.QtNetwork import QLocalServer

        self._window = window
        self._buffers: dict[int, bytearray] = {}
        self._server = QLocalServer(window)
        self._server.newConnection.connect(self._accept_connections)
        try:
            QLocalServer.removeServer(SERVER_NAME)
            self._server.listen(SERVER_NAME)
        except Exception:
            pass

    def _accept_connections(self) -> None:
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            if socket is None:
                continue
            key = id(socket)
            self._buffers[key] = bytearray()
            socket.readyRead.connect(lambda s=socket, k=key: self._read(s, k))
            socket.disconnected.connect(lambda s=socket, k=key: self._finish(s, k))
            if socket.bytesAvailable():
                self._read(socket, key)

    def _read(self, socket, key: int) -> None:
        try:
            data = bytes(socket.readAll())
        except RuntimeError:
            return
        buffer = self._buffers.get(key)
        if buffer is not None:
            buffer.extend(data)

    def _finish(self, socket, key: int) -> None:
        buffer = self._buffers.pop(key, bytearray())
        try:
            if socket.bytesAvailable():
                buffer.extend(bytes(socket.readAll()))
        except RuntimeError:
            pass
        socket.deleteLater()
        paths: list[str] = []
        try:
            payload = json.loads(bytes(buffer).decode("utf-8")) if buffer else []
            if isinstance(payload, dict):
                payload = payload.get("paths", [])
            if isinstance(payload, list):
                paths = [str(item) for item in payload if isinstance(item, str)]
        except (UnicodeDecodeError, ValueError):
            paths = []
        try:
            self._window.handle_open_request(paths)
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    _set_windows_app_id()
    raw = list(sys.argv if argv is None else argv)
    program = raw[0] if raw else "Love Your Song"
    open_paths = parse_open_paths(raw[1:])

    from .core.store import Store
    from .ui.main_window import MainWindow

    store = Store()
    configure_startup_scale(store.appearance)
    app = create_app([program], appearance=store.appearance)

    if _send_open_request(open_paths):
        return 0

    window = MainWindow(store, open_paths=open_paths)
    open_server = _OpenRequestServer(window)
    window.show()
    _center_on_screen(window)
    event_loop_result = int(app.exec())
    del open_server
    return event_loop_result
