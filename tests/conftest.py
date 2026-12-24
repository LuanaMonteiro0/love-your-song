from __future__ import annotations

import sys
import wave
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def write_wav(path: Path, seconds: float = 1.0, sample_rate: int = 8000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = int(seconds * sample_rate)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(b"\x00\x00" * frames)
    return path


def write_mp3_with_tags(
    path: Path,
    *,
    title: str = "Minha Música",
    artist: str = "Artista Teste",
    album: str = "Álbum Teste",
    track: str = "3/10",
    cover: bytes | None = None,
) -> Path:
    """Cria um MP3 mínimo válido (etiqueta ID3v2.3 + alguns quadros MPEG) para testes."""
    from mutagen.id3 import APIC, ID3, TALB, TIT2, TPE1, TRCK

    path.parent.mkdir(parents=True, exist_ok=True)
    tags = ID3()
    tags.add(TIT2(encoding=3, text=title))
    tags.add(TPE1(encoding=3, text=artist))
    tags.add(TALB(encoding=3, text=album))
    tags.add(TRCK(encoding=3, text=track))
    if cover:
        tags.add(APIC(encoding=3, mime="image/png", type=3, desc="Cover", data=cover))
    tags.save(str(path), v2_version=3)
    frame = b"\xff\xfb\x90\x00" + b"\x00" * 413
    with open(path, "ab") as handle:
        handle.write(frame * 6)
    return path


@pytest.fixture
def music_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "musicas"
    folder.mkdir()
    return folder
