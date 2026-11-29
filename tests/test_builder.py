from argparse import Namespace
from pathlib import Path
import struct

import pytest

from genshin_dict.crawler import TraversalError, _article_url
from genshin_dict.cli import generate_phase, load_pronunciation_overrides
from genshin_dict.exporters import (
    pinyin_for, write_data_license_note, write_fcitx, write_microsoft_dat,
    write_microsoft_dat_from_fcitx,
)


def test_raw_unicode_url_is_percent_encoded():
    url = _article_url("https://wiki.biligame.com/ys/%E9%A6%96%E9%A1%B5", "/ys/纳西妲")
    assert url == "https://wiki.biligame.com/ys/%E7%BA%B3%E8%A5%BF%E5%A6%B2"
    assert url.isascii()


def test_mediawiki_index_url_is_canonicalized():
    url = _article_url(
        "https://wiki.biligame.com/ys/%E9%A6%96%E9%A1%B5",
        "https://wiki.biligame.com/ys/index.php?title=1.1版本「迫近的客星」更新专题&oldid=118700",
    )
    assert url == (
        "https://wiki.biligame.com/ys/1.1%E7%89%88%E6%9C%AC"
        "%E3%80%8C%E8%BF%AB%E8%BF%91%E7%9A%84%E5%AE%A2%E6%98%9F%E3%80%8D"
        "%E6%9B%B4%E6%96%B0%E4%B8%93%E9%A2%98"
    )
    assert "oldid" not in url


def test_mediawiki_index_url_with_literal_percent_is_canonicalized():
    url = _article_url(
        "https://wiki.biligame.com/ys/首页",
        "https://wiki.biligame.com/ys/index.php?title=100%25侦察骑士&oldid=674242",
    )
    assert url == (
        "https://wiki.biligame.com/ys/100%25"
        "%E4%BE%A6%E5%AF%9F%E9%AA%91%E5%A3%AB"
    )
    assert url.isascii()


def test_mediawiki_index_url_without_title_is_ignored():
    assert _article_url(
        "https://wiki.biligame.com/ys/首页",
        "https://wiki.biligame.com/ys/index.php?oldid=118700",
    ) is None


def test_pronunciation_override(tmp_path: Path):
    path = tmp_path / "pronunciation-overrides.txt"
    path.write_text("# comment\n重云\tchong yun\n", encoding="utf-8")
    overrides = load_pronunciation_overrides(path)
    assert overrides == {"重云": "chong'yun"}
    assert pinyin_for("重云", overrides) == "chong'yun"
    assert pinyin_for("重云的决心", overrides) == "chong'yun'de'jue'xin"
    assert pinyin_for("重云重云", overrides) == "chong'yun'chong'yun"


def test_longest_pronunciation_override_wins():
    overrides = {"重云": "chong'yun", "小重云": "xiao'chong'yun"}
    assert pinyin_for("小重云登场", overrides) == "xiao'chong'yun'deng'chang"


def test_generate_uses_filtered_words_without_semantic_cleanup(tmp_path: Path):
    words = tmp_path / "filtered-words.txt"
    overrides = tmp_path / "overrides.txt"
    words.write_text("角色图鉴\n纳西妲\n纳西妲\n", encoding="utf-8")
    overrides.write_text("", encoding="utf-8")
    args = Namespace(
        words=words,
        output=tmp_path,
        weight=10,
        pronunciation_overrides=overrides,
    )
    assert generate_phase(args) == 2
    assert not (tmp_path / "genshin-words.txt").exists()
    assert not (tmp_path / "genshin-microsoft-pinyin-source.txt").exists()
    assert (tmp_path / "ChsPinyinEUDPv1.lex").read_bytes().startswith(b"mschxudp")
    assert "CC BY-NC-SA 4.0" in (tmp_path / "DATA-LICENSE.txt").read_text(
        encoding="utf-8"
    )


def test_generate_rejects_override_that_matches_no_word(tmp_path: Path):
    words = tmp_path / "filtered-words.txt"
    overrides = tmp_path / "overrides.txt"
    words.write_text("纳西妲\n", encoding="utf-8")
    overrides.write_text("重云\tchong'yun\n", encoding="utf-8")
    args = Namespace(
        words=words,
        output=tmp_path,
        weight=10,
        pronunciation_overrides=overrides,
    )
    with pytest.raises(TraversalError, match="do not match any filtered word"):
        generate_phase(args)


def test_generate_accepts_substring_only_override(tmp_path: Path):
    words = tmp_path / "filtered-words.txt"
    overrides = tmp_path / "overrides.txt"
    words.write_text("纳西妲\n", encoding="utf-8")
    overrides.write_text("西妲\txi'da\n", encoding="utf-8")
    args = Namespace(
        words=words,
        output=tmp_path,
        weight=10,
        pronunciation_overrides=overrides,
    )
    assert generate_phase(args) == 1
    output = (tmp_path / "genshin-fcitx5-android.txt").read_text(encoding="utf-8")
    assert "纳西妲 na'xi'da 10" in output


def test_exports(tmp_path: Path):
    assert pinyin_for("纳西妲") == "na'xi'da"
    fcitx = tmp_path / "fcitx.txt"
    write_fcitx(["纳西妲"], fcitx)
    assert fcitx.read_text(encoding="utf-8") == "纳西妲 na'xi'da 100\n"
    note = write_data_license_note(tmp_path)
    assert "CC BY-NC-SA 4.0" in note.read_text(encoding="utf-8")
    assert "BSD 3-Clause" in note.read_text(encoding="utf-8")


def test_microsoft_dat_export(tmp_path: Path):
    path = tmp_path / "phrases.dat"
    write_microsoft_dat(["纳西妲", "重云"], path, {"重云": "chong'yun"})
    data = path.read_bytes()
    assert data[:8] == b"mschxudp"
    offset_start, phrase_start, phrase_end, count = struct.unpack_from("<IIII", data, 16)
    assert offset_start == 64
    assert phrase_start == 64 + 4 * count
    assert phrase_end == len(data)
    assert count == 2
    assert "naxida".encode("utf-16le") in data
    assert "chongyun".encode("utf-16le") in data
    assert "纳西妲".encode("utf-16le") in data


def test_microsoft_dat_export_from_fcitx(tmp_path: Path):
    fcitx = tmp_path / "phrases.txt"
    path = tmp_path / "phrases.lex"
    fcitx.write_text("茜特菈莉 xi'te'la'li 10\n", encoding="utf-8")
    write_microsoft_dat_from_fcitx(fcitx, path)
    data = path.read_bytes()
    assert "xitelali".encode("utf-16le") in data
    assert "茜特菈莉".encode("utf-16le") in data
