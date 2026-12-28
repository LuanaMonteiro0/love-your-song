"""Modos de ordenação da biblioteca (ordem natural e estável)."""

from __future__ import annotations

from typing import Iterable

from .library import Track
from .util import natural_key

UNKNOWN_ARTIST = "Artista desconhecido"
UNKNOWN_ALBUM = "Álbum desconhecido"

SORT_MODES: tuple[tuple[str, str], ...] = (
    ("title_asc", "Título (A–Z)"),
    ("title_desc", "Título (Z–A)"),
    ("artist_asc", "Artista (A–Z)"),
    ("artist_desc", "Artista (Z–A)"),
    ("album_asc", "Álbum (A–Z)"),
    ("album_desc", "Álbum (Z–A)"),
    ("duration_desc", "Duração (maior primeiro)"),
    ("duration_asc", "Duração (menor primeiro)"),
    ("recent", "Arquivo mais recente"),
)

DEFAULT_SORT_MODE = "title_asc"
_VALID_KEYS = frozenset(key for key, _ in SORT_MODES)


def normalize_sort_mode(key: str | None) -> str:
    if isinstance(key, str) and key in _VALID_KEYS:
        return key
    return DEFAULT_SORT_MODE


def sort_mode_label(key: str | None) -> str:
    normalized = normalize_sort_mode(key)
    for mode_key, label in SORT_MODES:
        if mode_key == normalized:
            return label
    return SORT_MODES[0][1]


def sort_tracks(tracks: Iterable[Track], mode: str = DEFAULT_SORT_MODE) -> list[Track]:
    """Ordena faixas de acordo com o modo escolhido (ordem natural e estável)."""
    items = list(tracks)
    if len(items) < 2:
        return items
    mode = normalize_sort_mode(mode)

    def _entry(track: Track):
        title_k = natural_key(track.title or track.stem)
        artist_k = natural_key(track.artist or UNKNOWN_ARTIST)
        album_k = natural_key(track.album.strip() or UNKNOWN_ALBUM)
        path_k = track.path.casefold()
        return title_k, artist_k, album_k, path_k, track

    entries = [_entry(track) for track in items]

    if mode == "title_asc":
        entries.sort(key=lambda e: (e[0], e[3]))
    elif mode == "title_desc":
        entries.sort(key=lambda e: (e[0], e[3]), reverse=True)
    elif mode == "artist_asc":
        entries.sort(key=lambda e: (e[1], e[0], e[3]))
    elif mode == "artist_desc":
        entries.sort(key=lambda e: (e[1], e[0], e[3]), reverse=True)
        entries.sort(key=lambda e: (e[1],), reverse=True)
        # Mantém desempate de título em ordem crescente para consistência.
        entries.sort(key=lambda e: (e[0], e[3]))
        entries.sort(key=lambda e: e[1], reverse=True)
    elif mode == "album_asc":
        entries.sort(key=lambda e: (e[2], e[0], e[3]))
    elif mode == "album_desc":
        entries.sort(key=lambda e: (e[0], e[3]))
        entries.sort(key=lambda e: e[2], reverse=True)
    elif mode == "duration_desc":
        entries.sort(key=lambda e: (e[0], e[3]))
        entries.sort(key=lambda e: e[4].duration_ms, reverse=True)
    elif mode == "duration_asc":
        entries.sort(key=lambda e: (e[4].duration_ms, e[0], e[3]))
    elif mode == "recent":
        entries.sort(key=lambda e: (e[0], e[3]))
        entries.sort(key=lambda e: e[4].mtime, reverse=True)
    else:
        entries.sort(key=lambda e: (e[0], e[3]))

    return [entry[4] for entry in entries]
