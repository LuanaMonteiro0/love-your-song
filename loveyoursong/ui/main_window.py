"""Janela principal: orquestra biblioteca, fila, player, letras e preferências."""

from __future__ import annotations

import json
import os
import subprocess
import time
from collections.abc import Iterable
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QTimer, QUrl, Qt
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.albums import group_tracks_by_album
from ..core.appearance import MIN_LAYOUT_HEIGHT, MIN_LAYOUT_WIDTH, sanitize_appearance
from ..core.embedded_lyrics import load_embedded_lyrics
from ..core.library import (
    MetadataFields,
    MetadataWriteError,
    Track,
    find_same_music,
    is_supported_audio,
    read_track,
    write_track_metadata,
)
from ..core.lrc import Lyrics, find_sidecar_lrc, load_lyrics, looks_like_lrc
from ..core.queue import PlayQueue
from ..core.replaygain import read_replaygain, replay_gain_factor
from ..core.store import REPEAT_MODES, Store, absolute_path, normalize_key
from ..core.util import format_time, natural_key
from . import icons, theme
from .appearance_dialog import AppearanceDialog
from .audio import AudioPlayer
from .audio_tools_dialog import AudioToolsDialog
from .window_fit import fitted_size
from .cover import CoverProvider
from .handsfree import set_keep_screen_on
from .library_page import LibraryPage
from .logo import make_app_icon
from .lyric_poster import LyricPosterDialog
from .metadata_dialog import EditMetadataDialog
from .now_playing import NowPlayingPage
from .player_bar import PlayerBar
from .playlist_page import PlaylistNameDialog, PlaylistPage, PlaylistPickerDialog
from .queue_dialog import QueueDialog
from .scanner import LibraryScanThread
from .sidebar import Sidebar
from .sleep_timer_dialog import SleepTimerDialog
from .widgets import Toast

MIN_OFFSET_MS = -30000
MAX_OFFSET_MS = 30000
SEEK_STEP_MS = 5000
RESTART_THRESHOLD_MS = 3000
SAVE_DEBOUNCE_MS = 400


def _lyrics_kind(lyrics: Lyrics | None) -> str:
    if lyrics is None or not lyrics.lines:
        return "none"
    return "synced" if (lyrics.synced and lyrics.timed_count > 0) else "plain"


