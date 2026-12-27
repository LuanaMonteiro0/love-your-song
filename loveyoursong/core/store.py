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
import uuid
from pathlib import Path

from .appearance import DEFAULT_APPEARANCE, sanitize_appearance
from .library import AUDIO_EXTENSIONS
from .util import normalize_text

REPEAT_MODES: tuple[str, ...] = ("off", "all", "one")

DEFAULTS: dict = {
    "version": 1,
    "folders": [],
    "playlists": [],
    "lrc_map": {},
    "favorites": [],
    "lyrics_offsets": {},
    "volume": 85,
    "repeat": "off",
    "shuffle": False,
    "last_track": "",
    "scan_cache": {},
    "appearance": dict(DEFAULT_APPEARANCE),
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
        self.data["playlists"] = self._clean_playlists(self.data["playlists"])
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
        self.data["appearance"] = sanitize_appearance(self.data.get("appearance"))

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

    # -- playlists ---------------------------------------------------------
    @staticmethod
    def _clean_playlist_name(name: object) -> str:
        if not isinstance(name, str):
            return ""
        cleaned = " ".join(name.strip().split())
        return cleaned[:80]

    @staticmethod
    def _clean_playlists(raw: object) -> list[dict]:
        if not isinstance(raw, list):
            return []
        playlists: list[dict] = []
        seen_ids: set[str] = set()
        for item in raw:
            if not isinstance(item, dict):
                continue
            playlist_id = item.get("id")
            name = Store._clean_playlist_name(item.get("name"))
            if not isinstance(playlist_id, str) or not playlist_id or playlist_id in seen_ids or not name:
                continue
            tracks: list[str] = []
            seen_tracks: set[str] = set()
            raw_tracks = item.get("tracks")
            if isinstance(raw_tracks, list):
                for raw_path in raw_tracks:
                    if not isinstance(raw_path, str) or not raw_path.strip():
                        continue
                    candidate = absolute_path(raw_path)
                    key = normalize_key(candidate)
                    if key in seen_tracks:
                        continue
                    seen_tracks.add(key)
                    tracks.append(candidate)
            playlists.append({"id": playlist_id, "name": name, "tracks": tracks})
            seen_ids.add(playlist_id)
        return playlists

    @property
    def playlists(self) -> list[dict]:
        return copy.deepcopy(self.data["playlists"])

    def find_playlist(self, playlist_id: str) -> dict | None:
        for playlist in self.data["playlists"]:
            if playlist["id"] == playlist_id:
                return playlist
        return None

    def get_playlist(self, playlist_id: str) -> dict | None:
        playlist = self.find_playlist(playlist_id)
        return copy.deepcopy(playlist) if playlist is not None else None

    def playlist_name_exists(self, name: str, *, ignore_id: str = "") -> bool:
        key = normalize_text(self._clean_playlist_name(name))
        if not key:
            return False
        return any(
            normalize_text(item["name"]) == key
            for item in self.data["playlists"]
            if item["id"] != ignore_id
        )

    def create_playlist(self, name: str) -> dict | None:
        cleaned = self._clean_playlist_name(name)
        if not cleaned or self.playlist_name_exists(cleaned):
            return None
        playlist = {"id": uuid.uuid4().hex, "name": cleaned, "tracks": []}
        self.data["playlists"].append(playlist)
        return copy.deepcopy(playlist)

    def rename_playlist(self, playlist_id: str, name: str) -> bool:
        playlist = self.find_playlist(playlist_id)
        cleaned = self._clean_playlist_name(name)
        if playlist is None or not cleaned or self.playlist_name_exists(cleaned, ignore_id=playlist_id):
            return False
        playlist["name"] = cleaned
        return True

    def delete_playlist(self, playlist_id: str) -> bool:
        before = len(self.data["playlists"])
        self.data["playlists"] = [
            item for item in self.data["playlists"] if item["id"] != playlist_id
        ]
        return len(self.data["playlists"]) != before

    def add_to_playlist(self, playlist_id: str, audio_path: str | Path) -> bool:
        playlist = self.find_playlist(playlist_id)
        if playlist is None:
            return False
        candidate = absolute_path(audio_path)
        key = normalize_key(candidate)
        if any(normalize_key(item) == key for item in playlist["tracks"]):
            return False
        playlist["tracks"].append(candidate)
        return True

    def remove_from_playlist(self, playlist_id: str, audio_path: str | Path) -> bool:
        playlist = self.find_playlist(playlist_id)
        if playlist is None:
            return False
        key = normalize_key(audio_path)
        before = len(playlist["tracks"])
        playlist["tracks"] = [item for item in playlist["tracks"] if normalize_key(item) != key]
        return len(playlist["tracks"]) != before

    def move_playlist_track(self, playlist_id: str, audio_path: str | Path, delta: int) -> bool:
        playlist = self.find_playlist(playlist_id)
        if playlist is None or not playlist["tracks"]:
            return False
        key = normalize_key(audio_path)
        try:
            index = next(
                position
                for position, item in enumerate(playlist["tracks"])
                if normalize_key(item) == key
            )
        except StopIteration:
            return False
        target = max(0, min(len(playlist["tracks"]) - 1, index + int(delta)))
        if target == index:
            return False
        track = playlist["tracks"].pop(index)
        playlist["tracks"].insert(target, track)
        return True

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

    # -- aparência ---------------------------------------------------------
    @property
    def appearance(self) -> dict:
        return copy.deepcopy(self.data["appearance"])

    def set_appearance(self, values: dict | None) -> dict:
        """Atualiza (parcialmente) a aparência e devolve a configuração normalizada."""
        merged = self.appearance
        if isinstance(values, dict):
            merged.update(values)
        self.data["appearance"] = sanitize_appearance(merged)
        return self.appearance

    # -- diagnóstico -------------------------------------------------------
    @staticmethod
    def matches_filter(track_search_blob: str, query: str) -> bool:
        normalized = normalize_text(query)
        return all(part in track_search_blob for part in normalized.split())


def audio_extensions_label() -> str:
    return " ".join(f"*{extension}" for extension in AUDIO_EXTENSIONS)
