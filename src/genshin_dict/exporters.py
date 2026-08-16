from __future__ import annotations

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


def pinyin_for(phrase: str, overrides: dict[str, str] | None = None) -> str:
    if overrides and phrase in overrides:
        return overrides[phrase]
    return "'".join(lazy_pinyin(phrase, style=Style.NORMAL, errors="ignore"))


def write_wordlist(phrases: list[str], path: Path) -> None:
    path.write_text("\n".join(phrases) + "\n", encoding="utf-8")


def write_data_license_note(output_dir: Path) -> Path:
    path = output_dir / "DATA-LICENSE.txt"
    path.write_text(DATA_LICENSE_NOTE, encoding="utf-8")
    return path


def write_microsoft(phrases: list[str], path: Path) -> None:
    # Microsoft Pinyin bulk import accepts one phrase per line. UTF-16 makes the
    # file work consistently across current and legacy Windows import dialogs.
    # Use logical newlines and let TextIO apply the platform convention. Passing
    # CRLF explicitly would become CR-CR-LF on Windows.
    path.write_text("\n".join(phrases) + "\n", encoding="utf-16")


def write_fcitx(
    phrases: list[str],
    path: Path,
    weight: int = 100,
    overrides: dict[str, str] | None = None,
) -> None:
    rows = (f"{word} {pinyin_for(word, overrides)} {weight}" for word in phrases)
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
