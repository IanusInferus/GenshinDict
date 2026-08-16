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
    """Raised when the source site cannot be traversed at all."""


class TraversalInterrupted(Exception):
    """Carry partial raw words after an interrupted traversal."""

    def __init__(self, raw_words: set[str]) -> None:
        super().__init__("traversal interrupted")
        self.raw_words = raw_words


class WikiParser(HTMLParser):
    """Collect article links and structured game-term labels."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self.terms: set[str] = set()
        self._href: str | None = None
        self._label: list[str] = []
        self._span_flags: list[tuple[bool, list[str] | None]] = []
        self._skill_span_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a":
            self._href = attributes.get("href")
            self._label = []
        elif tag == "span":
            classes = set((attributes.get("class") or "").split())
            is_skill = "skill" in classes
            tab_buffer = [] if "tab-panel" in classes else None
            self._span_flags.append((is_skill, tab_buffer))
            if is_skill:
                self._skill_span_depth += 1
        elif tag == "img" and self._skill_span_depth:
            alt = (attributes.get("alt") or "").strip()
            if alt:
                self.terms.add(alt)

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._label.append(data)
        for _, tab_buffer in self._span_flags:
            if tab_buffer is not None:
                tab_buffer.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            self.links.append((self._href, "".join(self._label).strip()))
            self._href = None
            self._label = []
        elif tag == "span" and self._span_flags:
            is_skill, tab_buffer = self._span_flags.pop()
            if is_skill:
                self._skill_span_depth -= 1
            if tab_buffer is not None:
                term = "".join(tab_buffer).strip()
                if term:
                    self.terms.add(term)


def _is_web_url(value: str) -> bool:
    value = value.strip()
    if value.startswith("//"):
        return True
    parts = urlsplit(value)
    return parts.scheme.lower() in {"http", "https"} and bool(parts.netloc)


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


def _load_cache(path: Path, start_url: str) -> tuple[deque[str], set[str], set[str]]:
    if not path.is_file():
        return deque([start_url]), set(), set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("version") not in (1, 2) or data.get("start_url") != start_url:
            raise ValueError("cache belongs to a different start URL or version")
        queue = deque(str(item) for item in data["queue"])
        seen = {str(item) for item in data["seen"]}
        # Version 1 stored already-cleaned phrases. Treat them as raw words so
        # existing long-running traversals can continue without losing progress.
        raw_words = {
            str(item)
            for item in data.get("raw_words", data.get("phrases", []))
            if not _is_web_url(str(item))
        }
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise TraversalError(f"Could not load page cache {path}: {exc}") from exc
    print(f"resuming: {len(seen)} pages; {len(queue)} pending; {len(raw_words)} raw words")
    return queue, seen, raw_words


def _save_cache(
    path: Path,
    start_url: str,
    queue: deque[str],
    seen: set[str],
    raw_words: set[str],
    *,
    refresh_depth: int | None = None,
    refresh_known: set[str] | None = None,
    queue_depths: dict[str, int] | None = None,
    unrestricted: set[str] | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    data = {
        "version": 2,
        "start_url": start_url,
        "queue": list(queue),
        "seen": sorted(seen),
        "raw_words": sorted(raw_words),
    }
    if refresh_depth is not None:
        data["refresh"] = {
            "depth": refresh_depth,
            "known": sorted(refresh_known or set()),
            "queue_depths": queue_depths or {},
            "unrestricted": sorted(unrestricted or set()),
        }
    temporary.write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    temporary.replace(path)


def crawl(
    start_url: str = START_URL,
    max_pages: int = 3000,
    delay: float = 0.15,
    *,
    cache_path: Path | None = None,
    fresh: bool = False,
    fresh_depth: int | None = None,
) -> set[str]:
    """Fetch raw article titles and link labels reachable from the wiki home page."""
    start_url = _article_url(start_url, start_url) or start_url
    refresh_known: set[str] = set()
    queue_depths: dict[str, int] = {}
    unrestricted: set[str] = set()
    if fresh and fresh_depth is not None:
        if cache_path is None or not cache_path.is_file():
            raise TraversalError("A bounded fresh fetch requires an existing page cache")
        queue, previous_seen, raw_words = _load_cache(cache_path, start_url)
        refresh_known = set(previous_seen)
        queue = deque([start_url])
        seen = set()
        queue_depths[start_url] = 0
        print(
            f"bounded refresh: known pages through depth {fresh_depth}; "
            "new branches are unlimited"
        )
    elif cache_path is not None and not fresh:
        queue, seen, raw_words = _load_cache(cache_path, start_url)
        if cache_path.is_file():
            try:
                cache_data = json.loads(cache_path.read_text(encoding="utf-8"))
                refresh = cache_data.get("refresh")
                if refresh:
                    fresh_depth = int(refresh["depth"])
                    refresh_known = {str(item) for item in refresh.get("known", [])}
                    queue_depths = {
                        str(url): int(depth)
                        for url, depth in refresh.get("queue_depths", {}).items()
                    }
                    unrestricted = {str(item) for item in refresh.get("unrestricted", [])}
                    print(f"resuming bounded refresh at depth {fresh_depth}")
            except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
                raise TraversalError(
                    f"Could not load refresh state from {cache_path}: {exc}"
                ) from exc
    else:
        queue, seen, raw_words = deque([start_url]), set(), set()
    # Preserve breadth-first order while removing duplicates from older caches.
    queue = deque(dict.fromkeys(queue))
    queued = set(queue)
    successful_pages = 0
    attempted_pages = 0
    failed_pages = 0
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    interrupted = False
    active_url: str | None = None
    try:
        while queue and len(seen) < max_pages:
            url = queue.popleft()
            queued.discard(url)
            if url in seen:
                continue
            page_depth = queue_depths.pop(url, 0)
            branch_unrestricted = url in unrestricted
            unrestricted.discard(url)
            active_url = url
            attempted_pages += 1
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
                    if attempt < 2:
                        time.sleep(1.5 * (attempt + 1))
            if html is None:
                exc = last_error or RuntimeError("unknown request failure")
                print(f"warning: skipped {url}: {exc}")
                failed_pages += 1
                seen.add(url)
                active_url = None
                continue
            seen.add(url)
            active_url = None
            successful_pages += 1
            parser = WikiParser()
            parser.feed(html)
            raw_words.update(parser.terms)
            for href, label in parser.links:
                target = _article_url(url, href)
                if target:
                    title = unquote(urlsplit(target).path.rsplit("/", 1)[-1])
                    if title.strip():
                        raw_words.add(title.strip())
                    if label.strip() and not _is_web_url(label):
                        raw_words.add(label.strip())
                    if target not in seen:
                        if fresh_depth is None:
                            if target not in queued:
                                queue.append(target)
                                queued.add(target)
                        elif branch_unrestricted or target not in refresh_known:
                            if target not in queued:
                                queue.append(target)
                                queued.add(target)
                            unrestricted.add(target)
                        elif page_depth < fresh_depth:
                            if target not in queued:
                                queue.append(target)
                                queued.add(target)
                            old_depth = queue_depths.get(target)
                            next_depth = page_depth + 1
                            if old_depth is None or next_depth < old_depth:
                                queue_depths[target] = next_depth
            print(
                f"\rpages: {len(seen)}/{max_pages}; raw words: {len(raw_words)}",
                end="",
                flush=True,
            )
            if delay:
                time.sleep(delay)
    except KeyboardInterrupt:
        if active_url is not None and active_url not in seen:
            if active_url not in queued:
                queue.appendleft(active_url)
                queued.add(active_url)
            queue_depths.setdefault(active_url, page_depth)
            if branch_unrestricted:
                unrestricted.add(active_url)
        interrupted = True
    except Exception:
        if active_url is not None and active_url not in seen:
            if active_url not in queued:
                queue.appendleft(active_url)
                queued.add(active_url)
            queue_depths.setdefault(active_url, page_depth)
            if branch_unrestricted:
                unrestricted.add(active_url)
        raise
    finally:
        print()
        if cache_path is not None:
            cache_seen = seen
            if fresh_depth is not None and not queue:
                cache_seen = seen | refresh_known
            _save_cache(
                cache_path,
                start_url,
                queue,
                cache_seen,
                raw_words,
                refresh_depth=fresh_depth,
                refresh_known=refresh_known,
                queue_depths=queue_depths,
                unrestricted=unrestricted,
            )
            print(f"saved page cache to {cache_path}")
    if interrupted:
        raise TraversalInterrupted(raw_words)
    if attempted_pages > 0 and successful_pages == 0:
        raise TraversalError(
            "Could not read the start page. Check the network connection or retry later; "
            "the site may be temporarily limiting access."
        )
    if not queue and failed_pages == 0:
        print("all pages are fetched")
    return raw_words
