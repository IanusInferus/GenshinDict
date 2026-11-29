"""Group local source pages by the kind of vocabulary they can supply."""
from __future__ import annotations

from collections import Counter
from datetime import date
import re
from pathlib import Path

from .crawler import TraversalError
from .pipeline import Document, digest, extractor_candidates, is_ignored, local_html, read_json, rejection_reason, write_json


def wiki_categories(html: str) -> list[str]:
    # The category footer is small; avoid building a DOM for the entire page.
    match = re.search(r'<div\b[^>]*\bid=["\']mw-normal-catlinks["\'][^>]*>', html)
    if not match:
        return []
    end = html.find('</div>', match.end())
    return Document(html[match.start():end + 6]).categories() if end >= 0 else []


def release_date(html: str) -> str | None:
    match = re.search(r'<th\b[^>]*>\s*实装日期\s*</th>\s*<td\b[^>]*>(.*?)</td>', html, re.S)
    if match:
        text = Document('<td>' + match[1] + '</td>').nodes[0].text()
        parts = re.search(r'(\d{4})年(\d{1,2})月(\d{1,2})日', text)
        if parts:
            try:
                return date(*map(int, parts.groups())).isoformat()
            except ValueError:
                pass
    return None


def match_group(group: dict, record: dict, categories: list[str], released: str | None, as_of: str,
                page_headings: set[str] | None = None) -> list[str]:
    match = group.get('match', {})
    title = record.get('title', '')
    reasons = ['wiki category: ' + category for category in categories if category in match.get('wiki_categories', [])]
    if title in match.get('titles', []):
        reasons.append('explicit source title: ' + title)
    reasons.extend('page heading: ' + heading for heading in match.get('page_headings', [])
                   if heading in (page_headings or set()))
    for pattern in match.get('title_patterns', []):
        if re.fullmatch(pattern, title):
            reasons.append('source title pattern: ' + pattern)
    if (not reasons or set(categories) & set(match.get('exclude_categories', []))
            or title in match.get('exclude_titles', [])):
        return []
    status = match.get('release_status')
    if status == 'released' and (released is None or released > as_of):
        return []
    if status == 'pending' and released is not None and released <= as_of:
        return []
    if status:
        reasons.append('profile release date: ' + (released or 'unknown'))
    return reasons


