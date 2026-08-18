from argparse import Namespace
from collections import deque
from http.client import RemoteDisconnected
from pathlib import Path
import struct

import pytest

from genshin_dict.crawler import (
    TraversalError,
    TraversalInterrupted,
    WikiParser,
    _article_url,
    _is_web_url,
    _load_cache,
    _save_cache,
    crawl,
)
from genshin_dict.cli import generate_phase, load_pronunciation_overrides, prepare_phase
from genshin_dict.exporters import (
    pinyin_for,
    write_data_license_note,
    write_fcitx,
    write_microsoft_dat,
    write_microsoft_dat_from_fcitx,
)
from genshin_dict.preprocessor import prepare_words


def test_parser_collects_links():
    parser = WikiParser()
    parser.feed('<a href="/ys/纳西妲">纳西妲</a>')
    assert parser.links == [("/ys/纳西妲", "纳西妲")]


def test_parser_collects_character_constellations_and_talents():
    parser = WikiParser()
    parser.feed(
        '<span class="img-tx2 skill"><img alt="湮远" src="icon.png"></span>'
        '<span class="tab-panel">极恶技·断</span>'
        '<p>技能描述不应收集</p>'
    )
    assert parser.terms == {"湮远", "极恶技·断"}


def test_web_url_labels_are_detected():
    assert _is_web_url(
        "https://wiki.biligame.com/ys/index.php?title=100%25侦察骑士&oldid=674242"
    )
    assert _is_web_url("//wiki.biligame.com/ys/侦察骑士")
    assert not _is_web_url("100%侦察骑士")


def test_prepare_words_removes_structural_prefixes_and_obvious_noise():
    lines = [
        "Ⅰ、湮远",
        "◆4&5. 尘歌壶",
        "+湮远",
        "-坠渊",
        "=理外之理",
        "●万流归寂",
        "一.湮远",
        "二·坠渊",
        "十二、万流归寂",
        "（3）理外之理",
        "（十二）.鲸天之章",
        "（九）、龙裔的亲王斯库拉",
        "▶鲸天之章第一幕",
        "龙裔的亲王斯库拉2",
        "100%侦察骑士",
        "一心为人 晋升之路",
        "文件:理外之理.png",
        "https://wiki.biligame.com/ys/可莉",
        "████引发的骚乱",
        "4",
        "雷",
        "CSS嵌套测试",
        "一 全新角色",
        "Data:Avatar.json",
        "Data:Map//稻妻.json",
        "Data:Map//雪山.json",
        "Data:Map/1",
        "Data:Map/point.json",
        "Data:Map/point/",
        "Data:Map/point/ 1lf557a2up9",
        "Data:Map/point/100ia3kjjb",
        "Data:Map/point/100kan3g0t",
        "Data:Map/point/100knc1w9l",
        "Data:Map/point/100obyv689",
        "Data:Map/point/100uqnr273",
        "Data:Map/point/100wgw92wh",
        "Data:Map/point/100y2f64x3",
        "[10]",
        "[102]",
        "[113]",
        "【原神】全游戏最可爱萝莉！可莉！试玩评测！技能解析！不抽血亏！大招自动攻击！",
    ]
    assert prepare_words(lines) == {
        "湮远",
        "尘歌壶",
        "坠渊",
        "万流归寂",
        "鲸天之章",
        "龙裔的亲王斯库拉",
        "侦察骑士",
        "一心为人",
        "晋升之路",
        "理外之理",
    }


def test_prepare_phase_writes_llm_input(tmp_path: Path):
    source = tmp_path / "raw-words.txt"
    source.write_text("Ⅰ、湮远\n4\n", encoding="utf-8")
    args = Namespace(words=source, output=tmp_path, destination=None)
    assert prepare_phase(args) == 1
    assert (tmp_path / "prepared-words.txt").read_text(encoding="utf-8") == "湮远\n"


def test_chinese_number_without_separator_is_not_a_prefix():
    assert prepare_words(["一心为人"]) == {"一心为人"}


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


def test_page_cache(tmp_path: Path):
    cache_path = tmp_path / "page-cache.json"
    queue = deque(["https://wiki.biligame.com/ys/B"])
    seen = {"https://wiki.biligame.com/ys/A"}
    phrases = {"纳西妲"}
    _save_cache(cache_path, "https://wiki.biligame.com/ys/start", queue, seen, phrases)
    loaded = _load_cache(cache_path, "https://wiki.biligame.com/ys/start")
    assert loaded == (queue, seen, phrases)


