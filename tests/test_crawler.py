from collections import deque
from http.client import RemoteDisconnected

import pytest

from genshin_dict.cli import parse_args
from genshin_dict.crawler import TraversalInterrupted, WikiParser, _load_cache, _save_cache, crawl
from genshin_dict.pipeline import read_json


class Response:
    def __init__(self, html):
        self.html = html

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.html.encode()


def test_link_parser_only_collects_hrefs():
    parser = WikiParser()
    parser.feed('<a href="/ys/纳西妲"><span>纳西妲</span></a><a>no href</a>')
    assert parser.links == ['/ys/纳西妲']


def test_dump_cache_round_trip_and_completed_resume(tmp_path, monkeypatch, capsys):
    start = 'https://wiki.biligame.com/ys/start'
    cache = tmp_path / 'dump-cache.json'
    _save_cache(cache, start, deque(), {start})
    assert _load_cache(cache, start) == (deque(), {start})

    class NoNetwork:
        def open(self, *args, **kwargs):
            raise AssertionError('completed cache must not refetch')

    monkeypatch.setattr('genshin_dict.crawler.build_opener', lambda *args: NoNetwork())
    assert crawl(start, dump_dir=tmp_path / 'html', cache_path=cache) == 0
    assert 'all pages are fetched' in capsys.readouterr().out
    assert set(read_json(cache)) == {'version', 'start_url', 'queue', 'seen'}


def test_interrupt_keeps_active_page_pending(tmp_path, monkeypatch):
    start = 'https://wiki.biligame.com/ys/start'
    cache = tmp_path / 'dump-cache.json'

    class Interrupted:
        def open(self, *args, **kwargs):
            raise KeyboardInterrupt

    monkeypatch.setattr('genshin_dict.crawler.build_opener', lambda *args: Interrupted())
    with pytest.raises(TraversalInterrupted):
        crawl(start, dump_dir=tmp_path / 'html', cache_path=cache)
    assert _load_cache(cache, start) == (deque([start]), set())


def test_retry_duplicate_links_and_fresh_dump(tmp_path, monkeypatch):
    start = 'https://wiki.biligame.com/ys/start'
    target = 'https://wiki.biligame.com/ys/A'
    calls = []

    class Opener:
        def open(self, request, timeout):
            calls.append(request.full_url)
            if len(calls) < 3:
                raise RemoteDisconnected('retry')
            return Response('<a href="/ys/A">A</a><a href="/ys/A">A</a>' if request.full_url == start else '')

    monkeypatch.setattr('genshin_dict.crawler.build_opener', lambda *args: Opener())
    monkeypatch.setattr('genshin_dict.crawler.time.sleep', lambda *args: None)
    cache = tmp_path / 'dump-cache.json'
    assert crawl(start, dump_dir=tmp_path / 'html', cache_path=cache, delay=0) == 2
    assert calls == [start, start, start, target]
    assert read_json(cache)['queue'] == []
    calls.clear()
    crawl(start, dump_dir=tmp_path / 'html', cache_path=cache, fresh=True, max_pages=1, delay=0)
    assert calls == [start, start, start]
    assert read_json(cache)['queue'] == [target]


@pytest.mark.parametrize('command', ['fetch', 'prepare'])
def test_removed_commands_are_rejected(command, monkeypatch):
    monkeypatch.setattr('sys.argv', ['genshin-dict', command])
    with pytest.raises(SystemExit) as exc:
        parse_args()
    assert exc.value.code == 2
