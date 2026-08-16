from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from .crawler import START_URL, TraversalError, TraversalInterrupted, crawl
from .exporters import (
    write_data_license_note,
    write_fcitx,
    write_microsoft_dat,
    write_microsoft_source,
    write_wordlist,
)
from .preprocessor import prepare_words


def _add_output_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--output", type=Path, default=Path("dist"))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Genshin IME dictionaries")
    subparsers = parser.add_subparsers(dest="command", required=True)

    fetch_parser = subparsers.add_parser("fetch", help="fetch raw words from the wiki")
    _add_output_argument(fetch_parser)
    fetch_parser.add_argument("--url", default=START_URL, help="wiki traversal start URL")
    fetch_parser.add_argument("--max-pages", type=int, default=3000)
    fetch_parser.add_argument("--delay", type=float, default=0.15, help="seconds between requests")
    fetch_parser.add_argument(
        "--cache", type=Path, help="continuation cache (default: OUTPUT/page-cache.json)"
    )

    prepare_parser = subparsers.add_parser(
        "prepare", help="apply deterministic cleanup before LLM processing"
    )
    _add_output_argument(prepare_parser)
    prepare_parser.add_argument(
        "--words", type=Path, help="raw word list (default: OUTPUT/raw-words.txt)"
    )
    prepare_parser.add_argument(
        "--destination",
        type=Path,
        help="prepared word list (default: OUTPUT/prepared-words.txt)",
    )
    fetch_parser.add_argument(
        "--fresh",
        nargs="?",
        const=-1,
        type=int,
        metavar="DEPTH",
        help=(
            "start fresh; with DEPTH, refresh known pages only to that depth "
            "while traversing new branches without a limit"
        ),
    )

    generate_parser = subparsers.add_parser(
        "generate", help="generate dictionaries from an LLM-filtered word list"
    )
    _add_output_argument(generate_parser)
    generate_parser.add_argument(
        "--words", type=Path, help="filtered word list (default: OUTPUT/filtered-words.txt)"
    )
    generate_parser.add_argument("--weight", type=int, default=100, help="Fcitx libime weight")
    generate_parser.add_argument(
        "--pronunciation-overrides",
        type=Path,
        help="LLM-generated overrides (default: OUTPUT/pronunciation-overrides.txt)",
    )

    argv = sys.argv[1:]
    if argv and argv[0].startswith("-"):
        argv.insert(0, "fetch")
    return parser.parse_args(argv)


def load_pronunciation_overrides(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise TraversalError(f"Pronunciation-override file does not exist: {path}")
    overrides: dict[str, str] = {}
    for line_number, raw_line in enumerate(
        path.read_text(encoding="utf-8-sig").splitlines(), start=1
    ):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            phrase, pronunciation = line.split("\t", 1)
        except ValueError as exc:
            raise TraversalError(
                f"Invalid pronunciation override at {path}:{line_number}; expected a tab"
            ) from exc
        pronunciation = "'".join(pronunciation.strip().lower().replace("'", " ").split())
        if not phrase.strip() or not re.fullmatch(r"[a-z]+(?:'[a-z]+)*", pronunciation):
            raise TraversalError(f"Invalid pronunciation override at {path}:{line_number}")
        if len(pronunciation.split("'")) != len(phrase.strip()):
            raise TraversalError(
                f"Pronunciation syllable count does not match phrase at {path}:{line_number}"
            )
        overrides[phrase.strip()] = pronunciation
    return overrides


def fetch_phase(args: argparse.Namespace) -> bool:
    cache_path = args.cache or args.output / "page-cache.json"
    interrupted = False
    if args.fresh is not None and args.fresh < -1:
        raise TraversalError("Fresh depth must be zero or greater")
    bounded_depth = args.fresh if args.fresh is not None and args.fresh >= 0 else None
    try:
        raw_words = crawl(
            args.url,
            args.max_pages,
            args.delay,
            cache_path=cache_path,
            fresh=args.fresh is not None,
            fresh_depth=bounded_depth,
        )
    except TraversalInterrupted as exc:
        interrupted = True
        raw_words = exc.raw_words
    raw_path = args.output / "raw-words.txt"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    write_wordlist(sorted(raw_words), raw_path)
    write_data_license_note(args.output)
    print(f"wrote {len(raw_words)} raw words to {raw_path}")
    return interrupted


def generate_phase(args: argparse.Namespace) -> int:
    words_path = args.words or args.output / "filtered-words.txt"
    if not words_path.is_file():
        raise TraversalError(
            f"Filtered-word file does not exist: {words_path}. See LLM_PROCESSING.md."
        )
    phrases = {
        line.strip()
        for line in words_path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    overrides_path = args.pronunciation_overrides or args.output / "pronunciation-overrides.txt"
    overrides = load_pronunciation_overrides(overrides_path)
    unmatched_overrides = sorted(
        key for key in overrides if not any(key in phrase for phrase in phrases)
    )
    if unmatched_overrides:
        sample = ", ".join(unmatched_overrides[:5])
        raise TraversalError(
            f"Pronunciation overrides do not match any filtered word: {sample}"
        )
    ordered = sorted(phrases, key=lambda item: (len(item), item))
    if not ordered:
        raise TraversalError("The filtered-word file is empty; existing outputs were not changed")
    args.output.mkdir(parents=True, exist_ok=True)
    write_wordlist(ordered, args.output / "genshin-words.txt")
    write_microsoft_source(ordered, args.output / "genshin-microsoft-pinyin-source.txt")
    write_microsoft_dat(
        ordered, args.output / "ChsPinyinEUDPv1.lex", overrides
    )
    write_fcitx(
        ordered,
        args.output / "genshin-fcitx5-android.txt",
        args.weight,
        overrides,
    )
    write_data_license_note(args.output)
    print(f"wrote {len(ordered)} approved phrases to {args.output}")
    return len(ordered)


def prepare_phase(args: argparse.Namespace) -> int:
    words_path = args.words or args.output / "raw-words.txt"
    destination = args.destination or args.output / "prepared-words.txt"
    if not words_path.is_file():
        raise TraversalError(f"Raw-word file does not exist: {words_path}")
    raw_lines = words_path.read_text(encoding="utf-8-sig").splitlines()
    prepared = prepare_words(raw_lines)
    if not prepared:
        raise TraversalError("Preparation produced no words; existing output was not changed")
    destination.parent.mkdir(parents=True, exist_ok=True)
    write_wordlist(sorted(prepared), destination)
    write_data_license_note(args.output)
    print(
        f"prepared {len(prepared)} words from {len(raw_lines)} raw lines "
        f"to {destination}"
    )
    return len(prepared)


def main() -> None:
    args = parse_args()
    try:
        if args.command == "fetch":
            interrupted = fetch_phase(args)
        elif args.command == "prepare":
            prepare_phase(args)
            interrupted = False
        else:
            generate_phase(args)
            interrupted = False
    except TraversalError as exc:
        raise SystemExit(f"error: {exc}") from exc
    if interrupted:
        print("interrupted: raw words and page cache saved; run the same command to continue")


if __name__ == "__main__":
    main()
