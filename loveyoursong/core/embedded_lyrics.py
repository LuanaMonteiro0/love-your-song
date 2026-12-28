"""Leitura de letras embutidas nas etiquetas de arquivos de áudio (via mutagen).

Suporta:
- MP3 / ID3v2: quadros ``USLT`` (texto) e ``SYLT`` (sincronizada)
- FLAC / OGG / OPUS (Vorbis comments): ``LYRICS``, ``UNSYNCEDLYRICS``, ``SYNCEDLYRICS``
- MP4 / M4A / ALAC: átomo ``©lyr``

Se o texto encontrado tiver marcações de tempo ``[mm:ss.xx]``, o parser de LRC
automaticamente o trata como letra sincronizada.
"""

from __future__ import annotations

from pathlib import Path

from .lrc import Lyrics, parse_lrc_text


def _format_lrc_timestamp(ms: int) -> str:
    safe = max(0, int(ms))
    minutes = safe // 60_000
    seconds = (safe % 60_000) // 1000
    centis = (safe % 1000) // 10
    return f"[{minutes:02d}:{seconds:02d}.{centis:02d}]"


def _extract_id3_lyrics(path: Path) -> str:
    from mutagen.id3 import ID3, ID3NoHeaderError

    try:
        tags = ID3(str(path))
    except ID3NoHeaderError:
        return ""
    except Exception:
        return ""

    # Prefere SYLT (sincronizada) se existir.
    for key in sorted(tags.keys()):
        if not key.startswith("SYLT"):
            continue
        frame = tags[key]
        entries = getattr(frame, "text", None)
        if not entries:
            continue
        lines: list[str] = []
        for entry in entries:
            if not isinstance(entry, (tuple, list)) or len(entry) < 2:
                continue
            text = str(entry[0] or "").strip()
            try:
                timestamp_ms = int(entry[1])
            except (TypeError, ValueError):
                continue
            if text:
                lines.append(f"{_format_lrc_timestamp(timestamp_ms)}{text}")
        if lines:
            return "\n".join(lines)

    for key in sorted(tags.keys()):
        if not key.startswith("USLT"):
            continue
        frame = tags[key]
        text = str(getattr(frame, "text", "") or "").strip()
        if text:
            return text
    return ""


def _extract_generic_lyrics(path: Path) -> str:
    from mutagen import File as MutagenFile

    audio = MutagenFile(str(path))
    if audio is None or audio.tags is None:
        return ""
    tags = audio.tags

    # MP4/M4A/ALAC: ©lyr
    for mp4_key in ("\xa9lyr",):
        try:
            if mp4_key in tags:
                val = tags[mp4_key]
                text = val[0] if isinstance(val, (list, tuple)) and val else val
                text_str = str(text or "").strip()
                if text_str:
                    return text_str
        except Exception:
            pass

    # Vorbis comments (FLAC / OGG / OPUS) e outras chaves comuns
    for key in ("SYNCEDLYRICS", "LYRICS", "UNSYNCEDLYRICS"):
        for candidate in (key, key.lower()):
            try:
                if candidate in tags:
                    val = tags[candidate]
                    text = val[0] if isinstance(val, (list, tuple)) and val else val
                    text_str = str(text or "").strip()
                    if text_str:
                        return text_str
            except Exception:
                pass
    return ""


def load_embedded_lyrics(path: str | Path) -> Lyrics | None:
    """Lê letra embutida no arquivo de áudio e devolve ``Lyrics`` ou ``None``."""
    file_path = Path(path)
    if not file_path.is_file():
        return None
    suffix = file_path.suffix.casefold()
    raw = ""
    try:
        if suffix == ".mp3":
            raw = _extract_id3_lyrics(file_path)
        if not raw:
            raw = _extract_generic_lyrics(file_path)
    except Exception:
        return None

    clean = raw.replace("\x00", "").strip().lstrip("\ufeff")
    if not clean:
        return None
    lyrics = parse_lrc_text(clean, source="tags")
    return lyrics if lyrics.lines else None