def test_page_cache_discards_url_shaped_raw_words(tmp_path: Path):
    cache_path = tmp_path / "page-cache.json"
    cache_path.write_text(
        __import__("json").dumps(
            {
                "version": 2,
                "start_url": "https://wiki.biligame.com/ys/start",
                "queue": [],
                "seen": [],
                "raw_words": [
                    "侦察骑士",
                    "https://wiki.biligame.com/ys/index.php?title=100%25侦察骑士",
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    _, _, raw_words = _load_cache(cache_path, "https://wiki.biligame.com/ys/start")
    assert raw_words == {"侦察骑士"}


def test_completed_page_cache_returns_without_network_access(
    tmp_path: Path, monkeypatch, capsys
):
    start_url = "https://wiki.biligame.com/ys/start"
    cache_path = tmp_path / "page-cache.json"
    _save_cache(cache_path, start_url, deque(), {start_url}, {"纳西妲"})

    class UnexpectedOpener:
        def open(self, request, timeout):
            raise AssertionError("completed cache must not access the network")

    monkeypatch.setattr("genshin_dict.crawler.build_opener", lambda *args: UnexpectedOpener())
    assert crawl(start_url, max_pages=30000, cache_path=cache_path) == {"纳西妲"}
    assert "all pages are fetched" in capsys.readouterr().out


def test_interruption_saves_and_returns_partial_phrases(tmp_path: Path, monkeypatch):
    cache_path = tmp_path / "page-cache.json"
    start_url = "https://wiki.biligame.com/ys/start"
    _save_cache(cache_path, start_url, deque([start_url]), set(), {"纳西妲"})

    class InterruptingOpener:
        def open(self, request, timeout):
            raise KeyboardInterrupt

    monkeypatch.setattr("genshin_dict.crawler.build_opener", lambda *args: InterruptingOpener())
    with pytest.raises(TraversalInterrupted) as caught:
        crawl(start_url, cache_path=cache_path)
    assert caught.value.raw_words == {"纳西妲"}
    assert _load_cache(cache_path, start_url)[2] == {"纳西妲"}


def test_remote_disconnect_is_retried(tmp_path: Path, monkeypatch):
    start_url = "https://wiki.biligame.com/ys/start"

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return '<a href="/ys/纳西妲">纳西妲</a>'.encode()

    class FlakyOpener:
        attempts = 0

        def open(self, request, timeout):
            self.attempts += 1
            if self.attempts < 3:
                raise RemoteDisconnected("test disconnect")
            return Response()

    opener = FlakyOpener()
    monkeypatch.setattr("genshin_dict.crawler.build_opener", lambda *args: opener)
    monkeypatch.setattr("genshin_dict.crawler.time.sleep", lambda seconds: None)
    raw_words = crawl(start_url, max_pages=1, cache_path=tmp_path / "cache.json")
    assert opener.attempts == 3
    assert "纳西妲" in raw_words


def test_bounded_fresh_limits_known_pages_but_not_new_branches(tmp_path: Path, monkeypatch):
    start = "https://wiki.biligame.com/ys/start"
    known_a = "https://wiki.biligame.com/ys/A"
    known_b = "https://wiki.biligame.com/ys/B"
    known_c = "https://wiki.biligame.com/ys/C"
    new_page = "https://wiki.biligame.com/ys/N"
    cache = tmp_path / "cache.json"
    _save_cache(cache, start, deque(), {start, known_a, known_b, known_c}, {"旧词"})
    pages = {
        start: '<a href="/ys/A">A页</a>',
        known_a: '<a href="/ys/B">B页</a><a href="/ys/N">新页</a>',
        new_page: '<a href="/ys/C">新分支内的旧页</a>',
        known_c: '<a href="/ys/终点">终点</a>',
        "https://wiki.biligame.com/ys/%E7%BB%88%E7%82%B9": "",
    }

    class Response:
        def __init__(self, html):
            self.html = html

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return self.html.encode()

    class RecordingOpener:
        requested = []

        def open(self, request, timeout):
            self.requested.append(request.full_url)
            return Response(pages[request.full_url])

    opener = RecordingOpener()
    monkeypatch.setattr("genshin_dict.crawler.build_opener", lambda *args: opener)
    crawl(start, max_pages=10, cache_path=cache, fresh=True, fresh_depth=1)
    assert known_b not in opener.requested
    assert opener.requested[:4] == [start, known_a, new_page, known_c]


def test_duplicate_links_are_enqueued_only_once(tmp_path: Path, monkeypatch):
    start = "https://wiki.biligame.com/ys/start"
    target = "https://wiki.biligame.com/ys/A"
    pages = {
        start: '<a href="/ys/A">甲</a><a href="/ys/A">甲</a>',
        target: "",
    }

    class Response:
        def __init__(self, html):
            self.html = html

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return self.html.encode()

    class RecordingOpener:
        requested = []

        def open(self, request, timeout):
            self.requested.append(request.full_url)
            return Response(pages[request.full_url])

    opener = RecordingOpener()
    monkeypatch.setattr("genshin_dict.crawler.build_opener", lambda *args: opener)
    crawl(start, max_pages=2, delay=0, cache_path=tmp_path / "cache.json")
    assert opener.requested == [start, target]
    cache = __import__("json").loads((tmp_path / "cache.json").read_text(encoding="utf-8"))
    assert len(cache["queue"]) == len(set(cache["queue"]))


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
        weight=100,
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
        weight=100,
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
        weight=100,
        pronunciation_overrides=overrides,
    )
    assert generate_phase(args) == 1
    output = (tmp_path / "genshin-fcitx5-android.txt").read_text(encoding="utf-8")
    assert "纳西妲 na'xi'da 100" in output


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
    fcitx.write_text("茜特菈莉 xi'te'la'li 100\n", encoding="utf-8")
    write_microsoft_dat_from_fcitx(fcitx, path)
    data = path.read_bytes()
    assert "xitelali".encode("utf-16le") in data
    assert "茜特菈莉".encode("utf-16le") in data
