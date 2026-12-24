"""Camada fina sobre QMediaPlayer / QAudioOutput (sinais em milissegundos)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer


class AudioPlayer(QObject):
    positionChanged = Signal(int)
    durationChanged = Signal(int)
    playingChanged = Signal(bool)
    ended = Signal()
    errorOccurred = Signal(str)

    def __init__(self, parent: QObject | None = None, volume: int = 85) -> None:
        super().__init__(parent)
        self._player = QMediaPlayer(self)
        self._output = QAudioOutput(self)
        self._output.setVolume(max(0.0, min(1.0, volume / 100.0)))
        self._player.setAudioOutput(self._output)
        self._has_media = False
        self._shutting_down = False

        self._player.positionChanged.connect(self._on_position_changed)
        self._player.durationChanged.connect(self._on_duration_changed)
        self._player.playbackStateChanged.connect(self._on_playback_state_changed)
        self._player.mediaStatusChanged.connect(self._on_media_status_changed)
        self._player.errorOccurred.connect(self._on_error)

    # -- mídia -------------------------------------------------------------
    def load(self, path: str | Path) -> None:
        self._shutting_down = False
        self._player.stop()
        self._has_media = True
        self._player.setSource(QUrl.fromLocalFile(str(Path(path).resolve())))

    def unload(self) -> None:
        self._player.stop()
        self._has_media = False
        self._player.setSource(QUrl())

    def shutdown(self) -> None:
        self._shutting_down = True
        self._player.stop()
        self._has_media = False
        self._player.setSource(QUrl())

    def has_media(self) -> bool:
        return self._has_media

    # -- transporte --------------------------------------------------------
    def play(self) -> None:
        if not self._has_media:
            return
        at_end = self._player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia
        duration = self.duration()
        if at_end or (duration > 0 and self.position() >= duration):
            self._player.setPosition(0)
        self._player.play()

    def pause(self) -> None:
        self._player.pause()

    def stop(self) -> None:
        self._player.stop()

    def toggle(self) -> None:
        if self.is_playing():
            self.pause()
        else:
            self.play()

    def seek(self, ms: int) -> None:
        if not self._has_media:
            return
        duration = self.duration()
        target = max(0, int(ms))
        if duration > 0:
            target = min(target, duration)
        self._player.setPosition(target)

    def skip(self, delta_ms: int) -> None:
        self.seek(self.position() + int(delta_ms))

    def set_volume(self, percent: int) -> None:
        self._output.setVolume(max(0.0, min(1.0, int(percent) / 100.0)))

    def volume(self) -> int:
        return int(round(self._output.volume() * 100))

    # -- estado ------------------------------------------------------------
    def position(self) -> int:
        return max(0, int(self._player.position()))

    def duration(self) -> int:
        return max(0, int(self._player.duration()))

    def is_playing(self) -> bool:
        return self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    # -- adaptadores -------------------------------------------------------
    def _on_position_changed(self, ms: int) -> None:
        self.positionChanged.emit(max(0, int(ms)))

    def _on_duration_changed(self, ms: int) -> None:
        self.durationChanged.emit(max(0, int(ms)))

    def _on_playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        self.playingChanged.emit(state == QMediaPlayer.PlaybackState.PlayingState)

    def _on_media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.ended.emit()

    def _on_error(self, error: QMediaPlayer.Error, error_string: str) -> None:
        if error == QMediaPlayer.Error.NoError or self._shutting_down:
            return
        message = (error_string or "").strip() or "Não foi possível reproduzir este arquivo de áudio."
        self.errorOccurred.emit(message)
