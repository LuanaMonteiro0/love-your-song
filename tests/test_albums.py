"""Testes do agrupamento de faixas por álbum dentro de uma pasta."""

from __future__ import annotations

from pathlib import Path

from loveyoursong.core.albums import album_key, group_tracks_by_album
from loveyoursong.core.library import Track


def make_track(
    folder: Path,
    name: str,
    *,
    title: str,
    artist: str = "Artista Teste",
    album: str = "Álbum Teste",
    track_no: int = 0,
    duration_ms: int = 180_000,
) -> Track:
    return Track(
        path=str(folder / name),
        title=title,
        artist=artist,
        album=album,
        duration_ms=duration_ms,
        track_no=track_no,
    )


def test_groups_by_album_orders_tracks_and_sums_duration(tmp_path):
    folder = tmp_path / "Album A"
    tracks = [
        make_track(folder, "03.mp3", title="Terceira", album="Álbum Alfa", track_no=3, duration_ms=100_000),
        make_track(folder, "01.mp3", title="Primeira", album="Álbum Alfa", track_no=1, duration_ms=120_000),
        make_track(folder, "02.mp3", title="Segunda", album="Álbum Alfa", track_no=2, duration_ms=140_000),
    ]

    groups = group_tracks_by_album(tracks)

    assert len(groups) == 1
    album = groups[0]
    assert album.key == "album:album alfa"
    assert album.title == "Álbum Alfa"
    assert album.artist == "Artista Teste"
    assert [track.title for track in album.tracks] == ["Primeira", "Segunda", "Terceira"]
    assert album.count == 3
    assert album.total_duration_ms == 360_000
    assert album.cover_track.title == "Primeira"


def test_sorts_albums_naturally_and_handles_various_or_unknown_artists(tmp_path):
    folder = tmp_path / "Discografia"
    tracks = [
        make_track(folder, "b.mp3", title="Faixa B", artist="Artista Dois", album="Álbum 10", track_no=2),
        make_track(folder, "a.mp3", title="Faixa A", artist="Artista Um", album="Álbum 10", track_no=1),
        make_track(folder, "c.mp3", title="Faixa C", artist="", album="Álbum 2", track_no=1),
        make_track(folder, "d.mp3", title="Faixa D", artist="Artista Três", album="Álbum 2", track_no=2),
        make_track(folder, "e.mp3", title="Faixa E", artist="Artista Três", album="Álbum 2", track_no=3),
    ]

    groups = group_tracks_by_album(tracks)

    assert [album.title for album in groups] == ["Álbum 2", "Álbum 10"]
    assert groups[0].artist == "Artista Três"
    assert groups[1].artist == "Vários artistas"
    assert [track.title for track in groups[1].tracks] == ["Faixa A", "Faixa B"]

    only_unknown = group_tracks_by_album(
        [make_track(folder, "x.mp3", title="Sem Artista", artist="", album="Álbum X")]
    )
    assert only_unknown[0].artist == "Artista desconhecido"


def test_groups_missing_album_by_folder_and_normalizes_album_names(tmp_path):
    folder_a = tmp_path / "Pasta A"
    folder_b = tmp_path / "Pasta B"
    tracks = [
        make_track(folder_a, "01.mp3", title="Sem Álbum A1", album="", track_no=1),
        make_track(folder_a, "02.mp3", title="Sem Álbum A2", album="", track_no=2),
        make_track(folder_b, "01.mp3", title="Sem Álbum B", album=""),
        make_track(folder_b, "03.mp3", title="Normalizada 1", album="Álbum Único"),
        make_track(folder_b, "04.mp3", title="Normalizada 2", album="album unico"),
    ]

    groups = group_tracks_by_album(tracks)
    by_title = {album.title: album for album in groups}

    assert album_key(tracks[0]).startswith("folder:")
    assert album_key(tracks[2]).startswith("folder:")
    assert by_title["Pasta A"].count == 2
    assert by_title["Pasta B"].count == 1
    assert by_title["Pasta A"].tracks[0].title == "Sem Álbum A1"
    assert by_title["Álbum Único"].count == 2
    assert [track.title for track in by_title["Álbum Único"].tracks] == [
        "Normalizada 1",
        "Normalizada 2",
    ]
