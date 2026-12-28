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

from .appearance import DEFAULT_APPEARANCE, is_valid_hex_color, sanitize_appearance
from .library import AUDIO_EXTENSIONS
from .sorting import DEFAULT_SORT_MODE, normalize_sort_mode
from .util import normalize_text

REPEAT_MODES: tuple[str, ...] = ("off", "all", "one")
MAX_RECENT_KEYS = 80

DEFAULTS: dict = {
    "version": 1,
    "folders": [],
    "playlists": [],
    "tags": [],
    "track_tags": {},
    "lrc_map": {},
    "favorites": [],
    "lyrics_offsets": {},
    "recent_keys": [],
    "play_counts": {},
    "sort_mode": DEFAULT_SORT_MODE,
    "hands_free": False,
    "playback_speed": 1.0,
    "replay_gain": False,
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
            elif isinstance(default, float):
                try:
                    self.data[key] = float(value)
                except (TypeError, ValueError):
                    self.data[key] = default
            else:
                self.data[key] = value if isinstance(value, type(default)) else default

        self.data["folders"] = [str(folder) for folder in self.data["folders"] if isinstance(folder, str)]
        self.data["playlists"] = self._clean_playlists(self.data["playlists"])
        self.data["tags"] = self._clean_tags(self.data["tags"])
        valid_tag_ids = {item["id"] for item in self.data["tags"]}
        self.data["track_tags"] = self._clean_track_tags(self.data["track_tags"], valid_tag_ids)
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
        self.data["sort_mode"] = normalize_sort_mode(self.data.get("sort_mode"))
        self.data["hands_free"] = bool(self.data.get("hands_free", False))
        try:
            speed = float(self.data.get("playback_speed", 1.0))
        except (TypeError, ValueError):
            speed = 1.0
        if speed != speed:  # NaN
            speed = 1.0
        self.data["playback_speed"] = max(0.5, min(2.0, speed))
        self.data["replay_gain"] = bool(self.data.get("replay_gain", False))
        self.data["recent_keys"] = self._clean_recent_keys(self.data.get("recent_keys"))
        self.data["play_counts"] = self._clean_play_counts(self.data.get("play_counts"))
        if self.data["repeat"] not in REPEAT_MODES:
            self.data["repeat"] = "off"
        if not isinstance(self.data["last_track"], str):
            self.data["last_track"] = ""
        self.data["appearance"] = sanitize_appearance(self.data.get("appearance"))

    @staticmethod
    def _clean_recent_keys(raw: object) -> list[str]:
        if not isinstance(raw, list):
            return []
        result: list[str] = []
        seen: set[str] = set()
        for item in raw:
            if not isinstance(item, str) or not item.strip():
                continue
            key = normalize_key(item)
            if key in seen:
                continue
            seen.add(key)
            result.append(key)
            if len(result) >= MAX_RECENT_KEYS:
                break
        return result

    @staticmethod
    def _clean_play_counts(raw: object) -> dict[str, int]:
        if not isinstance(raw, dict):
            return {}
        result: dict[str, int] = {}
        for raw_key, raw_count in raw.items():
            if not isinstance(raw_key, str) or not raw_key.strip():
                continue
            try:
                count = int(raw_count)
            except (TypeError, ValueError):
                continue
            if count > 0:
                key = normalize_key(raw_key)
                result[key] = max(result.get(key, 0), count)
        return result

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

    def move_playlist_track_to(self, playlist_id: str, audio_path: str | Path, target_index: int) -> bool:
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
        target = max(0, min(len(playlist["tracks"]) - 1, int(target_index)))
        if target == index:
            return False
        track = playlist["tracks"].pop(index)
        playlist["tracks"].insert(target, track)
        return True

    # -- tags --------------------------------------------------------------
    @staticmethod
    def _clean_tag_name(name: object) -> str:
        if not isinstance(name, str):
            return ""
        cleaned = " ".join(name.strip().split())
        return cleaned[:40]

    @staticmethod
    def _clean_tag_color(color: object) -> str:
        if not isinstance(color, str):
            return ""
        candidate = color.strip().upper()
        return candidate if is_valid_hex_color(candidate) else ""

    @staticmethod
    def _clean_tags(raw: object) -> list[dict]:
        if not isinstance(raw, list):
            return []
        tags: list[dict] = []
        seen_ids: set[str] = set()
        seen_names: set[str] = set()
        for item in raw:
            if not isinstance(item, dict):
                continue
            tag_id = item.get("id")
            name = Store._clean_tag_name(item.get("name"))
            if not isinstance(tag_id, str) or not tag_id or tag_id in seen_ids or not name:
                continue
            name_key = normalize_text(name)
            if not name_key or name_key in seen_names:
                continue
            tag: dict = {"id": tag_id, "name": name}
            color = Store._clean_tag_color(item.get("color"))
            if color:
                tag["color"] = color
            tags.append(tag)
            seen_ids.add(tag_id)
            seen_names.add(name_key)
        return tags

    @staticmethod
    def _clean_track_tags(raw: object, valid_tag_ids: set[str]) -> dict[str, list[str]]:
        if not isinstance(raw, dict) or not valid_tag_ids:
            return {}
        result: dict[str, list[str]] = {}
        for raw_key, raw_ids in raw.items():
            if not isinstance(raw_key, str) or not raw_key.strip() or not isinstance(raw_ids, list):
                continue
            key = normalize_key(raw_key)
            cleaned_ids: list[str] = []
            seen: set[str] = set()
            for tag_id in raw_ids:
                if not isinstance(tag_id, str) or tag_id not in valid_tag_ids or tag_id in seen:
                    continue
                seen.add(tag_id)
                cleaned_ids.append(tag_id)
            if cleaned_ids:
                existing = result.get(key, [])
                for tag_id in cleaned_ids:
                    if tag_id not in existing:
                        existing.append(tag_id)
                result[key] = existing
        return result

    @property
    def tags(self) -> list[dict]:
        return copy.deepcopy(self.data["tags"])

    def find_tag(self, tag_id: str) -> dict | None:
        for tag in self.data["tags"]:
            if tag["id"] == tag_id:
                return tag
        return None

    def get_tag(self, tag_id: str) -> dict | None:
        tag = self.find_tag(tag_id)
        return copy.deepcopy(tag) if tag is not None else None

    def tag_name_exists(self, name: str, *, ignore_id: str = "") -> bool:
        key = normalize_text(self._clean_tag_name(name))
        if not key:
            return False
        return any(
            normalize_text(item["name"]) == key
            for item in self.data["tags"]
            if item["id"] != ignore_id
        )

    def create_tag(self, name: str, color: str = "") -> dict | None:
        cleaned = self._clean_tag_name(name)
        if not cleaned or self.tag_name_exists(cleaned):
            return None
        tag: dict = {"id": uuid.uuid4().hex, "name": cleaned}
        cleaned_color = self._clean_tag_color(color)
        if cleaned_color:
            tag["color"] = cleaned_color
        self.data["tags"].append(tag)
        return copy.deepcopy(tag)

    def set_tag_color(self, tag_id: str, color: str) -> bool:
        tag = self.find_tag(tag_id)
        if tag is None:
            return False
        cleaned_color = self._clean_tag_color(color)
        if cleaned_color:
            tag["color"] = cleaned_color
        else:
            tag.pop("color", None)
        return True

    def rename_tag(self, tag_id: str, name: str) -> bool:
        tag = self.find_tag(tag_id)
        cleaned = self._clean_tag_name(name)
        if tag is None or not cleaned or self.tag_name_exists(cleaned, ignore_id=tag_id):
            return False
        tag["name"] = cleaned
        return True

    def delete_tag(self, tag_id: str) -> bool:
        before = len(self.data["tags"])
        self.data["tags"] = [item for item in self.data["tags"] if item["id"] != tag_id]
        if len(self.data["tags"]) == before:
            return False
        cleaned: dict[str, list[str]] = {}
        for key, ids in self.data["track_tags"].items():
            kept = [item for item in ids if item != tag_id]
            if kept:
                cleaned[key] = kept
        self.data["track_tags"] = cleaned
        return True

    def replace_tags(self, tags: list[dict]) -> None:
        """Atualiza a lista completa de tags e limpa associações de tags removidas."""
        cleaned = self._clean_tags(tags)
        self.data["tags"] = cleaned
        valid_ids = {item["id"] for item in cleaned}
        self.data["track_tags"] = self._clean_track_tags(self.data["track_tags"], valid_ids)

    def tags_for(self, audio_path: str | Path) -> list[str]:
        return list(self.data["track_tags"].get(normalize_key(audio_path), ()))

    def track_tags_map(self) -> dict[str, set[str]]:
        return {key: set(ids) for key, ids in self.data["track_tags"].items() if ids}

    def has_tag(self, audio_path: str | Path, tag_id: str) -> bool:
        return tag_id in self.data["track_tags"].get(normalize_key(audio_path), ())

    def set_track_tag(self, audio_path: str | Path, tag_id: str, enabled: bool) -> bool:
        if self.find_tag(tag_id) is None:
            return False
        key = normalize_key(audio_path)
        current = list(self.data["track_tags"].get(key, ()))
        if enabled:
            if tag_id not in current:
                current.append(tag_id)
                self.data["track_tags"][key] = current
            return True
        if tag_id in current:
            current.remove(tag_id)
            if current:
                self.data["track_tags"][key] = current
            else:
                self.data["track_tags"].pop(key, None)
        return False

    def toggle_track_tag(self, audio_path: str | Path, tag_id: str) -> bool:
        return self.set_track_tag(audio_path, tag_id, not self.has_tag(audio_path, tag_id))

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

    # -- histórico e contagens ---------------------------------------------
    @property
    def recent_keys(self) -> list[str]:
        return list(self.data["recent_keys"])

    @property
    def play_counts(self) -> dict[str, int]:
        return dict(self.data["play_counts"])

    def play_count(self, audio_path: str | Path) -> int:
        return int(self.data["play_counts"].get(normalize_key(audio_path), 0))

    def record_play(self, audio_path: str | Path) -> None:
        key = normalize_key(audio_path)
        if not key:
            return
        recent: list[str] = self.data["recent_keys"]
        if key in recent:
            recent.remove(key)
        recent.insert(0, key)
        if len(recent) > MAX_RECENT_KEYS:
            del recent[MAX_RECENT_KEYS:]
        counts: dict[str, int] = self.data["play_counts"]
        counts[key] = int(counts.get(key, 0)) + 1

    # -- backup ------------------------------------------------------------
    def export_backup(self) -> dict:
        """Exporta preferências, playlists, tags, letras e histórico (sem scan_cache nem last_track)."""
        payload = copy.deepcopy(self.data)
        payload.pop("scan_cache", None)
        payload.pop("last_track", None)
        payload["backup"] = True
        payload["app"] = "love-your-song"
        return payload

    def import_backup(self, raw: object) -> bool:
        """Restaura um backup JSON preservando o cache de varredura local."""
        if not isinstance(raw, dict):
            return False
        has_known = any(
            key in raw for key in ("favorites", "playlists", "folders", "lrc_map", "tags")
        )
        if not has_known:
            return False
        cache = copy.deepcopy(self.data.get("scan_cache", {}))
        last_track = self.data.get("last_track", "")
        restored = copy.deepcopy(DEFAULTS)
        for key, default in DEFAULTS.items():
            if key in ("scan_cache", "last_track"):
                continue
            if key not in raw:
                continue
            value = raw[key]
            if isinstance(default, dict) and isinstance(value, dict):
                restored[key] = copy.deepcopy(value)
            elif isinstance(default, list) and isinstance(value, list):
                restored[key] = copy.deepcopy(value)
            elif isinstance(default, bool):
                restored[key] = bool(value)
            elif isinstance(default, int):
                try:
                    restored[key] = int(value)
                except (TypeError, ValueError):
                    restored[key] = default
            elif isinstance(default, float):
                try:
                    restored[key] = float(value)
                except (TypeError, ValueError):
                    restored[key] = default
            elif isinstance(value, type(default)):
                restored[key] = value
        # Sanitiza usando a mesma lógica de load()
        self.data = restored
        self.data["folders"] = [str(folder) for folder in self.data["folders"] if isinstance(folder, str)]
        self.data["playlists"] = self._clean_playlists(self.data["playlists"])
        self.data["tags"] = self._clean_tags(self.data["tags"])
        valid_tag_ids = {item["id"] for item in self.data["tags"]}
        self.data["track_tags"] = self._clean_track_tags(self.data["track_tags"], valid_tag_ids)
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
        self.data["sort_mode"] = normalize_sort_mode(self.data.get("sort_mode"))
        self.data["hands_free"] = bool(self.data.get("hands_free", False))
        try:
            speed = float(self.data.get("playback_speed", 1.0))
        except (TypeError, ValueError):
            speed = 1.0
        self.data["playback_speed"] = max(0.5, min(2.0, 1.0 if speed != speed else speed))
        self.data["replay_gain"] = bool(self.data.get("replay_gain", False))
        self.data["recent_keys"] = self._clean_recent_keys(self.data.get("recent_keys"))
        self.data["play_counts"] = self._clean_play_counts(self.data.get("play_counts"))
        if self.data["repeat"] not in REPEAT_MODES:
            self.data["repeat"] = "off"
        self.data["appearance"] = sanitize_appearance(self.data.get("appearance"))
        self.data["scan_cache"] = cache
        self.data["last_track"] = last_track
        return True

    # -- ajustes simples ---------------------------------------------------
    @property
    def sort_mode(self) -> str:
        return str(self.data["sort_mode"])

    @sort_mode.setter
    def sort_mode(self, value: str) -> None:
        self.data["sort_mode"] = normalize_sort_mode(value)

    @property
    def hands_free(self) -> bool:
        return bool(self.data["hands_free"])

    @hands_free.setter
    def hands_free(self, value: bool) -> None:
        self.data["hands_free"] = bool(value)

    @property
    def playback_speed(self) -> float:
        return float(self.data["playback_speed"])

    @playback_speed.setter
    def playback_speed(self, value: float) -> None:
        try:
            speed = float(value)
        except (TypeError, ValueError):
            speed = 1.0
        if speed != speed:
            speed = 1.0
        self.data["playback_speed"] = max(0.5, min(2.0, speed))

    @property
    def replay_gain(self) -> bool:
        return bool(self.data["replay_gain"])

    @replay_gain.setter
    def replay_gain(self, value: bool) -> None:
        self.data["replay_gain"] = bool(value)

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
