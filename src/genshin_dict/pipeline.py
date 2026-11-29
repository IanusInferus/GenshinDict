"""Offline, evidence-preserving category extraction and review.

Rules are data, never generated Python. Selectors match tags and exact attributes;
class selectors match whitespace-separated class tokens.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .crawler import TraversalError


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("expected a JSON object")
        return value
    except (OSError, ValueError) as exc:
        raise TraversalError(f"Cannot read {path}: {exc}") from exc


@dataclass
class Node:
    tag: str
    attrs: dict[str, str | None]
    parts: list = field(default_factory=list)

    def text(self, *, exclude_tags: set[str] | None = None) -> str:
        if exclude_tags and self.tag in exclude_tags:
            return ""
        return "".join(part.text(exclude_tags=exclude_tags) if isinstance(part, Node) else part for part in self.parts)


class Document(HTMLParser):
    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.nodes: list[Node] = []
        self.stack: list[Node] = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        node = Node(tag, dict(attrs))
        self.nodes.append(node)
        if self.stack:
            self.stack[-1].parts.append(node)
        if tag not in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        if self.stack:
            self.stack[-1].parts.append(data)

    def select(self, selector: dict) -> list[Node]:
        if not isinstance(selector, dict) or not selector.get("tag"):
            raise TraversalError("Every selector needs a tag and optional attrs object")
        attrs = selector.get("attrs", {})
        if not isinstance(attrs, dict) or not all(isinstance(v, str) for v in attrs.values()):
            raise TraversalError("Selector attrs must map attribute names to strings")
        scope = None
        if "within" in selector:
            scope = set()
            def collect(parent):
                for part in parent.parts:
                    if isinstance(part, Node):
                        scope.add(id(part))
                        collect(part)
            for parent in self.select(selector["within"]):
                collect(parent)
        sections = None
        if "section" in selector:
            sections = set()
            for index, heading in enumerate(self.nodes):
                if heading.tag not in {"h2", "h3", "h4", "h5", "h6"}:
                    continue
                if heading.text().strip() != selector["section"]:
                    continue
                level = int(heading.tag[1])
                for node in self.nodes[index + 1:]:
                    if node.tag in {"h1", "h2", "h3", "h4", "h5", "h6"} and int(node.tag[1]) <= level:
                        break
                    sections.add(id(node))
        return [node for node in self.nodes if (scope is None or id(node) in scope)
                and (sections is None or id(node) in sections)
                and node.tag == selector["tag"] and all(
            set(value.split()) <= set((node.attrs.get(key) or "").split())
            if key == "class" else node.attrs.get(key) == value
            for key, value in attrs.items()
        )]

    def categories(self) -> list[str]:
        categories = set()
        footers = [node for node in self.nodes if node.attrs.get("id") == "mw-normal-catlinks"]
        def descendants(node):
            for part in node.parts:
                if isinstance(part, Node):
                    yield part
                    yield from descendants(part)
        for node in (child for footer in footers for child in descendants(footer)):
            if node.tag != "a":
                continue
            href = unquote(node.attrs.get("href") or "")
            # Category links in MediaWiki's category footer, not arbitrary links
            # to category pages in navigation or prose.
            if "分类:" in href or "Category:" in href:
                name = node.text().strip()
                if name:
                    categories.add(name)
        return sorted(categories)


def page_title(url: str, html: str) -> str:
    document = Document(html)
    for selector in ({"tag": "h1", "attrs": {"id": "firstHeading"}},
                     {"tag": "title"}, {"tag": "h1"}):
        for node in document.select(selector):
            title = " ".join(node.text().split())
            if title:
                return title
    return unquote(urlsplit(url).path.removeprefix("/ys/")).replace("_", " ") or url


def prepare_dump(directory: Path, start_url: str) -> None:
    """Upgrade existing metadata locally and add an entry point for resumed dumps."""
    for metadata in sorted(directory.glob("*.json")):
        if not re.fullmatch(r"[a-f0-9]{64}\.json", metadata.name):
            continue
        record = read_json(metadata)
        if "title" not in record:
            html = local_html(directory, record).read_text(encoding="utf-8")
            record["title"] = page_title(record["url"], html)
            write_json(metadata, record)
    write_json(directory / "root.json", {
        "url": start_url, "page": digest(start_url.encode()) + ".json",
    })


def save_page(directory: Path, url: str, html: str) -> None:
    key = digest(url.encode())
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{key}.html"
    temporary = path.with_suffix(".html.tmp")
    temporary.write_text(html, encoding="utf-8")
    temporary.replace(path)
    write_json(directory / f"{key}.json", {
        "url": url, "html": path.name, "title": page_title(url, html),
    })


def local_html(directory: Path, record: dict) -> Path:
    name = record.get("html", "")
    if not isinstance(name, str) or not re.fullmatch(r"[a-f0-9]{64}\.html", name):
        raise TraversalError("Invalid HTML filename in dump metadata")
    path = directory / name
    if not path.is_file():
        raise TraversalError(f"Missing dumped page: {path}")
    return path


def cluster(directory: Path, workspace: Path) -> int:
    groups: dict[str, list[dict]] = {}
    for metadata in sorted(directory.glob("*.json")):
        record = read_json(metadata)
        if "html" not in record or "url" not in record:
            continue
        document = Document(local_html(directory, record).read_text(encoding="utf-8"))
        # A page may belong to several categories; merge deduplicates words.
        for category in document.categories() or ["__unclassified__"]:
            groups.setdefault(category, []).append(record)
    if not groups:
        raise TraversalError(f"No HTML dump found in {directory}")
    manifest = []
    for category, pages in sorted(groups.items()):
        key = digest(category.encode())[:16]
        folder = workspace / key
        write_json(folder / "pages.json", {"category": category, "pages": pages})
        if not (folder / "rules.json").exists():
            write_json(folder / "rules.json", {
                "action": "pending", "category": category,
                "required": [{"tag": "h1", "attrs": {"id": "firstHeading"}}],
                "extractors": [{"tag": "h1", "attrs": {"id": "firstHeading"}}],
                "validator": {"require_han": True, "reject": []},
            })
        manifest.append({"id": key, "category": category, "page_count": len(pages)})
    write_json(workspace / "clusters.json", {"version": 1, "groups": manifest})
    return len(manifest)


def group_ids(workspace: Path) -> list[str]:
    groups = read_json(workspace / "clusters.json")["groups"]
    ids = [group["id"] for group in groups]
    if len(ids) != len(set(ids)) or not all(re.fullmatch(r"[a-f0-9]{16}", key) for key in ids):
        raise TraversalError("Invalid or duplicate category IDs")
    return ids


def fingerprint(directory: Path, folder: Path) -> str:
    hasher = hashlib.sha256()
    for name in ("rules.json", "pages.json"):
        hasher.update((folder / name).read_bytes())
    for page in read_json(folder / "pages.json")["pages"]:
        hasher.update(local_html(directory, page).read_bytes())
    return hasher.hexdigest()


def extracted_value(node: Node, selector: dict) -> str | None:
    attribute = selector.get("attribute")
    word = ((node.attrs.get(attribute) or "") if attribute else node.text(exclude_tags={"rt", "rp"})).strip()
    if "capture_pattern" in selector:
        try:
            pattern = re.compile(selector["capture_pattern"])
        except (re.error, TypeError) as exc:
            raise TraversalError(f"Invalid extractor capture_pattern: {exc}") from exc
        if pattern.groups != 1:
            raise TraversalError("Extractor capture_pattern must contain exactly one capture group")
        match = pattern.fullmatch(word)
        if match is None:
            return None
        word = (match[1] or "").strip()
    if selector.get("normalize_parentheses"):
        word = word.translate(str.maketrans({"(": "（", ")": "）"}))
    return word


def extracted_values(node: Node, selector: dict) -> list[str]:
    word = extracted_value(node, selector)
    if word is None:
        return []
    if not selector.get("split_pattern"):
        return [word]
    try:
        pattern = re.compile(selector["split_pattern"])
    except (re.error, TypeError) as exc:
        raise TraversalError(f"Invalid extractor split_pattern: {exc}") from exc
    if pattern.groups:
        raise TraversalError("Extractor split_pattern must not contain capture groups")
    parts = [part.strip() for part in pattern.split(word)]
    if len(parts) > 1 and selector.get("strip_split_quotes"):
        pairs = {"「": "」", "『": "』", '"': '"', "'": "'"}
        parts = [part[1:-1].strip() if len(part) >= 2 and pairs.get(part[0]) == part[-1] else part
                 for part in parts]
    return list(dict.fromkeys(part for part in parts if part))


def extractor_candidates(document: Document, selector: dict, page: dict) -> list[str]:
    if selector.get("source") == "url_title":
        path = urlsplit(page["url"]).path
        if not path.startswith("/ys/"):
            raise TraversalError("URL-title extractor requires a wiki article URL")
        title = unquote(path.removeprefix("/ys/")).replace("_", " ").strip()
        if title == page.get("title"):
            return []
        return extracted_values(Node("source", {}, [title]), selector)
    if selector.get("source") not in {None, "html"}:
        raise TraversalError(f"Unknown extractor source: {selector['source']}")
    return [word for node in document.select(selector) for word in extracted_values(node, selector)]


def is_ignored(word: str, validator: dict) -> bool:
    return word in validator.get("ignore", [])


def rejection_reason(word: str, validator: dict) -> str | None:
    if not word:
        return "empty word"
    if any(char.isspace() for char in word) and word not in validator.get("allow_whitespace", []):
        return "contains whitespace"
    if validator.get("require_han", True) and not re.search(r"[\u3400-\u9fff\U00020000-\U0002fa1f]", word):
        return "no Han characters"
    if word in validator.get("reject", []):
        return "explicitly rejected"
    return None


def document_for_rules(html: str, selectors: list[dict]) -> Document:
    """Use only h1 fragments when all selectors address the article heading."""
    selectors = [selector for selector in selectors if selector.get("source") != "url_title"]
    if selectors and all(selector.get("tag") == "h1" and not {"within", "section"} & selector.keys()
                         for selector in selectors):
        html = "\n".join(match[0] for match in re.finditer(r"<h1\b[^>]*>.*?</h1\s*>", html, re.S | re.I))
    return Document(html)


def extract_group(directory: Path, folder: Path) -> dict:
    rules = read_json(folder / "rules.json")
    action = rules.get("action")
    if action not in {"include", "exclude"}:
        raise TraversalError(f"Set action to include or exclude after reviewing {folder / 'rules.json'}")
    pages = read_json(folder / "pages.json")
    result = {"category": pages["category"], "action": action,
              "fingerprint": fingerprint(directory, folder), "accepted": [], "rejected": [], "ignored": [], "errors": []}
    if action == "exclude":
        return result
    extractors = rules.get("extractors")
    required = rules.get("required")
    validator = rules.get("validator")
    if not isinstance(extractors, list) or not extractors or not isinstance(required, list) or not required or not isinstance(validator, dict):
        raise TraversalError(f"Category requires nonempty extractors, required selectors and a validator: {folder}")
    for page in pages["pages"]:
        document = document_for_rules(local_html(directory, page).read_text(encoding="utf-8"), required + extractors)
        evidence = {"url": page["url"], "html": page["html"]}
        if not all(document.select(selector) for selector in required):
            result["errors"].append({**evidence, "reason": "required page structure missing"})
            continue
        candidates = 0
        for index, selector in enumerate(extractors):
            for word in extractor_candidates(document, selector, page):
                candidates += 1
                row = {**evidence, "word": word, "extractor": index}
                if is_ignored(word, validator):
                    result["ignored"].append({**row, "reason": "explicitly ignored after review"})
                    continue
                reason = rejection_reason(word, validator)
                if reason:
                    result["rejected"].append({**row, "reason": reason})
                else:
                    result["accepted"].append(row)
        if not candidates:
            result["errors"].append({**evidence, "reason": "extractors matched no candidates"})
    return result


def extract(directory: Path, workspace: Path, category: str | None = None) -> int:
    ids = group_ids(workspace)
    if category is not None:
        if category not in ids:
            raise TraversalError(f"Unknown category ID: {category}")
        ids = [category]
    # Validate every group before replacing any results.
    results = [(key, extract_group(directory, workspace / key)) for key in ids]
    for key, result in results:
        write_json(workspace / key / "result.json", result)
        print(f"{key} ({result['category']}): {len(result['accepted'])} accepted, "
              f"{len(result['rejected'])} rejected, {len(result['errors'])} page errors")
    return len(results)


def checked_result(directory: Path, folder: Path) -> dict:
    result = read_json(folder / "result.json")
    if result.get("fingerprint") != fingerprint(directory, folder):
        raise TraversalError(f"Stale result; extract again: {folder}")
    # Recompute as well: hand-editing result.json must not bypass validators.
    if result != extract_group(directory, folder):
        raise TraversalError(f"Result differs from extraction; extract again: {folder}")
    if result["errors"]:
        raise TraversalError(f"Resolve {len(result['errors'])} page errors before approval: {folder}")
    if result["action"] == "include" and not result["accepted"]:
        raise TraversalError(f"Included category has no accepted words: {folder}")
    return result


def approve(directory: Path, workspace: Path, category: str) -> None:
    if category not in group_ids(workspace):
        raise TraversalError(f"Unknown category ID: {category}")
    folder = workspace / category
    checked_result(directory, folder)
    write_json(folder / "approval.json", {"result_sha256": digest((folder / "result.json").read_bytes())})


def merge(directory: Path, workspace: Path, destination: Path) -> int:
    words = set()
    provenance = []
    for key in group_ids(workspace):
        folder = workspace / key
        result = checked_result(directory, folder)
        approval = read_json(folder / "approval.json")
        if approval.get("result_sha256") != digest((folder / "result.json").read_bytes()):
            raise TraversalError(f"Result changed since approval: {folder}")
        for row in result["accepted"]:
            words.add(row["word"])
            provenance.append({"category_id": key, **row})
    if not words:
        raise TraversalError("No approved words to merge; existing output was not changed")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text("\n".join(sorted(words)) + "\n", encoding="utf-8")
    temporary.replace(destination)
    write_json(destination.with_suffix(".sources.json"), {"sources": provenance})
    return len(words)
