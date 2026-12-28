"""Testes das extensões de Store e PlayQueue trazidas do app Android."""

from __future__ import annotations

from pathlib import Path

from loveyoursong.core.queue import PlayQueue
from loveyoursong.core.store import MAX_RECENT_KEYS, Store


def test_queue_add_next_move_and_remove() -> None:
    q = PlayQueue(["a", "b", "c"], start_index=0)
    assert q.ordered_items() == ["a", "b", "c"]
    assert q.current == "a"

    assert q.add_next("d") is True
    assert q.ordered_items() == ["a", "d", "b", "c"]
    assert q.current == "a"

    assert q.add_next("a") is False  # atual não move para depois de si mesma

    assert q.move_key_by("c", -1) is True
    assert q.ordered_items() == ["a", "d", "c", "b"]
    assert q.current == "a"

    assert q.remove_key("a") is False  # não remove a atual
    assert q.remove_key("d") is True
    assert q.ordered_items() == ["a", "c", "b"]


def test_store_history_and_play_counts(tmp_path: Path) -> None:
    store = Store(tmp_path / "store.json")
    for i in range(MAX_RECENT_KEYS + 5):
        store.record_play(f"C:/m/t{i}.mp3")
    assert len(store.recent_keys) == MAX_RECENT_KEYS
    assert store.play_count(f"C:/m/t{MAX_RECENT_KEYS + 4}.mp3") == 1

    store.record_play(f"C:/m/t{MAX_RECENT_KEYS + 2}.mp3")
    assert store.play_count(f"C:/m/t{MAX_RECENT_KEYS + 2}.mp3") == 2
    assert store.recent_keys[0].endswith(f"t{MAX_RECENT_KEYS + 2}.mp3")

    store.sort_mode = "duration_desc"
    store.hands_free = True
    store.playback_speed = 1.5
    store.replay_gain = True
    assert store.save() is True

    reloaded = Store(tmp_path / "store.json")
    assert reloaded.sort_mode == "duration_desc"
    assert reloaded.hands_free is True
    assert reloaded.playback_speed == 1.5
    assert reloaded.replay_gain is True
    assert reloaded.play_count(f"C:/m/t{MAX_RECENT_KEYS + 2}.mp3") == 2


def test_store_backup_export_import_preserves_cache(tmp_path: Path) -> None:
    store = Store(tmp_path / "store.json")
    store.add_folder(str(tmp_path))
    pl = store.create_playlist("Favoritas Rock")
    assert pl is not None
    store.add_to_playlist(pl["id"], str(tmp_path / "song.mp3"))
    store.set_favorite(str(tmp_path / "song.mp3"), True)
    store.set_scan_cache({"cache_key": {"path": "keep_me"}})
    store.last_track = str(tmp_path / "keep_last.mp3")

    backup = store.export_backup()
    assert backup["backup"] is True
    assert "scan_cache" not in backup
    assert "last_track" not in backup

    # Modifica o store e restaura o backup
    store.delete_playlist(pl["id"])
    store.set_favorite(str(tmp_path / "song.mp3"), False)
    assert store.import_backup(backup) is True

    assert len(store.playlists) == 1
    assert store.playlists[0]["name"] == "Favoritas Rock"
    assert store.is_favorite(str(tmp_path / "song.mp3")) is True
    assert "cache_key" in store.scan_cache
    assert store.last_track.endswith("keep_last.mp3")


def test_store_move_playlist_track_to(tmp_path: Path) -> None:
    store = Store(tmp_path / "store.json")
    pl = store.create_playlist("Lista")
    assert pl is not None
    a, b, c = str(tmp_path / "a.mp3"), str(tmp_path / "b.mp3"), str(tmp_path / "c.mp3")
    store.add_to_playlist(pl["id"], a)
    store.add_to_playlist(pl["id"], b)
    store.add_to_playlist(pl["id"], c)

    assert store.move_playlist_track_to(pl["id"], c, 0) is True
    assert store.get_playlist(pl["id"])["tracks"] == [c, a, b]
