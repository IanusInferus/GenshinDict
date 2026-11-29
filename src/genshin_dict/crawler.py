from __future__ import annotations

import json
import time
from collections import deque
from http.client import HTTPException
from http.cookiejar import CookieJar
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urldefrag, urljoin, urlsplit, urlunsplit
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, Request, build_opener

START_URL = "https://wiki.biligame.com/ys/%E9%A6%96%E9%A1%B5"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://wiki.biligame.com/",
}
_RETRYABLE_NETWORK_ERRORS = (HTTPError, URLError, TimeoutError, ConnectionError, HTTPException)
_IGNORED_NAMESPACES = {
    "MediaWiki",
    "Special",
    "User",
    "Category",
    "File",
    "Help",
    "Module",
    "Template",
    "特殊",
    "用户",
    "分类",
    "文件",
    "帮助",
    "模块",
    "模板",
}


class TraversalError(RuntimeError):
    """Raised when a wiki page cannot be dumped."""


class TraversalInterrupted(Exception):
    """An HTML dump was interrupted after saving its continuation state."""


class WikiParser(HTMLParser):
    """Collect links for traversal; vocabulary is extracted offline."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)


def _article_url(base: str, href: str) -> str | None:
    url = urldefrag(urljoin(base, href))[0]
    parts = urlsplit(url)
    if parts.netloc != "wiki.biligame.com" or not parts.path.startswith("/ys/"):
        return None
    if parts.path.rstrip("/") == "/ys/index.php":
        titles = parse_qs(parts.query).get("title")
        if not titles:
            return None
        title = titles[0].replace("_", " ").strip()
    else:
        title = unquote(parts.path.removeprefix("/ys/")).replace("_", " ").strip()
    namespace = title.split(":", 1)[0] if ":" in title else None
    if not title or namespace in _IGNORED_NAMESPACES or title == "首页":
        return None
    # urllib's HTTP client requires an ASCII request target. Discard query
    # parameters to canonicalize article links and percent-encode raw Unicode.
    path = "/ys/" + quote(title, safe="/")
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def _load_cache(path: Path, start_url: str) -> tuple[deque[str], set[str]]:
    if not path.is_file():
        return deque([start_url]), set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("version") != 2 or data.get("start_url") != start_url:
            raise ValueError("cache belongs to a different start URL or version")
        queue = deque(str(item) for item in data["queue"])
        seen = {str(item) for item in data["seen"]}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise TraversalError(f"Could not load dump cache {path}: {exc}") from exc
    print(f"resuming: {len(seen)} pages; {len(queue)} pending")
    return queue, seen


def _save_cache(path: Path, start_url: str, queue: deque[str], seen: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps({
        "version": 2, "start_url": start_url, "queue": list(queue), "seen": sorted(seen),
    }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temporary.replace(path)


def crawl(
    start_url: str = START_URL,
    max_pages: int = 3000,
    delay: float = 0.15,
    *,
    dump_dir: Path,
    cache_path: Path | None = None,
    fresh: bool = False,
) -> int:
    """Save reachable wiki HTML and return the number of pages saved this run."""
    from .pipeline import prepare_dump, save_page

    if max_pages < 1 or delay < 0:
        raise TraversalError("max-pages must be positive and delay must be nonnegative")
    start_url = _article_url(start_url, start_url) or start_url
    if cache_path is not None and not fresh:
        queue, seen = _load_cache(cache_path, start_url)
    else:
        queue, seen = deque([start_url]), set()
    prepare_dump(dump_dir, start_url)
    queue = deque(dict.fromkeys(queue))
    queued = set(queue)
    successful_pages = 0
    missing_pages = 0
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    interrupted = False
    active_url: str | None = None
    try:
        while queue and len(seen) < max_pages:
            url = queue.popleft()
            queued.discard(url)
            if url in seen:
                continue
            active_url = url
            request = Request(url, headers=_HEADERS)
            html = None
            last_error: Exception | None = None
            for attempt in range(3):
                try:
                    with opener.open(request, timeout=30) as response:
                        html = response.read().decode("utf-8", errors="replace")
                    break
                except _RETRYABLE_NETWORK_ERRORS as exc:
                    last_error = exc
                    if isinstance(exc, HTTPError) and exc.code in {404, 410}:
                        break
                    if attempt < 2:
                        time.sleep(1.5 * (attempt + 1))
            if html is None:
                exc = last_error or RuntimeError("unknown request failure")
                if not isinstance(exc, HTTPError) or exc.code not in {404, 410}:
                    raise TraversalError(f"Could not dump {url}: {exc}") from exc
                print(f"warning: skipped {url}: {exc}")
                missing_pages += 1
                seen.add(url)
                active_url = None
                continue
            save_page(dump_dir, url, html)
            parser = WikiParser()
            parser.feed(html)
            for href in parser.links:
                target = _article_url(url, href)
                if target and target != url and target not in seen and target not in queued:
                    queue.append(target)
                    queued.add(target)
            seen.add(url)
            active_url = None
            successful_pages += 1
            print(f"\rpages: {len(seen)}/{max_pages}", end="", flush=True)
            if delay:
                time.sleep(delay)
    except KeyboardInterrupt:
        interrupted = True
    finally:
        if active_url is not None and active_url not in seen and active_url not in queued:
            queue.appendleft(active_url)
        print()
        if cache_path is not None:
            _save_cache(cache_path, start_url, queue, seen)
            print(f"saved dump cache to {cache_path}")
    if interrupted:
        raise TraversalInterrupted("HTML dump interrupted; progress saved")
    if not queue:
        if missing_pages:
            print(f"all pages processed; {missing_pages} missing pages skipped")
        else:
            print("all pages are fetched")
    return successful_pages
