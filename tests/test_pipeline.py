import json
import sys
from collections import deque

import pytest

from genshin_dict import pipeline as p
from genshin_dict.crawler import TraversalError, _save_cache, crawl
from genshin_dict.cli import main


def html(title="纳西妲", category="角色"):
    return (f'<h1 id="firstHeading">{title}</h1>'
            '<a href="/ys/Category:导航">导航</a>'
            '<div id="mw-normal-catlinks"><ul><li>'
            f'<a href="/ys/分类:{category}">{category}</a>'
            '</li></ul></div>')


@pytest.fixture
def staged(tmp_path):
    dump, work = tmp_path / "html", tmp_path / "categories"
    p.save_page(dump, "https://wiki.biligame.com/ys/A", html())
    assert p.cluster(dump, work) == 1
    key = p.group_ids(work)[0]
    folder = work / key
    rules = p.read_json(folder / "rules.json")
    rules["action"] = "include"
    p.write_json(folder / "rules.json", rules)
    return dump, work, key, folder


def test_offline_pipeline_and_review_gate(staged, tmp_path):
    dump, work, key, folder = staged
    assert p.extract(dump, work) == 1
    result = p.read_json(folder / "result.json")
    assert result["category"] == "角色"
    assert result["accepted"][0]["word"] == "纳西妲"
    assert result["accepted"][0]["url"].endswith("/A")
    destination = tmp_path / "filtered-words.txt"
    destination.write_text("old\n", encoding="utf-8")
    with pytest.raises(TraversalError, match="approval.json"):
        p.merge(dump, work, destination)
    assert destination.read_text(encoding="utf-8") == "old\n"
    p.approve(dump, work, key)
    assert p.merge(dump, work, destination) == 1
    assert destination.read_text(encoding="utf-8") == "纳西妲\n"
    assert p.read_json(destination.with_suffix(".sources.json"))["sources"]


@pytest.mark.parametrize("change", ["html", "rules", "result", "pages"])
def test_changes_invalidate_review(staged, tmp_path, change):
    dump, work, key, folder = staged
    p.extract(dump, work)
    p.approve(dump, work, key)
    if change == "html":
        p.save_page(dump, "https://wiki.biligame.com/ys/A", html("重云"))
    elif change == "rules":
        rules = p.read_json(folder / "rules.json")
        rules["validator"]["reject"] = ["纳西妲"]
        p.write_json(folder / "rules.json", rules)
    elif change == "pages":
        pages = p.read_json(folder / "pages.json")
        pages["pages"][0]["url"] += "/changed"
        p.write_json(folder / "pages.json", pages)
    else:
        result = p.read_json(folder / "result.json")
        result["accepted"][0]["word"] = "伪造词"
        p.write_json(folder / "result.json", result)
    with pytest.raises(TraversalError):
        p.merge(dump, work, tmp_path / "filtered.txt")


def test_page_errors_block_approval(staged):
    dump, work, key, folder = staged
    p.save_page(dump, "https://wiki.biligame.com/ys/A", "<p>error page</p>")
    p.extract(dump, work)
    assert p.read_json(folder / "result.json")["errors"]
    with pytest.raises(TraversalError, match="page errors"):
        p.approve(dump, work, key)


def test_rules_are_pending_and_preserved(staged):
    dump, work, key, folder = staged
    p.save_page(dump, "https://wiki.biligame.com/ys/B", html("重云", "未知"))
    p.cluster(dump, work)
    assert p.read_json(folder / "rules.json")["action"] == "include"
    with pytest.raises(TraversalError, match="include or exclude"):
        p.extract(dump, work)
    assert not (folder / "result.json").exists()


