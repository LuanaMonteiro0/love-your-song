"""Biblioteca local: leitura de etiquetas, capas e varredura de pastas.

Usa ``mutagen`` para ler título, artista, álbum, duração, qualidade e capa
embutida. Quando o arquivo não tem etiquetas, o nome do arquivo é aproveitado
(``Artista - Título.mp3``). Nada aqui depende de Qt.
"""

from __future__ import annotations

import base64
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Iterable

from .util import natural_key, normalize_text, split_artist_title

AUDIO_EXTENSIONS: tuple[str, ...] = (
    ".mp3",
    ".flac",
    ".wav",
    ".ogg",
    ".opus",
    ".m4a",
    ".mp4",
    ".alac",
    ".aac",
    ".wma",
)
_AUDIO_SET = frozenset(AUDIO_EXTENSIONS)
FOLDER_COVER_NAMES: tuple[str, ...] = ("cover", "folder", "front", "album", "capa")
_FOLDER_COVER_EXTENSIONS: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".webp")
_SCAN_WORKERS = 2
_ID3_TEXT_FRAMES = ("TIT2", "TPE1", "TALB", "TRCK")
_ID3_SELECTED_FRAMES: dict | None = None
_ID3_COVER_FRAMES: dict | None = None


@dataclass(frozen=True)
class Track:
    """Uma faixa de áudio da biblioteca."""

    path: str
    title: str
    artist: str = ""
    album: str = ""
    duration_ms: int = 0
    track_no: int = 0
    format: str = ""
    sample_rate: int = 0
    bits_per_sample: int = 0
    bitrate: int = 0
    size: int = 0
    mtime: float = 0.0

    @property
    def format_label(self) -> str:
        parts = [self.format or Path(self.path).suffix.lstrip(".").upper() or "ÁUDIO"]
        if self.sample_rate:
            parts.append(f"{self.sample_rate / 1000:g} kHz")
        if self.bits_per_sample:
            parts.append(f"{self.bits_per_sample} bits")
        return " · ".join(parts)

    @property
    def folder(self) -> str:
        return str(Path(self.path).parent)

    @property
    def stem(self) -> str:
        return Path(self.path).stem

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Track":
        allowed = cls.__dataclass_fields__.keys()
        return cls(**{key: data.get(key, cls.__dataclass_fields__[key].default) for key in allowed if key in data})

    def search_blob(self) -> str:
        return normalize_text(f"{self.title} {self.artist} {self.album} {Path(self.path).stem}")


def is_supported_audio(path: str | Path) -> bool:
    return Path(path).suffix.casefold() in _AUDIO_SET


