"""Testes de integração da interface (Qt em modo offscreen, player simulado)."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

from loveyoursong.core.library import Track
from loveyoursong.core.store import Store, absolute_path, normalize_key
from loveyoursong.ui.main_window import MainWindow

from conftest import write_mp3_with_tags

SYNCED_LRC = """[ti:Beta]
[ar:Artista Dois]
[00:02.00]Primeira linha da letra
[00:05.50]Segunda linha da letra
[00:09.00]Terceira linha da letra
"""

PLAIN_LRC = """Uma letra simples
sem nenhuma marcação de tempo
"""


class FakePlayer(QObject):
    """Imita o AudioPlayer sem tocar áudio de verdade."""

    positionChanged = Signal(int)
    durationChanged = Signal(int)
    playingChanged = Signal(bool)
    ended = Signal()
    errorOccurred = Signal(str)

    def __init__(self, duration_ms: int = 180_000) -> None:
        super().__init__()
        self.duration_ms = duration_ms
        self.loaded: str | None = None
        self.loads: list[str] = []
        self._playing = False
        self._position = 0
        self._volume = 85
        self.seeks: list[int] = []
        self.stopped = 0
        self.shutdown_called = False

    # -- API equivalente ao AudioPlayer ------------------------------------
    def load(self, path) -> None:
        self.loaded = str(path)
        self.loads.append(str(path))
        self._position = 0
        self._playing = False
        self.durationChanged.emit(self.duration_ms)

    def unload(self) -> None:
        self.loaded = None
        self._playing = False

    def shutdown(self) -> None:
        self.shutdown_called = True
        self._playing = False

    def has_media(self) -> bool:
        return self.loaded is not None

    def play(self) -> None:
        self._playing = True
        self.playingChanged.emit(True)

    def pause(self) -> None:
        self._playing = False
        self.playingChanged.emit(False)

    def stop(self) -> None:
        self.stopped += 1
        self._playing = False
        self.playingChanged.emit(False)

    def toggle(self) -> None:
        if self._playing:
            self.pause()
        else:
            self.play()

    def seek(self, ms: int) -> None:
        self._position = max(0, int(ms))
        self.seeks.append(self._position)
        self.positionChanged.emit(self._position)

    def skip(self, delta_ms: int) -> None:
        self.seek(self._position + int(delta_ms))

    def set_volume(self, percent: int) -> None:
        self._volume = int(percent)

    def volume(self) -> int:
        return self._volume

    def position(self) -> int:
        return self._position

    def duration(self) -> int:
        return self.duration_ms

    def is_playing(self) -> bool:
        return self._playing

    # -- helpers de teste ---------------------------------------------------
    def advance(self, ms: int) -> None:
        self._position = int(ms)
        self.positionChanged.emit(self._position)

    def finish(self) -> None:
        self._position = self.duration_ms
        self._playing = False
        self.playingChanged.emit(False)
        self.ended.emit()


@pytest.fixture(scope="module")
def qapp():
    from loveyoursong.app import create_app

    app = create_app([])
    yield app


@pytest.fixture
def make_window(qapp, tmp_path):
    created: list[MainWindow] = []

    def factory(
        folder: str | Path | None = None,
        *,
        last_track: str | Path | None = None,
        open_paths: list[str | Path] | None = None,
    ):
        index = len(created)
        store = Store(tmp_path / f"data{index}" / "store.json")
        if folder is not None:
            store.add_folder(str(folder))
        if last_track is not None:
            store.last_track = str(last_track)
        player = FakePlayer()
        window = MainWindow(store, player=player, autostart=False, open_paths=open_paths)
        window.show()
        qapp.processEvents()
        created.append(window)
        return window, store, player

    yield factory
    for window in created:
        window._save_timer.stop()
        window._tick_timer.stop()
        window.close()
    qapp.processEvents()


def run_scan(app, window: MainWindow, timeout: float = 15.0) -> None:
    window.start_scan()
    deadline = time.time() + timeout
    while window._scan_thread is not None and time.time() < deadline:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    assert window._scan_thread is None, "a varredura não terminou a tempo"


@pytest.fixture
def library(qapp, tmp_path):
    """Pasta com três faixas: Alfa, Beta (letra sincronizada) e Gama (letra simples)."""
    folder = tmp_path / "musicas"
    folder.mkdir()
    alfa = write_mp3_with_tags(folder / "01 - Alfa.mp3", title="Alfa", artist="Artista Um", album="Álbum Um")
    beta = write_mp3_with_tags(folder / "02 - Beta.mp3", title="Beta", artist="Artista Dois", album="Álbum Dois")
    gama = write_mp3_with_tags(folder / "03 - Gama.mp3", title="Gama", artist="Artista Três", album="Álbum Três")
    (folder / "02 - Beta.lrc").write_text(SYNCED_LRC, encoding="utf-8")
    (folder / "03 - Gama.lrc").write_text(PLAIN_LRC, encoding="utf-8")
    return folder, [alfa, beta, gama]


# ------------------------------------------------------------------ estados
def test_startup_empty_state(make_window):
    window, store, player = make_window()

    assert window.windowTitle() == "Love Your Song"
    assert window._stack.currentWidget() is window.library_page
    assert window.sidebar.current_nav() == "library"
    assert window.tracks == []
    assert window.library_page.visible_count() == 0
    assert window.current_track is None
    assert not window.is_playing()
    assert player.loaded is None
    # Botão de tocar desabilitado sem faixa; volume inicial aplicado.
    assert not window.bar._play.isEnabled()
    assert player.volume() == store.volume == 85
    # Clicar em tocar sem música nenhuma apenas orienta o usuário.
    window.toggle_play()
    assert window._toast.isVisible() or window._toast._text != ""
    assert window._stack.currentWidget() is window.library_page
    # Tocar letra sem faixa também orienta.
    assert window.associate_lyrics(Path("inexistente.lrc")) is False


def test_scan_populates_library_and_restores_last_track(qapp, make_window, library):
    folder, files = library
    beta = files[1]
    window, store, player = make_window(folder, last_track=beta)

    run_scan(qapp, window)

    assert [t.title for t in window.tracks] == ["Alfa", "Beta", "Gama"]
    states = window.lrc_states
    assert states[normalize_key(beta)] == "synced"
    assert states[normalize_key(files[2])] == "plain"
    assert normalize_key(files[0]) not in states
    assert window.library_page.visible_count() == 3
    assert window.library_page.delegate.lrc_states == states
    assert window.library_page._subtitle.text().startswith("3 músicas")

    # Última faixa ouvida é preparada sem tocar.
    assert window.current_track is not None
    assert window.current_track.title == "Beta"
    assert player.loaded == absolute_path(beta)
    assert not window.is_playing()
    assert window.queue.current_index == 1
    assert window.queue.count == 3
    assert window.windowTitle() == "Beta · Love Your Song"
    assert window.bar._title.text() == "Beta"
    assert window.bar._lyrics_button.text() == "  Letra LRC"
    # Continua na biblioteca, não pula para "Tocando agora".
    assert window._stack.currentWidget() is window.library_page
    # Letra veio do arquivo ao lado do áudio; não há vínculo manual para remover.
    assert window.current_lyrics() is not None
    assert len(window.current_lyrics().lines) == 3
    assert window.current_lyrics().synced
    assert window.now_page._remove_button.isHidden() is True


def test_now_playing_lyrics_states_for_plain_and_missing(make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)

    window.play_path(files[2])
    assert window.current_track.title == "Gama"
    assert window.current_lyrics() is not None
    assert not window.current_lyrics().synced
    assert window.bar._lyrics_button.text() == "  Letra"
    # Letra sem sincronia não mostra o ajuste de tempo.
    assert window.now_page._offset_control.isHidden()

    window.play_path(files[0])
    assert window.current_lyrics() is None
    assert window.bar._lyrics_button.text() == "  Sem letra"
    assert window.now_page._empty_lyrics.isVisibleTo(window.now_page)

    window.show_now_playing()
    assert window._stack.currentWidget() is window.now_page
    assert window.sidebar.current_nav() == "now_playing"
    window.show_library()
    assert window._stack.currentWidget() is window.library_page
    assert window.sidebar.current_nav() == "library"


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance()


# ------------------------------------------------------------------ tocar
def test_play_flow_queue_and_transport(make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)

    window.library_page.playRequested.emit(absolute_path(files[1]))
    assert window.current_track.title == "Beta"
    assert window.is_playing()
    assert player.loaded == absolute_path(files[1])
    assert [Path(p).name for p in window.queue.items] == ["01 - Alfa.mp3", "02 - Beta.mp3", "03 - Gama.mp3"]
    assert window.queue.current_index == 1
    assert window.queue.current == absolute_path(files[1])
    assert store.last_track == absolute_path(files[1])
    assert window.library_page.delegate.playing_key == normalize_key(files[1])
    assert window.library_page.delegate.playing is True
    assert window.bar._play.is_playing()

    # Pausa e retomada.
    window.toggle_play()
    assert not window.is_playing() and not player.is_playing()
    assert window.library_page.delegate.playing is False
    window.toggle_play()
    assert window.is_playing() and player.is_playing()

    # Próxima e anterior.
    window.next_track(manual=True)
    assert window.current_track.title == "Gama"
    assert window.is_playing()
    assert window.queue.current_index == 2
    window.previous_track()
    assert window.current_track.title == "Beta"

    # Com repetição desligada, "próxima" no fim da fila não sai da última.
    window.play_path(files[2], context=[str(p) for p in files])
    window.next_track(manual=True)
    assert window.current_track.title == "Gama"
    assert window.is_playing()

    # Voltar com a música já avançada reinicia a mesma faixa.
    player.advance(42_000)
    window.previous_track()
    assert window.current_track.title == "Gama"
    assert player.position() == 0
    assert window.bar._elapsed.text() == "0:00"

    # Com a música no início, "anterior" volta de verdade.
    window.previous_track()
    assert window.current_track.title == "Beta"

    # Busca no áudio pela barra.
    window.bar.seekRequested.emit(6_000)
    assert player.position() == 6_000
    assert window.bar._seek.value() == 6_000
    assert window.now_page.lyrics_view.active_index() == 1


def test_player_bar_controls_stay_separated_and_play_is_clickable_at_min_width(qapp, make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(qapp, window)
    window.play_path(files[0])
    bar = window.bar

    def deepest_at(widget, global_point):
        child = widget.childAt(widget.mapFromGlobal(global_point))
        if child is None:
            return widget
        return deepest_at(child, global_point)

    # Em escala alta a janela pode ficar no tamanho mínimo lógico; a barra
    # precisa encolher a coluna central em vez de deixar a direita cobrir o play.
    for width, height in ((1060, 700), (1173, 700), (1320, 860)):
        window.resize(width, height)
        qapp.processEvents()
        left = bar._left.geometry()
        center = bar._center.geometry()
        right = bar._right.geometry()
        assert not left.intersects(center)
        assert not center.intersects(right)
        assert not left.intersects(right)
        assert left.right() < center.left()
        assert center.right() < right.left()
        for widget in (bar._play, bar._previous, bar._next, bar._seek, bar._lyrics_button, bar._volume_slider):
            hit = deepest_at(bar, widget.mapToGlobal(widget.rect().center()))
            assert hit is widget, f"{widget!r} coberto por {hit!r} em {width}px"

    # Clicar no círculo do play continua alternando a reprodução.
    assert window.is_playing()
    QTest.mouseClick(bar._play, Qt.MouseButton.LeftButton)
    assert not window.is_playing()
    QTest.mouseClick(bar._play, Qt.MouseButton.LeftButton)
    assert window.is_playing()


def test_ended_behaviour_with_repeat_modes(make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    window.play_path(files[1])
    assert window.queue.repeat == "off" and window.bar._repeat.is_active() is False

    # off -> all
    window.cycle_repeat()
    assert window.queue.repeat == "all" and store.repeat == "all"
    assert window.bar._repeat.is_active() is True

    # Com "all", terminar a última faixa volta para a primeira.
    window.play_path(files[2], context=[str(p) for p in files])
    player.finish()
    assert window.current_track.title == "Alfa"
    assert window.is_playing() and player.is_playing()

    # all -> one
    window.cycle_repeat()
    assert window.queue.repeat == "one" and store.repeat == "one"
    assert window.bar._repeat._icon_name == "repeat-one"
    player.advance(90_000)
    player.finish()
    assert window.current_track.title == "Alfa"
    assert window.is_playing() and player.position() == 0

    # one -> off
    window.cycle_repeat()
    assert window.queue.repeat == "off" and store.repeat == "off"
    window.play_path(files[2], context=[str(p) for p in files])
    player.finish()
    assert not window.is_playing()
    assert player.stopped >= 1
    assert window.current_track.title == "Gama"  # continua selecionada, parada no fim


def test_shuffle_toggle_keeps_current_first(make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    window.play_path(files[1])

    window.toggle_shuffle()
    assert window.queue.shuffle is True and store.shuffle is True
    assert window.bar._shuffle.is_active() is True
    order = window.queue.order
    assert len(order) == 3
    assert order[0] == window.queue.items.index(absolute_path(files[1]))
    assert set(order) == {0, 1, 2}
    assert window.queue.current_index == 1

    window.toggle_shuffle()
    assert window.queue.shuffle is False and store.shuffle is False
    assert window.queue.order == [0, 1, 2]
    assert window.queue.current_index == 1


def test_player_error_shows_toast_and_stops(make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    window.play_path(files[0])
    assert window.is_playing()

    player.errorOccurred.emit("Arquivo corrompido")
    assert not window.is_playing()
    assert "Arquivo corrompido" in window._toast._text
    assert window._toast._kind == "error"


# ------------------------------------------------------------------ volume
def test_volume_and_mute(make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)

    window.bar.volumeChanged.emit(40)
    assert store.volume == 40
    assert player.volume() == 40

    window.toggle_mute()
    assert window.bar.is_muted() is True
    assert player.volume() == 0
    assert window.bar._mute._icon_name == "volume-mute"

    # Mexer no volume enquanto está mudo reativa o som.
    window.bar.volumeChanged.emit(60)
    assert window.bar.is_muted() is False
    assert player.volume() == 60
    assert store.volume == 60

    window.toggle_mute()
    assert player.volume() == 0
    window.toggle_mute()
    assert player.volume() == 60
    assert window.bar.is_muted() is False


# ---------------------------------------------------------------- favoritas
def test_favorites_toggle_and_filters(make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    alfa, beta, gama = files

    window.play_path(beta)
    window.bar.favoriteToggled.emit()
    assert store.is_favorite(beta)
    assert normalize_key(beta) in window.favorites
    assert window.bar._favorite_button.is_active()
    assert window.bar._favorite_button._icon_name == "heart-filled"
    assert window.now_page._fav_button.isChecked()
    assert window.now_page._fav_button.text() == "  Favorita"
    assert Store(store.path).is_favorite(beta)  # já gravado no disco

    # Favoritar pela lista (sinal do delegate).
    window.library_page.favoriteRequested.emit(absolute_path(gama))
    assert store.is_favorite(gama)
    assert window.library_page.delegate.favorites == {normalize_key(beta), normalize_key(gama)}

    # Favoritas pela barra lateral.
    window._on_nav("favorites")
    assert window._stack.currentWidget() is window.library_page
    assert window.sidebar.current_nav() == "favorites"
    assert window.library_page._title.text() == "Favoritas"
    assert {t.title for t in window.library_page.visible_tracks()} == {"Beta", "Gama"}
    assert window.library_page._subtitle.text().startswith("2 de 3 músicas")

    # Favoritas + busca.
    window.library_page.search_field.setText("gama")
    assert [t.title for t in window.library_page.visible_tracks()] == ["Gama"]
    window.library_page.search_field.setText("")
    assert len(window.library_page.visible_tracks()) == 2

    # Chips da biblioteca sincronizam a navegação lateral.
    window.library_page.set_filter_mode("all")
    assert window.sidebar.current_nav() == "library"
    assert window.library_page.visible_count() == 3
    window.library_page.set_filter_mode("with")
    assert window.library_page._title.text() == "Com letra"
    assert {t.title for t in window.library_page.visible_tracks()} == {"Beta", "Gama"}
    window.library_page.set_filter_mode("without")
    assert [t.title for t in window.library_page.visible_tracks()] == ["Alfa"]
    window.library_page.set_filter_mode("all")

    # Voltar para a biblioteca pela barra lateral.
    window._on_nav("favorites")
    window._on_nav("library")
    assert window.sidebar.current_nav() == "library"
    assert window.library_page._title.text() == "Biblioteca"
    assert window.library_page.visible_count() == 3

    # Busca ignora acentos e maiúsculas.
    window.library_page.search_field.setText("ALBUM TRES")
    assert [t.title for t in window.library_page.visible_tracks()] == ["Gama"]
    window.library_page.search_field.setText("nao existe")
    assert window.library_page.visible_count() == 0
    window.library_page.clear_search()
    assert window.library_page.visible_count() == 3

    # Desfavoritar pelo painel "Tocando agora".
    window.play_path(beta)
    window.now_page.favoriteToggled.emit()
    assert not store.is_favorite(beta)
    assert not window.bar._favorite_button.is_active()
    assert not window.now_page._fav_button.isChecked()


def test_favorites_filter_empty_hint(make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    window._on_nav("favorites")
    assert window.library_page.visible_count() == 0
    assert "coração" in window.library_page._filter_hint.text()
    assert window.library_page._chips["favorites"].text() == "Favoritas"


# ------------------------------------------------------------------ pastas
def test_folder_selection_and_nav_reset(make_window, tmp_path, library):
    folder, files = library
    other = tmp_path / "outra"
    other.mkdir()
    write_mp3_with_tags(other / "Extra.mp3", title="Extra", artist="Outro Artista")
    window, store, player = make_window(folder)
    store.add_folder(other)
    run_scan(_app(), window)
    assert window.library_page.visible_count() == 4

    # Clicar numa pasta na barra lateral filtra a biblioteca.
    window._on_folder_selected(folder)
    assert window.library_page.current_folder_filter() == folder
    assert window.sidebar.current_nav() == "library_folder"
    assert {t.title for t in window.library_page.visible_tracks()} == {"Alfa", "Beta", "Gama"}
    assert window.library_page._folder_chip.isHidden() is False

    # Clicar em "Biblioteca" limpa o filtro de pasta.
    window._on_nav("library")
    assert window.library_page.current_folder_filter() is None
    assert window.sidebar._active_folder == ""
    assert window.library_page.visible_count() == 4

    # O chip de pasta limpa o filtro e avisa a barra lateral.
    window._on_folder_selected(other)
    assert [t.title for t in window.library_page.visible_tracks()] == ["Extra"]
    window._library_page._clear_folder_filter()
    assert window.library_page.current_folder_filter() is None
    assert window.sidebar._active_folder == ""
    assert window.library_page.visible_count() == 4


def test_add_and_remove_folder(make_window, tmp_path, library):
    folder, files = library
    window, store, player = make_window()

    assert window.add_folder(folder) is True
    assert store.folders == [absolute_path(folder)]
    assert window._pending_folder == absolute_path(folder)
    assert Path(store.path).is_file()
    run_scan(_app(), window)
    # A varredura já terminou dentro de add_folder + run_scan? Garante que foi carregada.
    assert len(window.tracks) == 3
    assert window.library_page.visible_count() == 3
    assert "3 músicas" in window._toast._text
    assert window._toast._kind == "success"
    assert window.sidebar._nav_buttons["library"]._count == "3"
    # Pasta aparece na barra lateral com a contagem.
    assert [(f, c) for f, c in window.sidebar._folders] == [(absolute_path(folder), 3)]

    # Repetir a pasta não duplica.
    assert window.add_folder(folder) is False
    assert "já está na biblioteca" in window._toast._text

    # Pasta sem músicas: aviso amigável.
    vazia = tmp_path / "vazia"
    vazia.mkdir()
    assert window.add_folder(vazia) is True
    if window._pending_folder:
        run_scan(_app(), window)
    assert "Nenhuma música" in window._toast._text
    assert normalize_key(vazia) in {normalize_key(f) for f in store.folders}

    # Pasta inexistente.
    assert window.add_folder(tmp_path / "nao_existe") is False
    assert window._toast._kind == "error"

    # Remover pasta: some da biblioteca, mas nada é apagado do disco.
    assert window.remove_folder(folder) is True
    run_scan(_app(), window)
    assert absolute_path(folder) not in store.folders
    assert window.tracks == []
    assert window.library_page.visible_count() == 0
    assert "removida da biblioteca" in window._toast._text
    assert Path(files[0]).is_file()


# ------------------------------------------------------------------ letras
def test_lyrics_associate_offset_disconnect_and_click_seek(make_window, tmp_path, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    alfa, beta, gama = files

    # Alfa não tem letra.
    window.play_path(alfa)
    assert window.current_lyrics() is None
    assert window.bar._lyrics_button.text() == "  Sem letra"
    assert window.now_page._empty_lyrics.isVisibleTo(window.now_page)

    # Arquivos inválidos ou vazios são recusados sem alterar o vínculo.
    empty = tmp_path / "vazia.lrc"
    empty.write_text("", encoding="utf-8")
    assert window.associate_lyrics(empty) is False
    assert "Não foi possível ler" in window._toast._text
    assert window.associate_lyrics(tmp_path / "sumiu.lrc") is False
    assert "não encontrado" in window._toast._text
    assert store.lrc_for(alfa) == ""

    # Associa um .lrc sincronizado à faixa atual.
    lrc = tmp_path / "Alfa.lrc"
    lrc.write_text(SYNCED_LRC, encoding="utf-8")
    assert window.associate_lyrics(lrc) is True
    assert store.lrc_for(alfa) == absolute_path(lrc)
    assert normalize_key(alfa) in window.lrc_states
    assert window.lrc_states[normalize_key(alfa)] == "synced"
    assert window.library_page.delegate.lrc_states[normalize_key(alfa)] == "synced"
    assert window.current_lyrics() is not None and len(window.current_lyrics().lines) == 3
    assert window.bar._lyrics_button.text() == "  Letra LRC"
    assert "sincronizada" in window._toast._text
    assert window.now_page._remove_button.isHidden() is False
    assert window.now_page._offset_control.isHidden() is False
    assert window.now_page._status_pill.text() == "SINCRONIZADA"
    assert "Alfa.lrc" in Path(store.path).read_text(encoding="utf-8")

    # Ajuste fino do tempo: +100ms adianta a letra; persiste no store.
    assert window.step_lyrics_offset(100) == 100
    assert window.now_page.lyrics_view_offset() == 100
    assert window.now_page._offset_control._label.text() == "+0,1 s"
    assert store.lyrics_offset(alfa) == 100
    assert window.now_page.lyrics_view.offset_ms() == 100

    # Clicar num verso busca o instante em que ele deve aparecer (início − ajuste).
    window.now_page.lineActivated.emit(1)
    assert player.position() == 5_500 - 100
    assert window.bar._seek.value() == 5_500 - 100
    assert window.now_page.lyrics_view.active_index() == 1
    player.advance(5_300)
    assert window.now_page.lyrics_view.active_index() == 0
    player.advance(5_400)
    assert window.now_page.lyrics_view.active_index() == 1

    # Ajuste negativo e limites.
    assert window.step_lyrics_offset(-300) == -200
    assert window.now_page._offset_control._label.text() == "−0,2 s"
    assert store.lyrics_offset(alfa) == -200
    for _ in range(400):
        window.step_lyrics_offset(100)
    assert window.lyrics_offset_ms() == 30_000
    assert window.step_lyrics_offset(100) == 30_000
    assert "Limite" in window._toast._text

    # Volta o ajuste para zero (sai do store).
    assert window.step_lyrics_offset(-30_000) == 0
    assert store.lyrics_offset(alfa) == 0
    assert window.now_page._offset_control._label.text() == "0,0 s"

    # Trocar de faixa recarrega a letra e o ajuste de cada música.
    window.play_path(beta)
    assert window.current_lyrics() is not None and window.current_lyrics().title == "Beta"
    assert window.lyrics_offset_ms() == 0
    assert window.now_page._remove_button.isHidden() is True  # letra veio do sidecar
    window.play_path(alfa)
    assert window.current_lyrics() is not None
    assert window.now_page._remove_button.isHidden() is False

    # Desvincular: a letra some (não há sidecar para Alfa) e o .lrc continua no disco.
    assert window.disconnect_lyrics() is True
    assert store.lrc_for(alfa) == ""
    assert normalize_key(alfa) not in window.lrc_states
    assert normalize_key(alfa) not in window.library_page.delegate.lrc_states
    assert window.current_lyrics() is None
    assert window.bar._lyrics_button.text() == "  Sem letra"
    assert window.now_page._empty_lyrics.isVisibleTo(window.now_page)
    assert window.now_page._remove_button.isHidden() is True
    assert "não foi apagado" in window._toast._text
    assert lrc.is_file()
    assert "Alfa.lrc" not in Path(store.path).read_text(encoding="utf-8")


def test_disconnect_falls_back_to_sidecar(make_window, tmp_path, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    beta = files[1]
    window.play_path(beta)

    other = tmp_path / "outra_letra.lrc"
    other.write_text("[00:01.00]Outra letra\n[00:03.00]Segundo verso\n", encoding="utf-8")
    assert window.associate_lyrics(other) is True
    assert window.now_page._remove_button.isHidden() is False
    assert window.current_lrc_path() == absolute_path(other)

    # Ao desvincular, volta a valer o .lrc que está ao lado do áudio.
    assert window.disconnect_lyrics() is True
    assert store.lrc_for(beta) == ""
    assert window.current_lyrics() is not None
    assert Path(window.current_lyrics().source) == folder / "02 - Beta.lrc"
    assert Path(window.current_lrc_path()) == folder / "02 - Beta.lrc"
    assert window.now_page._remove_button.isHidden() is True
    assert window.lrc_states[normalize_key(beta)] == "synced"


def test_associate_lyrics_for_non_current_track(make_window, tmp_path, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    alfa = files[0]
    lrc = tmp_path / "alfa.lrc"
    lrc.write_text(SYNCED_LRC, encoding="utf-8")

    assert window.associate_lyrics(lrc, alfa) is True
    assert store.lrc_for(alfa) == absolute_path(lrc)
    assert window.lrc_states[normalize_key(alfa)] == "synced"
    # Nada foi carregado no player só por associar.
    assert window.current_track is None
    assert player.loaded is None
    # Ao tocar depois, a letra já vem junto e pode ser desvinculada.
    window.play_path(alfa)
    assert window.current_lyrics() is not None
    assert window.now_page._remove_button.isHidden() is False


# ------------------------------------------------------------------ atalhos
def test_keyboard_shortcuts(make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    window.play_path(files[1])
    assert window.is_playing()
    assert not isinstance(window.focusWidget(), QLineEdit)

    QTest.keyClick(window, Qt.Key.Key_Space)
    assert not window.is_playing()
    QTest.keyClick(window, Qt.Key.Key_Space)
    assert window.is_playing()

    player.advance(10_000)
    QTest.keyClick(window, Qt.Key.Key_Right)
    assert player.position() == 15_000
    QTest.keyClick(window, Qt.Key.Key_Left)
    assert player.position() == 10_000

    # Volume sobe/desce de 5 em 5.
    QTest.keyClick(window, Qt.Key.Key_Down)
    assert store.volume == 80
    QTest.keyClick(window, Qt.Key.Key_Up)
    assert store.volume == 85
    QTest.keyClick(window, Qt.Key.Key_M)
    assert window.bar.is_muted() and player.volume() == 0
    QTest.keyClick(window, Qt.Key.Key_M)
    assert not window.bar.is_muted() and player.volume() == 85

    QTest.keyClick(window, Qt.Key.Key_S)
    assert window.queue.shuffle is True
    QTest.keyClick(window, Qt.Key.Key_S)
    assert window.queue.shuffle is False

    QTest.keyClick(window, Qt.Key.Key_R)
    assert window.queue.repeat == "all"

    QTest.keyClick(window, Qt.Key.Key_F)
    assert store.is_favorite(files[1])
    QTest.keyClick(window, Qt.Key.Key_F)
    assert not store.is_favorite(files[1])

    # Ctrl+→ / Ctrl+← trocam de faixa.
    QTest.keyClick(window, Qt.Key.Key_Right, Qt.KeyboardModifier.ControlModifier)
    assert window.current_track.title == "Gama"
    QTest.keyClick(window, Qt.Key.Key_Left, Qt.KeyboardModifier.ControlModifier)
    assert window.current_track.title == "Beta"

    # Ctrl+F abre a biblioteca e foca a busca; digitar não dispara atalhos.
    QTest.keyClick(window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    assert window._stack.currentWidget() is window.library_page
    assert window.focusWidget() is window.library_page.search_field
    QTest.keyClicks(window.library_page.search_field, "b")
    assert window.library_page.search_field.text() == "b"
    assert window.is_playing()  # espaço não foi enviado; música segue tocando
    QTest.keyClick(window.library_page.search_field, Qt.Key.Key_Escape)
    window.library_page.clear_search()


def test_click_cover_or_title_opens_now_playing(make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)

    # Sem faixa carregada, capa e título não navegam.
    center = window.bar._thumb.rect().center()
    QTest.mouseClick(window.bar._thumb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
    QTest.mouseClick(
        window.bar._title,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        window.bar._title.rect().center(),
    )
    _app().processEvents()
    assert window._stack.currentWidget() is window.library_page

    window.play_path(files[1])
    window.show_library()
    assert window._stack.currentWidget() is window.library_page

    # Clicar na capa abre "Tocando agora".
    QTest.mouseClick(window.bar._thumb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
    _app().processEvents()
    assert window._stack.currentWidget() is window.now_page
    assert window.sidebar.current_nav() == "now_playing"

    # Clicar no título também abre "Tocando agora".
    window.show_library()
    assert window._stack.currentWidget() is window.library_page
    QTest.mouseClick(
        window.bar._title,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        window.bar._title.rect().center(),
    )
    _app().processEvents()
    assert window._stack.currentWidget() is window.now_page
    assert window.sidebar.current_nav() == "now_playing"


def test_now_playing_location_actions(make_window, library, tmp_path, monkeypatch):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    beta = files[1]
    window.play_path(beta)
    window.show_now_playing()
    page = window.now_page
    _app().processEvents()

    # Os dois botões ficam visíveis na tela "Tocando agora" com o caminho no tooltip.
    assert page._open_location_button.text().strip() == "Abrir local do arquivo"
    assert page._copy_location_button.text().strip() == "Copiar local do arquivo"
    assert absolute_path(beta) in page._open_location_button.toolTip()
    assert absolute_path(beta) in page._copy_location_button.toolTip()

    # Copiar local copia o caminho completo e confirma no toast.
    page._copy_location_button.click()
    _app().processEvents()
    assert QGuiApplication.clipboard().text() == absolute_path(beta)
    assert "copiado" in window._toast._text

    # Abrir local seleciona o arquivo (ou abre a pasta fora do Windows).
    import loveyoursong.ui.main_window as main_window_module

    if os.name == "nt":
        opened_commands: list[str] = []

        class FakePopen:
            def __init__(self, args, *a, **kwargs):
                opened_commands.append(args)

        monkeypatch.setattr(main_window_module.subprocess, "Popen", FakePopen)
        page._open_location_button.click()
        _app().processEvents()
        assert len(opened_commands) == 1
        assert f'/select,"{absolute_path(beta)}"' in opened_commands[0]
    else:
        opened_folders: list[str] = []

        class FakeDesktop:
            @staticmethod
            def openUrl(url) -> bool:
                opened_folders.append(url.toLocalFile())
                return True

        monkeypatch.setattr(main_window_module, "QDesktopServices", FakeDesktop)
        page._open_location_button.click()
        _app().processEvents()
        assert [Path(p) for p in opened_folders] == [folder]

    # O menu de botão direito da tela tem as duas ações com os mesmos nomes.
    menu, actions = window._build_location_menu()
    assert [a.text() for a in menu.actions() if not a.isSeparator()] == [
        "Editar metadados…",
        "Abrir local do arquivo",
        "Copiar local do arquivo",
    ]
    assert actions["edit_metadata"].text() == "Editar metadados…"
    assert actions["open_location"].text() == "Abrir local do arquivo"
    assert actions["copy_location"].text() == "Copiar local do arquivo"

    # Botão direito na capa/título pede o menu de localização.
    menu_positions: list = []
    page.locationMenuRequested.disconnect(window._show_now_location_menu)
    page.locationMenuRequested.connect(menu_positions.append)
    page._cover.customContextMenuRequested.emit(page._cover.rect().center())
    page._title_label.customContextMenuRequested.emit(page._title_label.rect().center())
    assert len(menu_positions) == 2

    # Arquivo que sumiu do disco não abre o Explorador e avisa.
    missing = Track(path=str(tmp_path / "sumiu.mp3"), title="Sumiu")
    assert window.open_file_location(missing) is False
    assert "não encontrado" in window._toast._text


def test_lyrics_button_opens_now_playing(make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    window.bar.lyricsRequested.emit()
    assert window._stack.currentWidget() is window.library_page  # sem faixa, fica na biblioteca
    window.play_path(files[1])
    window.bar.lyricsRequested.emit()
    assert window._stack.currentWidget() is window.now_page
    assert window.sidebar.current_nav() == "now_playing"
    window.now_page.openLibraryRequested.emit()
    assert window._stack.currentWidget() is window.library_page


# ---------------------------------------------------------- arrastar e menu
def test_drop_audio_and_lrc_and_folder(qapp, make_window, tmp_path, library):
    folder, files = library
    window, store, player = make_window()
    # Arrastar uma pasta adiciona e varre.
    window.handle_dropped_paths([str(folder)])
    assert absolute_path(folder) in store.folders
    run_scan(qapp, window)
    assert len(window.tracks) == 3

    # Arrastar um .lrc associa à música atual.
    lrc = tmp_path / "extra.lrc"
    lrc.write_text(SYNCED_LRC, encoding="utf-8")
    window.play_path(files[0])
    window.handle_dropped_paths([str(lrc)])
    assert store.lrc_for(files[0]) == absolute_path(lrc)
    assert window.current_lyrics() is not None

    # Arrastar um áudio de fora toca na hora, sem entrar nas pastas da biblioteca.
    outside = tmp_path / "fora"
    outside.mkdir()
    avulsa = write_mp3_with_tags(outside / "Artista X - Avulsa.mp3", title="Avulsa", artist="Artista X")
    before_folders = list(store.folders)
    window.handle_dropped_paths([str(avulsa)])
    assert store.folders == before_folders
    assert window.current_track is not None
    assert window.current_track.title == "Avulsa"
    assert window.is_playing()
    assert window.queue.items == [absolute_path(avulsa)]
    assert len(window.tracks) == 4
    assert window.library_page.visible_count() == 4


def test_track_context_menu_actions(make_window, tmp_path, library, monkeypatch):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    alfa, beta, gama = files
    tracks = {t.title: t for t in window.tracks}

    # O menu muda conforme o estado da faixa.
    menu, actions = window._build_track_menu(tracks["Beta"])
    labels = [a.text() for a in menu.actions() if not a.isSeparator()]
    assert labels == [
        "Tocar agora",
        "Favoritar",
        "Adicionar à playlist",
        "Tags",
        "Editar metadados…",
        "Associar letra .lrc…",
        "Abrir local do arquivo",
        "Copiar local do arquivo",
    ]
    assert "disconnect" not in actions
    assert actions["new_playlist"].text() == "Nova playlist…"

    window._handle_track_context_choice(tracks["Beta"], "favorite")
    assert store.is_favorite(beta)
    menu, actions = window._build_track_menu(tracks["Beta"])
    assert actions["favorite"].text() == "Remover das favoritas"
    window._handle_track_context_choice(tracks["Beta"], "favorite")
    assert not store.is_favorite(beta)
    _, actions = window._build_track_menu(tracks["Beta"])
    assert actions["favorite"].text() == "Favoritar"

    # Tocar agora respeita o contexto visível (filtro ativo).
    window._handle_track_context_choice(tracks["Gama"], "play")
    assert window.current_track.title == "Gama"
    assert window.is_playing()
    assert window.queue.current_index == 2

    # Desvincular letra de uma faixa que não é a atual.
    lrc = tmp_path / "gama.lrc"
    lrc.write_text(SYNCED_LRC, encoding="utf-8")
    assert window.associate_lyrics(lrc, gama) is True
    _, actions = window._build_track_menu(tracks["Gama"])
    assert actions["disconnect"].text() == "Desvincular letra"
    window.play_path(alfa)
    window._handle_track_context_choice(tracks["Gama"], "disconnect")
    assert store.lrc_for(gama) == ""
    assert window.lrc_states[normalize_key(gama)] == "plain"  # volta a valer o sidecar simples
    _, actions = window._build_track_menu(tracks["Gama"])
    assert "disconnect" not in actions

    # Abrir local seleciona o arquivo no Explorador (ou abre a pasta fora do Windows).
    import loveyoursong.ui.main_window as main_window_module

    opened_commands: list[str] = []

    class FakePopen:
        def __init__(self, args, *a, **kwargs):
            opened_commands.append(args)

    if os.name == "nt":
        monkeypatch.setattr(main_window_module.subprocess, "Popen", FakePopen)
        window._handle_track_context_choice(tracks["Beta"], "open_location")
        assert len(opened_commands) == 1
        assert "/select," in opened_commands[0]
        assert absolute_path(beta) in opened_commands[0]
    else:
        opened_folders: list[str] = []

        class FakeDesktop:
            @staticmethod
            def openUrl(url) -> bool:
                opened_folders.append(url.toLocalFile())
                return True

        monkeypatch.setattr(main_window_module, "QDesktopServices", FakeDesktop)
        window._handle_track_context_choice(tracks["Beta"], "open_location")
        assert [Path(p) for p in opened_folders] == [folder]

    # Copiar local envia o caminho completo para a área de transferência.
    window._handle_track_context_choice(tracks["Beta"], "copy_location")
    assert QGuiApplication.clipboard().text() == absolute_path(beta)
    assert "copiado" in window._toast._text


# ------------------------------------------------------------ persistência
def test_close_saves_store(qapp, tmp_path, library):
    folder, files = library
    store = Store(tmp_path / "data" / "store.json")
    store.add_folder(str(folder))
    player = FakePlayer()
    window = MainWindow(store, player=player, autostart=False)
    window.show()
    window.start_scan()
    deadline = time.time() + 15
    while window._scan_thread is not None and time.time() < deadline:
        qapp.processEvents()
        time.sleep(0.005)
    qapp.processEvents()

    lrc = tmp_path / "beta.lrc"
    lrc.write_text(SYNCED_LRC, encoding="utf-8")
    window.play_path(files[1])
    window.associate_lyrics(lrc)
    window.step_lyrics_offset(500)
    window.bar.volumeChanged.emit(55)
    window.cycle_repeat()  # all
    window.toggle_shuffle()
    window.toggle_favorite(files[1])
    window._apply_position(33_000)
    playlist = window.create_playlist("Para a estrada", show=True)
    assert playlist is not None
    assert window.add_tracks_to_playlist(playlist["id"], [files[1], files[2]]) == 2

    window.close()
    assert player.shutdown_called is True
    assert window._save_timer.isActive() is False

    reloaded = Store(tmp_path / "data" / "store.json")
    assert reloaded.folders == [absolute_path(folder)]
    assert reloaded.volume == 55
    assert reloaded.repeat == "all"
    assert reloaded.shuffle is True
    assert reloaded.last_track == absolute_path(files[1])
    assert reloaded.lrc_for(files[1]) == absolute_path(lrc)
    assert reloaded.lyrics_offset(files[1]) == 500
    assert reloaded.is_favorite(files[1])
    assert normalize_key(files[1]) in reloaded.scan_cache
    assert reloaded.playlists == [
        {
            "id": playlist["id"],
            "name": "Para a estrada",
            "tracks": [absolute_path(files[1]), absolute_path(files[2])],
        }
    ]


# ------------------------------------------------------------- abrir com
def test_parse_open_paths_accepts_files_folders_quotes_and_ignores_flags(tmp_path):
    from loveyoursong.app import parse_open_paths

    folder = tmp_path / "Pasta Música"
    folder.mkdir()
    audio = folder / "Faixa 1.mp3"
    audio.write_bytes(b"")
    missing = tmp_path / "nao existe.mp3"

    parsed = parse_open_paths(
        ["--style", "fusion", str(audio), f'"{folder}"', str(missing), str(audio)]
    )
    assert parsed == [absolute_path(audio), absolute_path(folder)]


def test_open_folder_registers_selects_and_does_not_duplicate(qapp, make_window, tmp_path, library):
    folder, files = library
    nested = folder / "subpasta"
    nested.mkdir()
    write_mp3_with_tags(nested / "Extra.mp3", title="Extra", artist="Outro Artista")
    window, store, player = make_window()

    window.handle_open_paths([str(folder)])
    assert store.folders == [absolute_path(folder)]
    assert window._pending_folder == absolute_path(folder)
    run_scan(qapp, window)

    assert {t.title for t in window.tracks} == {"Alfa", "Beta", "Gama", "Extra"}
    assert window.library_page.current_folder_filter() == absolute_path(folder)
    assert window.sidebar.current_nav() == "library_folder"
    assert window.sidebar._active_folder == absolute_path(folder)
    assert window.library_page._folder_chip.isHidden() is False
    assert {(f, c) for f, c in window.sidebar._folders} == {(absolute_path(folder), 4)}
    # A pasta aparece como atalho lateral; os arquivos continuam no disco.
    assert [(Path(f).name, c) for f, c in window.sidebar._folders] == [(folder.name, 4)]
    assert all(Path(p).is_file() for p in files)

    # Abrir de novo não duplica nem refaz a varredura: só seleciona a pasta.
    window.handle_open_paths([str(folder)])
    assert store.folders == [absolute_path(folder)]
    assert window._scan_thread is None
    assert window.library_page.visible_count() == 4

    # Abrir uma subpasta de uma pasta já cadastrada seleciona a entrada existente.
    window.handle_open_paths([str(nested)])
    assert store.folders == [absolute_path(folder)]
    assert window.library_page.current_folder_filter() == absolute_path(folder)
    assert window.sidebar._active_folder == absolute_path(folder)
    # Pasta inexistente avisa sem alterar a biblioteca.
    window.handle_open_paths([str(tmp_path / "nao_existe")])
    assert window._toast._kind == "error"
    assert store.folders == [absolute_path(folder)]


def test_open_audio_file_queues_siblings_and_navigates(make_window, library):
    folder, files = library
    window, store, player = make_window()
    alpha, beta, gamma = files
    (folder / "capa.jpg").write_bytes(b"nao e audio")
    nested = folder / "subpasta"
    nested.mkdir()
    write_mp3_with_tags(nested / "04 - Delta.mp3", title="Delta", artist="Outro")

    window.handle_open_paths([str(beta)])

    # Abrir um arquivo não adiciona a pasta à biblioteca nem toca as subpastas.
    assert store.folders == []
    assert [Path(p).name for p in window.queue.items] == [
        "01 - Alfa.mp3",
        "02 - Beta.mp3",
        "03 - Gama.mp3",
    ]
    assert window.queue.current_index == 1
    assert window.queue.current == absolute_path(beta)
    assert window.current_track is not None and window.current_track.title == "Beta"
    assert player.loaded == absolute_path(beta)
    assert window.is_playing()
    assert window._stack.currentWidget() is window.now_page
    assert window.sidebar.current_nav() == "now_playing"
    # Letra ao lado do arquivo aberto veio junto.
    assert window.current_lyrics() is not None and window.current_lyrics().synced
    assert window.bar._lyrics_button.text() == "  Letra LRC"
    # Faixas abertas de fora ficam só na fila: não poluem a biblioteca.
    assert window.tracks == []
    assert window.library_page.visible_count() == 0

    # Navegar para os lados dentro da fila da pasta.
    window.next_track(manual=True)
    assert window.current_track.title == "Gama"
    assert player.loaded == absolute_path(gamma)
    assert window.is_playing()
    window.previous_track()
    assert window.current_track.title == "Beta"
    window.previous_track()
    assert window.current_track.title == "Alfa"
    assert player.loaded == absolute_path(alpha)
    assert window.is_playing()


def test_open_audio_file_keeps_queue_after_library_scan(qapp, make_window, tmp_path, library):
    folder, files = library
    outside = tmp_path / "fora"
    outside.mkdir()
    first = write_mp3_with_tags(outside / "01 - Um.mp3", title="Um", artist="Artista Fora")
    second = write_mp3_with_tags(outside / "02 - Vinte.mp3", title="Vinte", artist="Artista Fora")
    window, store, player = make_window(folder)

    window.handle_open_paths([str(first)])
    assert window.current_track.title == "Um"
    assert [Path(p).name for p in window.queue.items] == ["01 - Um.mp3", "02 - Vinte.mp3"]
    assert window.is_playing()

    # A varredura da biblioteca termina depois e não pode derrubar a fila aberta.
    run_scan(qapp, window)
    assert window.current_track is not None and window.current_track.title == "Um"
    assert window.is_playing()
    assert len(window.tracks) == 3
    assert {t.title for t in window.tracks} == {"Alfa", "Beta", "Gama"}

    window.next_track(manual=True)
    assert window.current_track.title == "Vinte"
    assert player.loaded == absolute_path(second)
    assert window.is_playing()
    window.previous_track()
    assert window.current_track.title == "Um"


def test_startup_processes_open_paths(qapp, make_window, library):
    folder, files = library

    # Pasta aberta na inicialização: entra na biblioteca, na barra lateral e é selecionada.
    window, store, player = make_window(open_paths=[folder])
    window._startup()
    run_scan(qapp, window)
    assert store.folders == [absolute_path(folder)]
    assert len(window.tracks) == 3
    assert window.library_page.current_folder_filter() == absolute_path(folder)
    assert window.sidebar._active_folder == absolute_path(folder)
    assert window.current_track is None and not window.is_playing()

    # Arquivo aberto na inicialização: toca na hora e abre "Tocando agora".
    window2, store2, player2 = make_window(open_paths=[files[2]])
    window2._startup()
    assert store2.folders == []
    assert window2.current_track is not None and window2.current_track.title == "Gama"
    assert window2.is_playing()
    assert window2._stack.currentWidget() is window2.now_page
    assert [Path(p).name for p in window2.queue.items] == [
        "01 - Alfa.mp3",
        "02 - Beta.mp3",
        "03 - Gama.mp3",
    ]
    assert window2.queue.current_index == 2


def test_handle_open_paths_invalid_and_unsupported(make_window, tmp_path):
    window, store, player = make_window()

    window.handle_open_paths([str(tmp_path / "sumiu.mp3")])
    assert window.current_track is None
    assert not window.is_playing()
    assert "não encontrado" in window._toast._text
    assert window._toast._kind == "error"

    text_file = tmp_path / "nota.txt"
    text_file.write_text("olá", encoding="utf-8")
    window.handle_open_paths([str(text_file)])
    assert window.current_track is None
    assert "não suportado" in window._toast._text
    assert window._toast._kind == "error"
    assert store.folders == []

    # Caminho entre aspas (como alguns atalhos antigos entregam) também funciona.
    folder = tmp_path / "com espacos"
    folder.mkdir()
    audio = write_mp3_with_tags(folder / "Única.mp3", title="Única")
    window.handle_open_paths([f'"{audio}"'])
    assert window.current_track is not None and window.current_track.title == "Única"
    assert window.is_playing()
    assert [Path(p).name for p in window.queue.items] == ["Única.mp3"]
    assert window.tracks == [] and window.library_page.visible_count() == 0


def test_open_audio_file_siblings_follow_natural_filename_order(make_window, tmp_path):
    folder = tmp_path / "ordem"
    folder.mkdir()
    # Os títulos das etiquetas estão fora da ordem das faixas; a fila deve seguir os arquivos.
    write_mp3_with_tags(folder / "01 - Zeta.mp3", title="Zeta", artist="Banda")
    segundo = write_mp3_with_tags(folder / "02 - Alfa.mp3", title="Alfa", artist="Banda")
    terceiro = write_mp3_with_tags(folder / "10 - Meio.mp3", title="Meio", artist="Banda")
    primeiro = folder / "01 - Zeta.mp3"
    window, store, player = make_window()

    window.handle_open_paths([str(segundo)])
    assert [Path(p).name for p in window.queue.items] == [
        "01 - Zeta.mp3",
        "02 - Alfa.mp3",
        "10 - Meio.mp3",
    ]
    assert window.queue.current_index == 1
    assert window.current_track.title == "Alfa"
    assert window.is_playing()
    window.next_track(manual=True)
    assert window.current_track.title == "Meio"
    assert player.loaded == absolute_path(terceiro)
    window.previous_track()
    window.previous_track()
    assert window.current_track.title == "Zeta"
    assert player.loaded == absolute_path(primeiro)


def test_open_audio_file_recognizes_same_music_copy_in_library(make_window, tmp_path, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    alfa, beta, gama = files
    window.toggle_favorite(beta)

    # Outra cópia do mesmo álbum, em outra pasta, com nomes de arquivo e álbum de etiqueta diferentes.
    copia = tmp_path / "Brothers of Metal - Prophecy of Ragnarok (2017)"
    copia.mkdir()
    write_mp3_with_tags(copia / "01 - Alfa.mp3", title="Alfa", artist="Artista Um", album="Álbum Um")
    beta_copia = write_mp3_with_tags(
        copia / "02 - Beta.mp3", title="Beta", artist="Artista Dois", album="Outro Nome"
    )
    write_mp3_with_tags(copia / "03 - Gama.mp3", title="Gama", artist="Artista Três", album="Álbum Três")

    window.handle_open_paths([str(beta_copia)])

    # O app reconhece a cópia como a mesma música já existente na biblioteca.
    assert window.current_track is not None
    assert normalize_key(window.current_track.path) == normalize_key(beta)
    assert player.loaded == absolute_path(beta)
    assert window.is_playing()
    assert window.queue.current == absolute_path(beta)
    assert [Path(p).name for p in window.queue.items] == [
        "01 - Alfa.mp3",
        "02 - Beta.mp3",
        "03 - Gama.mp3",
    ]
    assert window.queue.current_index == 1
    # Nada de duplicatas na biblioteca; favorita, letra e destaque continuam valendo.
    assert len(window.tracks) == 3
    assert window.library_page.visible_count() == 3
    assert window.library_page.delegate.playing_key == normalize_key(beta)
    assert window.library_page.delegate.playing is True
    assert window.bar._favorite_button.is_active() is True
    assert window.now_page._fav_button.isChecked() is True
    assert window.current_lyrics() is not None and window.current_lyrics().synced
    assert window._external_tracks == {}
    assert store.folders == [absolute_path(folder)]


def test_startup_open_copy_uses_cached_library_before_scan(qapp, tmp_path, library):
    folder, files = library
    alfa, beta, gama = files
    store_path = tmp_path / "shared" / "store.json"
    store = Store(store_path)
    store.add_folder(str(folder))
    player = FakePlayer()
    first_window = MainWindow(store, player=player, autostart=False)
    first_window.show()
    run_scan(qapp, first_window)
    first_window.toggle_favorite(beta)
    first_window._save_now()
    first_window.close()
    qapp.processEvents()

    copia = tmp_path / "copia"
    copia.mkdir()
    beta_copia = write_mp3_with_tags(copia / "02 - Beta.mp3", title="Beta", artist="Artista Dois")

    store2 = Store(store_path)
    assert store2.scan_cache
    player2 = FakePlayer()
    window = MainWindow(store2, player=player2, autostart=False, open_paths=[beta_copia])
    window.show()
    try:
        window._startup()
        # Já reconheceu a cópia pela biblioteca em cache, antes mesmo da varredura terminar.
        assert window.current_track is not None
        assert normalize_key(window.current_track.path) == normalize_key(beta)
        assert player2.loaded == absolute_path(beta)
        assert window.is_playing()
        run_scan(qapp, window)
        assert len(window.tracks) == 3
        assert window.library_page.visible_count() == 3
        assert normalize_key(window.current_track.path) == normalize_key(beta)
        assert window.library_page.delegate.playing_key == normalize_key(beta)
        assert window.bar._favorite_button.is_active() is True
    finally:
        window._save_timer.stop()
        window._tick_timer.stop()
        window.close()
        qapp.processEvents()


def test_startup_preloads_cached_library_and_shows_progress(qapp, tmp_path, library):
    folder, files = library
    store_path = tmp_path / "cache" / "store.json"
    store = Store(store_path)
    store.add_folder(str(folder))
    first = MainWindow(store, player=FakePlayer(), autostart=False)
    first.show()
    run_scan(qapp, first)
    first._save_now()
    first._save_timer.stop()
    first._tick_timer.stop()
    first.close()
    qapp.processEvents()

    store2 = Store(store_path)
    assert store2.scan_cache
    window = MainWindow(store2, player=FakePlayer(), autostart=False)
    window.show()
    window.start_scan = lambda: None  # verifica o estado antes da varredura
    try:
        window._startup()
        qapp.processEvents()
        assert [track.title for track in window.tracks] == ["Alfa", "Beta", "Gama"]
        assert window.library_page.visible_count() == 3
        assert window.sidebar._nav_buttons["library"]._count == "3"

        window.library_page.set_loading(True)
        window.library_page.set_scan_progress(2, 5)
        assert "2 de 5" in window.library_page._subtitle.text()
        window.library_page.set_loading(False)
        assert window.library_page._subtitle.text().startswith("3 músicas")
    finally:
        window._save_timer.stop()
        window._tick_timer.stop()
        window.close()
        qapp.processEvents()


# ---------------------------------------------------------------- playlists
def test_playlist_create_rename_delete_and_sidebar(make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)

    created = window.create_playlist("  Para   Viajar ", show=True)
    assert created is not None
    pid = created["id"]
    assert created["name"] == "Para Viajar"
    assert store.get_playlist(pid)["name"] == "Para Viajar"
    assert window.sidebar._playlists == [(pid, "Para Viajar", 0)]
    assert window.selected_playlist_id == pid
    assert window._stack.currentWidget() is window.playlist_page
    assert window.sidebar.current_nav() == "playlist"
    assert window.sidebar._active_playlist == pid
    assert window.playlist_page.current_playlist_id() == pid
    assert window.playlist_page._title.text() == "Para Viajar"
    assert window.playlist_page._stack.currentWidget() is window.playlist_page._empty
    assert len(window.sidebar._playlist_buttons) == 1
    button = window.sidebar._playlist_buttons[0]
    assert button.playlist_id == pid and button.isChecked()
    assert button._count == "0"

    # Nomes vazios ou repetidos (ignorando caixa/acentos) são recusados.
    assert window.create_playlist("para viajar") is None
    assert window._toast._kind == "error"
    assert "Já existe" in window._toast._text
    assert window.create_playlist("   ") is None
    assert len(store.playlists) == 1

    # Criar outra sem mostrar não muda a playlist aberta.
    other = window.create_playlist("Foco", show=False)
    assert other is not None
    assert window.selected_playlist_id == pid
    assert window._stack.currentWidget() is window.playlist_page
    assert len(window.sidebar._playlist_buttons) == 2

    assert window.rename_playlist(pid, "foco") is False
    assert "Já existe" in window._toast._text
    assert store.get_playlist(pid)["name"] == "Para Viajar"
    assert window.rename_playlist(pid, "") is False
    assert window.rename_playlist(pid, "  Estrada  ") is True
    assert store.get_playlist(pid)["name"] == "Estrada"
    assert window.playlist_page._title.text() == "Estrada"
    assert window.sidebar._active_playlist == pid
    assert [b.playlist_id for b in window.sidebar._playlist_buttons] == [pid, other["id"]]
    assert window.sidebar._playlist_buttons[0].isChecked()

    # Sair da playlist limpa a seleção; clicar no atalho lateral reabre.
    window._on_nav("library")
    assert window.selected_playlist_id == ""
    assert window._stack.currentWidget() is window.library_page
    assert window.sidebar.current_nav() == "library"
    assert all(not b.isChecked() for b in window.sidebar._playlist_buttons)
    window.sidebar._playlist_buttons[0].click()
    _app().processEvents()
    assert window.selected_playlist_id == pid
    assert window._stack.currentWidget() is window.playlist_page
    assert window.sidebar.current_nav() == "playlist"
    assert window.sidebar._playlist_buttons[0].isChecked()

    # Excluir uma playlist não selecionada mantém a atual aberta.
    assert window.delete_playlist(other["id"]) is True
    assert window.selected_playlist_id == pid
    assert window._stack.currentWidget() is window.playlist_page
    assert [item["id"] for item in store.playlists] == [pid]

    # Excluir a playlist aberta volta para a biblioteca sem apagar arquivos.
    assert window.delete_playlist(pid) is True
    assert window.selected_playlist_id == ""
    assert window._stack.currentWidget() is window.library_page
    assert window.sidebar.current_nav() == "library"
    assert window.sidebar._active_playlist == ""
    assert store.playlists == []
    assert "excluída" in window._toast._text
    assert all(path.is_file() for path in files)
    assert window.delete_playlist(pid) is False


def test_playlist_name_dialog_validates(qapp):
    from loveyoursong.ui.playlist_page import PlaylistNameDialog

    dialog = PlaylistNameDialog(None, title="Nova playlist", existing_names=["Rock", "Foco"])
    assert dialog._confirm.isEnabled() is False
    dialog._edit.setText("rock")
    assert "Já existe" in dialog._error.text()
    assert dialog._confirm.isEnabled() is False
    dialog._edit.setText("  Jazz   Clássico ")
    assert dialog._confirm.isEnabled() is True
    assert dialog._error.text() == ""
    assert dialog.name() == "Jazz Clássico"

    rename = PlaylistNameDialog(
        None,
        title="Renomear playlist",
        initial="Rock",
        existing_names=["Rock", "Foco"],
        ignore_name="Rock",
    )
    assert rename._confirm.isEnabled() is True
    assert rename.name() == "Rock"
    rename._edit.setText("Foco")
    assert "Já existe" in rename._error.text()
    assert rename._confirm.isEnabled() is False


def test_playlist_add_reorder_remove_and_picker(make_window, tmp_path, library):
    from loveyoursong.ui.playlist_page import PlaylistPickerDialog

    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    tracks = {track.title: track for track in window.tracks}
    created = window.create_playlist("Minha Mix", show=True)
    assert created is not None
    pid = created["id"]

    # Menu de contexto da biblioteca mostra a playlist na subseção de adicionar.
    menu, actions = window._build_track_menu(tracks["Gama"])
    assert actions[f"add_to_playlist:{pid}"].text() == "Minha Mix"
    assert actions["new_playlist"].text() == "Nova playlist…"

    window._handle_track_context_choice(tracks["Gama"], f"add_to_playlist:{pid}")
    assert store.get_playlist(pid)["tracks"] == [absolute_path(files[2])]
    assert [track.title for track in window.playlist_page.visible_tracks()] == ["Gama"]
    assert window.playlist_page._stack.currentWidget() is window.playlist_page._content
    assert "adicionada" in window._toast._text
    assert window.sidebar._playlist_buttons[0]._count == "1"

    # Adicionar de novo a mesma música não duplica.
    window._handle_track_context_choice(tracks["Gama"], f"add_to_playlist:{pid}")
    assert len(store.get_playlist(pid)["tracks"]) == 1
    assert "já está" in window._toast._text

    assert window.add_tracks_to_playlist(pid, [files[0], files[1]]) == 2
    assert [Path(p).name for p in store.get_playlist(pid)["tracks"]] == [
        "03 - Gama.mp3",
        "01 - Alfa.mp3",
        "02 - Beta.mp3",
    ]
    assert [track.title for track in window.playlist_page.visible_tracks()] == [
        "Gama",
        "Alfa",
        "Beta",
    ]
    assert window.playlist_page._subtitle.text().startswith("3 músicas")
    assert "Botão direito" in window.playlist_page._subtitle.text()
    assert window.sidebar._playlist_buttons[0]._count == "3"

    # Reordenar mantém a ordem no store e na página.
    assert window.move_playlist_track(pid, files[0], -1) is True
    assert [track.title for track in window.playlist_page.visible_tracks()] == [
        "Alfa",
        "Gama",
        "Beta",
    ]
    assert [Path(p).name for p in store.get_playlist(pid)["tracks"]] == [
        "01 - Alfa.mp3",
        "03 - Gama.mp3",
        "02 - Beta.mp3",
    ]
    assert window.move_playlist_track(pid, files[0], -1) is False
    assert window.move_playlist_track(pid, files[2], 1) is True
    assert [track.title for track in window.playlist_page.visible_tracks()] == [
        "Alfa",
        "Beta",
        "Gama",
    ]
    assert window.move_playlist_track(pid, files[2], 1) is False
    assert window.move_playlist_track(pid, tmp_path / "nao.mp3", 1) is False

    # Menu de contexto da playlist: limites de reordenação, favoritar e remover.
    current = store.get_playlist(pid)
    menu, actions = window._build_playlist_track_menu(
        tracks["Alfa"], current, index=0, count=3
    )
    labels = [action.text() for action in menu.actions() if not action.isSeparator()]
    assert labels == [
        "Tocar agora",
        "Favoritar",
        "Tags",
        "Editar metadados…",
        "Mover para cima",
        "Mover para baixo",
        "Remover da playlist",
        "Associar letra .lrc…",
        "Abrir local do arquivo",
        "Copiar local do arquivo",
    ]
    assert actions["move_up"].isEnabled() is False
    assert actions["move_down"].isEnabled() is True
    window._handle_playlist_context_choice(pid, tracks["Alfa"], "move_down")
    assert [track.title for track in window.playlist_page.visible_tracks()] == [
        "Beta",
        "Alfa",
        "Gama",
    ]
    window._handle_playlist_context_choice(pid, tracks["Alfa"], "favorite")
    assert store.is_favorite(files[0])
    assert normalize_key(files[0]) in window.playlist_page.delegate.favorites
    window._handle_playlist_context_choice(pid, tracks["Beta"], "remove")
    assert [track.title for track in window.playlist_page.visible_tracks()] == ["Alfa", "Gama"]
    assert [Path(p).name for p in store.get_playlist(pid)["tracks"]] == [
        "01 - Alfa.mp3",
        "03 - Gama.mp3",
    ]
    assert Path(files[1]).is_file()  # remover da playlist não apaga o arquivo
    assert "continuam no disco" in window._toast._text
    assert window.sidebar._playlist_buttons[0]._count == "2"
    assert window.remove_from_playlist(pid, files[1]) is False

    # Busca dentro da playlist.
    window.playlist_page.search_field.setText("gama")
    assert [track.title for track in window.playlist_page.visible_tracks()] == ["Gama"]
    assert window.playlist_page._subtitle.text().startswith("1 de 2 músicas")
    window.playlist_page.search_field.setText("")
    assert window.playlist_page.visible_count() == 2

    # Diálogo de escolha de músicas: busca, seleção e contagem.
    dialog = PlaylistPickerDialog(None, playlist_name="Minha Mix", tracks=window.tracks)
    assert dialog._list.count() == 3
    assert dialog._confirm.isEnabled() is False
    dialog._search.setText("beta")
    visible = [
        dialog._list.item(row)
        for row in range(dialog._list.count())
        if not dialog._list.item(row).isHidden()
    ]
    assert len(visible) == 1 and "Beta" in visible[0].text()
    visible[0].setCheckState(Qt.CheckState.Checked)
    assert dialog.selected_paths() == [absolute_path(files[1])]
    assert dialog._confirm.isEnabled() is True
    assert "(1)" in dialog._confirm.text()
    dialog._search.setText("")
    assert sum(
        1
        for row in range(dialog._list.count())
        if not dialog._list.item(row).isHidden()
    ) == 3


def test_playlist_playback_order_navigation_and_sync(make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    created = window.create_playlist("Ordem", show=True)
    assert created is not None
    pid = created["id"]

    # Playlist vazia não começa a tocar e orienta.
    assert window.play_playlist(pid) is False
    assert window.current_track is None
    assert "ainda não tem músicas" in window._toast._text

    assert window.add_tracks_to_playlist(pid, [files[2], files[0]]) == 2
    assert [track.title for track in window.playlist_page.visible_tracks()] == [
        "Gama",
        "Alfa",
    ]

    # Tocar uma faixa da playlist cria a fila na ordem da playlist.
    window.playlist_page.playRequested.emit(absolute_path(files[0]))
    assert window.current_track.title == "Alfa"
    assert window.is_playing()
    assert [Path(p).name for p in window.queue.items] == ["03 - Gama.mp3", "01 - Alfa.mp3"]
    assert window.queue.current_index == 1
    assert window._stack.currentWidget() is window.playlist_page
    assert window.playlist_page.delegate.playing_key == normalize_key(files[0])
    assert window.playlist_page.delegate.playing is True
    assert window.library_page.delegate.playing_key == normalize_key(files[0])

    # Anterior/próxima seguem a ordem da playlist, e não a da biblioteca.
    window.previous_track()
    assert window.current_track.title == "Gama"
    assert window.queue.current_index == 0
    window.playlist_page.playAllRequested.emit()
    assert window.current_track.title == "Gama"
    assert window.queue.current_index == 0
    window.next_track(manual=True)
    assert window.current_track.title == "Alfa"
    window.next_track(manual=True)
    assert window.current_track.title == "Alfa"  # fim da fila, repetição desligada

    # Modo aleatório continua valendo ao tocar uma playlist.
    window.toggle_shuffle()
    assert window.play_playlist(pid) is True
    assert window.current_track.title == "Gama"
    assert window.queue.shuffle is True
    window.toggle_shuffle()
    assert window.queue.shuffle is False

    # Favoritas e letras atualizam também a página da playlist.
    window.playlist_page.favoriteRequested.emit(absolute_path(files[0]))
    assert store.is_favorite(files[0])
    assert normalize_key(files[0]) in window.playlist_page.delegate.favorites
    lrc = folder.parent / "alfa.lrc"
    lrc.write_text(SYNCED_LRC, encoding="utf-8")
    assert window.associate_lyrics(lrc, files[0]) is True
    assert window.playlist_page.delegate.lrc_states[normalize_key(files[0])] == "synced"
    window._handle_track_context_choice(window._lookup_track(files[0]), "disconnect")
    assert normalize_key(files[0]) not in window.playlist_page.delegate.lrc_states


def test_playlist_missing_files_state(make_window, tmp_path, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    created = window.create_playlist("Sumiu", show=True)
    assert created is not None
    pid = created["id"]
    outside = write_mp3_with_tags(tmp_path / "sumiu.mp3", title="Sumiu", artist="X")
    assert store.add_to_playlist(pid, outside)
    window._refresh_playlist_page()
    assert [track.title for track in window.playlist_page.visible_tracks()] == ["Sumiu"]

    outside.unlink()
    window._refresh_playlist_page()
    assert window.playlist_page.visible_count() == 0
    assert window.playlist_page._stack.currentWidget() is window.playlist_page._empty
    assert window.playlist_page._empty._title.text() == "Músicas não encontradas"
    assert store.get_playlist(pid)["tracks"] == [absolute_path(outside)]  # caminho preservado
    assert window.play_playlist(pid) is False
    assert "não foram encontradas" in window._toast._text


def test_playlist_add_from_now_playing_menu(make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    created = window.create_playlist("No Player", show=False)
    assert created is not None
    pid = created["id"]
    window.play_path(files[0])

    assert window.now_page._playlist_button.text() == "  Adicionar à playlist"
    menu, actions = window._build_add_to_playlist_menu()
    labels = [action.text() for action in menu.actions() if not action.isSeparator()]
    assert labels == ["No Player", "Nova playlist…"]
    window._handle_track_context_choice(window.current_track, f"add_to_playlist:{pid}")
    assert store.get_playlist(pid)["tracks"] == [absolute_path(files[0])]
    assert window.now_page._playlist_button.isEnabled()


def test_playlist_can_store_external_opened_track_without_library_pollution(
    qapp, make_window, tmp_path, library
):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(qapp, window)
    outside_dir = tmp_path / "fora"
    outside_dir.mkdir()
    avulsa = write_mp3_with_tags(outside_dir / "Avulsa.mp3", title="Avulsa", artist="Artista X")

    window.handle_open_paths([str(avulsa)])
    assert window.current_track.title == "Avulsa"
    assert len(window.tracks) == 3

    created = window.create_playlist("Fora da Biblioteca", show=True)
    assert created is not None
    pid = created["id"]
    assert window.add_to_playlist(pid, avulsa) is True
    assert store.get_playlist(pid)["tracks"] == [absolute_path(avulsa)]
    assert len(window.tracks) == 3  # a playlist não polui a biblioteca
    assert window.library_page.visible_count() == 3
    assert [track.title for track in window.playlist_page.visible_tracks()] == ["Avulsa"]

    window.play_playlist(pid)
    assert window.current_track.title == "Avulsa"
    assert window.queue.items == [absolute_path(avulsa)]
    assert window.is_playing()

    # Mesmo sem redescobrir a pasta, a playlist resolve a faixa externa pelo caminho salvo.
    window._save_now()
    window.close()
    qapp.processEvents()
    store2 = Store(store.path)
    player2 = FakePlayer()
    window2 = MainWindow(store2, player=player2, autostart=False)
    window2.show()
    qapp.processEvents()
    try:
        assert window2.show_playlist(pid) is True
        assert [track.title for track in window2.playlist_page.visible_tracks()] == ["Avulsa"]
        assert window2.play_playlist(pid) is True
        assert window2.current_track.title == "Avulsa"
        assert window2.queue.items == [absolute_path(avulsa)]
        assert len(window2.tracks) == 0
    finally:
        window2._save_timer.stop()
        window2._tick_timer.stop()
        window2.close()
        qapp.processEvents()


def test_playlist_deduplicates_same_music_copy(make_window, tmp_path, library):
    folder, files = library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    copia_dir = tmp_path / "copia"
    copia_dir.mkdir()
    beta_copia = write_mp3_with_tags(
        copia_dir / "Beta copia.mp3", title="Beta", artist="Artista Dois", album="Outro Nome"
    )
    created = window.create_playlist("Copia", show=True)
    assert created is not None
    pid = created["id"]
    assert window.add_to_playlist(pid, files[1]) is True
    assert window.add_to_playlist(pid, beta_copia) is False
    assert store.get_playlist(pid)["tracks"] == [absolute_path(files[1])]
    assert [track.title for track in window.playlist_page.visible_tracks()] == ["Beta"]
    assert "já está" in window._toast._text


def test_playlist_selection_survives_library_scan(qapp, make_window, library):
    folder, files = library
    window, store, player = make_window(folder)
    created = window.create_playlist("Antes da Varredura", show=True)
    assert created is not None
    pid = created["id"]
    assert window.add_to_playlist(pid, files[1]) is True
    assert window.selected_playlist_id == pid
    assert [track.title for track in window.playlist_page.visible_tracks()] == ["Beta"]

    run_scan(qapp, window)
    assert window.selected_playlist_id == pid
    assert window._stack.currentWidget() is window.playlist_page
    assert window.sidebar.current_nav() == "playlist"
    assert window.sidebar._active_playlist == pid
    assert window.sidebar._playlist_buttons[0].isChecked()
    assert [track.title for track in window.playlist_page.visible_tracks()] == ["Beta"]
    assert window.playlist_page.visible_tracks()[0].path == absolute_path(files[1])
    assert normalize_key(files[1]) in window.playlist_page.delegate.lrc_states


# ---------------------------------------------------------- álbuns na pasta
@pytest.fixture
def album_library(qapp, tmp_path):
    """Pasta com dois álbuns: um com artista único e outro com participações."""
    folder = tmp_path / "discografia"
    alfa = folder / "Album Alfa"
    beta = folder / "Album Beta"
    primeira = write_mp3_with_tags(
        alfa / "01 - Primeira.mp3",
        title="Primeira",
        artist="Artista A",
        album="Álbum Alfa",
        track="1/2",
    )
    segunda = write_mp3_with_tags(
        alfa / "02 - Segunda.mp3",
        title="Segunda",
        artist="Artista A",
        album="Álbum Alfa",
        track="2/2",
    )
    unica = write_mp3_with_tags(
        beta / "01 - Única.mp3",
        title="Única",
        artist="Artista B",
        album="Álbum Beta",
        track="1/1",
    )
    parceria = write_mp3_with_tags(
        beta / "02 - Parceria.mp3",
        title="Parceria",
        artist="Artista C",
        album="Álbum Beta",
        track="2/2",
    )
    (alfa / "01 - Primeira.lrc").write_text(SYNCED_LRC, encoding="utf-8")
    return folder, [primeira, segunda, unica, parceria]


def test_folder_album_view_groups_filters_and_resets(make_window, album_library):
    folder, files = album_library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    page = window.library_page

    # A alternância só existe com uma pasta filtrada; sem pasta, nada muda.
    assert page._folder_bar.isHidden() is True
    page.set_view_mode("albums")
    assert page.current_view_mode() == "tracks"

    window._on_folder_selected(folder)
    _app().processEvents()
    assert page._folder_bar.isHidden() is False
    assert page._view_toggle.isHidden() is False
    assert page.current_view_mode() == "tracks"
    assert page._view_stack.currentWidget() is page._tracks_view

    page.set_view_mode("albums")
    _app().processEvents()
    assert page.current_view_mode() == "albums"
    assert page._title.text() == "Álbuns"
    assert page._subtitle.text().startswith("2 álbuns  ·  4 músicas")
    assert page._view_stack.currentWidget() is page.album_grid
    albums = page.albums()
    assert [(a.title, a.artist, a.count) for a in albums] == [
        ("Álbum Alfa", "Artista A", 2),
        ("Álbum Beta", "Vários artistas", 2),
    ]
    assert [track.title for track in albums[0].tracks] == ["Primeira", "Segunda"]
    assert [track.title for track in albums[1].tracks] == ["Única", "Parceria"]
    assert page.album_grid.album_count() == 2
    # A lista de faixas da pasta continua pronta para o modo Faixas.
    assert page.visible_count() == 4

    # A busca filtra os álbuns e as faixas mostradas dentro de cada um.
    page.search_field.setText("segunda")
    assert [(album.title, album.count) for album in page.albums()] == [("Álbum Alfa", 1)]
    assert page.album_grid.album_count() == 1
    page.search_field.setText("inexistente")
    assert page.albums() == []
    assert page.album_grid.album_count() == 0
    page.clear_search()
    assert page.album_grid.album_count() == 2

    # Filtros de letra e favoritas também valem para os álbuns.
    page.set_filter_mode("with")
    assert [(album.title, album.count) for album in page.albums()] == [("Álbum Alfa", 1)]
    page.set_filter_mode("favorites")
    assert page.albums() == []
    page.set_filter_mode("all")
    assert page.album_grid.album_count() == 2

    # Limpar a pasta volta para Faixas e esconde a alternância.
    page._clear_folder_filter()
    _app().processEvents()
    assert page.current_folder_filter() is None
    assert page.current_view_mode() == "tracks"
    assert page._folder_bar.isHidden() is True
    assert page._view_toggle.isHidden() is True
    assert page._view_stack.currentWidget() is page._tracks_view
    assert page.visible_count() == 4


def test_album_detail_playback_favorites_filters_and_back(make_window, album_library):
    folder, files = album_library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    window._on_folder_selected(folder)
    page = window.library_page
    page.set_view_mode("albums")
    _app().processEvents()

    # Clicar no cartão do álbum abre o detalhe.
    grid = page.album_grid
    index = grid.model().index(0, 0)
    assert index.isValid()
    QTest.mouseClick(
        grid.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        grid.visualRect(index).center(),
    )
    _app().processEvents()
    alfa_key = page.current_album_key()
    assert alfa_key == "album:album alfa"
    assert page._view_stack.currentWidget() is page.album_detail
    detail = page.album_detail
    assert detail.album is not None and detail.album.title == "Álbum Alfa"
    assert [track.title for track in detail._model.tracks()] == ["Primeira", "Segunda"]
    assert detail._title_label.text() == "Álbum Alfa"
    assert detail._artist_label.text() == "Artista A"
    assert detail.delegate.lrc_states[normalize_key(files[0])] == "synced"

    # Tocar álbum monta a fila só com as faixas do álbum, na ordem dele.
    detail.play_button.click()
    _app().processEvents()
    assert window.is_playing()
    assert window.current_track.title == "Primeira"
    assert [Path(path).name for path in window.queue.items] == [
        "01 - Primeira.mp3",
        "02 - Segunda.mp3",
    ]
    assert window.queue.count == 2 and window.queue.current_index == 0
    assert detail.delegate.playing_key == normalize_key(files[0])
    assert detail.delegate.playing is True
    assert page.delegate.playing_key == normalize_key(files[0])
    assert page.delegate.playing is True

    # Clicar em outra faixa do álbum mantém o contexto do álbum.
    detail.track_list.playRequested.emit(1)
    _app().processEvents()
    assert window.current_track.title == "Segunda"
    assert window.queue.current_index == 1
    assert [Path(path).name for path in window.queue.items] == [
        "01 - Primeira.mp3",
        "02 - Segunda.mp3",
    ]

    # O menu "Tocar agora" também respeita o álbum aberto.
    segunda_track = window._tracks_by_key[normalize_key(files[1])]
    window._handle_track_context_choice(segunda_track, "play")
    assert window.current_track.title == "Segunda"
    assert window.queue.count == 2
    assert window.queue.current_index == 1

    # Favoritar pelo detalhe sincroniza os dois delegates e o armazenamento.
    detail.track_list.favoriteRequested.emit(1)
    assert store.is_favorite(files[1])
    assert normalize_key(files[1]) in detail.delegate.favorites
    assert normalize_key(files[1]) in page.delegate.favorites
    window.toggle_play()
    assert window.is_playing() is False
    assert detail.delegate.playing is False
    assert page.delegate.playing is False

    # A busca filtra as faixas dentro do álbum; se o álbum sumir, volta à grade.
    page.search_field.setText("segunda")
    _app().processEvents()
    assert [track.title for track in detail._model.tracks()] == ["Segunda"]
    page.search_field.setText("inexistente")
    _app().processEvents()
    assert page.current_album_key() == ""
    assert page._view_stack.currentWidget() is page.album_grid
    assert page.album_grid.album_count() == 0
    page.clear_search()
    _app().processEvents()
    assert page._view_stack.currentWidget() is page.album_grid
    assert page.album_grid.album_count() == 2

    # Abrir e voltar; depois alternar para Faixas encerra o detalhe.
    assert page.open_album(alfa_key) is True
    detail.back_button.click()
    _app().processEvents()
    assert page.current_album_key() == ""
    assert page._view_stack.currentWidget() is page.album_grid
    assert page.open_album(alfa_key) is True
    page._view_tracks_button.click()
    _app().processEvents()
    assert page.current_view_mode() == "tracks"
    assert page._view_stack.currentWidget() is page._tracks_view
    assert page.visible_count() == 4

# ------------------------------------------------------- álbuns da biblioteca
def test_global_albums_nav_groups_whole_library_and_syncs(make_window, tmp_path, album_library):
    folder, files = album_library
    other = tmp_path / "outra_pasta"
    other.mkdir()
    write_mp3_with_tags(
        other / "01 - Extra.mp3",
        title="Extra",
        artist="Artista D",
        album="Álbum Gama",
        track="1/1",
    )
    window, store, player = make_window(folder)
    store.add_folder(str(other))
    run_scan(_app(), window)
    page = window.library_page

    # "Álbuns" fica na barra de navegação, ao lado de Biblioteca, com a contagem total.
    assert list(window.sidebar._nav_buttons) == [
        "now_playing",
        "library",
        "albums",
        "favorites",
    ]
    albums_button = window.sidebar._nav_buttons["albums"]
    assert albums_button._text == "Álbuns"
    assert albums_button._count == "3"
    assert albums_button.isCheckable() is True

    window._on_nav("albums")
    _app().processEvents()
    assert window._stack.currentWidget() is page
    assert window.sidebar.current_nav() == "albums"
    assert albums_button.isChecked() is True
    assert page.current_folder_filter() is None
    assert page.is_global_albums_mode() is True
    assert page.current_view_mode() == "albums"
    assert page._folder_bar.isHidden() is True
    assert page._view_toggle.isHidden() is True
    assert page._chips["all"].isChecked() is True
    assert page._title.text() == "Álbuns"
    assert page._subtitle.text().startswith("3 álbuns  ·  5 músicas")
    assert page._view_stack.currentWidget() is page.album_grid
    assert page.album_grid.album_count() == 3
    assert [(a.title, a.artist, a.count) for a in page.albums()] == [
        ("Álbum Alfa", "Artista A", 2),
        ("Álbum Beta", "Vários artistas", 2),
        ("Álbum Gama", "Artista D", 1),
    ]

    # Busca e filtros valem dentro da visão global e não trocam a seção ativa.
    page.set_filter_mode("with")
    assert page.albums()[0].title == "Álbum Alfa"
    assert [a.title for a in page.albums()] == ["Álbum Alfa"]
    assert page.album_grid.album_count() == 1
    assert window.sidebar.current_nav() == "albums"
    assert page.is_global_albums_mode() is True
    page.search_field.setText("parceria")
    assert [(a.title, a.count) for a in page.albums()] == []
    page.set_filter_mode("all")
    assert [(a.title, a.count) for a in page.albums()] == [("Álbum Beta", 1)]
    page.clear_search()
    assert page.album_grid.album_count() == 3

    # Favoritas pela barra lateral saem dos álbuns e voltam para a lista de faixas.
    window._on_nav("favorites")
    _app().processEvents()
    assert page.is_global_albums_mode() is False
    assert page.current_view_mode() == "tracks"
    assert page._title.text() == "Favoritas"
    assert window.sidebar.current_nav() == "favorites"

    # Biblioteca encerra a visão de álbuns e limpa o filtro.
    window._on_nav("albums")
    window._on_nav("library")
    _app().processEvents()
    assert page.is_global_albums_mode() is False
    assert page.current_view_mode() == "tracks"
    assert page._title.text() == "Biblioteca"
    assert page.visible_count() == 5
    assert window.sidebar.current_nav() == "library"

    # Abrir uma pasta troca para Faixas da pasta; clicar em Álbuns volta à grade global.
    window._on_nav("albums")
    window._on_folder_selected(folder)
    _app().processEvents()
    assert page.current_folder_filter() == folder
    assert page.is_global_albums_mode() is False
    assert page.current_view_mode() == "tracks"
    assert page._folder_bar.isHidden() is False
    assert window.sidebar.current_nav() == "library_folder"
    page.set_view_mode("albums")
    assert [a.title for a in page.albums()] == ["Álbum Alfa", "Álbum Beta"]
    window._on_nav("albums")
    _app().processEvents()
    assert page.current_folder_filter() is None
    assert page.is_global_albums_mode() is True
    assert page.album_grid.album_count() == 3
    assert page._folder_bar.isHidden() is True

    # show_library() (usado por atalhos e ao excluir playlist) também encerra os álbuns.
    window.show_library()
    _app().processEvents()
    assert page.is_global_albums_mode() is False
    assert page.current_view_mode() == "tracks"
    assert window.sidebar.current_nav() == "library"


def test_global_albums_empty_and_scan_keeps_mode(make_window, album_library):
    window, store, player = make_window()
    page = window.library_page
    window._on_nav("albums")
    _app().processEvents()
    assert window.sidebar.current_nav() == "albums"
    assert page.is_global_albums_mode() is True
    assert page._stack.currentWidget() is page._empty
    assert page.album_grid.album_count() == 0

    folder, files = album_library
    store.add_folder(str(folder))
    window.start_scan()
    # A visão de álbuns continua ativa quando a varredura termina.
    window._on_nav("albums")
    deadline = time.time() + 15.0
    while window._scan_thread is not None and time.time() < deadline:
        _app().processEvents()
        time.sleep(0.005)
    _app().processEvents()
    assert page.is_global_albums_mode() is True
    assert page._stack.currentWidget() is page._content
    assert page._view_stack.currentWidget() is page.album_grid
    assert [a.title for a in page.albums()] == ["Álbum Alfa", "Álbum Beta"]
    assert window.sidebar.current_nav() == "albums"
    assert window.sidebar._nav_buttons["albums"]._count == "2"


def test_global_album_detail_playback_filters_and_back(make_window, album_library):
    folder, files = album_library
    window, store, player = make_window(folder)
    run_scan(_app(), window)
    page = window.library_page
    window._on_nav("albums")
    _app().processEvents()

    grid = page.album_grid
    index = grid.model().index(0, 0)
    QTest.mouseClick(
        grid.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        grid.visualRect(index).center(),
    )
    _app().processEvents()
    assert page._view_stack.currentWidget() is page.album_detail
    detail = page.album_detail
    assert detail.album is not None and detail.album.title == "Álbum Alfa"
    assert detail.delegate.lrc_states[normalize_key(files[0])] == "synced"

    # Tocar álbum na visão global cria a fila só com as faixas daquele álbum.
    detail.play_button.click()
    _app().processEvents()
    assert window.current_track.title == "Primeira"
    assert [Path(path).name for path in window.queue.items] == [
        "01 - Primeira.mp3",
        "02 - Segunda.mp3",
    ]
    assert window.queue.current_index == 0
    assert detail.delegate.playing is True
    assert window.sidebar.current_nav() == "albums"

    detail.track_list.favoriteRequested.emit(1)
    assert store.is_favorite(files[1])
    assert normalize_key(files[1]) in detail.delegate.favorites
    assert normalize_key(files[1]) in page.delegate.favorites

    page.search_field.setText("segunda")
    _app().processEvents()
    assert [track.title for track in detail._model.tracks()] == ["Segunda"]
    page.search_field.setText("inexistente")
    _app().processEvents()
    assert page.current_album_key() == ""
    assert page._view_stack.currentWidget() is page.album_grid
    assert page.album_grid.album_count() == 0
    assert page.album_grid._empty_hint.endswith("disponíveis em Biblioteca.")
    page.clear_search()
    _app().processEvents()
    assert page.album_grid.album_count() == 2

    assert page.open_album("album:album beta") is True
    detail.back_button.click()
    _app().processEvents()
    assert page.current_album_key() == ""
    assert page._view_stack.currentWidget() is page.album_grid
    assert page.is_global_albums_mode() is True
