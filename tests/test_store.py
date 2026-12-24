from __future__ import annotations

import json
from pathlib import Path

from loveyoursong.core.store import Store, normalize_key


def test_defaults_when_file_missing(tmp_path: Path) -> None:
    store = Store(tmp_path / "nao" / "existe.json")
    assert store.folders == []
    assert store.volume == 85
    assert store.repeat == "off"
    assert store.shuffle is False
    assert store.lrc_map == {}
    assert store.favorites == []


def test_roundtrip_save_and_load(tmp_path: Path) -> None:
    path = tmp_path / "config" / "store.json"
    store = Store(path)
    assert store.add_folder(tmp_path / "musicas") is True
    assert store.add_folder(tmp_path / "musicas") is False  # duplicada
    audio = tmp_path / "musicas" / "a.mp3"
    audio.parent.mkdir(parents=True, exist_ok=True)
    store.set_lrc(audio, tmp_path / "letras" / "a.lrc")
    assert store.set_favorite(audio, True) is True
    assert store.is_favorite(audio) is True
    store.set_lyrics_offset(audio, 250)
    store.volume = 140
    store.repeat = "all"
    store.shuffle = True
    store.last_track = audio
    store.set_scan_cache({"x": {"title": "A"}})
    assert store.save() is True

    loaded = Store(path)
    assert loaded.folders == [str((tmp_path / "musicas").resolve())]
    assert loaded.lrc_for(audio) == str((tmp_path / "letras" / "a.lrc").resolve())
    assert loaded.is_favorite(audio) is True
    assert loaded.lyrics_offset(audio) == 250
    assert loaded.volume == 100
    assert loaded.repeat == "all"
    assert loaded.shuffle is True
    assert loaded.last_track == str(audio.resolve())
    assert loaded.scan_cache == {"x": {"title": "A"}}


def test_corrupt_or_weird_file_falls_back_to_defaults(tmp_path: Path) -> None:
    path = tmp_path / "store.json"
    path.write_text("{isto não é json", encoding="utf-8")
    store = Store(path)
    assert store.volume == 85 and store.folders == []

    path.write_text(
        json.dumps({"volume": "alto", "repeat": "x", "folders": "nope", "favorites": [1, "a"], "lrc_map": {"k": 3}}),
        encoding="utf-8",
    )
    store = Store(path)
    assert store.volume == 85
    assert store.repeat == "off"
    assert store.folders == []
    assert store.favorites == ["a"]
    assert store.lrc_map == {}


def test_add_folder_nested_rules(tmp_path: Path) -> None:
    store = Store(tmp_path / "s.json")
    parent = tmp_path / "musicas"
    child = parent / "rock"
    other = tmp_path / "outras"
    for folder in (parent, child, other):
        folder.mkdir(parents=True, exist_ok=True)
    assert store.add_folder(child) is True
    assert store.add_folder(parent) is True  # substitui a subpasta
    assert len(store.folders) == 1 and store.folders[0] == str(parent.resolve())
    assert store.add_folder(child) is False  # já coberta pela pasta pai
    assert store.add_folder(other) is True
    assert len(store.folders) == 2
    assert store.remove_folder(other) is True
    assert store.remove_folder(other) is False
    assert store.folders == [str(parent.resolve())]


def test_favorites_and_lrc_removal(tmp_path: Path) -> None:
    store = Store(tmp_path / "s.json")
    audio = tmp_path / "x.mp3"
    audio.write_bytes(b"")
    assert store.toggle_favorite(audio) is True
    assert store.toggle_favorite(audio) is False
    assert store.favorites == []
    other = tmp_path / "outro.mp3"
    store.set_lrc(audio, tmp_path / "x.lrc")
    store.set_lyrics_offset(audio, -120)
    assert store.lrc_for(audio)
    assert store.lyrics_offset(audio) == -120
    store.set_lrc(audio, tmp_path / "y.lrc")
    assert store.lrc_for(audio).endswith("y.lrc")
    store.clear_lrc(audio)
    assert store.lrc_for(audio) == ""
    assert store.lyrics_offset(audio) == 0
    store.set_lyrics_offset(other, 0)
    assert normalize_key(audio) != normalize_key(other)
    assert store.lrc_for(other) == ""
    assert store.is_favorite(other) is False


def test_set_lrc_none_removes_mapping(tmp_path: Path) -> None:
    store = Store(tmp_path / "s.json")
    audio = tmp_path / "a.mp3"
    store.set_lrc(audio, tmp_path / "a.lrc")
    store.set_lrc(audio, None)
    assert store.lrc_for(audio) == ""
