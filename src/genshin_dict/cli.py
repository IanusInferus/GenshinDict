from __future__ import annotations

import argparse
import re
from pathlib import Path

from .crawler import START_URL, TraversalError, TraversalInterrupted, crawl
from .exporters import (
    write_data_license_note,
    write_fcitx,
    write_microsoft_dat,
)


def _add_output_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--output", type=Path, default=Path("dist"))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Genshin IME dictionaries")
    subparsers = parser.add_subparsers(dest="command", required=True)

    dump_parser = subparsers.add_parser("dump", help="save wiki HTML for offline processing")
    _add_output_argument(dump_parser)
    dump_parser.add_argument("--url", default=START_URL)
    dump_parser.add_argument("--max-pages", type=int, default=3000)
    dump_parser.add_argument("--delay", type=float, default=0.15)
    dump_parser.add_argument("--fresh", action="store_true", help="refetch reachable pages")

    for command, help_text in (
        ("cluster", "group dumped pages by wiki category and scaffold rules"),
        ("extract", "run category extractors and validators offline"),
        ("approve", "record human approval of a reviewed category result"),
        ("merge", "merge all reviewed category results into filtered-words.txt"),
        ("examples", "write category examples and unmatched page-name reports"),
        ("validate", "dump every category and flag suspicious word candidates"),
        ("wordset", "build normalized IME words from the saved category selection"),
    ):
        stage_parser = subparsers.add_parser(command, help=help_text)
        _add_output_argument(stage_parser)
        stage_parser.add_argument("--dump-dir", type=Path, help="default: OUTPUT/html")
        stage_parser.add_argument("--workspace", type=Path, help="default: OUTPUT/word-categories")
        if command == "cluster":
            stage_parser.add_argument("--taxonomy", type=Path, default=Path("word-categories.json"), help="classify vocabulary sources with a taxonomy JSON file")
        if command == "examples":
            stage_parser.add_argument("--limit", type=int, default=10, help="examples per category (default: 10)")
        if command == "wordset":
            stage_parser.add_argument("--config", type=Path, default=Path("ime-config.json"))
            stage_parser.add_argument("--pronunciation-overrides", type=Path,
                                      help="source overrides (default: OUTPUT/pronunciation-overrides.txt)")
        if command in {"extract", "approve"}:
            stage_parser.add_argument("--category", required=command == "approve", help="category ID from clusters.json")
        if command in {"merge", "validate"}:
            stage_parser.add_argument("--destination", type=Path, help=(
                "default: WORKSPACE/dump" if command == "validate" else "default: OUTPUT/filtered-words.txt"))

    generate_parser = subparsers.add_parser(
        "generate", help="export IME dictionaries from the generated word set"
    )
    _add_output_argument(generate_parser)
    generate_parser.add_argument(
        "--words", type=Path, help="word set (default: OUTPUT/filtered-words.txt)"
    )
    generate_parser.add_argument("--weight", type=int, default=100, help="Fcitx libime rank (default: 100)")
    generate_parser.add_argument(
        "--pronunciation-overrides",
        type=Path,
        help="pronunciation overrides (default: OUTPUT/pronunciation-overrides.txt)",
    )

    return parser.parse_args()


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




def generate_phase(args: argparse.Namespace) -> int:
    words_path = args.words or args.output / "filtered-words.txt"
    if not words_path.is_file():
        raise TraversalError(
            f"Word-set file does not exist: {words_path}. Run the wordset command first."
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
    fcitx_path = args.output / "genshin-fcitx5-android.txt"
    fcitx_count = write_fcitx(
        ordered,
        fcitx_path,
        args.weight,
        overrides,
    )
    write_microsoft_dat(ordered, args.output / "ChsPinyinEUDPv1.lex", overrides)
    write_data_license_note(args.output)
    print(f"wrote {len(ordered)} Microsoft Pinyin phrases and {fcitx_count} Fcitx phrases to {args.output}")
    return len(ordered)




def main() -> None:
    args = parse_args()
    try:
        if args.command == "generate":
            generate_phase(args)
            interrupted = False
        elif args.command == "dump":
            if args.max_pages < 1 or args.delay < 0:
                raise TraversalError("max-pages must be positive and delay must be nonnegative")
            interrupted = False
            try:
                crawl(args.url, args.max_pages, args.delay,
                      cache_path=args.output / "dump-cache.json", fresh=args.fresh,
                      dump_dir=args.output / "html")
            except TraversalInterrupted:
                interrupted = True
            write_data_license_note(args.output)
            print(f"HTML dump: {args.output / 'html'}")
        else:
            from . import pipeline

            directory = args.dump_dir or args.output / "html"
            workspace = args.workspace or args.output / "word-categories"
            if args.command == "cluster":
                from .taxonomy import cluster_terms

                count = cluster_terms(directory, workspace, args.taxonomy)
                print(f"clustered {count} categories; review {workspace / 'clusters.json'} and each rules.json")
            elif args.command == "extract":
                count = pipeline.extract(directory, workspace, args.category)
                print(f"extracted {count} categories; review accepted, rejected and errors in each result.json")
            elif args.command == "approve":
                pipeline.approve(directory, workspace, args.category)
                print(f"approved category {args.category}")
            elif args.command == "examples":
                from .taxonomy import write_category_reports

                counts = write_category_reports(directory, workspace, args.limit)
                print(f"wrote {counts['examples']} examples across {counts['categories']} categories to {workspace}")
                print(f"dumped {counts['unique_unmatched_names']} unclassified names from {counts['unmatched_pages']} pages")
            elif args.command == "validate":
                from .audit import dump_and_validate

                destination = args.destination or workspace / "dump"
                summary = dump_and_validate(directory, workspace, destination)
                print(f"dumped {summary['category_count']} categories to {destination}")
                print(f"flagged {summary['suspicious_category_words']} category/word pairs; {summary['page_errors']} page errors")
            elif args.command == "wordset":
                from .wordset import build_word_set

                source = args.pronunciation_overrides or args.output / "pronunciation-overrides.txt"
                if args.pronunciation_overrides and not source.is_file():
                    raise TraversalError(f"Pronunciation-override file does not exist: {source}")
                overrides = load_pronunciation_overrides(source) if source.is_file() else {}
                report = build_word_set(directory, workspace, args.config, args.output)
                words = (args.output / "filtered-words.txt").read_text(encoding="utf-8").splitlines()
                selected = {key: value for key, value in overrides.items() if any(key in word for word in words)}
                effective = args.output / "ime-pronunciation-overrides.txt"
                effective.write_text("".join(f"{key}\t{value}\n" for key, value in sorted(selected.items())), encoding="utf-8")
                report["pronunciation_override_count"] = len(selected)
                report["unused_pronunciation_overrides"] = sorted(set(overrides) - set(selected))
                pipeline.write_json(args.output / "word-set-report.json", report)
                write_data_license_note(args.output)
                print(f"wrote {report['unique_words']} words from {report['included_categories']} selected categories")
                print(f"effective pronunciation overrides: {effective}")
            else:
                destination = args.destination or args.output / "filtered-words.txt"
                count = pipeline.merge(directory, workspace, destination)
                write_data_license_note(args.output)
                print(f"merged {count} approved words to {destination}")
            interrupted = False
    except (TraversalError, OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"error: {exc}") from exc
    if interrupted:
        print("interrupted: progress saved; run the same command to continue")


if __name__ == "__main__":
    main()