def test_explicit_exclusion_and_deduplication(staged, tmp_path):
    dump, work, key, folder = staged
    p.save_page(dump, "https://wiki.biligame.com/ys/B", html(category="武器"))
    p.save_page(dump, "https://wiki.biligame.com/ys/C", "<h1>unclassified</h1>")
    p.cluster(dump, work)
    for category_id in p.group_ids(work):
        rules_path = work / category_id / "rules.json"
        rules = p.read_json(rules_path)
        rules["action"] = "exclude" if rules["category"] == "__unclassified__" else "include"
        p.write_json(rules_path, rules)
    p.extract(dump, work)
    for category_id in p.group_ids(work):
        p.approve(dump, work, category_id)
    assert p.merge(dump, work, tmp_path / "filtered.txt") == 1
    assert len(p.read_json(tmp_path / "filtered.sources.json")["sources"]) == 2


def test_attribute_extraction_and_rejection(staged):
    dump, work, key, folder = staged
    p.save_page(dump, "https://wiki.biligame.com/ys/A", html() +
                '<span class="skill icon"><img alt="心景幻成"><img alt="123"></span>'
                '<img alt="不应提取">')
    rules = p.read_json(folder / "rules.json")
    rules["extractors"] = [{"tag": "img", "within": {"tag": "span", "attrs": {"class": "skill"}}, "attribute": "alt"}]
    p.write_json(folder / "rules.json", rules)
    p.extract(dump, work)
    result = p.read_json(folder / "result.json")
    assert [row["word"] for row in result["accepted"]] == ["心景幻成"]
    assert result["rejected"][0]["word"] == "123"


def test_dump_persists_before_resume(tmp_path, monkeypatch, capsys):
    start = "https://wiki.biligame.com/ys/start"
    cache, dump = tmp_path / "cache.json", tmp_path / "html"

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return html().encode()

    class Opener:
        def open(self, request, timeout):
            return Response()

    monkeypatch.setattr("genshin_dict.crawler.build_opener", lambda *args: Opener())
    assert crawl(start, max_pages=1, delay=0, cache_path=cache,
                 dump_dir=dump) == 1
    files = list(dump.glob("*.html"))
    assert len(files) == 1
    assert files[0].read_text(encoding="utf-8") == html()
    root = p.read_json(dump / "root.json")
    metadata = p.read_json(dump / root["page"])
    assert metadata["url"] == start
    assert metadata["title"] == "纳西妲"
    assert "raw_words" not in p.read_json(cache)

    class NoNetwork:
        def open(self, *args, **kwargs):
            raise AssertionError("must resume without refetching")

    monkeypatch.setattr("genshin_dict.crawler.build_opener", lambda *args: NoNetwork())
    crawl(start, max_pages=1, cache_path=cache, dump_dir=dump)
    assert "raw words" not in capsys.readouterr().out


def test_dump_write_failure_leaves_page_pending(tmp_path, monkeypatch):
    start = "https://wiki.biligame.com/ys/start"
    cache = tmp_path / "cache.json"
    _save_cache(cache, start, deque([start]), set())

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b"<html></html>"

    class Opener:
        def open(self, *args, **kwargs):
            return Response()

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr("genshin_dict.crawler.build_opener", lambda *args: Opener())
    monkeypatch.setattr(p, "save_page", fail)
    with pytest.raises(OSError, match="disk full"):
        crawl(start, cache_path=cache, dump_dir=tmp_path / "html")
    state = p.read_json(cache)
    assert state["queue"] == [start]
    assert state["seen"] == []


def test_network_failure_remains_pending(tmp_path, monkeypatch):
    from urllib.error import URLError

    start = "https://wiki.biligame.com/ys/start"
    cache = tmp_path / "cache.json"

    class Opener:
        def open(self, *args, **kwargs):
            raise URLError("offline")

    monkeypatch.setattr("genshin_dict.crawler.build_opener", lambda *args: Opener())
    monkeypatch.setattr("genshin_dict.crawler.time.sleep", lambda *args: None)
    with pytest.raises(TraversalError, match="Could not dump"):
        crawl(start, cache_path=cache, dump_dir=tmp_path / "html")
    assert p.read_json(cache)["queue"] == [start]
    assert p.read_json(cache)["seen"] == []


