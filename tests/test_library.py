from __future__ import annotations

import os
from pathlib import Path

from conftest import write_mp3_with_tags, write_wav
from loveyoursong.core.library import (
    Track,
    find_folder_cover,
    find_same_music,
    is_supported_audio,
    read_cover_art,
    read_track,
    same_music,
    scan_folders,
)


def test_read_track_tags_duration_and_cover(music_dir: Path) -> None:
    cover = b"\x89PNG\r\n\x1a\nconteudo-fake"
    path = write_mp3_with_tags(music_dir / "faixa.mp3", cover=cover)
    track = read_track(path)
    assert track.title == "Minha Música"
    assert track.artist == "Artista Teste"
    assert track.album == "Álbum Teste"
    assert track.track_no == 3
    assert track.format == "MP3"
    assert track.duration_ms > 0
    assert track.sample_rate == 44100
    assert track.size == path.stat().st_size
    assert read_cover_art(path) == cover
    assert "minha musica" in track.search_blob()
    assert "kHz" in track.format_label


def test_read_track_falls_back_to_filename_and_survives_corrupt_file(music_dir: Path) -> None:
    broken = music_dir / "Artista Desconhecido - Título Bonito.mp3"
    broken.write_bytes(b"isto nao e um mp3")
    track = read_track(broken)
    assert track.title == "Título Bonito"
    assert track.artist == "Artista Desconhecido"
    assert track.duration_ms == 0
    assert read_cover_art(broken) is None


def test_wav_without_tags_gets_filename_title(music_dir: Path) -> None:
    path = write_wav(music_dir / "Só o nome.wav", seconds=0.5)
    track = read_track(path)
    assert track.title == "Só o nome"
    assert track.artist == ""
    assert track.format == "WAV"
    assert abs(track.duration_ms - 500) <= 5


def test_folder_cover_lookup(music_dir: Path) -> None:
    (music_dir / "Cover.JPG").write_bytes(b"img")
    assert find_folder_cover(music_dir / "x.mp3") == music_dir / "Cover.JPG"
    other = music_dir / "sem"
    other.mkdir()
    assert find_folder_cover(other / "x.mp3") is None


def test_supported_audio_extensions() -> None:
    assert (
        is_supported_audio("a.MP3")
        and is_supported_audio("b.flac")
        and is_supported_audio("c.m4a")
        and is_supported_audio("d.MP4")
    )
    assert is_supported_audio("e.alac")
    assert not is_supported_audio("capa.jpg") and not is_supported_audio("letra.lrc")


def test_alac_in_m4a_mp4_and_alac_extension_is_supported(music_dir: Path) -> None:
    fixture = Path(__file__).resolve().parent / "fixtures" / "alac_tone.m4a"
    for filename in ("faixa_alac.m4a", "faixa_alac.mp4", "faixa_alac.alac"):
        path = music_dir / filename
        path.write_bytes(fixture.read_bytes())
        assert is_supported_audio(path)
        track = read_track(path)
        assert track.title == "Faixa ALAC"
        assert track.artist == "Artista Lossless"
        assert track.album == "Álbum Sem Perdas"
        assert track.track_no == 4
        assert track.format == "ALAC"
        assert track.format_label.startswith("ALAC ·")
        assert track.sample_rate == 8000
        assert track.bits_per_sample == 16
        assert 350 <= track.duration_ms <= 450
        assert read_cover_art(path) is None

    result = scan_folders([music_dir])
    assert len(result.tracks) == 3
    assert {track.format for track in result.tracks} == {"ALAC"}
    assert {track.title for track in result.tracks} == {"Faixa ALAC"}


def test_corrupt_alac_file_falls_back_gracefully(music_dir: Path) -> None:
    path = music_dir / "Artista - Título ALAC Quebrado.alac"
    path.write_bytes(b"isto nao e um container mp4")
    assert is_supported_audio(path)
    track = read_track(path)
    assert track.title == "Título ALAC Quebrado"
    assert track.artist == "Artista"
    assert track.duration_ms == 0
    assert read_cover_art(path) is None


def test_scan_folders_includes_mp4_music(music_dir: Path) -> None:
    clip = music_dir / "Artista MP4 - Faixa em Vídeo.mp4"
    clip.write_bytes(b"\x00\x00\x00\x18ftypmp42conteudo")
    result = scan_folders([music_dir])
    assert len(result.tracks) == 1
    track = result.tracks[0]
    assert track.path.endswith("Faixa em Vídeo.mp4")
    assert track.title == "Faixa em Vídeo"
    assert track.artist == "Artista MP4"
    assert track.format == "MP4"


