"""Varredura da biblioteca em segundo plano, sem travar a interface."""

from __future__ import annotations

import os

from PySide6.QtCore import QThread, Signal

from ..core.library import scan_folders
from ..core.lrc import find_sidecar_lrc, load_lyrics
from ..core.store import normalize_key


class _ScanCancelled(Exception):
    pass


class LibraryScanThread(QThread):
    progressed = Signal(int, int)
    finished_result = Signal(object)
    failed = Signal(str)

    def __init__(self, folders: list[str], cache: dict, lrc_map: dict, parent=None) -> None:
        super().__init__(parent)
        self._folders = list(folders)
        self._cache = dict(cache)
        self._lrc_map = dict(lrc_map)

    def run(self) -> None:  # noqa: D401
        try:
            def progress(done: int, total: int) -> None:
                if self.isInterruptionRequested():
                    raise _ScanCancelled()
                self.progressed.emit(done, total)

            result = scan_folders(self._folders, self._cache, progress=progress)

            lrc_files: dict[str, dict] = {}
            for track in result.tracks:
                if self.isInterruptionRequested():
                    return
                key = normalize_key(track.path)
                mapped = self._lrc_map.get(key, "")
                lrc_path = mapped if mapped and os.path.isfile(mapped) else ""
                if not lrc_path:
                    sidecar = find_sidecar_lrc(track.path)
                    if sidecar is not None:
                        lrc_path = str(sidecar)
                if not lrc_path:
                    continue
                try:
                    lyrics = load_lyrics(lrc_path)
                except Exception:
                    continue
                if not lyrics.lines:
                    continue
                synced = bool(lyrics.synced and lyrics.timed_count > 0)
                lrc_files[key] = {"path": lrc_path, "state": "synced" if synced else "plain"}

            if self.isInterruptionRequested():
                return
            self.finished_result.emit({"scan": result, "lrc_files": lrc_files})
        except _ScanCancelled:
            return
        except Exception as exc:  # pragma: no cover - proteção contra falhas inesperadas
            if not self.isInterruptionRequested():
                self.failed.emit(str(exc))
