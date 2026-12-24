"""Leitura e interpretação de arquivos ``.lrc`` (simples e sincronizados).

Regras principais:

* ``[mm:ss.xx]``, ``[mm:ss.xxx]``, ``[mm:ss]`` e ``[mm:ss:xx]`` viram tempos em ms.
* Vários tempos na mesma linha (``[00:10.00][01:20.00]refrão``) geram um verso por tempo.
* Tags conhecidas (``ti``, ``ar``, ``al``, ``by``, ``offset``, ``length``…) vão para
  ``Lyrics.metadata``; tags desconhecidas são preservadas.
* ``[offset:N]`` positivo antecipa a letra em N ms (o tempo efetivo é ``tempo - offset``),
  que é a convenção usada pela maioria dos reprodutores.
* Letras com marcação de palavra (LRC aprimorado, ``<mm:ss.xx>``) guardam os tempos de
  cada pedaço para o preenchimento tipo karaokê.
* Linhas sem tempo nenhum formam uma letra sem sincronia (``synced=False``).

O módulo não importa Qt: é só texto e matemática.
"""

from __future__ import annotations

import os
import re
from bisect import bisect_right
from dataclasses import dataclass, field
from pathlib import Path

_TIME_TAG_RE = re.compile(r"^\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_META_TAG_RE = re.compile(r"^\[([A-Za-z][A-Za-z0-9#_+-]*):(.*)\]\s*$")
_INLINE_TIME_RE = re.compile(r"<(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?>")
_LRC_EXTENSIONS = (".lrc",)


def _fraction_to_ms(fraction: str | None) -> int:
    if not fraction:
        return 0
    digits = fraction[:3]
    if len(digits) == 1:
        return int(digits) * 100
    if len(digits) == 2:
        return int(digits) * 10
    return int(digits)


def decode_lrc_bytes(data: bytes) -> str:
    """Decodifica o arquivo aceitando UTF-8 (com ou sem BOM), UTF-16 e Windows-1252."""
    if not data:
        return ""
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig", errors="replace")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            pass
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


@dataclass(frozen=True)
class Word:
    """Um pedaço da letra (palavra ou trecho) com tempo absoluto opcional em ms."""

    text: str
    start_ms: int | None = None


@dataclass(frozen=True)
class LyricLine:
    """Um verso. ``start_ms`` é ``None`` em letras sem sincronia."""

    start_ms: int | None
    text: str
    words: tuple[Word, ...] = ()

    @property
    def synced(self) -> bool:
        return self.start_ms is not None

    @property
    def has_word_timing(self) -> bool:
        return len(self.words) > 1 and all(word.start_ms is not None for word in self.words)


@dataclass(frozen=True)
class Lyrics:
    lines: tuple[LyricLine, ...]
    metadata: dict[str, str] = field(default_factory=dict)
    synced: bool = False
    source: str = ""

    # Índices das linhas com tempo, em ordem crescente de tempo.
    _timed_indices: tuple[int, ...] = field(init=False, repr=False, compare=False)
    _timed_starts: tuple[int, ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        timed = sorted(
            ((line.start_ms, index) for index, line in enumerate(self.lines) if line.start_ms is not None),
            key=lambda pair: pair[0],
        )
        object.__setattr__(self, "_timed_indices", tuple(index for _, index in timed))
        object.__setattr__(self, "_timed_starts", tuple(start for start, _ in timed))

    # -- metadados ---------------------------------------------------------
    def meta(self, key: str, default: str = "") -> str:
        return self.metadata.get(key.casefold(), default)

    @property
    def title(self) -> str:
        return self.meta("ti")

    @property
    def artist(self) -> str:
        return self.meta("ar")

    @property
    def album(self) -> str:
        return self.meta("al")

    @property
    def offset_ms(self) -> int:
        raw = self.meta("offset").strip()
        try:
            return int(float(raw.replace(",", ".")))
        except ValueError:
            return 0

    @property
    def timed_count(self) -> int:
        return len(self._timed_indices)

    @property
    def is_empty(self) -> bool:
        return not self.lines

    # -- consultas de tempo ------------------------------------------------
    def active_index(self, position_ms: int) -> int:
        """Índice do verso que está tocando em ``position_ms``; ``-1`` antes do primeiro."""
        if not self._timed_starts:
            return -1
        slot = bisect_right(self._timed_starts, int(position_ms)) - 1
        if slot < 0:
            return -1
        return self._timed_indices[slot]

    def line_start_ms(self, index: int) -> int | None:
        if 0 <= index < len(self.lines):
            return self.lines[index].start_ms
        return None

    def line_end_ms(self, index: int, fallback_duration_ms: int | None = None) -> int | None:
        """Quando o verso termina: início do próximo verso com tempo, ou a duração."""
        if not (0 <= index < len(self.lines)):
            return None
        start = self.lines[index].start_ms
        if start is None:
            return None
        if index in self._timed_indices:
            slot = self._timed_indices.index(index)
            if slot + 1 < len(self._timed_indices):
                return self._timed_starts[slot + 1]
        if fallback_duration_ms is not None and fallback_duration_ms > start:
            return int(fallback_duration_ms)
        return None


@dataclass
class _RawEntry:
    order: int
    timestamps: tuple[int, ...]
    text: str


def _parse_inline_words(text: str, line_start_ms: int | None, offset_ms: int) -> tuple[str, tuple[Word, ...]]:
    """Separa ``<mm:ss.xx>`` do texto e devolve (texto limpo, palavras com tempo)."""
    if "<" not in text:
        return text, ()
    matches = list(_INLINE_TIME_RE.finditer(text))
    if not matches:
        return text, ()

    words: list[Word] = []
    prefix = text[: matches[0].start()]
    if prefix.strip():
        words.append(Word(prefix, line_start_ms))

    for position, match in enumerate(matches):
        end = matches[position + 1].start() if position + 1 < len(matches) else len(text)
        chunk = text[match.end() : end]
        if not chunk:
            continue
        minutes = int(match.group(1))
        seconds = int(match.group(2))
        raw_ms = (minutes * 60 + seconds) * 1000 + _fraction_to_ms(match.group(3))
        start_ms = max(0, raw_ms - offset_ms)
        if not chunk.strip() and words:
            # Espaço entre dois pedaços pertence ao pedaço anterior.
            words[-1] = Word(words[-1].text + chunk, words[-1].start_ms)
        else:
            words.append(Word(chunk, start_ms))

    if words and words[0].start_ms is None:
        words[0] = Word(words[0].text, line_start_ms)

    clean_text = re.sub(r"[ \t]{2,}", " ", "".join(word.text for word in words)).strip()
    if len([word for word in words if word.text.strip()]) > 1:
        return clean_text, tuple(words)
    return clean_text, ()


def parse_lrc_text(text: str, *, source: str = "") -> Lyrics:
    """Interpreta o conteúdo de um ``.lrc`` e devolve :class:`Lyrics`."""
    metadata: dict[str, str] = {}
    entries: list[_RawEntry] = []
    order = 0

    for raw_line in (text or "").splitlines():
        line = raw_line.replace("\x00", "").lstrip("\ufeff").strip()
        if not line:
            continue

        timestamps: list[int] = []
        rest = line
        while rest.startswith("["):
            time_match = _TIME_TAG_RE.match(rest)
            if not time_match:
                break
            minutes = int(time_match.group(1))
            seconds = int(time_match.group(2))
            milliseconds = (minutes * 60 + seconds) * 1000 + _fraction_to_ms(time_match.group(3))
            timestamps.append(milliseconds)
            rest = rest[time_match.end() :].lstrip()

        if timestamps:
            entries.append(_RawEntry(order=order, timestamps=tuple(timestamps), text=rest.strip()))
            order += 1
            continue

        meta_match = _META_TAG_RE.match(line)
        if meta_match:
            metadata[meta_match.group(1).casefold()] = meta_match.group(2).strip()
            continue

        entries.append(_RawEntry(order=order, timestamps=(), text=line))
        order += 1

    offset_ms = 0
    raw_offset = metadata.get("offset", "").strip()
    if raw_offset:
        try:
            offset_ms = int(float(raw_offset.replace(",", ".")))
        except ValueError:
            offset_ms = 0

    lines: list[LyricLine] = []
    has_timed = any(entry.timestamps for entry in entries)

    for entry in entries:
        if not entry.timestamps:
            if entry.text:
                lines.append(LyricLine(None, entry.text, ()))
            continue
        single_timestamp = len(entry.timestamps) == 1
        for raw_start in entry.timestamps:
            effective_start = max(0, int(raw_start) - offset_ms)
            clean_text, words = _parse_inline_words(entry.text, effective_start, offset_ms)
            if not clean_text:
                continue
            if not single_timestamp:
                words = ()
            lines.append(LyricLine(effective_start, clean_text, words))

    if has_timed:
        timed = sorted(
            (line for line in lines if line.start_ms is not None),
            key=lambda line: line.start_ms or 0,
        )
        untimed = [line for line in lines if line.start_ms is None]
        lines = timed + untimed

    return Lyrics(lines=tuple(lines), metadata=metadata, synced=has_timed, source=source)


def load_lyrics(path: str | Path) -> Lyrics:
    """Lê um ``.lrc`` do disco (detectando a codificação) e interpreta."""
    file_path = Path(path)
    data = file_path.read_bytes()
    return parse_lrc_text(decode_lrc_bytes(data), source=str(file_path))


def find_sidecar_lrc(audio_path: str | Path) -> Path | None:
    """Procura ``NomeDoAudio.lrc`` na mesma pasta (sem diferenciar maiúsculas)."""
    audio = Path(audio_path)
    try:
        folder = audio.parent
        wanted = (audio.stem + ".lrc").casefold()
        exact = folder / (audio.stem + ".lrc")
        if exact.is_file():
            return exact
        for entry in folder.iterdir():
            if entry.is_file() and entry.name.casefold() == wanted:
                return entry
    except OSError:
        return None
    return None


def build_sidecar_lrc_index(folder: str | Path) -> dict[str, Path]:
    """Lista uma pasta uma única vez e mapeia ``nome.lrc`` em minúsculas para o caminho."""
    index: dict[str, Path] = {}
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                name = entry.name.casefold()
                if not name.endswith(".lrc"):
                    continue
                try:
                    if entry.is_file():
                        index[name] = Path(entry.path)
                except OSError:
                    continue
    except OSError:
        pass
    return index


def looks_like_lrc(path: str | Path) -> bool:
    return Path(path).suffix.casefold() in _LRC_EXTENSIONS
