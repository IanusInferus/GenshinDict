"""Build the selected, normalized IME vocabulary from local category sources."""
from __future__ import annotations

from pathlib import Path
import re

from .crawler import TraversalError
from .pipeline import digest, extract_group, group_ids, read_json, write_json
from .taxonomy import assign_unclassified


BRACKETS = frozenset('()（）[]［］【】{}｛｝<>＜＞〈〉《》「」『』〔〕〖〗〘〙〚〛')


def normalize_word(word: str, normalization: dict) -> str:
    result = []
    depth = 0
    for char in word:
        if normalization.get('remove_parenthetical_contents', True):
            if char in '(（':
                depth += 1
                continue
            if char in ')）':
                if not depth:
                    raise TraversalError(f'Unmatched parenthesis in word: {word}')
                depth -= 1
                continue
            if depth:
                continue
        if normalization.get('remove_bracket_characters', True) and char in BRACKETS:
            continue
        result.append(char)
    if depth:
        raise TraversalError(f'Unmatched parenthesis in word: {word}')
    normalized = ''.join(result).strip()
    if not normalized:
        raise TraversalError(f'Normalization produced an empty word: {word}')
    return normalized


def word_variants(word: str) -> set[str]:
    """Keep the full normalized word and each nonempty dot-separated part."""
    return {word} | {part.strip() for part in re.split(r'[.·・･．]', word) if part.strip()}


def build_word_set(directory: Path, workspace: Path, config_path: Path, output: Path) -> dict:
    assign_unclassified(workspace)
    config = read_json(config_path)
    manifest = read_json(workspace / 'clusters.json')
    if manifest.get('mode') != 'word-categories':
        raise TraversalError('Word-set generation requires a taxonomy workspace')
    selection = config['categories']
    groups = manifest['groups']
    group_ids(workspace)
    slugs = {group['term_category'] for group in groups}
    if (not isinstance(selection, dict) or len(slugs) != len(groups) or set(selection) != slugs
            or any(type(value) is not bool for value in selection.values())):
        raise TraversalError('IME configuration must give an explicit true/false selection for every category')
    if config.get('empty_extraction', 'error') not in {'report', 'error'}:
        raise TraversalError('empty_extraction must be report or error')
    if not any(selection.values()):
        raise TraversalError('No categories selected for the IME word set')
    normalization = config.get('normalization', {})
    manual_path = config_path.parent / config['manual_words_file'] if config.get('manual_words_file') else None
    manual_data = manual_path.read_bytes() if manual_path else b''
    words = set()
    source_words = set()
    provenance = []
    normalizations = {}
    skipped = []
    reports = []
    results = []
    category_words = {}
    manual_words = set()
    for line_number, line in enumerate(manual_data.decode('utf-8-sig').splitlines(), start=1):
        original = line.strip()
        if not original or original.startswith('#'):
            continue
        word = normalize_word(original, normalization)
        if any(char.isspace() for char in word):
            raise TraversalError(f'Manual word contains whitespace at {manual_path}:{line_number}')
        variants = word_variants(word)
        manual_words.update(variants)
        words.update(variants)
        source_words.add(original)
        provenance.extend({'category': 'manual', 'source_file': str(manual_path), 'line': line_number,
                           'original_word': original, 'word': variant} for variant in sorted(variants))
        if word != original:
            normalizations[original] = word
    for group in groups:
        slug = group['term_category']
        folder = workspace / group['id']
        rules = read_json(folder / 'rules.json')
        rules['action'] = 'include' if selection[slug] else 'exclude'
        write_json(folder / 'rules.json', rules)
        if not selection[slug]:
            reports.append({'category': slug, 'included': False, 'unique_words': 0})
            continue
        if group.get('example_kind') == 'source_page_names' or not rules.get('extractors'):
            raise TraversalError(f'Selected category has no vocabulary extractor: {slug}')
        result = extract_group(directory, folder)
        errors = result['errors']
        fatal = [row for row in errors if row['reason'] != 'extractors matched no candidates'
                 or config.get('empty_extraction') != 'report']
        if fatal:
            raise TraversalError(f"Cannot build {slug}: {fatal[0]['reason']} at {fatal[0]['url']}")
        if result['rejected']:
            row = result['rejected'][0]
            raise TraversalError(f"Cannot build {slug}: rejected word {row['word']}: {row['reason']}")
        titles = {page['url']: page.get('title', '') for page in read_json(folder / 'pages.json')['pages']}
        skipped.extend({'category': slug, 'title': titles.get(row['url'], ''), **row} for row in errors)
        normalized_words = set()
        for row in result['accepted']:
            original = row['word']
            word = normalize_word(original, normalization)
            source_words.add(original)
            variants = word_variants(word)
            words.update(variants)
            normalized_words.update(variants)
            provenance.extend({**row, 'category': slug, 'original_word': original, 'word': variant}
                              for variant in sorted(variants))
            if word != original:
                normalizations[original] = word
        category_words[slug] = normalized_words
        reports.append({'category': slug, 'included': True, 'source_words': len({r['word'] for r in result['accepted']}),
                        'unique_words': len(normalized_words), 'ignored_entries': len(result['ignored']),
                        'empty_source_pages': len(errors)})
        results.append((folder, result))
        print(f'{slug}: {len(normalized_words)} normalized words', flush=True)
    if not words:
        raise TraversalError('Selected categories produced no words; existing outputs were not changed')
    output.mkdir(parents=True, exist_ok=True)
    word_path = output / 'filtered-words.txt'
    temporary = word_path.with_suffix('.txt.tmp')
    temporary.write_text('\n'.join(sorted(words)) + '\n', encoding='utf-8')
    temporary.replace(word_path)
    write_json(word_path.with_suffix('.sources.json'), {'sources': provenance})
    for folder, result in results:
        write_json(folder / 'result.json', result)
    category_output = output / 'ime-word-set'
    category_output.mkdir(parents=True, exist_ok=True)
    for slug in [*selection, 'manual']:
        selected_words = manual_words if slug == 'manual' else category_words.get(slug, set())
        (category_output / (slug + '.txt')).write_text(
            '\n'.join(sorted(selected_words)) + ('\n' if selected_words else ''), encoding='utf-8')
    report = {'config_sha256': digest(config_path.read_bytes()),
              'normalization': normalization, 'included_categories': sum(selection.values()),
              'excluded_categories': len(selection) - sum(selection.values()),
              'source_unique_words': len(source_words), 'unique_words': len(words),
              'manual_words_file': str(manual_path) if manual_path else None,
              'manual_words_sha256': digest(manual_data) if manual_path else None,
              'manual_unique_words': len(manual_words),
              'normalizations': [{'original': original, 'normalized': normalized}
                                 for original, normalized in sorted(normalizations.items())],
              'skipped_empty_sources': skipped, 'groups': reports}
    write_json(output / 'word-set-report.json', report)
    return report