def cluster_terms(directory: Path, workspace: Path, taxonomy_path: Path) -> int:
    taxonomy = read_json(taxonomy_path)
    definitions = taxonomy['groups']
    slugs = [group['id'] for group in definitions]
    if len(slugs) != len(set(slugs)) or not all(re.fullmatch(r'[a-z][a-z0-9_]*', slug) for slug in slugs):
        raise TraversalError('Taxonomy IDs must be unique lowercase identifiers')
    as_of = taxonomy['as_of']
    date.fromisoformat(as_of)
    groups = {slug: [] for slug in slugs}
    groups.update({'unclassified': [], 'excluded_site_pages': []})
    ordered_definitions = sorted(definitions, key=lambda group: bool(group.get('match', {}).get('fallback_only')))
    heading_targets = {heading for group in definitions for heading in group.get('match', {}).get('page_headings', [])}
    counts: Counter = Counter()
    page_count = 0
    for metadata in sorted(directory.glob('*.json')):
        if not re.fullmatch(r'[a-f0-9]{64}\.json', metadata.name):
            continue
        record = read_json(metadata)
        page_count += 1
        title = record.get('title', '')
        if re.search(taxonomy['exclude_title_pattern'], title):
            groups['excluded_site_pages'].append({**record, 'classification_evidence': ['data or site-maintenance title']})
            continue
        html = local_html(directory, record).read_text(encoding='utf-8')
        categories = wiki_categories(html)
        headings = set()
        if any(heading in html for heading in heading_targets):
            for match in re.finditer(r'<h([2-6])\b[^>]*>(.*?)</h\1\s*>', html, re.S | re.I):
                heading = Document(match[0]).nodes[0].text().strip()
                if heading in heading_targets:
                    headings.add(heading)
        counts.update(categories)
        released = release_date(html) if '角色' in categories else None
        matches = []
        # Fallback groups classify leftover references without taking named
        # entities or canonical systems/terms into guide-title vocabulary.
        for definition in ordered_definitions:
            if matches and definition.get('match', {}).get('fallback_only'):
                continue
            evidence = match_group(definition, record, categories, released, as_of, headings)
            if evidence:
                groups[definition['id']].append({**record, 'wiki_categories': categories,
                    'classification_evidence': evidence})
                matches.append(definition['id'])
        if not matches:
            groups['unclassified'].append({**record, 'wiki_categories': categories,
                'classification_evidence': ['assigned to unclassified: no named category matched']})
        if page_count % 2000 == 0:
            print(f'classified {page_count} source pages', flush=True)
    if not page_count:
        raise TraversalError(f'No HTML dump found in {directory}')
    special = [
        {'id': 'unclassified', 'label': 'Unclassified', 'parent': 'unclassified',
         'description': 'Remaining page names assigned to unclassified; retained for validation and review.',
         'example_kind': 'source_page_names'},
        {'id': 'excluded_site_pages', 'label': 'Data and site-maintenance pages', 'parent': 'excluded',
         'description': 'Technical source pages, not dictionary words.'},
    ]
    manifest = []
    for definition in definitions + special:
        slug = definition['id']
        pages = groups[slug]
        key = digest(slug.encode())[:16]
        folder = workspace / key
        write_json(folder / 'pages.json', {'category': definition['label'], 'term_category': slug, 'pages': pages})
        if not (folder / 'rules.json').exists():
            write_json(folder / 'rules.json', {
                'action': 'exclude' if slug == 'excluded_site_pages' or not pages else 'pending',
                'category': definition['label'],
                'required': definition.get('required', [{'tag': 'h1', 'attrs': {'id': 'firstHeading'}}]),
                'extractors': definition.get('extractors', [{'tag': 'h1', 'attrs': {'id': 'firstHeading'}}]),
                'validator': {'require_han': True,
                              'reject': definition.get('reject', []), **definition.get('validator', {})},
            })
        rules = read_json(folder / 'rules.json')
        source_only = definition.get('example_kind') == 'source_page_names'
        previews = []
        if slug not in {'unclassified', 'excluded_site_pages'}:
            sampled_titles = set()
            for page in pages:
                if page.get('title') in sampled_titles:
                    continue
                sampled_titles.add(page.get('title'))
                candidates = []
                if source_only:
                    candidates = [page.get('title', '')]
                else:
                    document = Document(local_html(directory, page).read_text(encoding='utf-8'))
                    for selector in rules['extractors']:
                        candidates.extend(word for word in extractor_candidates(document, selector, page)
                                          if not is_ignored(word, rules.get('validator', {})))
                previews.append({'title': page.get('title'), 'url': page['url'], 'html': page['html'],
                                 'unreviewed_candidates': list(dict.fromkeys(candidates))})
                if len(previews) == 3:
                    break
        write_json(folder / 'preview.json', {
            'notice': 'Source page names only.' if source_only else 'Unvalidated samples only; not approved extraction results.',
            'pages': previews,
        })
        manifest.append({'id': key, 'term_category': slug, 'category': definition['label'],
                         'example_kind': 'source_page_names' if source_only else 'unapproved_word_candidates',
                         'parent': definition.get('parent'), 'description': definition['description'],
                         'page_count': len(pages), 'unique_titles': len({p.get('title') for p in pages}),
                         'samples': list(dict.fromkeys(p.get('title') for p in pages))[:6]})
    write_json(workspace / 'taxonomy.json', taxonomy)
    write_json(workspace / 'clusters.json', {'version': 1, 'mode': 'word-categories', 'as_of': as_of,
        'source_page_count': page_count, 'taxonomy_sha256': digest(taxonomy_path.read_bytes()),
        'wiki_category_counts': dict(counts.most_common()), 'groups': manifest})
    write_category_reports(directory, workspace)
    return len(manifest)


def assign_unclassified(workspace: Path) -> None:
    """Upgrade an existing workspace without re-reading or re-crawling HTML."""
    path = workspace / 'clusters.json'
    manifest = read_json(path)
    for group in manifest['groups']:
        if group.get('term_category') != 'review_unclassified':
            continue
        previous = workspace / group['id']
        key = digest(b'unclassified')[:16]
        folder = workspace / key
        pages = read_json(previous / 'pages.json')
        pages.update(category='Unclassified', term_category='unclassified')
        for page in pages['pages']:
            page['classification_evidence'] = ['assigned to unclassified: no named category matched']
        write_json(folder / 'pages.json', pages)
        if not (folder / 'rules.json').exists():
            rules = read_json(previous / 'rules.json')
            rules['category'] = 'Unclassified'
            write_json(folder / 'rules.json', rules)
        group.update(id=key, term_category='unclassified', category='Unclassified',
                     parent='unclassified', example_kind='source_page_names',
                     description='Remaining page names assigned to unclassified; retained for validation and review.')
    write_json(path, manifest)


