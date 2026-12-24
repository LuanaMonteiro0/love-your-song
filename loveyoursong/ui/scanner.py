"""Varredura da biblioteca em segundo plano, sem travar a interface."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from ..core.library import scan_folders
from ..core.lrc import build_sidecar_lrc_index, load_lyrics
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
            last_reported = 0

            def progress(done: int, total: int) -> None:
                nonlocal last_reported
                if self.isInterruptionRequested():
                    raise _ScanCancelled()
                if total <= 0:
                    return
                step = max(1, total // 100)
                if last_reported == 0 or done == total or done - last_reported >= step:
                    last_reported = done
                    self.progressed.emit(done, total)

            result = scan_folders(self._folders, self._cache, progress=progress)

            lrc_files: dict[str, dict] = {}
            sidecar_indexes: dict[str, dict[str, Path]] = {}
            lyric_states: dict[str, str] = {}
            for track in result.tracks:
                if self.isInterruptionRequested():
                    return
                key = normalize_key(track.path)
                mapped = self._lrc_map.get(key, "")
                lrc_path = mapped if mapped and os.path.isfile(mapped) else ""
                if not lrc_path:
                    folder = os.path.dirname(track.path)
                    folder_key = os.path.normcase(folder)
                    index = sidecar_indexes.get(folder_key)
                    if index is None:
                        index = build_sidecar_lrc_index(folder)
                        sidecar_indexes[folder_key] = index
                    sidecar = index.get((Path(track.path).stem + ".lrc").casefold())
                    if sidecar is not None:
                        lrc_path = str(sidecar)
                if not lrc_path:
                    continue
                state_key = os.path.normcase(os.path.normpath(lrc_path))
                state = lyric_states.get(state_key)
                if state is None:
                    try:
                        lyrics = load_lyrics(lrc_path)
                    except Exception:
                        state = ""
                    else:
                        if not lyrics.lines:
                            state = ""
                        else:
                            synced = bool(lyrics.synced and lyrics.timed_count > 0)
                            state = "synced" if synced else "plain"
                    lyric_states[state_key] = state
                if not state:
                    continue
                lrc_files[key] = {"path": lrc_path, "state": state}

            if self.isInterruptionRequested():
                return
            self.finished_result.emit({"scan": result, "lrc_files": lrc_files})
        except _ScanCancelled:
            return
        except Exception as exc:  # pragma: no cover - proteção contra falhas inesperadas
            if not self.isInterruptionRequested():
                self.failed.emit(str(exc))
