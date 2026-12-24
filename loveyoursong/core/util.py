"""Pequenos utilitários de texto e tempo compartilhados pelo núcleo e pela interface."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

_INVALID_NAME_RE = re.compile(r'[\\/:*?"<>|]+')
_LEADING_TRACK_RE = re.compile(r"^\s*(\d{1,3})[\s.\-_)]+")


def format_time(ms: int, *, show_hours: bool = False) -> str:
    """Formata milissegundos como ``m:ss`` (ou ``h:mm:ss`` quando pedido)."""
    total_seconds = max(0, int(ms)) // 1000
    hours, rest = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    if show_hours and hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def format_total_time(ms: int) -> str:
    """Duração total de uma coleção, por exemplo ``3 h 12 min`` ou ``48 min``."""
    minutes = max(0, int(ms)) // 60000
    if minutes >= 60:
        hours, mins = divmod(minutes, 60)
        return f"{hours} h {mins:02d} min" if mins else f"{hours} h"
    if minutes >= 1:
        return f"{minutes} min"
    seconds = max(0, int(ms)) // 1000
    return f"{seconds} s"


def normalize_text(text: str) -> str:
    """Minúsculas e sem acentos, para busca e ordenação amigáveis em português."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(stripped.casefold().split())


def natural_key(text: str) -> tuple:
    """Chave de ordenação que coloca ``Faixa 2`` antes de ``Faixa 10``."""
    normalized = normalize_text(text)
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part)
        for part in re.split(r"(\d+)", normalized)
        if part
    )


def is_unknown_artist(artist: str) -> bool:
    return normalize_text(artist) in ("", "artista desconhecido", "unknown artist")


def split_artist_title(stem: str) -> tuple[str, str]:
    """Separa ``Artista - Título`` do nome do arquivo; devolve (título, artista)."""
    base = _LEADING_TRACK_RE.sub("", stem).strip()
    if " - " in base:
        left, right = base.split(" - ", 1)
        left, right = left.strip(), right.strip()
        if left and right:
            return right, left
    return base.strip() or stem, ""


def safe_file_stem(text: str) -> str:
    cleaned = _INVALID_NAME_RE.sub(" ", text).strip().rstrip(".")
    return cleaned or "musica"


def hidden_name(path: str | Path) -> bool:
    try:
        return Path(path).name.startswith(".")
    except Exception:
        return False


def shorten(text: str, limit: int = 48) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"