def write_category_reports(directory: Path, workspace: Path, limit: int = 10) -> dict:
    """Export review examples and every unmatched source without re-clustering."""
    if limit < 1:
        raise TraversalError('Example limit must be positive')
    assign_unclassified(workspace)
    manifest = read_json(workspace / 'clusters.json')
    if manifest.get('mode') != 'word-categories':
        raise TraversalError('Examples require a workspace clustered with --taxonomy')
    reports = []
    unmatched = []
    for group in manifest['groups']:
        folder = workspace / group['id']
        pages = read_json(folder / 'pages.json')['pages']
        rules = read_json(folder / 'rules.json')
        source_only = (group.get('example_kind') == 'source_page_names'
                       or group['term_category'] in {'unclassified', 'excluded_site_pages'})
        if group['term_category'] == 'unclassified':
            unmatched = pages
        examples = []
        previews = []
        seen_texts, seen_titles = set(), set()
        for page in pages:
            title = page.get('title', '')
            if title in seen_titles:
                continue
            seen_titles.add(title)
            if source_only:
                candidates = [title]
            else:
                document = Document(local_html(directory, page).read_text(encoding='utf-8'))
                if not all(document.select(selector) for selector in rules['required']):
                    continue
                candidates = []
                for selector in rules['extractors']:
                    for word in extractor_candidates(document, selector, page):
                        if not is_ignored(word, rules['validator']) and rejection_reason(word, rules['validator']) is None:
                            candidates.append(word)
            if len(previews) < 3:
                previews.append({'title': title, 'url': page['url'], 'html': page['html'],
                                 'unreviewed_candidates': list(dict.fromkeys(candidates))})
            added = 0
            for candidate in candidates:
                if not candidate or candidate in seen_texts:
                    continue
                seen_texts.add(candidate)
                examples.append({'text': candidate, 'source_title': title,
                                 'url': page['url'], 'html': page['html']})
                added += 1
                # Spread embedded-field examples across several profiles.
                if len(examples) == limit or added == 3:
                    break
            if len(examples) == limit:
                break
        write_json(folder / 'preview.json', {
            'notice': 'Source page names only.' if source_only else 'Unapproved samples from current extraction rules.',
            'pages': previews,
        })
        reports.append({'id': group['id'], 'term_category': group['term_category'],
                        'category': group['category'], 'page_count': len(pages),
                        'example_kind': 'source_page_names' if source_only else 'unapproved_word_candidates',
                        'examples': examples})
    titles = sorted({page.get('title', '') for page in unmatched if page.get('title')})
    write_json(workspace / 'category-examples.json', {
        'notice': 'Candidates pass mechanical rules only; semantic review and approval are still required.',
        'example_limit_per_category': limit, 'groups': reports,
    })
    lines = ['Category examples', 'Word candidates are unapproved. Source-only groups show page names.', '']
    for report in reports:
        lines.extend([f"{report['category']} ({report['term_category']})",
                      f"Source pages: {report['page_count']}; example type: {report['example_kind']}"])
        for example in report['examples']:
            lines.extend([f"  {example['text']}", f"    Source: {example['source_title']} | {example['url']}"])
        if not report['examples']:
            lines.append('  No examples matched the current rules.')
        lines.append('')
    (workspace / 'category-examples.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    (workspace / 'unmatched-page-names.txt').write_text(
        '\n'.join(titles) + ('\n' if titles else ''), encoding='utf-8')
    (workspace / 'unclassified-page-names.txt').write_text(
        '\n'.join(titles) + ('\n' if titles else ''), encoding='utf-8')
    write_json(workspace / 'unclassified-pages.json', {
        'source_page_count': len(unmatched), 'unique_title_count': len(titles), 'pages': unmatched,
    })
    write_json(workspace / 'unmatched-pages.json', {
        'source_page_count': len(unmatched), 'unique_title_count': len(titles), 'pages': unmatched,
    })
    return {'categories': len(reports), 'examples': sum(len(group['examples']) for group in reports),
            'unmatched_pages': len(unmatched), 'unique_unmatched_names': len(titles)}
