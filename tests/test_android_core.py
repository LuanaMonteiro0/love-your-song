"""Testes dos módulos core trazidos do app Android: ordenação, ReplayGain e letras embutidas."""

from __future__ import annotations

from pathlib import Path

from loveyoursong.core.embedded_lyrics import load_embedded_lyrics
from loveyoursong.core.library import Track
from loveyoursong.core.replaygain import parse_replaygain_bytes, replay_gain_factor
from loveyoursong.core.sorting import SORT_MODES, normalize_sort_mode, sort_tracks


def _make_sample_tracks() -> list[Track]:
    return [
        Track(path="/m/c.mp3", title="Zebra", artist="Banda B", album="Segundo", duration_ms=120_000, mtime=10.0),
        Track(path="/m/a.mp3", title="Água", artist="Artista A", album="Primeiro", duration_ms=300_000, mtime=30.0),
        Track(path="/m/b.mp3", title="Faixa 2", artist="Artista A", album="Primeiro", duration_ms=180_000, mtime=20.0),
        Track(path="/m/d.mp3", title="Faixa 10", artist="Cantor C", album="Terceiro", duration_ms=240_000, mtime=15.0),
    ]


def test_sort_mode_normalization() -> None:
    keys = [k for k, _ in SORT_MODES]
    assert "title_asc" in keys
    assert "recent" in keys
    assert normalize_sort_mode("duration_desc") == "duration_desc"
    assert normalize_sort_mode("invalido") == "title_asc"
    assert normalize_sort_mode(None) == "title_asc"


def test_sort_tracks_title_natural_and_reverse() -> None:
    tracks = _make_sample_tracks()
    asc = [t.title for t in sort_tracks(tracks, "title_asc")]
    assert asc == ["Água", "Faixa 2", "Faixa 10", "Zebra"]
    desc = [t.title for t in sort_tracks(tracks, "title_desc")]
    assert desc == ["Zebra", "Faixa 10", "Faixa 2", "Água"]


def test_sort_tracks_artist_album_duration_recent() -> None:
    tracks = _make_sample_tracks()
    by_artist = [t.title for t in sort_tracks(tracks, "artist_asc")]
    assert by_artist[:2] == ["Água", "Faixa 2"]
    by_dur_desc = [t.duration_ms for t in sort_tracks(tracks, "duration_desc")]
    assert by_dur_desc == [300_000, 240_000, 180_000, 120_000]
    by_dur_asc = [t.duration_ms for t in sort_tracks(tracks, "duration_asc")]
    assert by_dur_asc == [120_000, 180_000, 240_000, 300_000]
    by_recent = [t.mtime for t in sort_tracks(tracks, "recent")]
    assert by_recent == [30.0, 20.0, 15.0, 10.0]


def test_replaygain_parse_and_factor() -> None:
    sample = b"...replaygain_album_gain=-2.5 dB...replaygain_track_gain=-6.00 dB..."
    assert parse_replaygain_bytes(sample) == -6.0
    album_only = b"REPLAYGAIN_ALBUM_GAIN\x00-3,5 dB"
    assert parse_replaygain_bytes(album_only) == -3.5
    assert parse_replaygain_bytes(b"sem etiqueta aqui") is None

    assert replay_gain_factor(None) == 1.0
    assert replay_gain_factor(2.5) == 1.0  # positivo não amplifica
    assert abs(replay_gain_factor(-6.0) - (10 ** (-6.0 / 20.0))) < 1e-4
    assert replay_gain_factor(-50.0) == 0.05


def test_embedded_lyrics_missing_file_returns_none(tmp_path: Path) -> None:
    assert load_embedded_lyrics(tmp_path / "nao_existe.mp3") is None