def test_read_track_skips_large_unused_id3_frame(music_dir: Path) -> None:
    from mutagen.id3 import ID3, TXXX

    path = write_mp3_with_tags(music_dir / "rapida.mp3", title="Rápida", artist="Artista")
    tags = ID3(str(path))
    tags.add(TXXX(encoding=3, desc="COVERART", value="A" * 300_000))
    tags.save(str(path), v2_version=3)
    track = read_track(path)
    assert track.title == "Rápida"
    assert track.artist == "Artista"
    assert track.duration_ms > 0
    assert read_cover_art(path) is None


def test_scan_folders_recursive_cache_and_changes(tmp_path: Path) -> None:
    folder = tmp_path / "lib"
    sub = folder / "sub"
    sub.mkdir(parents=True)
    first = write_mp3_with_tags(folder / "b.mp3", title="Zebra")
    second = write_wav(sub / "a.wav", seconds=0.2)
    (folder / "ignorar.txt").write_text("x")
    (folder / ".oculta").mkdir()

    result = scan_folders([folder])
    assert {Path(t.path).name for t in result.tracks} == {"a.wav", "b.mp3"}
    assert [t.title for t in result.tracks] == ["a", "Zebra"]  # ordenação natural por título
    assert result.read_count == 2 and result.reused_count == 0

    again = scan_folders([folder], result.cache)
    assert again.reused_count == 2 and again.read_count == 0
    assert again.tracks == result.tracks

    # Conteúdo alterado => relê só aquela faixa.
    write_mp3_with_tags(folder / "b.mp3", title="Zebra Nova")
    os.utime(first, (first.stat().st_atime, first.stat().st_mtime + 5))
    changed = scan_folders([folder], result.cache)
    assert changed.read_count == 1 and changed.reused_count == 1
    assert [t.title for t in changed.tracks] == ["a", "Zebra Nova"]

    # Pasta pai + subpasta duplicada não duplica faixas.
    dup = scan_folders([folder, sub], changed.cache)
    assert len(dup.tracks) == 2
    assert scan_folders([tmp_path / "nao-existe"]).tracks == []


def test_same_music_matches_copies_by_tags_and_duration() -> None:
    base = Track(
        path="C:/a/07. Tyr.mp3",
        title="Tyr",
        artist="Brothers of Metal",
        album="Prophecy Of Ragnarok",
        duration_ms=215_563,
        size=100,
    )
    copia = Track(
        path="D:/b/07 - Tyr.mp3",
        title="Tyr",
        artist="brothers of metal",
        album="Prophecy of Ragnarök",
        duration_ms=215_700,
        size=200,
    )
    assert same_music(base, copia)
    assert not same_music(
        base, Track(path="D:/b/outra.mp3", title="Outra", artist="Brothers of Metal", duration_ms=215_563)
    )
    assert not same_music(
        base, Track(path="D:/b/outra.mp3", title="Tyr", artist="Outra Banda", duration_ms=215_563)
    )
    assert not same_music(
        base, Track(path="D:/b/live.mp3", title="Tyr", artist="Brothers of Metal", duration_ms=240_000)
    )
    # Sem duração em uma das cópias, exige álbum igual para não juntar músicas diferentes.
    sem_duracao = Track(path="D:/b/x.mp3", title="Tyr", artist="Brothers of Metal", album="Prophecy Of Ragnarok")
    assert same_music(base, sem_duracao)
    assert not same_music(sem_duracao, Track(path="D:/b/y.mp3", title="Tyr", artist="Brothers of Metal", album="Outro"))

    # Em empate, prefere a cópia com álbum normalizado igual.
    outra_edicao = Track(
        path="D:/c/Tyr.mp3",
        title="Tyr",
        artist="Brothers of Metal",
        album="Outro",
        duration_ms=215_563,
    )
    assert find_same_music(base, [outra_edicao, copia]) == copia


def test_track_roundtrip_dict() -> None:
    track = Track(path="C:/x.mp3", title="Oi", artist="A", duration_ms=1234)
    assert Track.from_dict(track.to_dict()) == track
    partial = Track.from_dict({"path": "y.flac", "title": "Y", "extra": 1})
    assert partial.artist == "" and partial.duration_ms == 0