class MainWindow(QMainWindow):
    def __init__(
        self,
        store: Store,
        *,
        player=None,
        provider: CoverProvider | None = None,
        autostart: bool = True,
        open_paths: Iterable[str | Path] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        theme.configure(store.appearance)
        self._store = store
        self._provider = provider or CoverProvider()
        self._player = player if player is not None else AudioPlayer(self, volume=store.volume)

        # -- estado ---------------------------------------------------------
        self._tracks: list[Track] = []
        self._tracks_by_key: dict[str, Track] = {}
        self._favorites: set[str] = {normalize_key(path) for path in store.favorites}
        self._lrc_states: dict[str, str] = {}
        self._current_track: Track | None = None
        self._lyrics: Lyrics | None = None
        self._lrc_path = ""
        self._can_remove_lyrics = False
        self._offset_ms = 0
        self._duration_ms = 0
        self._position_ms = 0
        self._playing = False
        self._muted = False
        self._filter_mode = "all"
        self._syncing = False
        self._scan_thread: LibraryScanThread | None = None
        self._pending_folder = ""
        self._external_tracks: dict[str, Track] = {}
        self._session_library_keys: set[str] = set()
        self._pending_open_paths: list[str] = [str(path) for path in (open_paths or []) if str(path)]
        self._title_bar_applied = False
        self._last_lrc_dir = ""
        self._selected_playlist_id = ""
        self._replaygain_cache: dict[str, float | None] = {}
        self._loop_start_ms: int | None = None
        self._loop_end_ms: int | None = None
        self._sleep_deadline_mono: float | None = None
        self._sleep_end_of_track = False
        self._queue_dialog: QueueDialog | None = None
        self._audio_dialog: AudioToolsDialog | None = None
        self._recorded_current_play = False

        self._queue = PlayQueue(shuffle=store.shuffle, repeat=store.repeat)

        # -- janela ---------------------------------------------------------
        self.setWindowTitle("Love Your Song")
        self.setWindowIcon(make_app_icon())
        self.setMinimumSize(MIN_LAYOUT_WIDTH, MIN_LAYOUT_HEIGHT)
        initial_size = fitted_size(
            self,
            1320,
            860,
            min_width=MIN_LAYOUT_WIDTH,
            min_height=MIN_LAYOUT_HEIGHT,
        )
        self.resize(initial_size)
        self.setAcceptDrops(True)

        root = QWidget(self)
        root.setObjectName("appRoot")
        self._root = root
        root.setStyleSheet(f"QWidget#appRoot {{ background-color: {theme.BG}; }}")
        self.setCentralWidget(root)
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self._sidebar = Sidebar(root)
        root_layout.addWidget(self._sidebar)

        right = QWidget(root)
        right.setObjectName("rightPane")
        right.setStyleSheet("QWidget#rightPane { background: transparent; }")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self._stack = QStackedWidget(right)
        self._stack.setObjectName("pageStack")
        self._stack.setStyleSheet(f"QStackedWidget#pageStack {{ background-color: {theme.BG}; border: none; }}")
        self._now_page = NowPlayingPage(self._provider, self._stack)
        self._library_page = LibraryPage(self._provider, self._stack)
        self._playlist_page = PlaylistPage(self._provider, self._stack)
        self._stack.addWidget(self._now_page)
        self._stack.addWidget(self._library_page)
        self._stack.addWidget(self._playlist_page)
        right_layout.addWidget(self._stack, 1)

        self._bar = PlayerBar(self._provider, right)
        right_layout.addWidget(self._bar)
        root_layout.addWidget(right, 1)

        self._toast = Toast(self._stack)
        self._stack.installEventFilter(self)

        # -- temporizadores --------------------------------------------------
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(33)
        self._tick_timer.timeout.connect(self._tick)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(SAVE_DEBOUNCE_MS)
        self._save_timer.timeout.connect(self._save_now)

        # -- ligações --------------------------------------------------------
        self._sidebar.navigate.connect(self._on_nav)
        self._sidebar.folderSelected.connect(self._on_folder_selected)
        self._sidebar.folderRemoveRequested.connect(self.remove_folder)
        self._sidebar.addFolderRequested.connect(self.choose_folder)
        self._sidebar.playlistSelected.connect(self.show_playlist)
        self._sidebar.playlistAddRequested.connect(self._on_new_playlist)
        self._sidebar.playlistRenameRequested.connect(self._on_rename_playlist)
        self._sidebar.playlistDeleteRequested.connect(self._on_delete_playlist)
        self._sidebar.settingsRequested.connect(self.open_appearance_settings)
        self._sidebar.exportBackupRequested.connect(self.export_backup)
        self._sidebar.importBackupRequested.connect(self.import_backup)

        self._library_page.playRequested.connect(self._on_library_play)
        self._library_page.playContextRequested.connect(self._on_library_play_context)
        self._library_page.favoriteRequested.connect(self._on_library_favorite)
        self._library_page.contextMenuRequested.connect(self._on_track_context)
        self._library_page.addFolderRequested.connect(self.choose_folder)
        self._library_page.filterChanged.connect(self._on_filter_changed)
        self._library_page.sortModeChanged.connect(self._on_sort_mode_changed)
        self._library_page.folderCleared.connect(self._on_folder_cleared)
        self._library_page.bulkFavoriteRequested.connect(self._on_bulk_favorite)
        self._library_page.bulkPlayNextRequested.connect(self._on_bulk_play_next)
        self._library_page.bulkAddToPlaylistRequested.connect(self._on_bulk_add_to_playlist)

        self._playlist_page.playRequested.connect(self._on_playlist_play)
        self._playlist_page.favoriteRequested.connect(self._on_library_favorite)
        self._playlist_page.trackContextMenuRequested.connect(self._on_playlist_context)
        self._playlist_page.addTracksRequested.connect(self._on_playlist_add_tracks)
        self._playlist_page.renameRequested.connect(
            lambda: self._on_rename_playlist(self._selected_playlist_id)
        )
        self._playlist_page.deleteRequested.connect(
            lambda: self._on_delete_playlist(self._selected_playlist_id)
        )
        self._playlist_page.playAllRequested.connect(self._on_playlist_play_all)

        self._now_page.associateRequested.connect(self.choose_lyrics_file)
        self._now_page.removeLyricsRequested.connect(self.disconnect_lyrics)
        self._now_page.favoriteToggled.connect(self._on_now_favorite)
        self._now_page.addToPlaylistRequested.connect(self._show_add_to_playlist_menu)
        self._now_page.editMetadataRequested.connect(self._on_now_edit_metadata)
        self._now_page.tagsMenuRequested.connect(self._show_now_tags_menu)
        self._now_page.offsetStepRequested.connect(self.step_lyrics_offset)
        self._now_page.lineActivated.connect(self._on_line_activated)
        self._now_page.openLibraryRequested.connect(self.show_library)
        self._now_page.openLocationRequested.connect(self._on_now_open_location)
        self._now_page.copyLocationRequested.connect(self._on_now_copy_location)
        self._now_page.locationMenuRequested.connect(self._show_now_location_menu)
        self._now_page.stageModeToggled.connect(self._on_stage_mode_toggled)
        self._now_page.sleepTimerRequested.connect(self.open_sleep_timer)
        self._now_page.shareLyricRequested.connect(self.open_lyric_poster)
        self._now_page.handsFreeToggled.connect(self.toggle_hands_free)

        self._bar.playPauseRequested.connect(self.toggle_play)
        self._bar.previousRequested.connect(self.previous_track)
        self._bar.nextRequested.connect(lambda: self.next_track(manual=True))
        self._bar.shuffleToggled.connect(self.toggle_shuffle)
        self._bar.repeatRequested.connect(self.cycle_repeat)
        self._bar.seekRequested.connect(self._on_seek_requested)
        self._bar.volumeChanged.connect(self._on_volume_changed)
        self._bar.muteToggled.connect(self.toggle_mute)
        self._bar.favoriteToggled.connect(self._on_bar_favorite)
        self._bar.lyricsRequested.connect(self._on_lyrics_requested)
        self._bar.nowPlayingRequested.connect(self.show_now_playing)
        self._bar.queueRequested.connect(self.open_queue_dialog)
        self._bar.audioToolsRequested.connect(self.open_audio_tools)

        self._player.positionChanged.connect(self._on_position_changed)
        self._player.durationChanged.connect(self._on_duration_changed)
        self._player.playingChanged.connect(self._on_playing_changed)
        self._player.ended.connect(self._on_ended)
        self._player.errorOccurred.connect(self._on_player_error)

        # -- estado inicial dos controles -------------------------------------
        self._queue.set_shuffle(store.shuffle)
        self._queue.set_repeat(store.repeat)
        self._bar.set_shuffle(self._queue.shuffle)
        self._bar.set_repeat(self._queue.repeat)
        self._player.set_volume(store.volume)
        if hasattr(self._player, "set_playback_rate"):
            self._player.set_playback_rate(store.playback_speed)
        self._bar.set_volume(store.volume)
        self._bar.set_muted(False)
        self._now_page.set_hands_free(store.hands_free)
        if store.hands_free:
            set_keep_screen_on(True)
        self._library_page.set_sort_mode(store.sort_mode)
        self._library_page.set_history(store.recent_keys, store.play_counts)
        self._apply_playing(False)

        self._show_library_page()
        self._sidebar.set_active_nav("library")
        self._refresh_library_tags()
        self._refresh_sidebar()

        if autostart:
            QTimer.singleShot(0, self._startup)

    # ------------------------------------------------------------------ API
    @property
    def player(self):
        return self._player

    @property
    def queue(self) -> PlayQueue:
        return self._queue

    @property
    def now_page(self) -> NowPlayingPage:
        return self._now_page

    @property
    def library_page(self) -> LibraryPage:
        return self._library_page

    @property
    def playlist_page(self) -> PlaylistPage:
        return self._playlist_page

    @property
    def selected_playlist_id(self) -> str:
        return self._selected_playlist_id

    @property
    def sidebar(self) -> Sidebar:
        return self._sidebar

    @property
    def bar(self) -> PlayerBar:
        return self._bar

    @property
    def toast(self) -> Toast:
        return self._toast

    @property
    def tracks(self) -> list[Track]:
        return list(self._tracks)

    @property
    def current_track(self) -> Track | None:
        return self._current_track

    @property
    def lrc_states(self) -> dict[str, str]:
        return dict(self._lrc_states)

    @property
    def favorites(self) -> set[str]:
        return set(self._favorites)

    def current_lyrics(self) -> Lyrics | None:
        return self._lyrics

    def current_lrc_path(self) -> str:
        return self._lrc_path

    def is_playing(self) -> bool:
        return self._playing

    def lyrics_offset_ms(self) -> int:
        return self._offset_ms

    # ------------------------------------------------------- aparência
    def apply_appearance(self, settings: dict, *, persist: bool = True) -> dict:
        """Aplica e persiste a aparência; letras/menus/acento mudam na hora."""
        normalized = theme.configure(settings)
        self._store.set_appearance(normalized)
        if persist:
            self._save_now()
        self._root.setStyleSheet(f"QWidget#appRoot {{ background-color: {theme.BG}; }}")
        self._stack.setStyleSheet(f"QStackedWidget#pageStack {{ background-color: {theme.BG}; border: none; }}")
        self._now_page.apply_appearance(normalized)
        self._library_page.apply_appearance()
        self._playlist_page.apply_appearance()
        self._sidebar.apply_appearance()
        self._bar.apply_appearance()
        from PySide6.QtWidgets import QApplication

        for widget in QApplication.allWidgets():
            try:
                widget.update()
            except RuntimeError:
                pass
        return self._store.appearance

    def open_appearance_settings(self, section: str | None = None) -> None:
        old_scale = int(self._store.appearance.get("ui_scale", 0) or 0)
        dialog = AppearanceDialog(self, self._store.appearance)
        if hasattr(dialog, "set_tags"):
            dialog.set_tags(self._store.tags)
        if section and hasattr(dialog, "select_section"):
            dialog.select_section(section)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if hasattr(dialog, "tags"):
            self.apply_tags(dialog.tags())
        normalized = self.apply_appearance(dialog.settings())
        new_scale = int(normalized.get("ui_scale", 0) or 0)
        if new_scale != old_scale:
            self._offer_restart_for_scale()

    # ------------------------------------------------------------------ tags
    def _track_tag_items(self, path: str | Path) -> list[tuple[str, str]]:
        tag_ids = set(self._store.tags_for(path))
        if not tag_ids:
            return []
        return [
            (item["name"], item.get("color", ""))
            for item in self._store.tags
            if item["id"] in tag_ids
        ]

    def _refresh_now_playing_tags(self) -> None:
        if self._current_track is None:
            self._now_page.set_tags([])
            return
        self._now_page.set_tags(self._track_tag_items(self._current_track.path))

    def _refresh_library_tags(self) -> None:
        self._library_page.set_tags(self._store.tags)
        self._library_page.set_track_tags(self._store.track_tags_map())
        self._refresh_now_playing_tags()

    def apply_tags(self, tags: list[dict]) -> None:
        self._store.replace_tags(tags)
        self._store.save()
        self._refresh_library_tags()

    def create_tag(self, name: str, color: str = "") -> dict | None:
        tag = self._store.create_tag(name, color=color)
        if tag is None:
            return None
        self._store.save()
        self._refresh_library_tags()
        return tag

    def set_tag_color(self, tag_id: str, color: str) -> bool:
        if not self._store.set_tag_color(tag_id, color):
            return False
        self._store.save()
        self._refresh_library_tags()
        return True

    def delete_tag(self, tag_id: str) -> bool:
        if not self._store.delete_tag(tag_id):
            return False
        self._store.save()
        self._refresh_library_tags()
        return True

    def set_track_tag(self, path: str | Path, tag_id: str, enabled: bool) -> bool:
        tag = self._store.get_tag(tag_id)
        if tag is None:
            return False
        active = self._store.set_track_tag(path, tag_id, enabled)
        self._store.save()
        self._refresh_library_tags()
        track = self._lookup_track(path)
        title = track.title if track is not None else Path(path).stem
        if active:
            self._toast.show_message(f'Tag “{tag["name"]}” adicionada a “{title}”.', "success", 2200)
        else:
            self._toast.show_message(f'Tag “{tag["name"]}” removida de “{title}”.', "info", 2200)
        return active

    def toggle_track_tag(self, path: str | Path, tag_id: str) -> bool:
        return self.set_track_tag(path, tag_id, not self._store.has_tag(path, tag_id))

    def _offer_restart_for_scale(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("Reiniciar para aplicar a escala")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText("A escala da interface foi salva.")
        box.setInformativeText(
            "Ela será aplicada quando o Love Your Song for reiniciado. Deseja reiniciar agora?"
        )
        restart_button = box.addButton("Reiniciar agora", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Depois", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is restart_button:
            self.restart_application()

    def restart_application(self) -> bool:
        import sys

        from PySide6.QtWidgets import QApplication

        self._save_now()
        try:
            env = dict(os.environ)
            # Limpa variáveis do PyInstaller e da escala antiga para o novo
            # processo não herdar o diretório temporário _MEI... do processo pai.
            for key in list(env):
                if key == "_MEIPASS2" or key.startswith("_PYI_") or key == "QT_SCALE_FACTOR":
                    env.pop(key, None)
            if getattr(sys, "frozen", False):
                env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
                command = [sys.executable]
                working_dir = str(Path(sys.executable).parent)
            else:
                command = [sys.executable, "-m", "loveyoursong"]
                working_dir = str(Path(__file__).resolve().parents[1])
            creationflags = 0
            if sys.platform == "win32":
                creationflags = (
                    getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
                )
            subprocess.Popen(
                command,
                cwd=working_dir,
                env=env,
                close_fds=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            started = True
        except Exception:
            started = False
        if started:
            app = QApplication.instance()
            if app is not None:
                app.quit()
        else:
            QMessageBox.information(
                self,
                "Reiniciar o aplicativo",
                "Feche e abra o Love Your Song novamente para aplicar a escala da interface.",
            )
        return bool(started)

    # -------------------------------------------------------- inicialização
    def _preload_cached_library(self) -> None:
        """Usa o cache da varredura para reconhecer músicas já conhecidas antes da varredura."""
        folders = [normalize_key(folder) for folder in self._store.folders]
        if not folders:
            return
        tracks: list[Track] = []
        seen: set[str] = set()
        for raw_key, data in self._store.scan_cache.items():
            if not isinstance(data, dict):
                continue
            key = normalize_key(raw_key)
            if key in seen:
                continue
            under = False
            for folder_key in folders:
                try:
                    if os.path.commonpath([key, folder_key]) == folder_key:
                        under = True
                        break
                except ValueError:
                    continue
            if not under:
                continue
            try:
                track = Track.from_dict(data)
            except Exception:
                continue
            if not os.path.isfile(track.path):
                continue
            seen.add(key)
            tracks.append(track)
        if not tracks:
            return
        tracks.sort(key=lambda track: natural_key(track.title or Path(track.path).stem))
        self._tracks = tracks
        self._tracks_by_key = {normalize_key(track.path): track for track in tracks}

    def _startup(self) -> None:
        pending = list(self._pending_open_paths)
        self._pending_open_paths = []
        if self._store.folders:
            self._preload_cached_library()
            if self._tracks:
                # Mostra na hora o que já está no cache; a varredura confere e
                # acrescenta as músicas novas em segundo plano.
                self._library_page.set_tracks(self._tracks)
                self._library_page.set_favorite_keys(self._favorites)
                self._library_page.set_lrc_states(self._lrc_states)
        self._refresh_sidebar()
        if pending:
            self.handle_open_paths(pending)
            if self._store.folders and self._scan_thread is None:
                self.start_scan()
            elif not self._store.folders:
                self._library_page.set_loading(False)
        elif self._store.folders:
            self.start_scan()
        else:
            self._library_page.set_loading(False)

    # ------------------------------------------------------------- varredura
    def start_scan(self) -> None:
        previous = self._scan_thread
        if previous is not None and previous.isRunning():
            previous.requestInterruption()
            previous.wait(8000)
        self._scan_thread = None

        self._library_page.set_loading(True)
        thread = LibraryScanThread(
            self._store.folders,
            dict(self._store.scan_cache),
            dict(self._store.lrc_map),
            self,
        )
        thread.progressed.connect(self._on_scan_progress)
        thread.finished_result.connect(self._on_scan_finished)
        thread.failed.connect(self._on_scan_failed)
        thread.finished.connect(thread.deleteLater)
        self._scan_thread = thread
        thread.start()

    def _on_scan_progress(self, done: int, total: int) -> None:
        self._library_page.set_scan_progress(done, total)

    def _on_scan_finished(self, payload: object) -> None:
        sender = self.sender()
        if sender is not None and self._scan_thread is not None and sender is not self._scan_thread:
            return  # resultado atrasado de uma varredura antiga
        if self._scan_thread is not None and (sender is None or sender is self._scan_thread):
            self._scan_thread = None

        if not isinstance(payload, dict) or "scan" not in payload:
            return
        scan = payload["scan"]
        lrc_files = payload.get("lrc_files") or {}

        old_lrc_states = self._lrc_states
        scanned_tracks = list(scan.tracks)
        scanned_keys = {normalize_key(track.path) for track in scanned_tracks}
        kept_external = {
            key: track for key, track in self._external_tracks.items() if key not in scanned_keys
        }
        self._external_tracks = kept_external
        self._session_library_keys = {
            key for key in self._session_library_keys if key in kept_external
        }
        # Faixas abertas fora da biblioteca (Abrir com) ficam só na fila, sem
        # duplicar a biblioteca; as arrastadas para a janela continuam visíveis
        # nesta sessão, como antes.
        session_extra = [
            kept_external[key] for key in self._session_library_keys if key in kept_external
        ]
        self._tracks = scanned_tracks + session_extra
        self._tracks.sort(key=lambda track: natural_key(track.title or Path(track.path).stem))
        self._tracks_by_key = {normalize_key(track.path): track for track in self._tracks}
        self._lrc_states = {
            key: info["state"]
            for key, info in lrc_files.items()
            if isinstance(info, dict) and info.get("state") in ("synced", "plain")
        }
        for key in self._session_library_keys:
            if key in old_lrc_states:
                self._lrc_states[key] = old_lrc_states[key]
        self._store.set_scan_cache(scan.cache)

        self._library_page.set_loading(False)
        self._library_page.set_tracks(self._tracks)
        self._library_page.set_favorite_keys(self._favorites)
        self._library_page.set_lrc_states(self._lrc_states)
        self._refresh_library_tags()
        self._refresh_sidebar()
        self._apply_playing(self._playing)
        self._reconcile_current_with_library()
        self._refresh_playlist_page()
        self._schedule_save()

        pending = self._pending_folder
        self._pending_folder = ""
        if pending:
            count = self._count_under(pending)
            name = Path(pending).name or pending
            if count == 0:
                self._toast.show_message(
                    f'Nenhuma música encontrada em "{name}".', "info", 3800
                )
            else:
                self._toast.show_message(
                    f"{count} música{'s' if count != 1 else ''} adicionada{'s' if count != 1 else ''} à biblioteca."
                    if count != 1
                    else "1 música adicionada à biblioteca.",
                    "success",
                    3000,
                )
        elif scan.read_count > 0 and (scan.reused_count > 0 or scan.missing_files > 0):
            self._toast.show_message(f"Biblioteca atualizada: {len(self._tracks)} músicas.", "success", 2400)

        # Restaura a última música ouvida, sem começar a tocar.
        if self._current_track is None and self._store.last_track:
            last_key = normalize_key(self._store.last_track)
            track = self._tracks_by_key.get(last_key)
            if track is not None:
                index = self._tracks.index(track)
                self._queue = PlayQueue(
                    [item.path for item in self._tracks],
                    start_index=index,
                    shuffle=self._queue.shuffle,
                    repeat=self._queue.repeat,
                )
                self._play_track(track, autoplay=False)

    def _on_scan_failed(self, message: str) -> None:
        sender = self.sender()
        if sender is not None and self._scan_thread is not None and sender is not self._scan_thread:
            return
        self._scan_thread = None
        self._library_page.set_loading(False)
        self._toast.show_message(f"Não foi possível analisar a biblioteca: {message}", "error", 4400)

    # ---------------------------------------------------------------- pastas
    def choose_folder(self) -> None:
        start_dir = self._store.folders[-1] if self._store.folders else str(Path.home())
        folder = QFileDialog.getExistingDirectory(
            self,
            "Escolher pasta de músicas",
            start_dir,
            QFileDialog.Option.ShowDirsOnly,
        )
        if folder:
            self.add_folder(folder)

    def add_folder(self, path: str | Path) -> bool:
        if not path:
            return False
        candidate = absolute_path(path)
        if not os.path.isdir(candidate):
            self._toast.show_message("Pasta não encontrada.", "error")
            return False
        added = self._store.add_folder(candidate)
        if not added:
            self._toast.show_message("Essa pasta já está na biblioteca.", "info", 2600)
            return False
        self._store.save()
        self._pending_folder = candidate
        self._syncing = True
        try:
            self._library_page.set_filter_mode("all")
            self._library_page.set_folder_filter(None)
        finally:
            self._syncing = False
        self._filter_mode = "all"
        self._sidebar.set_active_folder(None)
        self.show_library()
        self._refresh_sidebar()
        self.start_scan()
        return True

    # ------------------------------------------------------------- abrir com
    def _registered_folder_for(self, path: str | Path) -> str | None:
        key = normalize_key(path)
        for folder in self._store.folders:
            folder_key = normalize_key(folder)
            if key == folder_key:
                return folder
            try:
                if os.path.commonpath([key, folder_key]) == folder_key:
                    return folder
            except ValueError:
                continue
        return None

    def open_folder(self, path: str | Path) -> bool:
        """Reconhece uma pasta aberta pelo Explorer/linha de comando na barra lateral."""
        if not path:
            return False
        candidate = absolute_path(path)
        if not os.path.isdir(candidate):
            self._toast.show_message("Pasta não encontrada.", "error")
            return False
        existing = self._registered_folder_for(candidate)
        if existing is not None:
            self._on_folder_selected(existing)
            self._refresh_sidebar()
            return True
        if not self.add_folder(candidate):
            return False
        self._on_folder_selected(candidate)
        self._refresh_sidebar()
        return True

    def _resolve_open_track(self, path: str | Path) -> Track | None:
        """Resolve um arquivo aberto para a faixa da biblioteca equivalente, se existir."""
        key = normalize_key(path)
        known = self._tracks_by_key.get(key)
        if known is not None:
            return known
        external = self._external_tracks.get(key)
        if external is None:
            candidate = absolute_path(path)
            if not (os.path.isfile(candidate) and is_supported_audio(candidate)):
                return None
            external = read_track(candidate)
        match = find_same_music(external, self._tracks)
        if match is not None:
            self._external_tracks.pop(key, None)
            return match
        self._external_tracks[key] = external
        return external

    def _sibling_tracks(self, folder: str | Path) -> list[Track]:
        """Músicas de áudio diretamente na pasta, em ordem natural dos arquivos."""
        try:
            entries = sorted(
                (
                    entry
                    for entry in Path(folder).iterdir()
                    if entry.is_file() and is_supported_audio(entry)
                ),
                key=lambda entry: natural_key(entry.name),
            )
        except OSError:
            return []
        tracks: list[Track] = []
        seen: set[str] = set()
        for entry in entries:
            track = self._resolve_open_track(entry)
            if track is None:
                continue
            key = normalize_key(track.path)
            if key in seen:
                continue
            seen.add(key)
            tracks.append(track)
        return tracks

    def open_audio_files(self, paths: Iterable[str | Path] | str | Path) -> bool:
        """Abre um arquivo (ou arquivos) e monta a fila com as músicas irmãs da pasta."""
        if isinstance(paths, (str, Path)):
            raw_paths: list[str | Path] = [paths]
        else:
            raw_paths = list(paths)
        files: list[str] = []
        seen: set[str] = set()
        for raw in raw_paths:
            if not raw:
                continue
            candidate = absolute_path(raw)
            key = normalize_key(candidate)
            if key in seen:
                continue
            if os.path.isfile(candidate) and is_supported_audio(candidate):
                seen.add(key)
                files.append(candidate)
        if not files:
            return False

        target = files[0]
        target_folder = normalize_key(Path(target).parent)
        same_folder = all(
            normalize_key(Path(item).parent) == target_folder for item in files
        )
        if same_folder:
            queue_tracks = self._sibling_tracks(Path(target).parent)
        else:
            queue_tracks = []
            for item in files:
                track = self._resolve_open_track(item)
                if track is not None:
                    queue_tracks.append(track)

        target_track = self._resolve_open_track(target)
        if target_track is None:
            return False
        target_key = normalize_key(target_track.path)
        if target_key not in {normalize_key(track.path) for track in queue_tracks}:
            queue_tracks.insert(0, target_track)

        queue_paths = [track.path for track in queue_tracks]
        start_index = next(
            (
                index
                for index, track in enumerate(queue_tracks)
                if normalize_key(track.path) == target_key
            ),
            0,
        )
        self._queue = PlayQueue(
            queue_paths,
            start_index=start_index,
            shuffle=self._queue.shuffle,
            repeat=self._queue.repeat,
        )
        self._play_track(target_track, autoplay=True)
        self.show_now_playing()
        return True

    def handle_open_paths(self, paths: Iterable[str | Path]) -> None:
        """Trata caminhos recebidos do Explorer, de "Abrir com" ou da linha de comando."""
        folders: list[str] = []
        audio_files: list[str] = []
        lrc_files: list[str] = []
        missing: list[str] = []
        unsupported: list[str] = []
        for raw in paths or []:
            if raw is None:
                continue
            text = str(raw).strip()
            if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
                text = text[1:-1]
            if not text:
                continue
            candidate = absolute_path(text)
            if os.path.isdir(candidate):
                folders.append(candidate)
            elif os.path.isfile(candidate):
                if is_supported_audio(candidate):
                    audio_files.append(candidate)
                elif looks_like_lrc(candidate):
                    lrc_files.append(candidate)
                else:
                    unsupported.append(candidate)
            else:
                missing.append(text)

        for folder in folders:
            self.open_folder(folder)
        if audio_files:
            if len(audio_files) > 1:
                self.open_multiple_audio_files(audio_files[:60])
            else:
                self.open_audio_files(audio_files)
        for lrc_path in lrc_files:
            self._open_lrc_file(lrc_path)
        if not folders and not audio_files and not lrc_files:
            if missing:
                name = Path(missing[0]).name or missing[0]
                self._toast.show_message(f'Arquivo ou pasta não encontrado: "{name}".', "error", 3600)
            elif unsupported:
                name = Path(unsupported[0]).name or unsupported[0]
                self._toast.show_message(
                    f'Formato de áudio não suportado: "{name}".', "error", 3600
                )

    def open_multiple_audio_files(self, paths: list[str]) -> None:
        """Abre vários áudios numa única fila, preferindo versões da biblioteca."""
        resolved: list[Track] = []
        seen: set[str] = set()
        for raw in paths:
            track = self._resolve_open_track(raw)
            if track is None:
                continue
            key = normalize_key(track.path)
            if key in seen:
                continue
            seen.add(key)
            resolved.append(track)
        if not resolved:
            return
        self._queue = PlayQueue(
            [t.path for t in resolved],
            start_index=0,
            shuffle=self._queue.shuffle,
            repeat=self._queue.repeat,
        )
        self._play_track(resolved[0], autoplay=True)
        self.show_now_playing()
        self._refresh_queue_dialog()

    def _open_lrc_file(self, lrc_path: str) -> None:
        """Associa um .lrc aberto pelo Explorer à música de mesmo nome ou à música atual."""
        stem_key = normalize_key(Path(lrc_path).stem)
        target: Track | None = None
        for track in self._tracks:
            if normalize_key(Path(track.path).stem) == stem_key:
                target = track
                break
        if target is None:
            target = self._current_track
        if target is None:
            self._toast.show_message(
                "Abra ou toque uma música para associar este arquivo .lrc.", "info", 3200
            )
            return
        self._store.set_lrc(target.path, lrc_path)
        self._store.save()
        if self._current_track is not None and normalize_key(self._current_track.path) == normalize_key(target.path):
            self._lyrics, self._lrc_path, self._can_remove_lyrics = self._load_lyrics_for(target)
            kind = _lyrics_kind(self._lyrics)
            self._now_page.set_lyrics(
                self._lyrics, offset_ms=self._offset_ms, can_remove=self._can_remove_lyrics and kind != "none"
            )
            self._bar.set_lyrics_state(kind)
        self._toast.show_message(
            f'Letra "{Path(lrc_path).name}" associada a "{target.title}".', "success", 3200
        )

    def handle_open_request(self, paths: list[str] | None = None) -> None:
        if paths:
            self.handle_open_paths(paths)
        self._bring_to_front()

    def _bring_to_front(self) -> None:
        state = self.windowState()
        if state & Qt.WindowState.WindowMinimized:
            self.setWindowState(state & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def remove_folder(self, path: str | Path) -> bool:
        if not path:
            return False
        candidate = absolute_path(path)
        if not self._store.remove_folder(candidate):
            return False
        self._store.save()
        if self._library_page.current_folder_filter() == candidate:
            self._syncing = True
            try:
                self._library_page.set_folder_filter(None)
            finally:
                self._syncing = False
            self._sidebar.set_active_folder(None)
            if self._selected_playlist_id:
                self._sidebar.set_active_nav("playlist")
                self._sidebar.set_active_playlist(self._selected_playlist_id)
            else:
                self._sidebar.set_active_nav("favorites" if self._filter_mode == "favorites" else "library")
        name = Path(candidate).name or candidate
        self._toast.show_message(
            f'Pasta "{name}" removida da biblioteca. Os arquivos continuam no disco.', "info", 3800
        )
        self.start_scan()
        return True

    def _count_under(self, folder: str) -> int:
        try:
            root = os.path.normcase(os.path.abspath(folder))
        except (OSError, ValueError):
            return 0
        total = 0
        for track in self._tracks:
            try:
                if os.path.commonpath([os.path.normcase(os.path.abspath(track.path)), root]) == root:
                    total += 1
            except ValueError:
                continue
        return total

    def _refresh_sidebar(self) -> None:
        library_count = len(self._tracks)
        favorites_count = sum(1 for key in self._favorites if key in self._tracks_by_key)
        album_count = len(group_tracks_by_album(self._tracks))
        recents_count = sum(1 for key in self._store.recent_keys if key in self._tracks_by_key)
        most_played_count = sum(
            1 for key, count in self._store.play_counts.items() if count > 0 and key in self._tracks_by_key
        )
        self._sidebar.set_counts(
            library_count,
            favorites_count,
            album_count,
            recents_count=recents_count,
            most_played_count=most_played_count,
        )
        folders = [(folder, self._count_under(folder)) for folder in self._store.folders]
        self._sidebar.set_folders(folders)
        playlists = [
            (playlist["id"], playlist["name"], len(playlist["tracks"]))
            for playlist in self._store.playlists
        ]
        self._sidebar.set_playlists(playlists)
        valid_ids = {playlist_id for playlist_id, _, _ in playlists}
        if self._selected_playlist_id and self._selected_playlist_id not in valid_ids:
            self._selected_playlist_id = ""
        if self._selected_playlist_id:
            self._sidebar.set_active_playlist(self._selected_playlist_id)
        else:
            self._sidebar.set_active_folder(self._library_page.current_folder_filter())

    # ------------------------------------------------------------ navegação
    def _show_library_page(self) -> None:
        self._stack.setCurrentWidget(self._library_page)

    def _clear_playlist_selection(self) -> None:
        if self._selected_playlist_id or self._sidebar._active_playlist:
            self._selected_playlist_id = ""
            self._sidebar.set_active_playlist(None)

    def show_library(self) -> None:
        self._clear_playlist_selection()
        self._show_library_page()
        if self._library_page.is_global_albums_mode():
            self._library_page.set_global_albums_mode(False)
        if not self._syncing:
            self._sidebar.set_active_nav("favorites" if self._filter_mode == "favorites" else "library")

    def show_now_playing(self) -> None:
        self._clear_playlist_selection()
        self._stack.setCurrentWidget(self._now_page)
        self._sidebar.set_active_nav("now_playing")

    def _sync_nav_to_filter(self) -> None:
        if self._library_page.is_global_albums_mode():
            key = "albums"
        else:
            key = "favorites" if self._filter_mode == "favorites" else "library"
        self._sidebar.set_active_nav(key)

    def _on_nav(self, key: str) -> None:
        self._clear_playlist_selection()
        if key == "now_playing":
            self.show_now_playing()
        elif key == "library":
            self._show_library_page()
            self._syncing = True
            try:
                self._library_page.set_collection_mode("library")
                self._library_page.set_filter_mode("all")
                self._library_page.set_folder_filter(None)
                self._library_page.set_global_albums_mode(False)
            finally:
                self._syncing = False
            self._filter_mode = "all"
            self._sidebar.set_active_folder(None)
            self._sidebar.set_active_nav("library")
        elif key == "albums":
            self._show_library_page()
            self._syncing = True
            try:
                self._library_page.set_filter_mode("all")
                self._library_page.set_global_albums_mode(True)
            finally:
                self._syncing = False
            self._filter_mode = "all"
            self._sidebar.set_active_folder(None)
            self._sidebar.set_active_nav("albums")
        elif key == "favorites":
            self._show_library_page()
            self._syncing = True
            try:
                self._library_page.set_collection_mode("library")
                self._library_page.set_filter_mode("favorites")
                self._library_page.set_folder_filter(None)
                self._library_page.set_global_albums_mode(False)
            finally:
                self._syncing = False
            self._filter_mode = "favorites"
            self._sidebar.set_active_folder(None)
            self._sidebar.set_active_nav("favorites")
        elif key == "recents":
            self._show_library_page()
            self._syncing = True
            try:
                self._library_page.set_filter_mode("all")
                self._library_page.set_collection_mode("recents")
                self._library_page.set_history(self._store.recent_keys, self._store.play_counts)
            finally:
                self._syncing = False
            self._filter_mode = "all"
            self._sidebar.set_active_folder(None)
            self._sidebar.set_active_nav("recents")
        elif key == "most_played":
            self._show_library_page()
            self._syncing = True
            try:
                self._library_page.set_filter_mode("all")
                self._library_page.set_collection_mode("most_played")
                self._library_page.set_history(self._store.recent_keys, self._store.play_counts)
            finally:
                self._syncing = False
            self._filter_mode = "all"
            self._sidebar.set_active_folder(None)
            self._sidebar.set_active_nav("most_played")

    def _on_filter_changed(self, mode: str) -> None:
        self._filter_mode = mode
        if self._syncing:
            return
        self._sync_nav_to_filter()

    def _on_folder_selected(self, folder: str) -> None:
        self._clear_playlist_selection()
        if folder:
            self._syncing = True
            try:
                self._library_page.set_folder_filter(folder)
            finally:
                self._syncing = False
            self._show_library_page()
            self._sidebar.set_active_nav("library_folder")
            self._sidebar.set_active_folder(folder)
        else:
            self._syncing = True
            try:
                self._library_page.set_folder_filter(None)
            finally:
                self._syncing = False
            self._sidebar.set_active_folder(None)
            self._sync_nav_to_filter()

    def _on_folder_cleared(self) -> None:
        self._sidebar.set_active_folder(None)
        if self._syncing:
            return
        self._sync_nav_to_filter()

    # ------------------------------------------------------------- playlists
    def _resolve_playlist_entry(self, path: str | Path) -> Track | None:
        """Resolve uma entrada de playlist sem remover faixas externas da fila atual."""
        key = normalize_key(path)
        known = self._tracks_by_key.get(key)
        if known is not None:
            return known
        external = self._external_tracks.get(key)
        if external is not None and not os.path.isfile(external.path):
            external = None
        if external is None:
            candidate = absolute_path(path)
            if not (os.path.isfile(candidate) and is_supported_audio(candidate)):
                return None
            try:
                external = read_track(candidate)
            except Exception:
                return None
        match = find_same_music(external, self._tracks)
        if match is not None:
            return match
        self._external_tracks[key] = external
        return external

    def _playlist_tracks(self, playlist: dict) -> list[Track]:
        tracks: list[Track] = []
        seen: set[str] = set()
        for raw in playlist.get("tracks", []):
            if not isinstance(raw, str) or not raw.strip():
                continue
            track = self._resolve_playlist_entry(raw)
            if track is None:
                continue
            key = normalize_key(track.path)
            if key in seen:
                continue
            seen.add(key)
            tracks.append(track)
        return tracks

    def _stored_playlist_path(self, playlist: dict, path: str | Path) -> str | None:
        target = normalize_key(path)
        raw_tracks = [str(item) for item in playlist.get("tracks", []) if isinstance(item, str)]
        for raw in raw_tracks:
            if normalize_key(raw) == target:
                return raw
        for raw in raw_tracks:
            resolved = self._resolve_playlist_entry(raw)
            if resolved is not None and normalize_key(resolved.path) == target:
                return raw
        return None

    def _refresh_playlist_page(self, *, keep_scroll: bool = False) -> None:
        playlist = (
            self._store.get_playlist(self._selected_playlist_id)
            if self._selected_playlist_id
            else None
        )
        if playlist is None:
            self._playlist_page.set_playlist(None, [])
            return
        tracks = self._playlist_tracks(playlist)
        self._playlist_page.set_playlist(playlist, tracks, keep_scroll=keep_scroll)
        self._playlist_page.set_favorite_keys(self._favorites)
        self._playlist_page.set_lrc_states(self._lrc_states)
        if self._current_track is not None:
            self._playlist_page.set_active_track(self._current_track.path, self._playing)
        else:
            self._playlist_page.set_active_track(None, False)

    def show_playlist(self, playlist_id: str) -> bool:
        playlist = self._store.get_playlist(playlist_id)
        if playlist is None:
            self._toast.show_message("Playlist não encontrada.", "error", 2800)
            return False
        self._selected_playlist_id = playlist_id
        self._sidebar.set_active_nav("playlist")
        self._sidebar.set_active_playlist(playlist_id)
        self._refresh_playlist_page()
        self._stack.setCurrentWidget(self._playlist_page)
        self._playlist_page.scroll_to_top()
        return True

    def _prompt_playlist_name(
        self,
        *,
        title: str,
        confirm_text: str,
        initial: str = "",
        ignore_id: str = "",
    ) -> str | None:
        ignore_name = ""
        if ignore_id:
            current = self._store.get_playlist(ignore_id)
            if current is None:
                return None
            ignore_name = current["name"]
        dialog = PlaylistNameDialog(
            self,
            title=title,
            initial=initial,
            confirm_text=confirm_text,
            existing_names=[playlist["name"] for playlist in self._store.playlists],
            ignore_name=ignore_name,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            return dialog.name()
        return None

    def create_playlist(self, name: str, *, show: bool = False) -> dict | None:
        if not isinstance(name, str) or not name.strip():
            self._toast.show_message("Digite um nome para a playlist.", "error", 2800)
            return None
        playlist = self._store.create_playlist(name)
        if playlist is None:
            self._toast.show_message("Já existe uma playlist com esse nome.", "error", 2800)
            return None
        self._store.save()
        self._refresh_sidebar()
        if show:
            self.show_playlist(playlist["id"])
            self._toast.show_message(
                f'Playlist “{playlist["name"]}” criada. Adicione músicas para começar.', "success", 3200
            )
        else:
            self._toast.show_message(f'Playlist “{playlist["name"]}” criada.', "success", 2400)
        return playlist

    def _on_new_playlist(self) -> None:
        name = self._prompt_playlist_name(
            title="Nova playlist", confirm_text="Criar playlist"
        )
        if name:
            self.create_playlist(name, show=True)

    def rename_playlist(self, playlist_id: str, name: str) -> bool:
        playlist = self._store.get_playlist(playlist_id)
        if playlist is None:
            self._toast.show_message("Playlist não encontrada.", "error", 2800)
            return False
        if not isinstance(name, str) or not name.strip():
            self._toast.show_message("Digite um nome para a playlist.", "error", 2800)
            return False
        if self._store.playlist_name_exists(name, ignore_id=playlist_id):
            self._toast.show_message("Já existe uma playlist com esse nome.", "error", 2800)
            return False
        if not self._store.rename_playlist(playlist_id, name):
            return False
        self._store.save()
        self._refresh_sidebar()
        if self._selected_playlist_id == playlist_id:
            self._refresh_playlist_page(keep_scroll=True)
        renamed = self._store.get_playlist(playlist_id)
        final_name = renamed["name"] if renamed is not None else name.strip()
        self._toast.show_message(f'Playlist renomeada para “{final_name}”.', "success", 2600)
        return True

    def _on_rename_playlist(self, playlist_id: str) -> None:
        playlist = self._store.get_playlist(playlist_id)
        if playlist is None:
            return
        name = self._prompt_playlist_name(
            title="Renomear playlist",
            confirm_text="Salvar nome",
            initial=playlist["name"],
            ignore_id=playlist_id,
        )
        if name is not None:
            self.rename_playlist(playlist_id, name)

    def delete_playlist(self, playlist_id: str) -> bool:
        playlist = self._store.get_playlist(playlist_id)
        if playlist is None:
            return False
        name = playlist["name"]
        if not self._store.delete_playlist(playlist_id):
            return False
        self._store.save()
        was_selected = self._selected_playlist_id == playlist_id
        if was_selected:
            self._selected_playlist_id = ""
            self._sidebar.set_active_playlist(None)
        self._refresh_sidebar()
        if was_selected:
            self.show_library()
        self._toast.show_message(
            f'Playlist “{name}” excluída. As músicas continuam no disco.', "info", 3800
        )
        return True

    def _on_delete_playlist(self, playlist_id: str) -> None:
        playlist = self._store.get_playlist(playlist_id)
        if playlist is None:
            return
        answer = QMessageBox.question(
            self,
            "Excluir playlist",
            f'Excluir a playlist “{playlist["name"]}”?\nAs músicas e os arquivos não serão apagados.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.delete_playlist(playlist_id)

    def add_tracks_to_playlist(
        self, playlist_id: str, paths: Iterable[str | Path]
    ) -> int:
        playlist = self._store.get_playlist(playlist_id)
        if playlist is None:
            self._toast.show_message("Playlist não encontrada.", "error", 2800)
            return 0
        raw_paths = [path for path in paths if path]
        if not raw_paths:
            return 0
        valid: list[str] = []
        for raw in raw_paths:
            candidate = absolute_path(raw)
            if os.path.isfile(candidate) and is_supported_audio(candidate):
                valid.append(candidate)
        if not valid:
            self._toast.show_message("Arquivo de áudio não encontrado.", "error", 3000)
            return 0

        added = 0
        last_title = ""
        for candidate in valid:
            resolved = self._resolve_playlist_entry(candidate)
            if resolved is None:
                continue
            if self._store.add_to_playlist(playlist_id, resolved.path):
                added += 1
                last_title = resolved.title
        if added:
            self._store.save()
            self._refresh_sidebar()
            if self._selected_playlist_id == playlist_id:
                self._refresh_playlist_page(keep_scroll=True)
            if added == 1:
                message = f'“{last_title}” adicionada à playlist “{playlist["name"]}”.'
            else:
                message = f'{added} músicas adicionadas à playlist “{playlist["name"]}”.'
            self._toast.show_message(message, "success", 3000)
            return added

        if len(valid) == 1:
            resolved = self._resolve_playlist_entry(valid[0])
            title = resolved.title if resolved is not None else Path(valid[0]).stem
            self._toast.show_message(
                f'“{title}” já está na playlist “{playlist["name"]}”.', "info", 2800
            )
        else:
            self._toast.show_message("As músicas escolhidas já estão na playlist.", "info", 2800)
        return 0

    def add_to_playlist(self, playlist_id: str, path: str | Path) -> bool:
        return self.add_tracks_to_playlist(playlist_id, [path]) > 0

    def remove_from_playlist(self, playlist_id: str, path: str | Path) -> bool:
        playlist = self._store.get_playlist(playlist_id)
        if playlist is None:
            return False
        stored = self._stored_playlist_path(playlist, path)
        if stored is None:
            self._toast.show_message("Essa música não está mais na playlist.", "info", 2400)
            return False
        track = self._lookup_track(stored) or self._lookup_track(path)
        if track is None:
            track = self._resolve_playlist_entry(stored)
        title = track.title if track is not None else (Path(stored).stem or stored)
        if not self._store.remove_from_playlist(playlist_id, stored):
            return False
        self._store.save()
        self._refresh_sidebar()
        if self._selected_playlist_id == playlist_id:
            self._refresh_playlist_page(keep_scroll=True)
        self._toast.show_message(
            f'“{title}” removida da playlist “{playlist["name"]}”. As músicas continuam no disco.',
            "info",
            3200,
        )
        return True

    def move_playlist_track(self, playlist_id: str, path: str | Path, delta: int) -> bool:
        playlist = self._store.get_playlist(playlist_id)
        if playlist is None:
            return False
        stored = self._stored_playlist_path(playlist, path)
        if stored is None:
            return False
        if not self._store.move_playlist_track(playlist_id, stored, delta):
            return False
        self._store.save()
        if self._selected_playlist_id == playlist_id:
            self._refresh_playlist_page(keep_scroll=True)
        return True

    def play_playlist(self, playlist_id: str, start_path: str | Path | None = None) -> bool:
        playlist = self._store.get_playlist(playlist_id)
        if playlist is None:
            self._toast.show_message("Playlist não encontrada.", "error", 2800)
            return False
        tracks = self._playlist_tracks(playlist)
        if not tracks:
            if playlist.get("tracks"):
                self._toast.show_message(
                    "As músicas desta playlist não foram encontradas no disco.", "error", 3600
                )
            else:
                self._toast.show_message(
                    "Essa playlist ainda não tem músicas. Adicione músicas primeiro.", "info", 3200
                )
            return False
        index = 0
        if start_path is not None:
            stored = self._stored_playlist_path(playlist, start_path) or str(start_path)
            resolved = self._resolve_playlist_entry(stored)
            target_key = normalize_key(resolved.path) if resolved is not None else normalize_key(start_path)
            index = next(
                (
                    position
                    for position, track in enumerate(tracks)
                    if normalize_key(track.path) == target_key
                ),
                0,
            )
        target = tracks[index]
        context = [track.path for track in tracks]
        return self.play_path(target.path, context=context, autoplay=True)

    def _on_playlist_play(self, path: str) -> None:
        if self._selected_playlist_id:
            self.play_playlist(self._selected_playlist_id, start_path=path)

    def _on_playlist_play_all(self) -> None:
        if self._selected_playlist_id:
            self.play_playlist(self._selected_playlist_id)

    def _on_playlist_add_tracks(self) -> None:
        playlist = (
            self._store.get_playlist(self._selected_playlist_id)
            if self._selected_playlist_id
            else None
        )
        if playlist is None:
            return
        in_playlist = {normalize_key(track.path) for track in self._playlist_tracks(playlist)}
        available = [
            track for track in self._tracks if normalize_key(track.path) not in in_playlist
        ]
        if not available:
            if self._tracks:
                self._toast.show_message(
                    "Todas as músicas da biblioteca já estão nesta playlist.", "info", 3200
                )
            else:
                self._toast.show_message(
                    "Sua biblioteca está vazia. Adicione uma pasta com músicas primeiro.",
                    "info",
                    3200,
                )
            return
        dialog = PlaylistPickerDialog(
            self, playlist_name=playlist["name"], tracks=available
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            selected = dialog.selected_paths()
            if selected:
                self.add_tracks_to_playlist(playlist["id"], selected)

    # --------------------------------------------------- menus de playlist
    def _fill_add_to_playlist_menu(self, menu: QMenu, actions: dict[str, object]) -> None:
        for playlist in self._store.playlists:
            action = menu.addAction(playlist["name"])
            actions[f"add_to_playlist:{playlist['id']}"] = action
        if self._store.playlists:
            menu.addSeparator()
        new_action = menu.addAction(
            icons.icon("plus", theme.TEXT_SOFT, 14), "Nova playlist…"
        )
        actions["new_playlist"] = new_action

    def _fill_tags_menu(
        self, menu: QMenu, actions: dict[str, object], track: Track
    ) -> None:
        tags = self._store.tags
        if not tags:
            empty_action = menu.addAction("Nenhuma tag criada")
            empty_action.setEnabled(False)
        else:
            for tag in tags:
                action = menu.addAction(
                    icons.icon("tag", tag.get("color") or theme.ACCENT, 13),
                    tag["name"],
                )
                action.setCheckable(True)
                action.setChecked(self._store.has_tag(track.path, tag["id"]))
                actions[f"toggle_tag:{tag['id']}"] = action
        menu.addSeparator()
        actions["manage_tags"] = menu.addAction(
            icons.icon("settings", theme.TEXT_SOFT, 14), "Gerenciar tags…"
        )

    def _build_playlist_track_menu(
        self, track: Track, playlist: dict, *, index: int, count: int
    ) -> tuple[QMenu, dict[str, object]]:
        favorite = self._store.is_favorite(track.path)
        mapped = self._store.lrc_for(track.path)
        has_manual = bool(mapped and os.path.isfile(mapped))

        menu = QMenu(self)
        actions: dict[str, object] = {}
        actions["play"] = menu.addAction(icons.icon("play", theme.ACCENT, 14), "Tocar agora")
        actions["play_next"] = menu.addAction(
            icons.icon("queue", theme.TEXT_SOFT, 14), "Tocar em seguida"
        )
        actions["favorite"] = menu.addAction(
            icons.icon(
                "heart-filled" if favorite else "heart",
                "#FF9A8B" if favorite else theme.TEXT_SOFT,
                14,
            ),
            "Remover das favoritas" if favorite else "Favoritar",
        )
        tags_menu = menu.addMenu(icons.icon("tag", theme.TEXT_SOFT, 14), "Tags")
        self._fill_tags_menu(tags_menu, actions, track)
        actions["edit_metadata"] = menu.addAction(
            icons.icon("edit", theme.TEXT_SOFT, 14), "Editar metadados…"
        )
        menu.addSeparator()
        actions["move_up"] = menu.addAction(
            icons.icon("chevron-up", theme.TEXT_SOFT if index > 0 else theme.FAINT, 14),
            "Mover para cima",
        )
        actions["move_up"].setEnabled(index > 0)
        actions["move_down"] = menu.addAction(
            icons.icon("chevron-down", theme.TEXT_SOFT if index < count - 1 else theme.FAINT, 14),
            "Mover para baixo",
        )
        actions["move_down"].setEnabled(0 <= index < count - 1)
        actions["remove"] = menu.addAction(
            icons.icon("x", theme.DANGER, 14), "Remover da playlist"
        )
        menu.addSeparator()
        actions["associate"] = menu.addAction(
            icons.icon("link", theme.TEXT_SOFT, 14), "Associar letra .lrc…"
        )
        if has_manual:
            actions["disconnect"] = menu.addAction(
                icons.icon("x", theme.DANGER, 14), "Desvincular letra"
            )
        menu.addSeparator()
        self._add_location_menu_actions(menu, actions)
        return menu, actions

    def _add_location_menu_actions(
        self, menu: QMenu, actions: dict[str, object]
    ) -> None:
        actions["open_location"] = menu.addAction(
            icons.icon("folder", theme.TEXT_SOFT, 14), "Abrir local do arquivo"
        )
        actions["copy_location"] = menu.addAction(
            icons.icon("copy", theme.TEXT_SOFT, 14), "Copiar local do arquivo"
        )

    def _build_location_menu(self) -> tuple[QMenu, dict[str, object]]:
        menu = QMenu(self)
        actions: dict[str, object] = {}
        actions["edit_metadata"] = menu.addAction(
            icons.icon("edit", theme.TEXT_SOFT, 14), "Editar metadados…"
        )
        menu.addSeparator()
        self._add_location_menu_actions(menu, actions)
        return menu, actions

    def _show_now_location_menu(self, global_pos: QPoint) -> None:
        track = self._current_track
        if track is None:
            return
        menu, actions = self._build_location_menu()
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        for key, action in actions.items():
            if chosen is action:
                self._handle_track_context_choice(track, key)
                break

    def _on_now_open_location(self) -> None:
        if self._current_track is not None:
            self.open_file_location(self._current_track)

    def _on_now_copy_location(self) -> None:
        if self._current_track is not None:
            self.copy_file_location(self._current_track)

    def _on_now_edit_metadata(self) -> None:
        if self._current_track is not None:
            self.edit_track_metadata(self._current_track)

    def edit_track_metadata(self, track: Track) -> bool:
        """Abre o diálogo de edição de metadados e aplica a alteração no arquivo."""
        dialog = EditMetadataDialog(track, self)
        while dialog.exec() == QDialog.DialogCode.Accepted:
            fields = dialog.fields()
            updated = self.update_track_metadata(track, fields)
            if updated is not None:
                return True
            dialog.set_error(self._last_metadata_error or "Não foi possível salvar os metadados.")
        return False

    def update_track_metadata(self, track: Track, fields: MetadataFields) -> Track | None:
        """Grava título/artista/álbum/nº da faixa no arquivo e atualiza a biblioteca."""
        self._last_metadata_error = ""
        target_key = normalize_key(track.path)
        is_current = (
            self._current_track is not None
            and normalize_key(self._current_track.path) == target_key
        )
        saved_position = self._position_ms if is_current else 0
        was_playing = self._playing if is_current else False
        unloaded = False

        try:
            try:
                updated = write_track_metadata(track.path, fields)
            except MetadataWriteError as exc:
                if not is_current:
                    raise
                message = str(exc)
                if "permissão" not in message.casefold() and "em uso" not in message.casefold():
                    raise
                # No Windows o player pode manter o arquivo travado durante a reprodução.
                unload = getattr(self._player, "unload", None)
                if not callable(unload):
                    raise
                import time

                from PySide6.QtWidgets import QApplication

                unload()
                unloaded = True
                app = QApplication.instance()
                last_exc: MetadataWriteError = exc
                updated = None
                for _attempt in range(10):
                    if app is not None:
                        app.processEvents()
                    try:
                        updated = write_track_metadata(track.path, fields)
                        break
                    except MetadataWriteError as retry_exc:
                        last_exc = retry_exc
                        retry_msg = str(retry_exc).casefold()
                        if "permissão" not in retry_msg and "em uso" not in retry_msg:
                            raise
                        time.sleep(0.04)
                if updated is None:
                    raise last_exc
        except MetadataWriteError as exc:
            self._last_metadata_error = str(exc)
            if unloaded:
                self._player.load(track.path)
                if saved_position > 0:
                    self._player.seek(saved_position)
                if was_playing:
                    self._player.play()
                self._apply_playing(bool(was_playing and self._player_has_playback()))
            self._toast.show_message(self._last_metadata_error, "error", 4400)
            return None

        if unloaded:
            self._player.load(updated.path)
            if saved_position > 0:
                self._player.seek(saved_position)
            if was_playing:
                self._player.play()

        self._apply_edited_track(updated)
        if unloaded:
            self._apply_position(saved_position)
            self._apply_playing(bool(was_playing and self._player_has_playback()))
        self._toast.show_message("Metadados atualizados.", "success", 2800)
        return updated

    def _apply_edited_track(self, updated: Track) -> None:
        key = normalize_key(updated.path)
        cache = dict(self._store.scan_cache)
        cache[key] = updated.to_dict()
        self._store.set_scan_cache(cache)

        if key in self._external_tracks:
            self._external_tracks[key] = updated

        updated_in_library = False
        new_tracks: list[Track] = []
        for item in self._tracks:
            if normalize_key(item.path) == key:
                new_tracks.append(updated)
                updated_in_library = True
            else:
                new_tracks.append(item)
        if updated_in_library:
            new_tracks.sort(key=lambda item: natural_key(item.title or Path(item.path).stem))
            self._tracks = new_tracks
            self._tracks_by_key = {normalize_key(item.path): item for item in new_tracks}
            self._library_page.set_tracks(self._tracks)
            self._library_page.set_favorite_keys(self._favorites)
            self._library_page.set_lrc_states(self._lrc_states)
            self._refresh_library_tags()

        if self._current_track is not None and normalize_key(self._current_track.path) == key:
            self._current_track = updated
            favorite = self._store.is_favorite(updated.path)
            self._now_page.set_track(updated)
            self._now_page.set_tags(self._track_tag_items(updated.path))
            self._now_page.set_duration(self._duration_ms or updated.duration_ms)
            self._now_page.set_favorite(favorite)
            self._now_page.set_lyrics(
                self._lyrics,
                offset_ms=self._offset_ms,
                can_remove=self._can_remove_lyrics and _lyrics_kind(self._lyrics) != "none",
            )
            self._bar.set_track(updated)
            self._bar.set_favorite(favorite)
            self._bar.set_lyrics_state(_lyrics_kind(self._lyrics))
            self._library_page.set_active_track(updated.path, self._playing)
            self.setWindowTitle(f"{updated.title} · Love Your Song")

        self._refresh_playlist_page(keep_scroll=True)
        self._refresh_sidebar()
        self._schedule_save()

    def open_file_location(self, track: Track) -> bool:
        candidate = absolute_path(track.path)
        if not os.path.isfile(candidate):
            self._toast.show_message("Arquivo não encontrado no disco.", "error", 3000)
            return False
        if os.name == "nt":
            try:
                subprocess.Popen(f'explorer.exe /select,"{candidate}"')
                return True
            except OSError:
                pass
        folder = str(Path(candidate).parent)
        if os.path.isdir(folder) and QDesktopServices.openUrl(QUrl.fromLocalFile(folder)):
            return True
        self._toast.show_message(
            "Não foi possível abrir o local do arquivo.", "error", 3000
        )
        return False

    def copy_file_location(self, track: Track) -> bool:
        candidate = absolute_path(track.path)
        if not candidate:
            return False
        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            self._toast.show_message(
                "Não foi possível copiar o local do arquivo.", "error", 3000
            )
            return False
        clipboard.setText(candidate)
        self._toast.show_message("Local do arquivo copiado.", "success", 2200)
        return True

    def _on_playlist_context(self, path: str, global_pos: QPoint) -> None:
        playlist = (
            self._store.get_playlist(self._selected_playlist_id)
            if self._selected_playlist_id
            else None
        )
        track = self._lookup_track(path)
        if playlist is None or track is None:
            return
        stored = self._stored_playlist_path(playlist, track.path)
        stored_tracks = playlist.get("tracks", [])
        index = (
            next(
                (
                    position
                    for position, item in enumerate(stored_tracks)
                    if stored is not None and normalize_key(item) == normalize_key(stored)
                ),
                -1,
            )
            if stored is not None
            else -1
        )
        menu, actions = self._build_playlist_track_menu(
            track, playlist, index=index, count=len(stored_tracks)
        )
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        for key, action in actions.items():
            if chosen is action:
                self._handle_playlist_context_choice(playlist["id"], track, key)
                break

    def _handle_playlist_context_choice(
        self, playlist_id: str, track: Track, key: str
    ) -> None:
        if key == "play":
            self.play_playlist(playlist_id, start_path=track.path)
        elif key == "favorite":
            self.toggle_favorite(track.path)
        elif key == "move_up":
            self.move_playlist_track(playlist_id, track.path, -1)
        elif key == "move_down":
            self.move_playlist_track(playlist_id, track.path, 1)
        elif key == "remove":
            self.remove_from_playlist(playlist_id, track.path)
        elif key.startswith("toggle_tag:"):
            self.toggle_track_tag(track.path, key.split(":", 1)[1])
        elif key == "manage_tags":
            self.open_appearance_settings(section="tags")
        elif key in ("edit_metadata", "associate", "disconnect", "open_location", "copy_location"):
            self._handle_track_context_choice(track, key)

    def _build_add_to_playlist_menu(self) -> tuple[QMenu, dict[str, object]]:
        menu = QMenu(self)
        actions: dict[str, object] = {}
        self._fill_add_to_playlist_menu(menu, actions)
        return menu, actions

    def _show_add_to_playlist_menu(self, global_pos: QPoint) -> None:
        track = self._current_track
        if track is None:
            return
        menu, actions = self._build_add_to_playlist_menu()
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        for key, action in actions.items():
            if chosen is action:
                self._handle_track_context_choice(track, key)
                break

    def _build_now_tags_menu(self) -> tuple[QMenu, dict[str, object]]:
        menu = QMenu(self)
        actions: dict[str, object] = {}
        if self._current_track is not None:
            self._fill_tags_menu(menu, actions, self._current_track)
        return menu, actions

    def _show_now_tags_menu(self, global_pos: QPoint) -> None:
        track = self._current_track
        if track is None:
            return
        menu, actions = self._build_now_tags_menu()
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        for key, action in actions.items():
            if chosen is action:
                self._handle_track_context_choice(track, key)
                break

    # ---------------------------------------------------------------- faixas
    def _lookup_track(self, path: str | Path | None) -> Track | None:
        if not path:
            return None
        key = normalize_key(path)
        track = self._tracks_by_key.get(key)
        if track is not None:
            return track
        external = self._external_tracks.get(key)
        if external is None:
            return None
        match = find_same_music(external, self._tracks)
        if match is not None:
            return match
        return external

    def _reconcile_current_with_library(self) -> None:
        """Se a música aberta de fora é a mesma de uma faixa da biblioteca, adota a da biblioteca."""
        track = self._current_track
        if track is None or normalize_key(track.path) in self._tracks_by_key:
            return
        match = find_same_music(track, self._tracks)
        if match is None:
            return
        self._current_track = match
        favorite = self._store.is_favorite(match.path)
        self._now_page.set_track(match)
        self._now_page.set_favorite(favorite)
        self._bar.set_track(match)
        self._bar.set_favorite(favorite)
        self._store.last_track = match.path
        self.setWindowTitle(f"{match.title} · Love Your Song")
        self._library_page.set_active_track(match.path, self._playing)
        self._playlist_page.set_active_track(match.path, self._playing)

    def _track_for_path(self, path: str | Path, *, allow_read: bool = False) -> Track | None:
        key = normalize_key(path)
        track = self._tracks_by_key.get(key)
        if track is not None:
            return track
        if allow_read:
            existing = self._external_tracks.get(key)
            if existing is not None:
                return existing
            candidate = absolute_path(path)
            if os.path.isfile(candidate) and is_supported_audio(candidate):
                track = read_track(candidate)
                key = normalize_key(track.path)
                self._external_tracks[key] = track
                self._session_library_keys.add(key)
                self._tracks.append(track)
                self._tracks_by_key[key] = track
                lyrics, _, _ = self._load_lyrics_for(track)
                kind = _lyrics_kind(lyrics)
                if kind != "none":
                    self._lrc_states[key] = kind
                return track
        return None

    def _on_library_play(self, path: str) -> None:
        context = self._library_page.playback_context(path)
        if not context:
            context = [track.path for track in self._tracks]
        self.play_path(path, context=context or None, autoplay=True)

    def _on_library_play_context(self, path: str, context: list[str]) -> None:
        self.play_path(path, context=list(context) or None, autoplay=True)

    def _on_library_favorite(self, path: str) -> None:
        self.toggle_favorite(path)

    def play_path(self, path: str | Path, context: list[str] | None = None, autoplay: bool = True) -> bool:
        track = self._track_for_path(path, allow_read=True)
        if track is None:
            return False
        items = [absolute_path(item) for item in (context or [])]
        target_key = normalize_key(track.path)
        known_keys = set(self._tracks_by_key) | set(self._external_tracks)
        items = [item for item in items if normalize_key(item) in known_keys]
        if target_key not in {normalize_key(item) for item in items}:
            items = [item.path for item in self._tracks]
        if target_key not in {normalize_key(item) for item in items}:
            items = [track.path, *items]
        start_index = next(
            (index for index, item in enumerate(items) if normalize_key(item) == target_key),
            0,
        )
        self._queue = PlayQueue(
            items,
            start_index=start_index,
            shuffle=self._queue.shuffle,
            repeat=self._queue.repeat,
        )
        self._play_track(track, autoplay=autoplay)
        return True

    def _load_lyrics_for(self, track: Track) -> tuple[Lyrics | None, str, bool]:
        mapped = self._store.lrc_for(track.path)
        manual_valid = bool(mapped and os.path.isfile(mapped))
        lrc_path = mapped if manual_valid else ""
        if not lrc_path:
            sidecar = find_sidecar_lrc(track.path)
            if sidecar is not None:
                lrc_path = str(sidecar)
        lyrics: Lyrics | None = None
        if lrc_path:
            try:
                loaded = load_lyrics(lrc_path)
                if loaded.lines:
                    lyrics = loaded
            except (OSError, ValueError):
                lyrics = None
        if lyrics is None:
            embedded = load_embedded_lyrics(track.path)
            if embedded is not None and embedded.lines:
                lyrics = embedded
        return lyrics, lrc_path, manual_valid

    def _play_track(self, track: Track, *, autoplay: bool = True) -> None:
        self._current_track = track
        self._position_ms = 0
        self._loop_start_ms = None
        self._loop_end_ms = None
        self._recorded_current_play = False
        self._duration_ms = max(0, int(track.duration_ms or 0))
        self._offset_ms = int(self._store.lyrics_offset(track.path))
        self._lyrics, self._lrc_path, self._can_remove_lyrics = self._load_lyrics_for(track)
        kind = _lyrics_kind(self._lyrics)
        favorite = self._store.is_favorite(track.path)

        self._now_page.set_track(track)
        self._now_page.set_tags(self._track_tag_items(track.path))
        self._now_page.set_position(0)
        self._now_page.set_duration(self._duration_ms)
        self._now_page.set_favorite(favorite)
        self._now_page.set_lyrics(
            self._lyrics,
            offset_ms=self._offset_ms,
            can_remove=self._can_remove_lyrics and kind != "none",
        )

        self._bar.set_track(track)
        self._bar.set_favorite(favorite)
        self._bar.set_lyrics_state(kind)
        self._bar.set_position(0)

        self._apply_replaygain_for(track)
        self._player.load(track.path)
        if autoplay:
            self._player.play()
            self._record_current_play()
        self._apply_playing(bool(autoplay and self._player_has_playback()))
        if not self._playing:
            self._library_page.set_active_track(track.path, False)

        self._store.last_track = track.path
        self.setWindowTitle(f"{track.title} · Love Your Song")
        self._refresh_queue_dialog()
        self._schedule_save()

    def _record_current_play(self) -> None:
        if self._current_track is None or self._recorded_current_play:
            return
        self._recorded_current_play = True
        self._store.record_play(self._current_track.path)
        self._library_page.set_history(self._store.recent_keys, self._store.play_counts)
        self._refresh_sidebar()

    def _gain_db_for(self, track: Track) -> float | None:
        key = normalize_key(track.path)
        if key not in self._replaygain_cache:
            self._replaygain_cache[key] = read_replaygain(track.path)
        return self._replaygain_cache[key]

    def _apply_replaygain_for(self, track: Track | None) -> None:
        if not hasattr(self._player, "set_gain_multiplier"):
            return
        if not self._store.replay_gain or track is None:
            self._player.set_gain_multiplier(1.0)
            return
        gain_db = self._gain_db_for(track)
        self._player.set_gain_multiplier(replay_gain_factor(gain_db))

    def _player_has_playback(self) -> bool:
        try:
            return bool(self._player.is_playing())
        except Exception:
            return False

    # --------------------------------------------------------------- controle
    def toggle_play(self) -> None:
        if self._current_track is None:
            visible = self._library_page.visible_tracks() or self._tracks
            if visible:
                self.play_path(visible[0].path, context=[t.path for t in visible], autoplay=True)
            else:
                self.show_library()
                self._toast.show_message(
                    "Adicione uma pasta com músicas para começar a ouvir.", "info", 3200
                )
            return
        self._player.toggle()
        self._apply_playing(self._player_has_playback())

    def next_track(self, manual: bool = True) -> None:
        self._advance(manual=manual)

    def _advance(self, *, manual: bool) -> None:
        if self._queue.count == 0:
            return
        target = self._queue.next(manual=manual)
        attempts = 0
        while target is not None and self._lookup_track(target) is None and attempts < self._queue.count:
            attempts += 1
            self._queue.remove(target)
            target = self._queue.next(manual=manual)
        track = self._lookup_track(target)
        if track is None:
            if manual:
                self._toast.show_message("Fim da fila.", "info", 2000)
            else:
                self._player.stop()
                self._apply_playing(False)
                end = self._duration_ms or self._position_ms
                self._apply_position(end)
            return
        self._play_track(track, autoplay=True)

    def previous_track(self) -> None:
        if self._current_track is None:
            return
        if self._position_ms > RESTART_THRESHOLD_MS:
            self._seek_to(0)
            return
        target = self._queue.previous()
        track = self._lookup_track(target)
        if track is None:
            self._seek_to(0)
            return
        self._play_track(track, autoplay=True)

    def _seek_to(self, target_ms: int) -> None:
        if self._current_track is None:
            return
        target = max(0, int(target_ms))
        if self._duration_ms > 0:
            target = min(target, self._duration_ms)
        self._player.seek(target)
        self._apply_position(target)

    def _seek_relative(self, delta_ms: int) -> None:
        if self._current_track is None:
            return
        self._seek_to(self._position_ms + delta_ms)

    def _on_seek_requested(self, value_ms: int) -> None:
        self._seek_to(value_ms)

    def _on_line_activated(self, index: int) -> None:
        if self._lyrics is None or not (0 <= index < len(self._lyrics.lines)):
            return
        line = self._lyrics.lines[index]
        if line.start_ms is None:
            return
        self._seek_to(max(0, line.start_ms - self._offset_ms))

    # --------------------------------------------------------------- posição
    def _apply_position(self, position_ms: int) -> None:
        position = max(0, int(position_ms))
        if self._duration_ms > 0:
            position = min(position, self._duration_ms)
        self._position_ms = position
        self._bar.set_position(position)
        self._now_page.set_position(position)

    def _on_position_changed(self, position_ms: int) -> None:
        if self._current_track is None:
            return
        self._apply_position(position_ms)

    def _on_duration_changed(self, duration_ms: int) -> None:
        if self._current_track is None or duration_ms <= 0:
            return
        self._duration_ms = int(duration_ms)
        self._bar.set_duration(self._duration_ms)
        self._now_page.set_duration(self._duration_ms)

    def _tick(self) -> None:
        if self._current_track is None:
            return
        try:
            position = int(self._player.position())
        except Exception:
            return
        # Loop A-B
        if (
            self._loop_start_ms is not None
            and self._loop_end_ms is not None
            and position >= self._loop_end_ms
        ):
            self._seek_to(self._loop_start_ms)
            position = self._loop_start_ms
        # Sleep timer (fade nos últimos 4 segundos)
        if self._sleep_deadline_mono is not None:
            remaining = self._sleep_deadline_mono - time.monotonic()
            if remaining <= 0:
                self._cancel_sleep_timer(notify=False)
                self._player.pause()
                self._apply_playing(False)
                if hasattr(self._player, "set_fade_multiplier"):
                    self._player.set_fade_multiplier(1.0)
                self._toast.show_message("Timer para dormir concluído. Música pausada.", "info", 3200)
                return
            if remaining < 4.0 and hasattr(self._player, "set_fade_multiplier"):
                self._player.set_fade_multiplier(max(0.0, remaining / 4.0))
        if position != self._position_ms:
            self._apply_position(position)

    def _on_playing_changed(self, playing: bool) -> None:
        self._apply_playing(bool(playing))

    def _apply_playing(self, playing: bool) -> None:
        playing = bool(playing and self._current_track is not None)
        self._playing = playing
        self._bar.set_playing(playing)
        if self._current_track is not None:
            self._library_page.set_active_track(self._current_track.path, playing)
            self._playlist_page.set_active_track(self._current_track.path, playing)
        else:
            self._library_page.set_active_track(None, False)
            self._playlist_page.set_active_track(None, False)
        if playing:
            if not self._tick_timer.isActive():
                self._tick_timer.start()
        else:
            self._tick_timer.stop()

    def _on_ended(self) -> None:
        if self._current_track is None:
            return
        if self._sleep_end_of_track:
            self._cancel_sleep_timer(notify=False)
            self._player.pause()
            self._apply_playing(False)
            self._toast.show_message("Timer para dormir: música pausada no fim da faixa.", "info", 3200)
            return
        if self._queue.repeat == "one":
            self._seek_to(0)
            self._player.play()
            self._apply_playing(self._player_has_playback())
            return
        self._advance(manual=False)

    def _on_player_error(self, message: str) -> None:
        text = (message or "Não foi possível reproduzir este arquivo de áudio.").strip()
        self._toast.show_message(f"Erro ao reproduzir: {text}", "error", 4400)
        self._apply_playing(False)

    # ---------------------------------------------------------------- volume
    def _on_volume_changed(self, value: int) -> None:
        volume = max(0, min(100, int(value)))
        was_muted = self._muted
        if was_muted and volume > 0:
            self._muted = False
            self._bar.set_muted(False)
        self._store.volume = volume
        self._player.set_volume(0 if self._muted else volume)
        self._bar.set_volume(volume)
        self._schedule_save()

    def _nudge_volume(self, delta: int) -> None:
        volume = max(0, min(100, self._store.volume + int(delta)))
        if self._muted and volume > 0:
            self._muted = False
            self._bar.set_muted(False)
        self._store.volume = volume
        self._player.set_volume(0 if self._muted else volume)
        self._bar.set_volume(volume)
        self._schedule_save()

    def toggle_mute(self) -> None:
        self._muted = not self._muted
        self._bar.set_muted(self._muted)
        self._player.set_volume(0 if self._muted else self._store.volume)

    # ------------------------------------------------------- modos de fila
    def toggle_shuffle(self) -> None:
        enabled = not self._queue.shuffle
        self._queue.set_shuffle(enabled)
        self._store.shuffle = enabled
        self._bar.set_shuffle(enabled)
        self._schedule_save()
        self._toast.show_message(
            "Modo aleatório ativado." if enabled else "Modo aleatório desativado.", "info", 1700
        )

    def cycle_repeat(self) -> None:
        order = list(REPEAT_MODES)
        current = self._queue.repeat if self._queue.repeat in order else "off"
        mode = order[(order.index(current) + 1) % len(order)]
        self._queue.set_repeat(mode)
        self._store.repeat = mode
        self._bar.set_repeat(mode)
        self._schedule_save()
        messages = {
            "off": "Repetição desligada.",
            "all": "Repetindo toda a fila.",
            "one": "Repetindo esta música.",
        }
        self._toast.show_message(messages[mode], "info", 1700)

    # ------------------------------------------------------------- favoritas
    def toggle_favorite(self, path: str | Path) -> bool:
        key = normalize_key(path)
        favorite = self._store.toggle_favorite(path)
        if favorite:
            self._favorites.add(key)
        else:
            self._favorites.discard(key)
        self._library_page.set_favorite_keys(self._favorites)
        self._playlist_page.set_favorite_keys(self._favorites)
        self._refresh_sidebar()
        if self._current_track is not None and normalize_key(self._current_track.path) == key:
            self._bar.set_favorite(favorite)
            self._now_page.set_favorite(favorite)
        self._store.save()
        return favorite

    def _on_now_favorite(self) -> None:
        if self._current_track is not None:
            self.toggle_favorite(self._current_track.path)

    def _on_bar_favorite(self) -> None:
        if self._current_track is not None:
            self.toggle_favorite(self._current_track.path)

    # ----------------------------------------------------------------- letras
    def choose_lyrics_file(self) -> None:
        if self._current_track is None:
            self._toast.show_message("Toque uma música primeiro para associar a letra.", "info", 2800)
            return
        start_dir = self._last_lrc_dir or self._current_track.folder
        if not os.path.isdir(start_dir):
            start_dir = self._current_track.folder
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Escolher arquivo de letra (.lrc)",
            start_dir,
            "Letras LRC (*.lrc);;Todos os arquivos (*)",
        )
        if path:
            self._last_lrc_dir = str(Path(path).parent)
            self.associate_lyrics(path)

    def associate_lyrics(self, lrc_path: str | Path, track_path: str | Path | None = None) -> bool:
        track = (
            (self._track_for_path(track_path) or self._resolve_playlist_entry(track_path))
            if track_path is not None
            else self._current_track
        )
        if track is None:
            self._toast.show_message("Toque uma música primeiro para associar a letra.", "info", 2800)
            return False
        candidate = absolute_path(lrc_path)
        if not os.path.isfile(candidate):
            self._toast.show_message("Arquivo .lrc não encontrado.", "error", 3200)
            return False
        try:
            lyrics = load_lyrics(candidate)
        except (OSError, ValueError):
            lyrics = None
        if lyrics is None or not lyrics.lines:
            self._toast.show_message("Não foi possível ler esse arquivo .lrc.", "error", 3600)
            return False

        key = normalize_key(track.path)
        self._store.set_lrc(track.path, candidate)
        self._store.set_lyrics_offset(track.path, 0)
        state = _lyrics_kind(lyrics)
        self._lrc_states[key] = state
        self._library_page.set_lrc_states(self._lrc_states)
        self._playlist_page.set_lrc_states(self._lrc_states)
        self._last_lrc_dir = str(Path(candidate).parent)

        if self._current_track is not None and normalize_key(self._current_track.path) == key:
            self._lyrics = lyrics
            self._lrc_path = candidate
            self._can_remove_lyrics = True
            self._offset_ms = 0
            self._now_page.set_lyrics(lyrics, offset_ms=0, can_remove=True)
            self._bar.set_lyrics_state(state)
        self._store.save()
        if state == "synced":
            self._toast.show_message("Letra sincronizada associada com sucesso.", "success", 2800)
        else:
            self._toast.show_message("Letra associada (sem marcações de tempo).", "success", 2800)
        return True

    def disconnect_lyrics(self) -> bool:
        track = self._current_track
        if track is None:
            return False
        self._store.clear_lrc(track.path)
        key = normalize_key(track.path)
        self._lyrics, self._lrc_path, self._can_remove_lyrics = self._load_lyrics_for(track)
        kind = _lyrics_kind(self._lyrics)
        if kind == "none":
            self._lrc_states.pop(key, None)
        else:
            self._lrc_states[key] = kind
        self._offset_ms = int(self._store.lyrics_offset(track.path))
        self._library_page.set_lrc_states(self._lrc_states)
        self._playlist_page.set_lrc_states(self._lrc_states)
        self._now_page.set_lyrics(self._lyrics, offset_ms=self._offset_ms, can_remove=False)
        self._bar.set_lyrics_state(kind)
        self._store.save()
        self._toast.show_message("Letra desvinculada. O arquivo .lrc não foi apagado.", "info", 3200)
        return True

    def step_lyrics_offset(self, delta_ms: int) -> int:
        track = self._current_track
        if track is None or self._lyrics is None:
            return self._offset_ms
        target = max(MIN_OFFSET_MS, min(MAX_OFFSET_MS, self._offset_ms + int(delta_ms)))
        if target == self._offset_ms:
            self._toast.show_message("Limite de ajuste da letra atingido.", "info", 1800)
            return self._offset_ms
        self._offset_ms = target
        self._store.set_lyrics_offset(track.path, target)
        self._now_page.set_offset_ms(target)
        self._schedule_save()
        return target

    def _on_lyrics_requested(self) -> None:
        if self._current_track is not None:
            self.show_now_playing()
        else:
            self.show_library()
            self._toast.show_message(
                "Escolha uma música na biblioteca para ver a letra.", "info", 2400
            )

    # ------------------------------------------------------- menu de contexto
    def _build_track_menu(self, track: Track) -> tuple[QMenu, dict[str, object]]:
        favorite = self._store.is_favorite(track.path)
        mapped = self._store.lrc_for(track.path)
        has_manual = bool(mapped and os.path.isfile(mapped))

        menu = QMenu(self)
        actions: dict[str, object] = {}
        actions["play"] = menu.addAction(icons.icon("play", theme.ACCENT, 14), "Tocar agora")
        actions["play_next"] = menu.addAction(
            icons.icon("queue", theme.TEXT_SOFT, 14), "Tocar em seguida"
        )
        actions["favorite"] = menu.addAction(
            icons.icon("heart-filled" if favorite else "heart", "#FF9A8B" if favorite else theme.TEXT_SOFT, 14),
            "Remover das favoritas" if favorite else "Favoritar",
        )
        playlist_menu = menu.addMenu(
            icons.icon("playlist", theme.TEXT_SOFT, 14), "Adicionar à playlist"
        )
        self._fill_add_to_playlist_menu(playlist_menu, actions)
        tags_menu = menu.addMenu(icons.icon("tag", theme.TEXT_SOFT, 14), "Tags")
        self._fill_tags_menu(tags_menu, actions, track)
        actions["edit_metadata"] = menu.addAction(
            icons.icon("edit", theme.TEXT_SOFT, 14), "Editar metadados…"
        )
        menu.addSeparator()
        actions["associate"] = menu.addAction(icons.icon("link", theme.TEXT_SOFT, 14), "Associar letra .lrc…")
        if has_manual:
            actions["disconnect"] = menu.addAction(icons.icon("x", theme.DANGER, 14), "Desvincular letra")
        menu.addSeparator()
        self._add_location_menu_actions(menu, actions)
        return menu, actions

    def _on_track_context(self, path: str, global_pos: QPoint) -> None:
        track = self._tracks_by_key.get(normalize_key(path))
        if track is None:
            return
        menu, actions = self._build_track_menu(track)
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        for key, action in actions.items():
            if chosen is action:
                self._handle_track_context_choice(track, key)
                break

    def _handle_track_context_choice(self, track: Track, key: str) -> None:
        if key.startswith("add_to_playlist:"):
            playlist_id = key.split(":", 1)[1]
            self.add_to_playlist(playlist_id, track.path)
            return
        if key.startswith("toggle_tag:"):
            self.toggle_track_tag(track.path, key.split(":", 1)[1])
            return
        if key == "manage_tags":
            self.open_appearance_settings(section="tags")
            return
        if key == "new_playlist":
            name = self._prompt_playlist_name(
                title="Nova playlist", confirm_text="Criar e adicionar"
            )
            if name:
                created = self.create_playlist(name, show=False)
                if created is not None:
                    self.add_to_playlist(created["id"], track.path)
            return
        if key == "play":
            context = self._library_page.playback_context(track.path)
            self.play_path(track.path, context=context or None, autoplay=True)
            return
        if key == "play_next":
            self.play_next(track.path)
            return
        if key == "favorite":
            self.toggle_favorite(track.path)
            return
        if key == "edit_metadata":
            self.edit_track_metadata(track)
            return
        if key == "associate":
            is_current = (
                self._current_track is not None
                and normalize_key(self._current_track.path) == normalize_key(track.path)
            )
            if is_current:
                self.choose_lyrics_file()
            else:
                self.choose_lyrics_for(track.path)
            return
        if key == "disconnect":
            is_current = (
                self._current_track is not None
                and normalize_key(self._current_track.path) == normalize_key(track.path)
            )
            if is_current:
                self.disconnect_lyrics()
                return
            self._store.clear_lrc(track.path)
            norm = normalize_key(track.path)
            sidecar = find_sidecar_lrc(track.path)
            state = ""
            if sidecar is not None:
                try:
                    state = _lyrics_kind(load_lyrics(sidecar))
                except (OSError, ValueError):
                    state = ""
            if state in ("synced", "plain"):
                self._lrc_states[norm] = state
            else:
                self._lrc_states.pop(norm, None)
            self._library_page.set_lrc_states(self._lrc_states)
            self._playlist_page.set_lrc_states(self._lrc_states)
            self._store.save()
            self._toast.show_message("Letra desvinculada. O arquivo .lrc não foi apagado.", "info", 3200)
            return
        if key == "open_location":
            self.open_file_location(track)
            return
        if key == "copy_location":
            self.copy_file_location(track)

    def choose_lyrics_for(self, track_path: str) -> None:
        track = self._track_for_path(track_path) or self._resolve_playlist_entry(track_path)
        if track is None:
            return
        start_dir = self._last_lrc_dir or track.folder
        if not os.path.isdir(start_dir):
            start_dir = track.folder
        path, _ = QFileDialog.getOpenFileName(
            self,
            f"Escolher letra .lrc para “{track.title}”",
            start_dir,
            "Letras LRC (*.lrc);;Todos os arquivos (*)",
        )
        if path:
            self._last_lrc_dir = str(Path(path).parent)
            self.associate_lyrics(path, track.path)

    # ------------------------------------------------------------ arrastar
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        mime = event.mimeData()
        if mime is not None and mime.hasUrls() and any(url.isLocalFile() for url in mime.urls()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if event.mimeData() is not None and event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        mime = event.mimeData()
        if mime is None or not mime.hasUrls():
            super().dropEvent(event)
            return
        paths = [url.toLocalFile() for url in mime.urls() if url.isLocalFile()]
        if paths:
            self.handle_dropped_paths(paths)
            event.acceptProposedAction()
            return
        super().dropEvent(event)

    def handle_dropped_paths(self, paths: list[str]) -> None:
        folders: list[str] = []
        lrc_files: list[str] = []
        audio_files: list[str] = []
        for raw in paths:
            if not raw:
                continue
            candidate = absolute_path(raw)
            if os.path.isdir(candidate):
                folders.append(candidate)
            elif looks_like_lrc(candidate):
                lrc_files.append(candidate)
            elif is_supported_audio(candidate) and os.path.isfile(candidate):
                audio_files.append(candidate)

        if folders:
            for folder in folders:
                self.add_folder(folder)

        if audio_files:
            before = len(self._tracks)
            dropped: list[str] = []
            for audio in audio_files:
                track = self._track_for_path(audio, allow_read=True)
                if track is not None:
                    dropped.append(track.path)
            if len(self._tracks) != before:
                # Faixas arrastadas de fora da biblioteca entram na lista só nesta sessão.
                self._library_page.set_tracks(self._tracks)
                self._library_page.set_favorite_keys(self._favorites)
                self._library_page.set_lrc_states(self._lrc_states)
                self._refresh_sidebar()
            if dropped:
                self.play_path(dropped[0], context=dropped, autoplay=True)

        if lrc_files:
            self.associate_lyrics(lrc_files[0])

    # ------------------------------------------------------------- atalhos
    def _text_input_focused(self) -> bool:
        focus = self.focusWidget()
        return isinstance(focus, QLineEdit)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self._text_input_focused():
            if event.key() == Qt.Key.Key_Escape:
                self.focusWidget().clearFocus()
                event.accept()
                return
            super().keyPressEvent(event)
            return

        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        alt = bool(mods & Qt.KeyboardModifier.AltModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)

        if ctrl and not alt:
            if key == Qt.Key.Key_Comma:
                self.open_appearance_settings()
                event.accept()
                return
            if key == Qt.Key.Key_O:
                self.choose_folder()
                event.accept()
                return
            if key == Qt.Key.Key_L:
                self.choose_lyrics_file()
                event.accept()
                return
            if key == Qt.Key.Key_F:
                self.show_library()
                self._show_library_page()
                self._sidebar.set_active_nav(
                    "favorites" if self._filter_mode == "favorites" else "library"
                )
                self._library_page.focus_search()
                event.accept()
                return
            if key == Qt.Key.Key_Left and not shift:
                self.previous_track()
                event.accept()
                return
            if key == Qt.Key.Key_Right and not shift:
                self.next_track(manual=True)
                event.accept()
                return

        if ctrl or alt:
            super().keyPressEvent(event)
            return

        if key == Qt.Key.Key_Escape and self._now_page.is_stage_mode():
            self._now_page.set_stage_mode(False, emit=True)
            event.accept()
            return
        if key == Qt.Key.Key_Space:
            self.toggle_play()
            event.accept()
            return
        if key == Qt.Key.Key_Left:
            self._seek_relative(-SEEK_STEP_MS)
            event.accept()
            return
        if key == Qt.Key.Key_Right:
            self._seek_relative(SEEK_STEP_MS)
            event.accept()
            return
        if key == Qt.Key.Key_Up:
            self._nudge_volume(5)
            event.accept()
            return
        if key == Qt.Key.Key_Down:
            self._nudge_volume(-5)
            event.accept()
            return
        if key == Qt.Key.Key_M:
            self.toggle_mute()
            event.accept()
            return
        if key == Qt.Key.Key_F:
            if self._current_track is not None:
                self.toggle_favorite(self._current_track.path)
            event.accept()
            return
        if key == Qt.Key.Key_R:
            self.cycle_repeat()
            event.accept()
            return
        if key == Qt.Key.Key_S:
            self.toggle_shuffle()
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_sort_mode_changed(self, mode: str) -> None:
        self._store.sort_mode = mode
        self._schedule_save()

    # ----------------------------------------------------- fila e ações em lote
    def play_next(self, path: str) -> bool:
        added = self._queue.add_next(path)
        if added:
            track = self._lookup_track(path)
            title = track.title if track is not None else Path(path).stem
            self._toast.show_message(f'“{title}” vai tocar em seguida.', "success", 2400)
            self._refresh_queue_dialog()
        return added

    def _on_bulk_favorite(self, paths: list[str]) -> None:
        for path in paths:
            self._store.set_favorite(path, True)
            self._favorites.add(normalize_key(path))
        self._store.save()
        self._library_page.set_favorite_keys(self._favorites)
        self._refresh_sidebar()
        self._toast.show_message(f"{len(paths)} música(s) adicionada(s) às favoritas.", "success", 2600)

    def _on_bulk_play_next(self, paths: list[str]) -> None:
        for path in reversed(paths):
            self._queue.add_next(path)
        self._refresh_queue_dialog()
        self._toast.show_message(f"{len(paths)} música(s) adicionada(s) para tocar em seguida.", "success", 2600)

    def _on_bulk_add_to_playlist(self, paths: list[str], global_pos: QPoint) -> None:
        menu = QMenu(self)
        actions: dict[str, object] = {}
        self._fill_add_to_playlist_menu(menu, actions)
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        for key, action in actions.items():
            if chosen is not action:
                continue
            if key == "new_playlist":
                name = self._prompt_playlist_name(title="Nova playlist", confirm_text="Criar e adicionar")
                if name:
                    created = self.create_playlist(name, show=False)
                    if created is not None:
                        for path in paths:
                            self._store.add_to_playlist(created["id"], path)
                        self._store.save()
                        self._refresh_sidebar()
                        self._refresh_playlist_page()
            elif key.startswith("add_to_playlist:"):
                pid = key.split(":", 1)[1]
                for path in paths:
                    self._store.add_to_playlist(pid, path)
                self._store.save()
                self._refresh_sidebar()
                self._refresh_playlist_page()
            break

    def _queue_tracks(self) -> list[Track]:
        result: list[Track] = []
        for path in self._queue.ordered_items():
            track = self._lookup_track(path)
            if track is not None:
                result.append(track)
        return result

    def _refresh_queue_dialog(self, *, force: bool = False) -> None:
        if self._queue_dialog is None or (not force and not self._queue_dialog.isVisible()):
            return
        current = self._current_track.path if self._current_track is not None else ""
        self._queue_dialog.set_queue(self._queue_tracks(), current_path=current)

    def open_queue_dialog(self) -> None:
        if self._queue_dialog is None:
            dialog = QueueDialog(self)
            dialog.jumpRequested.connect(self._on_queue_jump)
            dialog.removeRequested.connect(self._on_queue_remove)
            dialog.moveRequested.connect(self._on_queue_move)
            dialog.reordered.connect(self._on_queue_reordered)
            self._queue_dialog = dialog
        self._refresh_queue_dialog(force=True)
        self._queue_dialog.show()
        self._queue_dialog.raise_()
        self._queue_dialog.activateWindow()

    def _on_queue_jump(self, path: str) -> None:
        if self._queue.select(path):
            track = self._lookup_track(path)
            if track is not None:
                self._play_track(track, autoplay=True)

    def _on_queue_remove(self, path: str) -> None:
        if self._queue.remove_key(path):
            self._refresh_queue_dialog()

    def _on_queue_move(self, path: str, delta: int) -> None:
        if self._queue.move_key_by(path, delta):
            self._refresh_queue_dialog()

    def _on_queue_reordered(self, paths: list[str]) -> None:
        current = self._current_track.path if self._current_track is not None else None
        start = paths.index(current) if (current and current in paths) else 0
        self._queue = PlayQueue(paths, start_index=start, shuffle=False, repeat=self._queue.repeat)
        self._refresh_queue_dialog()

    # ---------------------------------------------------- áudio, timer, palco
    def open_audio_tools(self) -> None:
        gain_db = self._gain_db_for(self._current_track) if self._current_track is not None else None
        dialog = AudioToolsDialog(
            self,
            speed=self._store.playback_speed,
            loop_start_ms=self._loop_start_ms,
            loop_end_ms=self._loop_end_ms,
            replay_gain=self._store.replay_gain,
            current_gain_db=gain_db,
        )
        dialog.speedChanged.connect(self._on_speed_changed)
        dialog.loopToggleRequested.connect(lambda: self._on_loop_toggle(dialog))
        dialog.replayGainToggled.connect(self._on_replaygain_toggled)
        self._audio_dialog = dialog
        dialog.exec()
        self._audio_dialog = None

    def _on_speed_changed(self, rate: float) -> None:
        self._store.playback_speed = rate
        if hasattr(self._player, "set_playback_rate"):
            self._player.set_playback_rate(self._store.playback_speed)
        self._schedule_save()

    def _on_loop_toggle(self, dialog: AudioToolsDialog | None = None) -> None:
        if self._current_track is None:
            return
        pos = self._position_ms
        if self._loop_start_ms is None:
            self._loop_start_ms = pos
            self._loop_end_ms = None
            self._toast.show_message(f"Ponto A marcado em {format_time(pos)}.", "info", 2000)
        elif self._loop_end_ms is None:
            if pos - self._loop_start_ms < 500:
                self._toast.show_message("O ponto B deve ser pelo menos 0,5 s depois do ponto A.", "info", 2400)
                return
            self._loop_end_ms = pos
            self._toast.show_message(
                f"Repetindo de {format_time(self._loop_start_ms)} até {format_time(pos)}.", "success", 2400
            )
        else:
            self._loop_start_ms = None
            self._loop_end_ms = None
            self._toast.show_message("Loop A–B desligado.", "info", 2000)
        if dialog is not None:
            dialog.set_loop_state(self._loop_start_ms, self._loop_end_ms)

    def _on_replaygain_toggled(self) -> None:
        self._store.replay_gain = not self._store.replay_gain
        self._apply_replaygain_for(self._current_track)
        self._schedule_save()

    def open_sleep_timer(self) -> None:
        active = self._sleep_deadline_mono is not None or self._sleep_end_of_track
        status = ""
        if self._sleep_end_of_track:
            status = "Ativo: a música será pausada no fim desta faixa."
        elif self._sleep_deadline_mono is not None:
            rem_min = max(1, int((self._sleep_deadline_mono - time.monotonic() + 59) // 60))
            status = f"Ativo: cerca de {rem_min} min restante(s)."
        dialog = SleepTimerDialog(self, status_text=status, active=active)
        dialog.minutesSelected.connect(self.start_sleep_timer)
        dialog.endOfTrackSelected.connect(self.start_sleep_end_of_track)
        dialog.cancelTimerRequested.connect(self._cancel_sleep_timer)
        dialog.exec()

    def start_sleep_timer(self, minutes: int) -> None:
        self._sleep_end_of_track = False
        self._sleep_deadline_mono = time.monotonic() + max(1, int(minutes)) * 60.0
        self._now_page.set_sleep_timer_state(True, f"Timer para dormir: {minutes} min")
        self._toast.show_message(f"Timer para dormir: {minutes} min.", "success", 2600)

    def start_sleep_end_of_track(self) -> None:
        self._sleep_deadline_mono = None
        self._sleep_end_of_track = True
        self._now_page.set_sleep_timer_state(True, "Timer para dormir: fim desta faixa")
        self._toast.show_message("A música será pausada no fim desta faixa.", "success", 2600)

    def _cancel_sleep_timer(self, *, notify: bool = True) -> None:
        self._sleep_deadline_mono = None
        self._sleep_end_of_track = False
        if hasattr(self._player, "set_fade_multiplier"):
            self._player.set_fade_multiplier(1.0)
        self._now_page.set_sleep_timer_state(False)
        if notify:
            self._toast.show_message("Timer para dormir desligado.", "info", 2200)

    def _on_stage_mode_toggled(self, enabled: bool) -> None:
        self._sidebar.setVisible(not enabled)
        self._bar.setVisible(not enabled)

    def toggle_hands_free(self) -> None:
        enabled = not self._store.hands_free
        self._store.hands_free = enabled
        self._now_page.set_hands_free(enabled)
        set_keep_screen_on(enabled)
        self._schedule_save()
        self._toast.show_message(
            "Modo handsfree ativado (tela sempre acesa)." if enabled else "Modo handsfree desligado.",
            "info",
            2400,
        )

    def _current_lyric_snippet(self) -> str:
        if self._lyrics is None or not self._lyrics.lines:
            return ""
        lines = self._lyrics.lines
        if self._lyrics.synced and self._lyrics.timed_count > 0:
            active_idx = self._lyrics.active_index(max(0, self._position_ms + self._offset_ms))
            start = max(0, active_idx if active_idx >= 0 else 0)
        else:
            start = 0
        chunk = [line.text for line in lines[start : start + 4] if line.text.strip()]
        return "\n".join(chunk)

    def open_lyric_poster(self) -> None:
        if self._current_track is None:
            return
        snippet = self._current_lyric_snippet()
        if not snippet:
            self._toast.show_message("Esta música não tem letra para compartilhar.", "info", 2600)
            return
        dialog = LyricPosterDialog(self._current_track, snippet, self._provider, self)
        dialog.exec()
        if dialog.saved_path:
            self._toast.show_message(f"Imagem da letra salva em {dialog.saved_path}", "success", 3400)
        elif dialog.copied:
            self._toast.show_message("Imagem da letra copiada!", "success", 2400)

    # ---------------------------------------------------------------- backup
    def export_backup(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar backup do Love Your Song",
            str(Path.home() / "love-your-song-backup.json"),
            "Backup JSON (*.json)",
        )
        if not path:
            return
        try:
            payload = self._store.export_backup()
            Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            self._toast.show_message("Backup exportado com sucesso!", "success", 2800)
        except OSError as exc:
            self._toast.show_message(f"Não foi possível exportar o backup: {exc}", "error", 4000)

    def import_backup(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Importar backup do Love Your Song",
            str(Path.home()),
            "Backup JSON (*.json)",
        )
        if not path:
            return
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            self._toast.show_message(f"Backup inválido: {exc}", "error", 4000)
            return
        if not self._store.import_backup(raw):
            self._toast.show_message("Arquivo não contém dados de backup válidos.", "error", 3600)
            return
        self._store.save()
        self._favorites = {normalize_key(p) for p in self._store.favorites}
        self._library_page.set_favorite_keys(self._favorites)
        self._library_page.set_sort_mode(self._store.sort_mode)
        self._library_page.set_history(self._store.recent_keys, self._store.play_counts)
        self._refresh_library_tags()
        self._refresh_sidebar()
        self.apply_appearance(self._store.appearance, persist=False)
        self.start_scan()
        self._toast.show_message("Backup restaurado com sucesso!", "success", 3200)

    # ---------------------------------------------------------- persistência
    def _schedule_save(self) -> None:
        self._save_timer.start()

    def _save_now(self) -> None:
        self._save_timer.stop()
        self._store.save()

    # ------------------------------------------------------------- eventos
    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self._stack and event.type() == QEvent.Type.Resize:
            self._toast.reposition()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._toast.reposition()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._title_bar_applied:
            self._title_bar_applied = True
            theme.apply_dark_title_bar(self)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._tick_timer.stop()
        if self._store.hands_free:
            set_keep_screen_on(False)
        try:
            shutdown = getattr(self._player, "shutdown", None)
            if callable(shutdown):
                shutdown()
        except Exception:
            pass
        thread = self._scan_thread
        if thread is not None and thread.isRunning():
            thread.requestInterruption()
            thread.wait(4000)
        self._scan_thread = None
        self._save_now()
        super().closeEvent(event)
