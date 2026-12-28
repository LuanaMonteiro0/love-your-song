from __future__ import annotations

from pathlib import Path

import pytest
from conftest import write_mp3_with_tags, write_wav
from loveyoursong.core.library import (
    MetadataFields,
    MetadataWriteError,
    is_metadata_editable,
    read_cover_art,
    read_track,
    write_track_metadata,
)
from loveyoursong.core.store import Store, normalize_key
from loveyoursong.ui.main_window import MainWindow
from loveyoursong.ui.metadata_dialog import EditMetadataDialog
from mutagen.id3 import ID3, TRCK


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    from loveyoursong.app import create_app

    app = QApplication.instance() or create_app([])
    yield app


def test_write_mp3_metadata_preserves_cover_and_total_tracks(music_dir: Path) -> None:
    cover = b"\x89PNG\r\n\x1a\ncapa-teste-preservada"
    path = write_mp3_with_tags(music_dir / "faixa.mp3", cover=cover)

    tags = ID3(str(path))
    tags.delall("TRCK")
    tags.add(TRCK(encoding=3, text="3/12"))
    tags.save(str(path), v2_version=3)

    updated = write_track_metadata(
        path,
        MetadataFields(
            title="Novo Título",
            artist="Novo Artista",
            album="Novo Álbum",
            track_no=7,
        ),
    )

    assert updated.title == "Novo Título"
    assert updated.artist == "Novo Artista"
    assert updated.album == "Novo Álbum"
    assert updated.track_no == 7
    assert read_cover_art(path) == cover

    reloaded_tags = ID3(str(path))
    assert str(reloaded_tags["TRCK"]) == "7/12"

    reread = read_track(path)
    assert reread.title == "Novo Título"
    assert reread.artist == "Novo Artista"
    assert reread.album == "Novo Álbum"
    assert reread.track_no == 7


def test_write_mp3_metadata_clears_optional_fields(music_dir: Path) -> None:
    path = write_mp3_with_tags(music_dir / "faixa.mp3")

    updated = write_track_metadata(
        path,
        MetadataFields(title="Só Título", artist="", album="", track_no=0),
    )

    assert updated.title == "Só Título"
    assert updated.artist == ""
    assert updated.album == ""
    assert updated.track_no == 0

    tags = ID3(str(path))
    assert "TPE1" not in tags
    assert "TALB" not in tags
    assert "TRCK" not in tags


def test_write_alac_m4a_metadata(music_dir: Path) -> None:
    fixture = Path(__file__).resolve().parent / "fixtures" / "alac_tone.m4a"
    path = music_dir / "alac.m4a"
    path.write_bytes(fixture.read_bytes())

    assert is_metadata_editable(path)
    updated = write_track_metadata(
        path,
        MetadataFields(
            title="ALAC Editada",
            artist="Artista Novo",
            album="Álbum Novo",
            track_no=9,
        ),
    )

    assert updated.title == "ALAC Editada"
    assert updated.artist == "Artista Novo"
    assert updated.album == "Álbum Novo"
    assert updated.track_no == 9
    assert updated.format == "ALAC"


def test_write_metadata_validation_and_unsupported_format(music_dir: Path) -> None:
    wav = write_wav(music_dir / "som.wav", seconds=0.3)
    assert not is_metadata_editable(wav)
    with pytest.raises(MetadataWriteError, match="Formatos suportados"):
        write_track_metadata(wav, MetadataFields(title="Teste"))

    mp3 = write_mp3_with_tags(music_dir / "faixa.mp3")
    with pytest.raises(MetadataWriteError, match="título"):
        write_track_metadata(mp3, MetadataFields(title="   "))

    with pytest.raises(MetadataWriteError, match="Número da faixa"):
        write_track_metadata(mp3, MetadataFields(title="OK", track_no=1000))

    with pytest.raises(MetadataWriteError, match="não encontrado"):
        write_track_metadata(music_dir / "inexistente.mp3", MetadataFields(title="OK"))


def test_edit_metadata_dialog_validation(qapp, music_dir: Path) -> None:
    path = write_mp3_with_tags(music_dir / "faixa.mp3")
    track = read_track(path)
    dialog = EditMetadataDialog(track)
    try:
        assert dialog.fields() == MetadataFields(
            title="Minha Música",
            artist="Artista Teste",
            album="Álbum Teste",
            track_no=3,
        )
        dialog._title_edit.setText("   ")
        dialog._on_save()
        assert dialog.result() == 0
        assert "título" in dialog._error.text().casefold()

        dialog._title_edit.setText("Faixa Atualizada")
        dialog._artist_edit.setText("Banda Nova")
        dialog._album_edit.setText("Disco Novo")
        dialog._track_no_edit.setText("11")
        assert dialog.fields() == MetadataFields(
            title="Faixa Atualizada",
            artist="Banda Nova",
            album="Disco Novo",
            track_no=11,
        )
    finally:
        dialog.close()


def test_main_window_update_track_metadata(qapp, tmp_path: Path, music_dir: Path) -> None:
    path = write_mp3_with_tags(music_dir / "faixa.mp3")
    store = Store(tmp_path / "store.json")
    store.add_folder(music_dir)
    window = MainWindow(store, autostart=False)
    try:
        window.play_path(path, autoplay=False)
        assert window.current_track is not None

        updated = window.update_track_metadata(
            window.current_track,
            MetadataFields(
                title="Título Na Janela",
                artist="Artista Na Janela",
                album="Álbum Na Janela",
                track_no=5,
            ),
        )
        assert updated is not None
        assert window.current_track.title == "Título Na Janela"
        assert window.current_track.artist == "Artista Na Janela"
        assert window.current_track.album == "Álbum Na Janela"
        assert window.current_track.track_no == 5
        assert window.now_page._title_label.text() == "Título Na Janela"
        assert window.windowTitle().startswith("Título Na Janela")

        cached = store.scan_cache.get(normalize_key(path))
        assert cached is not None
        assert cached["title"] == "Título Na Janela"
        assert cached["track_no"] == 5

        assert window._build_track_menu(window.current_track)[1].get("edit_metadata") is not None
        assert window._build_location_menu()[1].get("edit_metadata") is not None
    finally:
        window.close()
