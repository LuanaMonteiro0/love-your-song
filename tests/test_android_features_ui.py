"""Testes de integracao das funcionalidades trazidas do app Android."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from loveyoursong.core.library import Track
from loveyoursong.core.lrc import parse_lrc_text
from loveyoursong.core.store import Store, normalize_key
from loveyoursong.ui.audio_tools_dialog import AudioToolsDialog
from loveyoursong.ui.lyric_poster import POSTER_H, POSTER_W, LyricPosterDialog, render_lyric_poster
from loveyoursong.ui.main_window import MainWindow
from loveyoursong.ui.queue_dialog import QueueDialog
from loveyoursong.ui.sleep_timer_dialog import SleepTimerDialog


class _FakePlayer(QObject):
    positionChanged = Signal(int)
    durationChanged = Signal(int)
    playingChanged = Signal(bool)
    ended = Signal()
    errorOccurred = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._pos = 0
        self._dur = 180_000
        self._playing = False
        self._volume = 85
        self._rate = 1.0
        self._gain = 1.0
        self._fade = 1.0

    def load(self, path) -> None:
        self._pos = 0

    def play(self) -> None:
        self._playing = True
        self.playingChanged.emit(True)

    def pause(self) -> None:
        self._playing = False
        self.playingChanged.emit(False)

    def toggle(self) -> None:
        if self._playing:
            self.pause()
        else:
            self.play()

    def seek(self, ms: int) -> None:
        self._pos = max(0, int(ms))
        self.positionChanged.emit(self._pos)

    def position(self) -> int:
        return self._pos

    def duration(self) -> int:
        return self._dur

    def is_playing(self) -> bool:
        return self._playing

    def set_volume(self, pct: int) -> None:
        self._volume = pct

    def set_playback_rate(self, rate: float) -> None:
        self._rate = rate

    def set_gain_multiplier(self, factor: float) -> None:
        self._gain = factor

    def set_fade_multiplier(self, factor: float) -> None:
        self._fade = factor

    def shutdown(self) -> None:
        self._playing = False


def test_android_features_in_main_window(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    store = Store(tmp_path / "store.json")
    player = _FakePlayer()
    win = MainWindow(store, player=player, autostart=False)

    a = tmp_path / "a.mp3"
    b = tmp_path / "b.mp3"
    c = tmp_path / "c.mp3"
    for f in (a, b, c):
        f.write_bytes(b"fake")

    t1 = Track(path=str(a), title="Alpha", artist="Art1", duration_ms=120_000)
    t2 = Track(path=str(b), title="Beta", artist="Art2", duration_ms=180_000)
    t3 = Track(path=str(c), title="Gamma", artist="Art3", duration_ms=240_000)
    win._tracks = [t1, t2, t3]
    win._tracks_by_key = {normalize_key(t.path): t for t in (t1, t2, t3)}
    win._library_page.set_tracks(win._tracks)

    # Queue play_next
    win.play_path(str(a), context=[str(a), str(b)], autoplay=True)
    assert win.queue.ordered_items() == [str(a), str(b)]
    win.play_next(str(c))
    assert win.queue.ordered_items() == [str(a), str(c), str(b)]

    # History recorded
    assert store.play_count(str(a)) == 1
    assert len(store.recent_keys) == 1

    # Stage mode
    win.show_now_playing()
    win.now_page.set_stage_mode(True, emit=True)
    assert win.now_page.is_stage_mode() is True
    assert not win.sidebar.isVisible()
    assert not win.bar.isVisible()
    win.now_page.set_stage_mode(False, emit=True)
    assert win.now_page.is_stage_mode() is False

    # Sleep timer
    win.start_sleep_timer(15)
    assert win._sleep_deadline_mono is not None
    win._cancel_sleep_timer(notify=False)
    assert win._sleep_deadline_mono is None

    # Handsfree toggle
    win.toggle_hands_free()
    assert store.hands_free is True
    win.toggle_hands_free()
    assert store.hands_free is False

    # Speed
    win._on_speed_changed(1.5)
    assert store.playback_speed == 1.5
    assert player._rate == 1.5

    # Loop A-B
    player.seek(2000)
    win._position_ms = 2000
    win._on_loop_toggle()
    assert win._loop_start_ms == 2000
    player.seek(6000)
    win._position_ms = 6000
    win._on_loop_toggle()
    assert win._loop_end_ms == 6000
    win._on_loop_toggle()
    assert win._loop_start_ms is None and win._loop_end_ms is None

    # Nav Recentes / Mais tocadas
    win._on_nav("recents")
    assert win.library_page.current_collection_mode() == "recents"
    win._on_nav("most_played")
    assert win.library_page.current_collection_mode() == "most_played"
    win._on_nav("library")
    assert win.library_page.current_collection_mode() == "library"

    # Lyric poster rendering + dialogs instantiation (regressão theme.PANEL)
    img = render_lyric_poster("Alpha", "Art1", "Linha 1\nLinha 2", None)
    assert img.width() == POSTER_W
    assert img.height() == POSTER_H

    win._lyrics = parse_lrc_text("[00:01.00]Linha 1\n[00:04.00]Linha 2")
    win.open_queue_dialog()
    assert win._queue_dialog is not None
    assert win._queue_dialog._list.count() == len(win.queue.ordered_items())
    assert win._queue_dialog._list.count() > 0
    win._queue_dialog.close()

    queue_dlg = QueueDialog(win, tracks=[t1, t2], current_path=str(a))
    assert queue_dlg is not None
    audio_dlg = AudioToolsDialog(
        win, speed=1.25, loop_start_ms=None, loop_end_ms=None, replay_gain=False, current_gain_db=None
    )
    assert audio_dlg is not None
    sleep_dlg = SleepTimerDialog(win, status_text="", active=False)
    assert sleep_dlg is not None
    poster_dlg = LyricPosterDialog(t1, win._current_lyric_snippet(), win._provider, win)
    assert poster_dlg is not None
    queue_dlg.close()
    audio_dlg.close()
    sleep_dlg.close()
    poster_dlg.close()

    win.close()
