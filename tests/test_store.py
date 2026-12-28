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
    assert store.playlists == []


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


def test_playlists_crud_order_and_persistence(tmp_path: Path) -> None:
    path = tmp_path / "store.json"
    store = Store(path)
    assert store.playlists == []
    assert store.create_playlist("   ") is None
    rock = store.create_playlist("  Rock   Clássico  ")
    assert rock is not None and rock["name"] == "Rock Clássico"
    assert rock["tracks"] == []
    assert store.create_playlist("rock classico") is None  # ignora caixa/acento
    foco = store.create_playlist("Foco")
    assert foco is not None
    assert len(store.playlists) == 2

    a, b, c = (tmp_path / name for name in ("a.mp3", "b.mp3", "c.mp3"))
    for audio in (a, b, c):
        audio.write_bytes(b"")
    pid = rock["id"]
    assert store.add_to_playlist(pid, a) is True
    assert store.add_to_playlist(pid, a) is False  # já está na playlist
    assert store.add_to_playlist(pid, b) is True
    assert store.add_to_playlist(pid, c) is True
    assert store.get_playlist(pid)["tracks"] == [
        str(a.resolve()),
        str(b.resolve()),
        str(c.resolve()),
    ]

    assert store.move_playlist_track(pid, b, -1) is True
    assert store.get_playlist(pid)["tracks"] == [
        str(b.resolve()),
        str(a.resolve()),
        str(c.resolve()),
    ]
    assert store.move_playlist_track(pid, b, -1) is False  # já é a primeira
    assert store.move_playlist_track(pid, c, 1) is False  # já é a última
    assert store.move_playlist_track(pid, tmp_path / "nao.mp3", 1) is False
    assert store.remove_from_playlist(pid, a) is True
    assert store.remove_from_playlist(pid, a) is False
    assert store.get_playlist(pid)["tracks"] == [str(b.resolve()), str(c.resolve())]

    assert store.rename_playlist(pid, "  ") is False
    assert store.rename_playlist(pid, "Foco") is False
    assert store.rename_playlist("nao-existe", "Outra") is False
    assert store.rename_playlist(pid, "Para Viajar") is True
    assert store.rename_playlist(pid, "para viajar") is True  # mesmo nome, sem conflito
    assert store.save() is True

    loaded = Store(path)
    assert loaded.playlists == [
        {"id": pid, "name": "para viajar", "tracks": [str(b.resolve()), str(c.resolve())]},
        {"id": foco["id"], "name": "Foco", "tracks": []},
    ]
    assert loaded.delete_playlist(pid) is True
    assert loaded.delete_playlist(pid) is False
    assert [item["name"] for item in loaded.playlists] == ["Foco"]


def test_playlists_load_sanitizes_corrupt_entries(tmp_path: Path) -> None:
    path = tmp_path / "store.json"
    audio = tmp_path / "a.mp3"
    path.write_text(
        json.dumps(
            {
                "playlists": [
                    "lixo",
                    {"id": "", "name": "Sem id", "tracks": []},
                    {"id": "p1", "name": "  Boa  ", "tracks": [str(audio), str(audio), 3, ""]},
                    {"id": "p1", "name": "Duplicada", "tracks": []},
                    {"id": "p2", "name": "   ", "tracks": []},
                    {"id": "p3", "name": "Sem trilhas", "tracks": "nope"},
                ]
            }
        ),
        encoding="utf-8",
    )
    store = Store(path)
    assert store.playlists == [
        {"id": "p1", "name": "Boa", "tracks": [str(audio.resolve())]},
        {"id": "p3", "name": "Sem trilhas", "tracks": []},
    ]


def test_tags_crud_associations_and_persistence(tmp_path: Path) -> None:
    path = tmp_path / "store.json"
    store = Store(path)
    assert store.tags == []
    assert store.create_tag("   ") is None
    chill = store.create_tag("  Chill   Vibes ")
    assert chill is not None and chill["name"] == "Chill Vibes"
    assert store.create_tag("chill vibes") is None  # ignora caixa/espaço
    assert store.create_tag("CHILL VIBES") is None
    rock = store.create_tag("Rock")
    assert rock is not None
    assert len(store.tags) == 2

    a = tmp_path / "a.mp3"
    b = tmp_path / "b.mp3"
    a.write_bytes(b"")
    b.write_bytes(b"")

    assert store.set_track_tag(a, chill["id"], True) is True
    assert store.set_track_tag(a, chill["id"], True) is True  # idempotente
    assert store.set_track_tag(a, rock["id"], True) is True
    assert store.set_track_tag(b, chill["id"], True) is True
    assert store.set_track_tag(a, "nao-existe", True) is False
    assert store.has_tag(a, chill["id"]) is True
    assert store.has_tag(a, rock["id"]) is True
    assert store.has_tag(b, rock["id"]) is False
    assert store.tags_for(a) == [chill["id"], rock["id"]]
    assert store.toggle_track_tag(a, rock["id"]) is False
    assert store.has_tag(a, rock["id"]) is False

    assert store.rename_tag(chill["id"], "  ") is False
    assert store.rename_tag(chill["id"], "Rock") is False
    assert store.rename_tag(chill["id"], "Relax") is True
    assert store.save() is True

    loaded = Store(path)
    assert loaded.tags == [
        {"id": chill["id"], "name": "Relax"},
        {"id": rock["id"], "name": "Rock"},
    ]
    assert loaded.has_tag(a, chill["id"]) is True
    assert loaded.has_tag(b, chill["id"]) is True
    assert loaded.track_tags_map()[normalize_key(a)] == {chill["id"]}

    assert loaded.delete_tag(chill["id"]) is True
    assert loaded.delete_tag(chill["id"]) is False
    assert loaded.tags_for(a) == []
    assert loaded.tags_for(b) == []
    assert loaded.track_tags_map() == {}


def test_tags_load_sanitizes_corrupt_entries(tmp_path: Path) -> None:
    path = tmp_path / "store.json"
    audio = tmp_path / "a.mp3"
    key = normalize_key(audio)
    path.write_text(
        json.dumps(
            {
                "tags": [
                    "lixo",
                    {"id": "", "name": "Sem id"},
                    {"id": "t1", "name": "  Favoritos  "},
                    {"id": "t2", "name": "favoritos"},
                    {"id": "t3", "name": "   "},
                    {"id": "t1", "name": "Duplicado"},
                ],
                "track_tags": {
                    key: ["t1", "t1", "invalida", 42],
                    "": ["t1"],
                    str(tmp_path / "b.mp3"): "nao-lista",
                },
            }
        ),
        encoding="utf-8",
    )
    store = Store(path)
    assert store.tags == [{"id": "t1", "name": "Favoritos"}]
    assert store.tags_for(audio) == ["t1"]


def test_tags_custom_color_persistence_and_sanitization(tmp_path: Path) -> None:
    path = tmp_path / "store.json"
    store = Store(path)
    chill = store.create_tag("Chill", color="#5ad8b5")
    assert chill is not None and chill["color"] == "#5AD8B5"
    plain = store.create_tag("Rock", color="invalida")
    assert plain is not None and "color" not in plain
    assert store.set_tag_color(plain["id"], "#ff7b7b") is True
    assert store.set_tag_color("nao-existe", "#123456") is False
    assert store.save() is True

    reloaded = Store(path)
    assert reloaded.get_tag(chill["id"])["color"] == "#5AD8B5"
    assert reloaded.get_tag(plain["id"])["color"] == "#FF7B7B"
    assert reloaded.set_tag_color(plain["id"], "") is True
    assert "color" not in reloaded.get_tag(plain["id"])
