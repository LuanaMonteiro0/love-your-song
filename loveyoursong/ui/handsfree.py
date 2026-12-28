"""Controle do modo handsfree (impede o desligamento da tela enquanto ativo)."""

from __future__ import annotations

import sys

_ES_CONTINUOUS = 0x80000000
_ES_DISPLAY_REQUIRED = 0x00000002


def set_keep_screen_on(enabled: bool) -> bool:
    """No Windows, solicita ao sistema manter a tela acesa enquanto ativo."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        flags = _ES_CONTINUOUS | (_ES_DISPLAY_REQUIRED if enabled else 0)
        result = ctypes.windll.kernel32.SetThreadExecutionState(flags)
        return bool(result)
    except Exception:
        return False
