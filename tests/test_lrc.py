from __future__ import annotations

from pathlib import Path

import pytest

from loveyoursong.core.lrc import (
    Word,
    build_sidecar_lrc_index,
    decode_lrc_bytes,
    find_sidecar_lrc,
    load_lyrics,
    parse_lrc_text,
)


def test_parse_basic_synced_lrc() -> None:
    lyrics = parse_lrc_text(
        "[ti:Evidências]\n"
        "[ar:Chitãozinho & Xororó]\n"
        "[length:05:12]\n"
        "[00:12.50]Quando eu digo que deixei de te amar\n"
        "[00:18.03]É porque eu te amo demais\n"
    )
    assert lyrics.synced is True
    assert lyrics.title == "Evidências"
    assert lyrics.artist == "Chitãozinho & Xororó"
    assert lyrics.meta("length") == "05:12"
    assert [line.start_ms for line in lyrics.lines] == [12500, 18030]
    assert lyrics.lines[0].text == "Quando eu digo que deixei de te amar"
    assert lyrics.timed_count == 2


def test_parse_all_timestamp_formats() -> None:
    lyrics = parse_lrc_text(
        "[00:01]um\n[00:02.5]dois\n[00:03.25]três\n[00:04.250]quatro\n[01:02:34]cinco\n"
    )
    assert [line.start_ms for line in lyrics.lines] == [1000, 2500, 3250, 4250, 62340]


def test_sorted_by_time_and_multiple_timestamps_split_lines() -> None:
    lyrics = parse_lrc_text(
        "[00:20.00]refrão\n"
        "[00:10.00][01:00.00]outra vez\n"
        "[00:15.00]meio\n"
    )
    assert [line.text for line in lyrics.lines] == ["outra vez", "meio", "refrão", "outra vez"]
    assert [line.start_ms for line in lyrics.lines] == [10000, 15000, 20000, 60000]


def test_offset_positive_anticipates_and_negative_delays() -> None:
    early = parse_lrc_text("[offset:500]\n[00:10.00]oi\n[00:00.20]início\n")
    assert [line.start_ms for line in early.lines] == [0, 9500]
    assert early.offset_ms == 500

    late = parse_lrc_text("[offset:-250]\n[00:10.00]oi\n")
    assert late.lines[0].start_ms == 10250


def test_offset_applies_even_when_declared_after_verses() -> None:
    lyrics = parse_lrc_text("[00:10.00]oi\n[offset:1000]\n")
    assert lyrics.lines[0].start_ms == 9000


def test_active_index_and_line_end() -> None:
    lyrics = parse_lrc_text("[00:05.00]a\n[00:10.00]b\n[00:20.00]c\n", )
    assert lyrics.active_index(0) == -1
    assert lyrics.active_index(4999) == -1
    assert lyrics.active_index(5000) == 0
    assert lyrics.active_index(9999) == 0
    assert lyrics.active_index(10000) == 1
    assert lyrics.active_index(25000) == 2
    assert lyrics.line_end_ms(0) == 10000
    assert lyrics.line_end_ms(2) is None
    assert lyrics.line_end_ms(2, fallback_duration_ms=45000) == 45000
    assert lyrics.line_start_ms(1) == 10000
    assert lyrics.line_start_ms(99) is None


def test_unsynced_lyrics() -> None:
    lyrics = parse_lrc_text("[ti:Canção]\nPrimeira linha\n\nSegunda linha\n")
    assert lyrics.synced is False
    assert [line.text for line in lyrics.lines] == ["Primeira linha", "Segunda linha"]
    assert all(line.start_ms is None for line in lyrics.lines)
    assert lyrics.active_index(5000) == -1
    assert lyrics.timed_count == 0


def test_enhanced_word_timings() -> None:
    lyrics = parse_lrc_text("[00:10.00]<00:10.00>Olá <00:10.60>meu <00:11.20>amor\n")
    line = lyrics.lines[0]
    assert line.start_ms == 10000
    assert line.text == "Olá meu amor"
    assert line.has_word_timing is True
    assert [word.text for word in line.words] == ["Olá ", "meu ", "amor"]
    assert [word.start_ms for word in line.words] == [10000, 10600, 11200]


def test_enhanced_word_timings_respect_offset_and_multiple_stamps_drop_words() -> None:
    lyric = parse_lrc_text("[offset:1000]\n[00:02.00]<00:02.00>bom <00:02.50>dia\n")
    line = lyric.lines[0]
    assert line.start_ms == 1000
    assert [(word.text, word.start_ms) for word in line.words] == [("bom ", 1000), ("dia", 1500)]
    assert line.words[0] == Word("bom ", 1000)

    repeated = parse_lrc_text("[00:02.00][00:04.00]<00:02.00>bom <00:02.50>dia\n")
    assert [line.has_word_timing for line in repeated.lines] == [False, False]
    assert [line.text for line in repeated.lines] == ["bom dia", "bom dia"]


def test_empty_timed_lines_are_skipped_and_unknown_tags_kept() -> None:
    lyrics = parse_lrc_text("[by:Alguém]\n[re:player]\n[00:05.00]\n[00:06.00]oi\n")
    assert lyrics.meta("by") == "Alguém"
    assert lyrics.meta("re") == "player"
    assert [line.text for line in lyrics.lines] == ["oi"]


def test_decode_encodings_and_bom() -> None:
    text = "[ti:Coração]\n[00:01.00]Não sei\n"
    assert decode_lrc_bytes(b"\xef\xbb\xbf" + text.encode("utf-8")) == text
    assert decode_lrc_bytes(text.encode("utf-16")) == text
    assert decode_lrc_bytes(text.encode("cp1252")) == text
    assert decode_lrc_bytes(b"") == ""


def test_load_lyrics_and_find_sidecar(tmp_path: Path) -> None:
    audio = tmp_path / "Música.mp3"
    audio.write_bytes(b"")
    sidecar = tmp_path / "Música.LRC"
    sidecar.write_text("[00:01.00]oi\n", encoding="utf-8")
    assert find_sidecar_lrc(audio) == sidecar
    lyrics = load_lyrics(sidecar)
    assert lyrics.lines[0].text == "oi"
    assert lyrics.source.endswith("Música.LRC")

    audio2 = tmp_path / "SemLetra.mp3"
    audio2.write_bytes(b"")
    assert find_sidecar_lrc(audio2) is None
    assert find_sidecar_lrc(tmp_path / "inexistente" / "x.mp3") is None

    (tmp_path / "ignorar.txt").write_text("x", encoding="utf-8")
    index = build_sidecar_lrc_index(tmp_path)
    assert index == {"música.lrc": sidecar}
    assert build_sidecar_lrc_index(tmp_path / "inexistente") == {}
