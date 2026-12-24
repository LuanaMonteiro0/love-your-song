"""Preferências do Love Your Song: pastas, letras associadas, favoritas e ajustes.

Tudo fica num único JSON local (``%APPDATA%/LoveYourSong/store.json`` no Windows,
``~/.config/love-your-song/store.json`` no Linux). A gravação é atômica.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from pathlib import Path

from .library import AUDIO_EXTENSIONS
from .util import normalize_text

REPEAT_MODES: tuple[str, ...] = ("off", "all", "one")

DEFAULTS: dict = {
    "version": 1,
    "folders": [],
    "lrc_map": {},
    "favorites": [],
    "lyrics_offsets": {},
    "volume": 85,
    "repeat": "off",
    "shuffle": False,
    "last_track": "",
    "scan_cache": {},
}


def default_data_dir() -> Path:
    override = os.environ.get("LOVE_YOUR_SONG_DATA")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "LoveYourSong"
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "love-your-song"


def default_store_path() -> Path:
    return default_data_dir() / "store.json"


def normalize_key(path: str | Path) -> str:
    """Chave estável para comparar caminhos (sem diferenciar maiúsculas no Windows)."""
    return os.path.normcase(os.path.normpath(os.path.abspath(str(path))))


def absolute_path(path: str | Path) -> str:
    return os.path.normpath(os.path.abspath(os.path.expanduser(str(path))))


class Store:
    """Leitura e escrita das preferências, com valores padrão sempre válidos."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else default_store_path()
        self.data: dict = copy.deepcopy(DEFAULTS)
        self.last_error = ""
        self.load()

    # -- disco -------------------------------------------------------------
    def load(self) -> None:
        self.data = copy.deepcopy(DEFAULTS)
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        for key, default in DEFAULTS.items():
            value = raw.get(key, default)
            if isinstance(default, dict):
                self.data[key] = value if isinstance(value, dict) else copy.deepcopy(default)
            elif isinstance(default, list):
                self.data[key] = value if isinstance(value, list) else copy.deepcopy(default)
            elif isinstance(default, bool):
                self.data[key] = bool(value)
            elif isinstance(default, int):
                try:
                    self.data[key] = int(value)
                except (TypeError, ValueError):
                    self.data[key] = default
            else:
                self.data[key] = value if isinstance(value, type(default)) else default

        self.data["folders"] = [str(folder) for folder in self.data["folders"] if isinstance(folder, str)]
        self.data["favorites"] = [str(item) for item in self.data["favorites"] if isinstance(item, str)]
        self.data["lrc_map"] = {
            str(key): str(value) for key, value in self.data["lrc_map"].items() if isinstance(value, str) and value
        }
        self.data["lyrics_offsets"] = {
            str(key): int(value)
            for key, value in self.data["lyrics_offsets"].items()
            if isinstance(value, (int, float)) and int(value) != 0
        }
        self.data["volume"] = max(0, min(100, int(self.data["volume"])))
        if self.data["repeat"] not in REPEAT_MODES:
            self.data["repeat"] = "off"
        if not isinstance(self.data["last_track"], str):
            self.data["last_track"] = ""

    def save(self) -> bool:
        self.last_error = ""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(self.data, ensure_ascii=False, indent=2)
            handle = tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=str(self.path.parent),
                prefix=self.path.name + ".",
                suffix=".tmp",
                delete=False,
            )
            try:
                with handle:
                    handle.write(payload)
                os.replace(handle.name, self.path)
            finally:
                if os.path.exists(handle.name):
                    try:
                        os.remove(handle.name)
                    except OSError:
                        pass
            return True
        except OSError as exc:
            self.last_error = str(exc)
            return False

    # -- pastas ------------------------------------------------------------
    @property
    def folders(self) -> list[str]:
        return list(self.data["folders"])

    def add_folder(self, folder: str | Path) -> bool:
        """Adiciona uma pasta; ignora duplicadas e pastas já cobertas por outra."""
        candidate = absolute_path(folder)
        key = normalize_key(candidate)
        existing = [normalize_key(item) for item in self.data["folders"]]
        if key in existing:
            return False
        # Já dentro de uma pasta cadastrada?
        for item_key in existing:
            try:
                if os.path.commonpath([key, item_key]) == item_key:
                    return False
            except ValueError:
                continue
        # Se a nova pasta contém pastas antigas, as antigas saem (evita varredura dupla).
        kept: list[str] = []
        for item in self.data["folders"]:
            item_key = normalize_key(item)
            try:
                if os.path.commonpath([key, item_key]) == key:
                    continue
            except ValueError:
                pass
            kept.append(item)
        kept.append(candidate)
        self.data["folders"] = kept
        return True

    def remove_folder(self, folder: str | Path) -> bool:
        key = normalize_key(folder)
        before = len(self.data["folders"])
        self.data["folders"] = [item for item in self.data["folders"] if normalize_key(item) != key]
        return len(self.data["folders"]) != before

    def clear_folders(self) -> None:
        self.data["folders"] = []

    # -- letras ------------------------------------------------------------
    @property
    def lrc_map(self) -> dict[str, str]:
        return self.data["lrc_map"]

    def lrc_for(self, audio_path: str | Path) -> str:
        return self.data["lrc_map"].get(normalize_key(audio_path), "")

    def set_lrc(self, audio_path: str | Path, lrc_path: str | Path | None) -> None:
        key = normalize_key(audio_path)
        if lrc_path is None:
            self.data["lrc_map"].pop(key, None)
            return
        self.data["lrc_map"][key] = absolute_path(lrc_path)

    def clear_lrc(self, audio_path: str | Path) -> None:
        self.data["lrc_map"].pop(normalize_key(audio_path), None)
        self.data["lyrics_offsets"].pop(normalize_key(audio_path), None)

    def lyrics_offset(self, audio_path: str | Path) -> int:
        return int(self.data["lyrics_offsets"].get(normalize_key(audio_path), 0))

    def set_lyrics_offset(self, audio_path: str | Path, offset_ms: int) -> None:
        key = normalize_key(audio_path)
        offset_ms = int(offset_ms)
        if offset_ms == 0:
            self.data["lyrics_offsets"].pop(key, None)
        else:
            self.data["lyrics_offsets"][key] = offset_ms

    # -- favoritas ---------------------------------------------------------
    @property
    def favorites(self) -> list[str]:
        return list(self.data["favorites"])

    def is_favorite(self, audio_path: str | Path) -> bool:
        return normalize_key(audio_path) in self.data["favorites"]

    def set_favorite(self, audio_path: str | Path, favorite: bool) -> bool:
        key = normalize_key(audio_path)
        current = key in self.data["favorites"]
        if favorite and not current:
            self.data["favorites"].append(key)
        elif not favorite and current:
            self.data["favorites"].remove(key)
        return self.is_favorite(audio_path)

    def toggle_favorite(self, audio_path: str | Path) -> bool:
        return self.set_favorite(audio_path, not self.is_favorite(audio_path))

    # -- ajustes simples ---------------------------------------------------
    @property
    def volume(self) -> int:
        return int(self.data["volume"])

    @volume.setter
    def volume(self, value: int) -> None:
        self.data["volume"] = max(0, min(100, int(value)))

    @property
    def repeat(self) -> str:
        return str(self.data["repeat"])

    @repeat.setter
    def repeat(self, value: str) -> None:
        self.data["repeat"] = value if value in REPEAT_MODES else "off"

    @property
    def shuffle(self) -> bool:
        return bool(self.data["shuffle"])

    @shuffle.setter
    def shuffle(self, value: bool) -> None:
        self.data["shuffle"] = bool(value)

    @property
    def last_track(self) -> str:
        return str(self.data["last_track"])

    @last_track.setter
    def last_track(self, value: str) -> None:
        self.data["last_track"] = absolute_path(value) if value else ""

    @property
    def scan_cache(self) -> dict[str, dict]:
        return self.data["scan_cache"]

    def set_scan_cache(self, cache: dict[str, dict]) -> None:
        self.data["scan_cache"] = dict(cache)

    # -- diagnóstico -------------------------------------------------------
    @staticmethod
    def matches_filter(track_search_blob: str, query: str) -> bool:
        normalized = normalize_text(query)
        return all(part in track_search_blob for part in normalized.split())


def audio_extensions_label() -> str:
    return " ".join(f"*{extension}" for extension in AUDIO_EXTENSIONS)