def _first(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return str(value[0]).strip() if value else ""
    return str(value).strip()


def _tag_value(tags: object, names: Iterable[str]) -> str:
    """Procura a primeira chave disponível, sem depender do tipo de etiqueta."""
    if not tags:
        return ""
    for name in names:
        for candidate in (name, name.casefold()):
            try:
                if candidate in tags:  # type: ignore[operator]
                    value = _first(tags[candidate])  # type: ignore[index]
                    if value:
                        return value
            except Exception:
                continue
    return ""


def _parse_track_number(raw: str) -> int:
    digits = ""
    for char in raw.strip():
        if char.isdigit():
            digits += char
        else:
            break
    return int(digits) if digits else 0


def _fallback_names(path: Path) -> tuple[str, str]:
    title, artist = split_artist_title(path.stem)
    return title, artist


def _selected_id3_frames() -> dict:
    """Apenas os quadros necessários: evita decodificar capas/letras gigantes no ID3."""
    global _ID3_SELECTED_FRAMES
    if _ID3_SELECTED_FRAMES is None:
        from mutagen.id3 import Frames, Frames_2_2

        wanted = {name: Frames[name] for name in _ID3_TEXT_FRAMES if name in Frames}
        for raw_name, frame_cls in Frames_2_2.items():
            alias = raw_name.rstrip("\x00")
            if alias and frame_cls.__base__.__name__ in _ID3_TEXT_FRAMES:
                wanted[alias] = frame_cls
        _ID3_SELECTED_FRAMES = wanted
    return _ID3_SELECTED_FRAMES


def _selected_cover_frames() -> dict:
    global _ID3_COVER_FRAMES
    if _ID3_COVER_FRAMES is None:
        from mutagen.id3 import Frames, Frames_2_2

        wanted: dict = {}
        if "APIC" in Frames:
            wanted["APIC"] = Frames["APIC"]
        for raw_name, frame_cls in Frames_2_2.items():
            alias = raw_name.rstrip("\x00")
            if alias and frame_cls.__base__.__name__ == "APIC":
                wanted[alias] = frame_cls
        _ID3_COVER_FRAMES = wanted
    return _ID3_COVER_FRAMES


def _looks_like_mpeg_audio(file_path: Path) -> bool:
    """Distingue MP3 de arquivos MP4 renomeados como .mp3 (comuns em downloads)."""
    try:
        with file_path.open("rb") as handle:
            head = handle.read(10)
    except OSError:
        return False
    if head.startswith(b"ID3"):
        return True
    return len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0


def _looks_like_mp4_container(file_path: Path) -> bool:
    """Reconhece contêiner MP4/M4A (inclusive ALAC) pelo cabeçalho ``ftyp``."""
    try:
        with file_path.open("rb") as handle:
            head = handle.read(12)
    except OSError:
        return False
    return len(head) >= 8 and head[4:8] == b"ftyp"


def _open_audio_file(file_path: Path, *, easy: bool = False):
    """Abre o áudio escolhendo MP4/M4A/ALAC explicitamente quando necessário."""
    try:
        suffix = file_path.suffix.casefold()
        if suffix in (".m4a", ".mp4", ".alac") or _looks_like_mp4_container(file_path):
            if easy:
                from mutagen.easymp4 import EasyMP4

                return EasyMP4(str(file_path))
            from mutagen.mp4 import MP4

            return MP4(str(file_path))
        import mutagen

        return mutagen.File(str(file_path), easy=easy)
    except Exception:
        return None


def _format_label(file_path: Path, info: object | None) -> str:
    """Mostra ALAC explicitamente quando o codec é Apple Lossless."""
    suffix = file_path.suffix.lstrip(".").upper() or "ÁUDIO"
    codec = str(getattr(info, "codec", "") or "").strip().casefold()
    description = str(getattr(info, "codec_description", "") or "").strip().casefold()
    if suffix == "ALAC" or codec == "alac" or description == "alac":
        return "ALAC"
    return suffix


def _id3_frame_text(tags: object, key: str) -> str:
    if tags is None:
        return ""
    try:
        frame = tags.get(key)  # type: ignore[attr-defined]
    except Exception:
        return ""
    if frame is None:
        return ""
    raw = getattr(frame, "text", None)
    if isinstance(raw, (list, tuple)):
        return str(raw[0]).strip() if raw else ""
    return str(raw or "").strip()


def _read_mpeg_metadata(file_path: Path) -> dict | None:
    """Leitura rápida de MP3: etiquetas ID3 selecionadas + informações do fluxo MPEG."""
    if not _looks_like_mpeg_audio(file_path):
        return None
    from mutagen.id3 import ID3
    from mutagen.mp3 import MPEGInfo

    tags = None
    try:
        tags = ID3(str(file_path), known_frames=_selected_id3_frames())
    except Exception:
        tags = None
    title = _id3_frame_text(tags, "TIT2")
    artist = _id3_frame_text(tags, "TPE1")
    album = _id3_frame_text(tags, "TALB")
    track_no = _parse_track_number(_id3_frame_text(tags, "TRCK"))

    duration_ms = sample_rate = bits = bitrate = 0
    try:
        with file_path.open("rb") as handle:
            info = MPEGInfo(handle)
        duration_ms = max(0, int(round(float(getattr(info, "length", 0.0) or 0.0) * 1000)))
        sample_rate = int(getattr(info, "sample_rate", 0) or 0)
        bits = int(getattr(info, "bits_per_sample", 0) or 0)
        bitrate = int(getattr(info, "bitrate", 0) or 0)
    except Exception:
        pass
    return {
        "title": title,
        "artist": artist,
        "album": album,
        "track_no": track_no,
        "duration_ms": duration_ms,
        "sample_rate": sample_rate,
        "bits": bits,
        "bitrate": bitrate,
    }


def read_track(path: str | Path) -> Track:
    """Lê uma faixa do disco; nunca levanta exceção por arquivo corrompido."""
    file_path = Path(path)
    absolute = os.path.normpath(os.path.abspath(str(file_path)))
    try:
        stat = file_path.stat()
        size, mtime = int(stat.st_size), float(stat.st_mtime)
    except OSError:
        size, mtime = 0, 0.0

    title = artist = album = ""
    duration_ms = track_no = sample_rate = bits = bitrate = 0

    metadata = None
    if file_path.suffix.casefold() == ".mp3":
        metadata = _read_mpeg_metadata(file_path)
    detected_format = file_path.suffix.lstrip(".").upper() or "ÁUDIO"
    if metadata is not None:
        title = metadata["title"]
        artist = metadata["artist"]
        album = metadata["album"]
        track_no = metadata["track_no"]
        duration_ms = metadata["duration_ms"]
        sample_rate = metadata["sample_rate"]
        bits = metadata["bits"]
        bitrate = metadata["bitrate"]
    else:
        audio = _open_audio_file(file_path, easy=True)
        if audio is not None:
            info = getattr(audio, "info", None)
            try:
                duration_ms = max(0, int(round(float(getattr(info, "length", 0.0) or 0.0) * 1000)))
                sample_rate = int(getattr(info, "sample_rate", 0) or 0)
                bits = int(getattr(info, "bits_per_sample", 0) or 0)
                bitrate = int(getattr(info, "bitrate", 0) or 0)
            except Exception:
                pass
            detected_format = _format_label(file_path, info)
            tags = getattr(audio, "tags", None)
            title = _tag_value(tags, ("title", "TIT2", "\xa9nam", "Title"))
            artist = _tag_value(tags, ("artist", "TPE1", "\xa9ART", "Author", "WM/Author"))
            album = _tag_value(tags, ("album", "TALB", "\xa9alb", "WM/AlbumTitle"))
            track_no = _parse_track_number(
                _tag_value(tags, ("tracknumber", "TRCK", "trkn", "WM/TrackNumber"))
            )
        elif file_path.suffix.casefold() == ".alac":
            detected_format = "ALAC"

    fallback_title, fallback_artist = _fallback_names(file_path)
    if not title:
        title = fallback_title
    if not artist:
        artist = fallback_artist
    if not album:
        album = ""

    return Track(
        path=absolute,
        title=title.strip() or file_path.stem,
        artist=artist.strip(),
        album=album.strip(),
        duration_ms=duration_ms,
        track_no=track_no,
        format=detected_format,
        sample_rate=sample_rate,
        bits_per_sample=bits,
        bitrate=bitrate,
        size=size,
        mtime=mtime,
    )


def read_cover_art(path: str | Path) -> bytes | None:
    """Extrai a capa embutida no áudio (ID3/APIC, FLAC, MP4, OGG), se houver."""
    file_path = Path(path)
    if file_path.suffix.casefold() == ".mp3" and _looks_like_mpeg_audio(file_path):
        try:
            from mutagen.id3 import ID3

            tags = ID3(str(file_path), known_frames=_selected_cover_frames())
        except Exception:
            tags = None
        if tags is not None:
            try:
                frames = tags.getall("APIC")
                if frames:
                    return bytes(frames[0].data)
            except Exception:
                return None
            return None
    audio = _open_audio_file(file_path, easy=False)
    if audio is None:
        return None
    try:
        tags = getattr(audio, "tags", None)
        if tags is not None:
            getall = getattr(tags, "getall", None)
            if callable(getall):
                frames = getall("APIC")
                if frames:
                    return bytes(frames[0].data)
            try:
                covr = tags.get("covr")
            except Exception:
                covr = None
            if covr:
                return bytes(covr[0])
            try:
                block = tags.get("metadata_block_picture")
            except Exception:
                block = None
            if block:
                from mutagen.flac import Picture

                raw = block[0] if isinstance(block, (list, tuple)) else block
                picture = Picture(base64.b64decode(raw))
                if picture.data:
                    return bytes(picture.data)
        pictures = getattr(audio, "pictures", None)
        if pictures:
            return bytes(pictures[0].data)
    except Exception:
        return None
    return None


def find_folder_cover(path: str | Path) -> Path | None:
    """Procura ``cover.jpg``/``folder.jpg``/etc. na pasta da faixa."""
    folder = Path(path).parent
    try:
        entries = {entry.name.casefold(): entry for entry in folder.iterdir() if entry.is_file()}
    except OSError:
        return None
    for name in FOLDER_COVER_NAMES:
        for extension in _FOLDER_COVER_EXTENSIONS:
            found = entries.get(name + extension)
            if found is not None:
                return found
    return None


def _cache_key(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(os.path.abspath(str(path))))


@dataclass
class ScanResult:
    tracks: list[Track]
    cache: dict[str, dict]
    read_count: int = 0
    reused_count: int = 0
    missing_files: int = 0


def same_music(first: Track, second: Track) -> bool:
    """Reconhece a mesma música em cópias diferentes (caminhos diferentes).

    Compara título, artista e duração normalizados; é o caso comum de quem tem
    o mesmo álbum em duas pastas. Cópias com etiquetas ligeiramente diferentes
    (por exemplo, acentos ou maiúsculas no álbum) continuam sendo reconhecidas.
    """
    if _cache_key(first.path) == _cache_key(second.path):
        return True
    title_a = normalize_text(first.title)
    title_b = normalize_text(second.title)
    if not title_a or title_a != title_b:
        return False
    if normalize_text(first.artist) != normalize_text(second.artist):
        return False
    if first.duration_ms > 0 and second.duration_ms > 0:
        return abs(int(first.duration_ms) - int(second.duration_ms)) <= 1500
    album_a = normalize_text(first.album)
    album_b = normalize_text(second.album)
    return bool(album_a) and album_a == album_b


def find_same_music(track: Track, candidates: Iterable[Track]) -> Track | None:
    """Procura em ``candidates`` a faixa que representa a mesma música de ``track``."""
    best: Track | None = None
    best_score: int | None = None
    album_norm = normalize_text(track.album)
    stem = Path(track.path).stem.casefold()
    for candidate in candidates:
        if not same_music(track, candidate):
            continue
        if _cache_key(track.path) == _cache_key(candidate.path):
            return candidate
        score = 0
        if album_norm and album_norm == normalize_text(candidate.album):
            score += 4
        if track.size and track.size == candidate.size:
            score += 2
        if Path(candidate.path).stem.casefold() == stem:
            score += 1
        if best_score is None or score > best_score:
            best = candidate
            best_score = score
    return best


def scan_folders(
    folders: Iterable[str | Path],
    cache: dict[str, dict] | None = None,
    *,
    progress: Callable[[int, int], None] | None = None,
) -> ScanResult:
    """Varre as pastas em busca de áudios, reaproveitando o cache por mtime/tamanho."""
    old_cache = cache or {}
    new_cache: dict[str, dict] = {}
    tracks: list[Track] = []
    seen: set[str] = set()
    read_count = reused_count = missing_files = 0

    unique_paths: list[tuple[str, Path]] = []
    for folder in folders:
        root = Path(folder)
        if not root.is_dir():
            continue
        try:
            for current_root, dirnames, filenames in os.walk(root):
                dirnames[:] = sorted(
                    (name for name in dirnames if not name.startswith(".")),
                    key=natural_key,
                )
                for filename in sorted(filenames, key=natural_key):
                    candidate = Path(current_root) / filename
                    if not is_supported_audio(candidate):
                        continue
                    key = _cache_key(candidate)
                    if key in seen:
                        continue
                    seen.add(key)
                    unique_paths.append((key, candidate))
        except OSError:
            continue

    total = len(unique_paths)
    processed = 0

    def advance() -> None:
        nonlocal processed
        processed += 1
        if progress is not None:
            progress(processed, total)

    pending: list[tuple[str, Path]] = []
    for key, candidate in unique_paths:
        try:
            stat = candidate.stat()
            size, mtime = int(stat.st_size), float(stat.st_mtime)
        except OSError:
            missing_files += 1
            advance()
            continue
        cached = old_cache.get(key)
        if (
            isinstance(cached, dict)
            and cached.get("mtime") == mtime
            and cached.get("size") == size
            and cached.get("title")
        ):
            try:
                track = Track.from_dict(cached)
            except Exception:
                pending.append((key, candidate))
                continue
            reused_count += 1
            new_cache[key] = track.to_dict()
            tracks.append(track)
            advance()
        else:
            pending.append((key, candidate))

    if pending:
        output: list[tuple[str, Track]] = []
        executor = ThreadPoolExecutor(
            max_workers=min(_SCAN_WORKERS, len(pending)),
            thread_name_prefix="lys-scan",
        )
        try:
            futures = {
                executor.submit(read_track, candidate): key
                for key, candidate in pending
            }
            try:
                for future in as_completed(futures):
                    key = futures[future]
                    output.append((key, future.result()))
                    advance()
            except BaseException:
                for future in futures:
                    future.cancel()
                raise
        finally:
            executor.shutdown(wait=True, cancel_futures=True)
        for key, track in output:
            read_count += 1
            new_cache[key] = track.to_dict()
            tracks.append(track)

    tracks.sort(key=lambda track: natural_key(track.title or Path(track.path).stem))
    return ScanResult(
        tracks=tracks,
        cache=new_cache,
        read_count=read_count,
        reused_count=reused_count,
        missing_files=missing_files,
    )
