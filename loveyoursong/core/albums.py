"""Agrupamento de faixas por álbum para a visualização de pastas.

A biblioteca guarda uma lista plana de faixas. Quando o usuário abre uma pasta,
estas funções reorganizam as faixas visíveis em álbuns, usando a etiqueta
``album`` e, quando ela não existe, o nome da pasta de cada arquivo.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .library import Track
from .store import normalize_key
from .util import is_unknown_artist, natural_key, normalize_text

UNKNOWN_ARTIST = "Artista desconhecido"
VARIOUS_ARTISTS = "Vários artistas"
UNKNOWN_ALBUM = "Sem álbum"


@dataclass(frozen=True)
class AlbumGroup:
    """Um conjunto de faixas que pertencem ao mesmo álbum dentro da pasta."""

    key: str
    title: str
    artist: str
    tracks: tuple[Track, ...]

    @property
    def count(self) -> int:
        return len(self.tracks)

    @property
    def total_duration_ms(self) -> int:
        return sum(max(0, track.duration_ms) for track in self.tracks)

    @property
    def cover_track(self) -> Track:
        return self.tracks[0]


def _album_title(track: Track) -> str:
    album = (track.album or "").strip()
    if album:
        return album
    folder_name = Path(track.path).parent.name.strip()
    return folder_name or UNKNOWN_ALBUM


def album_key(track: Track) -> str:
    """Chave estável: etiqueta de álbum normalizada ou, sem etiqueta, a pasta."""
    album = normalize_text(track.album or "")
    if album:
        return f"album:{album}"
    return f"folder:{normalize_key(Path(track.path).parent)}"


def _summarize_artist(tracks: list[Track]) -> str:
    artists: dict[str, str] = {}
    for track in tracks:
        name = (track.artist or "").strip()
        if is_unknown_artist(name):
            continue
        artists.setdefault(normalize_text(name), name)
    if not artists:
        return UNKNOWN_ARTIST
    if len(artists) == 1:
        return next(iter(artists.values()))
    return VARIOUS_ARTISTS


def _track_order(track: Track) -> tuple:
    track_no = max(0, int(track.track_no or 0))
    return (
        0 if track_no > 0 else 1,
        track_no,
        natural_key(track.title or Path(track.path).stem),
        natural_key(Path(track.path).name),
    )


def group_tracks_by_album(tracks: list[Track]) -> list[AlbumGroup]:
    """Agrupa as faixas por álbum, ordenando álbuns e faixas de forma natural.

    Faixas sem a etiqueta ``album`` são agrupadas pela pasta onde estão. Se um
    álbum tiver artistas diferentes, o subtítulo vira ``Vários artistas``.
    """
    buckets: dict[str, list[Track]] = {}
    for track in tracks:
        buckets.setdefault(album_key(track), []).append(track)

    albums: list[AlbumGroup] = []
    for key, grouped in buckets.items():
        ordered = sorted(grouped, key=_track_order)
        albums.append(
            AlbumGroup(
                key=key,
                title=_album_title(ordered[0]),
                artist=_summarize_artist(ordered),
                tracks=tuple(ordered),
            )
        )
    albums.sort(key=lambda album: (natural_key(album.title), natural_key(album.artist), album.key))
    return albums
