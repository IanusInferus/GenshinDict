from __future__ import annotations

import struct
import time
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path

from pypinyin import Style, lazy_pinyin


DATA_LICENSE_NOTE = """GenshinDict data license notice

Source: Bilibili Game Genshin Impact Wiki
Source URL: https://wiki.biligame.com/ys/%E9%A6%96%E9%A1%B5
Source license: Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International
License URL: https://creativecommons.org/licenses/by-nc-sa/4.0/

The source wiki states that its content is provided under CC BY-NC-SA 4.0.
This output contains material collected from and adapted from that wiki.
Processing may include selection, normalization, deduplication, pronunciation
annotation, and format conversion. Redistributors must provide attribution,
use the material only for non-commercial purposes, and distribute adaptations
under the same or a compatible license as required by CC BY-NC-SA 4.0.

This notice applies to the fetched and generated data files. The GenshinDict
software itself is licensed separately under the BSD 3-Clause License.

Genshin Impact and related names are trademarks of their respective owners.
This project is unofficial and is not affiliated with or endorsed by HoYoverse
or Bilibili.
"""


def _pronunciation_code(syllables: list[str], phrase: str) -> str:
    digits = dict(zip('0123456789', ['ling', 'yi', 'er', 'san', 'si', 'wu', 'liu', 'qi', 'ba', 'jiu']))
    code = []
    for syllable in syllables:
        if syllable in digits:
            code.append(digits[syllable])
        elif re.fullmatch(r'[a-z]+', syllable.lower()):
            code.append(syllable.lower())
        elif all(unicodedata.category(char)[0] in {'P', 'S', 'Z', 'C'} for char in syllable):
            continue
        else:
            raise ValueError(f'Cannot generate pinyin for {syllable!r} in {phrase!r}; add a pronunciation override')
    if not code:
        raise ValueError(f'No pronunciation code for {phrase!r}')
    return "'".join(code)


def pinyin_for(phrase: str, overrides: dict[str, str] | None = None) -> str:
    syllables = lazy_pinyin(
        phrase,
        style=Style.NORMAL,
        errors=lambda unknown: list(unknown),
    )
    if not overrides:
        return _pronunciation_code(syllables, phrase)

    occupied = [False] * len(phrase)
    # Prefer the most specific rule when override keys overlap.
    for key, pronunciation in sorted(
        overrides.items(), key=lambda item: (-len(item[0]), item[0])
    ):
        replacement = pronunciation.split("'")
        if len(replacement) != len(key):
            raise ValueError(
                f"Pronunciation override syllable count does not match phrase: {key}"
            )
        start = 0
        while (index := phrase.find(key, start)) != -1:
            end = index + len(key)
            if not any(occupied[index:end]):
                syllables[index:end] = replacement
                occupied[index:end] = [True] * len(key)
            start = index + 1
    return _pronunciation_code(syllables, phrase)


def write_data_license_note(output_dir: Path) -> Path:
    path = output_dir / "DATA-LICENSE.txt"
    path.write_text(DATA_LICENSE_NOTE, encoding="utf-8")
    return path


def _write_microsoft_entries(entries_source: Iterable[tuple[str, str]], path: Path) -> None:
    positions: defaultdict[str, int] = defaultdict(int)
    entries: list[tuple[bytes, bytes, int]] = []
    for phrase, pronunciation in entries_source:
        code = pronunciation.replace("'", "")
        if not code:
            continue
        positions[code] += 1
        position = positions[code]
        if position > 255:
            raise ValueError(f"Too many Microsoft Pinyin phrases for code: {code}")
        entries.append((code.encode("utf-16le"), phrase.encode("utf-16le"), position))
    entries.sort(key=lambda item: (item[0], item[1]))

    records: list[bytes] = []
    for code_bytes, phrase_bytes, position in entries:
        record_header = (
            b"\x10\x00\x10\x00"
            + struct.pack("<H", 16 + len(code_bytes) + 2)
            + bytes([position])
            + b"\x06\x00\x00\x00\x00"
            + b"\x00\x00"
            + b"\xA5\x2C"
        )
        records.append(record_header + code_bytes + b"\x00\x00" + phrase_bytes + b"\x00\x00")

    count = len(records)
    phrase_start = 64 + 4 * count
    offsets: list[int] = []
    cumulative = 0
    for record in records[:-1]:
        cumulative += len(record)
        offsets.append(cumulative)

    header = bytearray(68)
    header[:16] = b"mschxudp" + struct.pack("<HHHH", 2, 0x60, 1, 0)
    struct.pack_into("<IIII", header, 16, 64, phrase_start, 0, count)
    struct.pack_into("<I", header, 32, int(time.time()))
    payload = bytes(header) + b"".join(struct.pack("<I", value) for value in offsets)
    payload += b"".join(records)
    payload = bytearray(payload)
    struct.pack_into("<I", payload, 24, len(payload))
    path.write_bytes(payload)


def write_microsoft_dat(
    phrases: list[str], path: Path, overrides: dict[str, str] | None = None
) -> None:
    """Write a Microsoft Pinyin dictionary from phrases and pronunciation rules."""
    _write_microsoft_entries(
        ((phrase, pinyin_for(phrase, overrides)) for phrase in phrases), path
    )


def write_microsoft_dat_from_fcitx(fcitx_path: Path, path: Path) -> None:
    """Write a Microsoft Pinyin dictionary from a Fcitx libime text dictionary."""
    entries: list[tuple[str, str]] = []
    for line_number, raw_line in enumerate(
        fcitx_path.read_text(encoding="utf-8-sig").splitlines(), start=1
    ):
        if not raw_line.strip():
            continue
        try:
            phrase, pronunciation, weight = raw_line.rsplit(" ", 2)
        except ValueError as exc:
            raise ValueError(f"Invalid Fcitx row at {fcitx_path}:{line_number}") from exc
        if not phrase or not pronunciation or not weight.isdigit():
            raise ValueError(f"Invalid Fcitx row at {fcitx_path}:{line_number}")
        entries.append((phrase, pronunciation))
    _write_microsoft_entries(entries, path)


def is_single_ideograph(word: str) -> bool:
    return len(word) == 1 and (word == '〇' or unicodedata.name(word, '').startswith(
        ('CJK UNIFIED IDEOGRAPH-', 'CJK COMPATIBILITY IDEOGRAPH-')))


def write_fcitx(
    phrases: list[str],
    path: Path,
    weight: int = 100,
    overrides: dict[str, str] | None = None,
) -> int:
    rows = [f"{word} {pinyin_for(word, overrides)} {weight}" for word in phrases
            if not is_single_ideograph(word)]
    path.write_text("\n".join(rows) + ("\n" if rows else ""), encoding="utf-8")
    return len(rows)
