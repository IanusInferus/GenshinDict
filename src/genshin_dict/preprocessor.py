from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from pathlib import PurePosixPath
from urllib.parse import urlsplit

_DECORATIVE_PREFIX_RE = re.compile(r"^[ⅠⅡⅢⅣⅤⅥ▌◈◆★⚝〓▶+\-=●]+\s*")
_NUMBER_PREFIX_RE = re.compile(r"^\d+(?:[.&]\d+)*(?:[.)、．:：])?\s*")
_CHINESE_NUMBER_PREFIX_RE = re.compile(r"^[一二三四五六七八九十]+[.·、]\s*")
_PAREN_DIGIT_PREFIX_RE = re.compile(r"^（\d）\s*")
_PAREN_CHINESE_NUMBER_PREFIX_RE = re.compile(
    r"^（[一二三四五六七八九十]+）[.、]\s*"
)
_LEADING_DEBRIS_RE = re.compile(r"^[#／/\\:：._－—–·•・、，。；;!?！？%％]+\s*")
_FILE_NAMESPACE_RE = re.compile(r"^(?:文件|File)\s*[:：]\s*", re.IGNORECASE)
_FILE_EXTENSION_RE = re.compile(
    r"\.(?:png|jpe?g|gif|webp|svg|bmp|ico|ogg|mp3|wav|mp4|webm)$",
    re.IGNORECASE,
)
_TRAILING_INDEX_RE = re.compile(r"(?:\d+|第?[一二三四五六七八九十]+(?:幕|期|卷))$")
_ASCII_LEADING_RE = re.compile(r"^[A-Za-z]")
_NUMBER_ONLY_RE = re.compile(r"^[\d\s.%％年月日号期至到~～→+<>=&./:：、-]+$")
_HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_META_RE = re.compile(
    r"(?:CSS|HTML|html|table|WIKI).*(?:测试|大事记|沙盒)|"
    r"(?:Data|数据|模板|模块|帮助|用户|分类|特殊)[:：]|"
    r"^(?:全新角色|全新活动)$",
    re.IGNORECASE,
)
_BRACKETED_INDEX_RE = re.compile(r"^\[\d+\]$")
_CHRONOLOGY_RE = re.compile(r"^\d+(?:年|月|日|天|小时|分钟|秒|年前|个月前)")
_PROMOTIONAL_TERMS = (
    "试玩评测",
    "技能解析",
    "不抽血亏",
    "必抽",
    "抽取建议",
    "全游戏最",
    "自动攻击",
)


def _is_web_url(value: str) -> bool:
    value = value.strip()
    if value.startswith("//"):
        return True
    parts = urlsplit(value)
    return parts.scheme.lower() in {"http", "https"} and bool(parts.netloc)


def _is_promotional_sentence(value: str) -> bool:
    endings = sum(value.count(mark) for mark in "!！?？")
    return endings >= 3 or (endings >= 1 and any(term in value for term in _PROMOTIONAL_TERMS))


def _strip_prefixes(value: str) -> str:
    previous = None
    while value and value != previous:
        previous = value
        value = _DECORATIVE_PREFIX_RE.sub("", value)
        value = _NUMBER_PREFIX_RE.sub("", value)
        value = _CHINESE_NUMBER_PREFIX_RE.sub("", value)
        value = _PAREN_DIGIT_PREFIX_RE.sub("", value)
        value = _PAREN_CHINESE_NUMBER_PREFIX_RE.sub("", value)
        value = _LEADING_DEBRIS_RE.sub("", value)
    return value.strip().strip("〓")


def _normalize_candidate(value: str) -> str | None:
    value = value.strip()
    if not value or _is_web_url(value) or "█" in value:
        return None
    if _META_RE.search(value) or _CHRONOLOGY_RE.match(value) or _is_promotional_sentence(value):
        return None
    value = _FILE_NAMESPACE_RE.sub("", value)
    value = _FILE_EXTENSION_RE.sub("", value)
    value = _strip_prefixes(value)
    if len(_HAN_RE.findall(value)) >= 2:
        value = _TRAILING_INDEX_RE.sub("", value).strip()
    if not value or _is_web_url(value) or _ASCII_LEADING_RE.match(value):
        return None
    if _NUMBER_ONLY_RE.fullmatch(value):
        return None
    han_count = len(_HAN_RE.findall(value))
    if han_count == 0 or (han_count == 1 and len(value) == 1):
        return None
    return value


def prepare_words(lines: Iterable[str]) -> set[str]:
    """Apply deterministic cleanup before semantic LLM review."""
    prepared: set[str] = set()
    for raw_line in lines:
        line = unicodedata.normalize("NFC", raw_line).strip()
        if (
            not line
            or _is_web_url(line)
            or _META_RE.search(line)
            or _BRACKETED_INDEX_RE.fullmatch(line)
            or _is_promotional_sentence(line)
        ):
            continue
        for whitespace_part in re.split(r"\s+", line):
            for path_part in re.split(r"[/\\]+", whitespace_part):
                candidate = _normalize_candidate(PurePosixPath(path_part).name)
                if candidate is not None:
                    prepared.add(candidate)
    return prepared