@pytest.mark.parametrize("status", [404, 410])
def test_dump_skips_missing_page_and_continues(tmp_path, monkeypatch, capsys, status):
    from urllib.error import HTTPError

    start = "https://wiki.biligame.com/ys/start"
    missing = "https://wiki.biligame.com/ys/missing"
    last = "https://wiki.biligame.com/ys/last"
    cache, dump = tmp_path / "cache.json", tmp_path / "html"
    _save_cache(cache, start, deque([missing, last]), {start})
    calls = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return html().encode()

    class Opener:
        def open(self, request, timeout):
            calls.append(request.full_url)
            if request.full_url == missing:
                raise HTTPError(missing, status, "missing", {}, None)
            return Response()

    monkeypatch.setattr("genshin_dict.crawler.build_opener", lambda *args: Opener())
    crawl(start, delay=0, cache_path=cache, dump_dir=dump)
    assert calls == [missing, last]
    state = p.read_json(cache)
    assert missing in state["seen"] and last in state["seen"]
    assert not state["queue"]
    assert "raw_words" not in state
    assert not (dump / (p.digest(missing.encode()) + ".html")).exists()
    assert (dump / (p.digest(last.encode()) + ".html")).exists()
    assert "raw words" not in capsys.readouterr().out


def test_resume_upgrades_existing_titles_and_root_offline(tmp_path, monkeypatch):
    start = "https://wiki.biligame.com/ys/start"
    dump, cache = tmp_path / "html", tmp_path / "cache.json"
    p.save_page(dump, start, html())
    page = dump / (p.digest(start.encode()) + ".json")
    record = p.read_json(page)
    del record["title"]
    p.write_json(page, record)
    _save_cache(cache, start, deque(), {start})

    class NoNetwork:
        def open(self, *args, **kwargs):
            raise AssertionError("metadata upgrade must use local HTML")

    monkeypatch.setattr("genshin_dict.crawler.build_opener", lambda *args: NoNetwork())
    crawl(start, cache_path=cache, dump_dir=dump)
    assert p.read_json(page)["title"] == "纳西妲"
    assert p.read_json(dump / "root.json") == {"url": start, "page": page.name}
    assert "raw_words" not in p.read_json(cache)
    assert p.cluster(dump, tmp_path / "categories") == 1


@pytest.mark.parametrize("source, expected", [
    ('<title>Site title</title><h1 id="firstHeading">纳<span>西妲</span></h1>', "纳西妲"),
    ("<title>  纳西妲 &amp;  重云 </title>", "纳西妲 & 重云"),
    ("<h1>角色</h1>", "角色"),
    ("<p>no title</p>", "纳西妲"),
])
def test_page_metadata_title_fallbacks(tmp_path, source, expected):
    url = "https://wiki.biligame.com/ys/%E7%BA%B3%E8%A5%BF%E5%A6%B2"
    p.save_page(tmp_path, url, source)
    assert p.read_json(tmp_path / (p.digest(url.encode()) + ".json"))["title"] == expected


def test_cli_offline_stages_through_dictionary_export(tmp_path, monkeypatch):
    p.save_page(tmp_path / "html", "https://wiki.biligame.com/ys/%E7%BA%B3%E8%A5%BF%E5%A6%B2", html())

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["genshin-dict", *args, "--output", str(tmp_path)])
        main()

    run("cluster")
    (tmp_path / "pronunciation-overrides.txt").write_text("", encoding="utf-8")
    run("wordset")
    run("generate", "--pronunciation-overrides", str(tmp_path / "ime-pronunciation-overrides.txt"))
    assert (tmp_path / "ChsPinyinEUDPv1.lex").read_bytes().startswith(b"mschxudp")
    assert "纳西妲" in (tmp_path / "genshin-fcitx5-android.txt").read_text(encoding="utf-8")
