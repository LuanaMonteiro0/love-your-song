"""Testes de integração do fluxo de tags: configurações, associação e filtro."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from loveyoursong.core.appearance import DEFAULT_APPEARANCE
from loveyoursong.core.library import Track
from loveyoursong.core.store import Store, normalize_key
from loveyoursong.ui.appearance_dialog import AppearanceDialog
from loveyoursong.ui.main_window import MainWindow

from test_ui import FakePlayer, qapp  # noqa: F401


def _make_window(tmp_path: Path) -> tuple[MainWindow, Store, list[Track]]:
    music_dir = tmp_path / "musicas"
    music_dir.mkdir(parents=True, exist_ok=True)
    tracks = []
    for name, title, artist in (
        ("a.mp3", "Alfa", "Artista Um"),
        ("b.mp3", "Beta", "Artista Dois"),
        ("c.mp3", "Gama", "Artista Tres"),
    ):
        file_path = music_dir / name
        file_path.write_bytes(b"")
        tracks.append(
            Track(path=str(file_path.resolve()), title=title, artist=artist, duration_ms=180_000)
        )
    store = Store(tmp_path / "store.json")
    window = MainWindow(store, player=FakePlayer(), autostart=False)
    window._tracks = list(tracks)
    window._tracks_by_key = {normalize_key(track.path): track for track in tracks}
    window.library_page.set_tracks(tracks)
    window.show_library()
    return window, store, tracks


def test_settings_dialog_creates_validates_and_removes_tags(qapp) -> None:
    dialog = AppearanceDialog(None, DEFAULT_APPEARANCE, tags=[])
    try:
        dialog.select_section("tags")
        assert dialog.current_section() == "tags"
        assert dialog.tags() == []

        assert dialog.add_tag("   ") is None
        assert not dialog._tag_feedback.isHidden()

        chill = dialog.add_tag("  Chill   ")
        assert chill is not None and chill["name"] == "Chill"
        assert dialog.add_tag("chill") is None
        assert len(dialog.tags()) == 1

        # Restaurar padrão de aparência não apaga as tags criadas pelo usuário.
        dialog.restore_defaults()
        assert len(dialog.tags()) == 1

        assert dialog.remove_tag(chill["id"]) is True
        assert dialog.remove_tag("nao-existe") is False
        assert dialog.tags() == []
    finally:
        dialog.close()


def test_tag_association_context_menu_and_library_filter(qapp, tmp_path: Path) -> None:
    window, store, tracks = _make_window(tmp_path)
    try:
        tag_bar = window.library_page.tag_filter_bar
        assert tag_bar.isHidden()

        # Sem tags ainda, o submenu de contexto indica que não há tags criadas.
        menu, actions = window._build_track_menu(tracks[0])
        assert "manage_tags" in actions
        assert not any(key.startswith("toggle_tag:") for key in actions)
        menu.deleteLater()

        # Cria duas tags com cores e confirma que a barra de chips aparece na biblioteca.
        chill = window.create_tag("Chill", color="#5AD8B5")
        treino = window.create_tag("Treino", color="#FF7B7B")
        assert chill is not None and treino is not None
        assert not tag_bar.isHidden()
        assert set(window.library_page.tag_chips) == {"", chill["id"], treino["id"]}
        assert window.library_page.tag_chips[chill["id"]].property("variant") == "chip"
        assert window.library_page.visible_count() == 3

        # Associa tags às músicas.
        assert window.toggle_track_tag(tracks[0].path, chill["id"]) is True
        assert window.toggle_track_tag(tracks[2].path, chill["id"]) is True
        assert window.toggle_track_tag(tracks[1].path, treino["id"]) is True

        # Menu de contexto marca corretamente as tags da faixa.
        menu, actions = window._build_track_menu(tracks[0])
        assert actions[f"toggle_tag:{chill['id']}"].isChecked() is True
        assert actions[f"toggle_tag:{treino['id']}"].isChecked() is False
        menu.deleteLater()

        # Filtra pela tag Chill -> mostra apenas Alfa e Gama.
        window.library_page.set_tag_filter(chill["id"])
        assert [track.title for track in window.library_page.visible_tracks()] == ["Alfa", "Gama"]
        assert window.library_page.current_tag_filter() == chill["id"]

        # Combina filtro de tag com busca.
        window.library_page.search_field.setText("Gama")
        assert [track.title for track in window.library_page.visible_tracks()] == ["Gama"]
        window.library_page.clear_search()

        # Troca para a tag Treino -> mostra apenas Beta.
        window.library_page.set_tag_filter(treino["id"])
        assert [track.title for track in window.library_page.visible_tracks()] == ["Beta"]

        # Excluir a tag ativa limpa o filtro e volta a exibir todas as músicas.
        assert window.delete_tag(treino["id"]) is True
        assert window.library_page.current_tag_filter() == ""
        assert window.library_page.visible_count() == 3

        # Persistência em disco.
        reloaded = Store(store.path)
        assert [tag["name"] for tag in reloaded.tags] == ["Chill"]
        assert reloaded.has_tag(tracks[0].path, chill["id"]) is True
        assert reloaded.has_tag(tracks[1].path, treino["id"]) is False
        assert reloaded.has_tag(tracks[2].path, chill["id"]) is True
    finally:
        window.close()


def test_playlist_context_menu_includes_tags(qapp, tmp_path: Path) -> None:
    window, _store, tracks = _make_window(tmp_path)
    try:
        tag = window.create_tag("Foco")
        assert tag is not None
        window.toggle_track_tag(tracks[0].path, tag["id"])
        playlist = window.create_playlist("Estudo", show=False)
        assert playlist is not None
        window.add_to_playlist(playlist["id"], tracks[0].path)

        menu, actions = window._build_playlist_track_menu(
            tracks[0], playlist, index=0, count=1
        )
        assert f"toggle_tag:{tag['id']}" in actions
        assert actions[f"toggle_tag:{tag['id']}"].isChecked() is True
        assert "manage_tags" in actions
        menu.deleteLater()
    finally:
        window.close()


def test_enter_in_tag_input_adds_multiple_tags_without_closing_dialog(qapp) -> None:
    dialog = AppearanceDialog(None, DEFAULT_APPEARANCE, tags=[])
    accepted = []
    dialog.accepted.connect(lambda: accepted.append(True))
    dialog.show()
    try:
        dialog.select_section("tags")
        qapp.processEvents()
        dialog._tag_input.setFocus()
        qapp.processEvents()

        dialog._tag_input.setText("Relax")
        QTest.keyClick(dialog._tag_input, Qt.Key.Key_Return)
        qapp.processEvents()
        assert [tag["name"] for tag in dialog.tags()] == ["Relax"]
        assert dialog._tag_input.text() == ""
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert accepted == []
        assert not dialog.isHidden()

        dialog._tag_input.setText("Viagem")
        QTest.keyClick(dialog._tag_input, Qt.Key.Key_Enter)
        qapp.processEvents()
        assert [tag["name"] for tag in dialog.tags()] == ["Relax", "Viagem"]
        assert dialog._tag_input.text() == ""
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert accepted == []
        assert not dialog.isHidden()
    finally:
        dialog.close()


def test_tags_shown_in_library_list_and_now_playing_menu(qapp, tmp_path: Path) -> None:
    window, _store, tracks = _make_window(tmp_path)
    try:
        chill = window.create_tag("Chill", color="#5AD8B5")
        foco = window.create_tag("Foco", color="#7DB7FF")
        assert chill is not None and foco is not None

        assert window.now_page._tags_button.height() >= 34
        window.play_path(tracks[0].path, context=[t.path for t in tracks], autoplay=False)
        assert window.now_page.tag_names() == []
        assert window.now_page._tags_row.isHidden()

        window.toggle_track_tag(tracks[0].path, chill["id"])
        window.toggle_track_tag(tracks[0].path, foco["id"])

        # Listagem da biblioteca recebe e expõe os nomes e cores das tags.
        key = normalize_key(tracks[0].path)
        assert window.library_page.delegate.tag_labels[key] == ["Chill", "Foco"]
        assert window.library_page.delegate.tag_items[key] == [
            ("Chill", "#5AD8B5"),
            ("Foco", "#7DB7FF"),
        ]
        index = window.library_page._model.index(0, 0)
        tooltip = window.library_page._model.data(index, Qt.ItemDataRole.ToolTipRole)
        assert "Tags: Chill, Foco" in tooltip

        # Tela "Tocando agora" exibe as tags com cores personalizadas e oferece menu para editá-las.
        assert window.now_page.tag_names() == ["Chill", "Foco"]
        assert window.now_page._tag_items == [("Chill", "#5AD8B5"), ("Foco", "#7DB7FF")]
        assert not window.now_page._tags_row.isHidden()
        menu, actions = window._build_now_tags_menu()
        assert actions[f"toggle_tag:{chill['id']}"].isChecked() is True
        assert actions[f"toggle_tag:{foco['id']}"].isChecked() is True
        assert "manage_tags" in actions
        menu.deleteLater()

        # Excluir uma tag atualiza imediatamente a tela "Tocando agora" e a listagem.
        window.delete_tag(chill["id"])
        assert window.now_page.tag_names() == ["Foco"]
        assert window.library_page.delegate.tag_labels[key] == ["Foco"]

        # Trocar para faixa sem tags limpa os selos em "Tocando agora".
        window.play_path(tracks[1].path, context=[t.path for t in tracks], autoplay=False)
        assert window.now_page.tag_names() == []
        assert window.now_page._tags_row.isHidden()
    finally:
        window.close()
