"""Leitura heurística de etiquetas ReplayGain embutidas (ID3/FLAC/Vorbis/MP4/OGG)."""

from __future__ import annotations

import re
from pathlib import Path

_TRACK_RE = re.compile(
    r"replaygain_track_gain[^0-9+\-]{0,24}([+\-]?\d+(?:[.,]\d+)?)\s*db",
    re.IGNORECASE,
)
_ALBUM_RE = re.compile(
    r"replaygain_album_gain[^0-9+\-]{0,24}([+\-]?\d+(?:[.,]\d+)?)\s*db",
    re.IGNORECASE,
)
_CHUNK_SIZE = 256 * 1024


def _find_gain(data: bytes, pattern: re.Pattern[str]) -> float | None:
    for encoding in ("latin-1", "utf-16-le"):
        try:
            text = data.decode(encoding, errors="ignore")
        except Exception:
            continue
        match = pattern.search(text)
        if not match:
            continue
        raw = match.group(1).replace(",", ".")
        try:
            value = float(raw)
        except ValueError:
            continue
        if -40.0 <= value <= 40.0:
            return value
    return None


def parse_replaygain_bytes(data: bytes) -> float | None:
    """Extrai o ganho em dB (track tem prioridade sobre album), ou ``None``."""
    if not data:
        return None
    track = _find_gain(data, _TRACK_RE)
    if track is not None:
        return track
    return _find_gain(data, _ALBUM_RE)


def read_replaygain(path: str | Path) -> float | None:
    """Lê ReplayGain do início (e fim, se o arquivo for maior) do áudio."""
    try:
        file_path = Path(path)
        size = file_path.stat().st_size
        if size <= 0:
            return None
        with file_path.open("rb") as fh:
            head = fh.read(_CHUNK_SIZE)
            gain = parse_replaygain_bytes(head)
            if gain is not None:
                return gain
            if size > _CHUNK_SIZE:
                fh.seek(max(0, size - _CHUNK_SIZE))
                tail = fh.read(_CHUNK_SIZE)
                return parse_replaygain_bytes(tail)
    except OSError:
        return None
    return None


def replay_gain_factor(gain_db: float | None) -> float:
    """Fator linear de atenuação para o ganho em dB (ganhos positivos ficam em 1.0)."""
    if gain_db is None or gain_db >= 0.0:
        return 1.0
    factor = 10.0 ** (gain_db / 20.0)
    return max(0.05, min(1.0, factor))
