"""Complete category dumps and reproducible, non-destructive word checks."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from pathlib import Path
import re

from .crawler import TraversalError
from .pipeline import document_for_rules, extractor_candidates, is_ignored, local_html, read_json, rejection_reason, write_json
from .taxonomy import assign_unclassified


GENERIC_HEADINGS = {
    '目录', '简介', '介绍', '基本信息', '备注', '来源', '名称', '详情', '数据',
    '相关攻略', '相关链接', '参考链接', '参考资料', '参考文献', '注释', '获取方式',
    '立绘', '抽卡立绘', '介绍立绘', '站立动作', '站立动作2', '入队动作', '技能效果',
}


def suspicious_reasons(word: str, slug: str, validator: dict) -> list[str]:
    if slug == 'unclassified' or is_ignored(word, validator) or word in validator.get('reviewed_words', []):
        return []
    reasons = []
    invalid = rejection_reason(word, validator)
    if invalid:
        reasons.append('validator: ' + invalid)
    if slug == 'character_profiles_review':
        reasons.append('character release date is missing or in the future')
    if word in GENERIC_HEADINGS:
        reasons.append('generic heading or gallery label')
    if re.search(r'^(?:Data|File|MediaWiki|Template|Module|Special|User|文件|模板|模块|特殊|用户|属性):', word, re.I):
        reasons.append('wiki namespace or implementation record')
    if re.search(r'\.(?:png|jpe?g|gif|webp|svg|mp[34]|ogg|json|lua|js)(?:$|[?#])', word, re.I):
        reasons.append('filename or media extension')
    if '/' in word or '\\' in word:
        reasons.append('subpage path or unsplit alternatives')
    if re.search(r'https?://|www\.', word, re.I):
        reasons.append('web address')
    if re.search(r'[\u200b-\u200f\ufeff\ufffd]', word):
        reasons.append('invisible or replacement character')
    if re.fullmatch(r'[\d\s.年月日:/—–\-]+', word):
        reasons.append('numeric/date label')
    if re.search(r'攻略|全收集|突破材料一览|快速采集|需要内容|创建页面|点击这里', word):
        reasons.append('guide, instruction or maintenance wording')
    if re.search(r'[█■]{2,}|[!?！？]{3,}', word):
        reasons.append('masked text or repeated punctuation')
    pairs = {'(': ')', '（': '）', '[': ']', '【': '】', '「': '」', '『': '』', '《': '》', '{': '}'}
    stack = []
    for char in word:
        if char in pairs:
            stack.append(pairs[char])
        elif char in pairs.values():
            if not stack or stack.pop() != char:
                reasons.append('unbalanced or mismatched brackets')
                break
    else:
        if stack:
            reasons.append('unbalanced or mismatched brackets')
    if slug == 'place_landmarks' and re.match(r'^(?:在|被|传说|参考|获取)', word):
        reasons.append('descriptive geography heading; verify that it is a place name')
    return list(dict.fromkeys(reasons))


def dump_and_validate(directory: Path, workspace: Path, destination: Path) -> dict:
    assign_unclassified(workspace)
    manifest = read_json(workspace / 'clusters.json')
    if manifest.get('mode') != 'word-categories':
        raise TraversalError('Category audit requires a workspace clustered with --taxonomy')
    destination.mkdir(parents=True, exist_ok=True)
    summaries = []
    suspicious = []
    page_errors = []
    ignored = []
    covered = set()
    membership = defaultdict(set)
    combined = ['Full category dump', 'All entries are for review. Flags do not automatically reject words.', '']
    for group in manifest['groups']:
        slug = group['term_category']
        if not re.fullmatch(r'[a-z][a-z0-9_]*', slug) or not re.fullmatch(r'[a-f0-9]{16}', group['id']):
            raise TraversalError('Invalid category identifier in audit workspace')
        folder = workspace / group['id']
        pages = read_json(folder / 'pages.json')['pages']
        rules = read_json(folder / 'rules.json')
        # Unclassified names stay in the dump but are exempt from suspicion
        # checks. Guide/version/technical titles are source listings only.
        reference_only = (slug != 'unclassified' and (
            group.get('example_kind') == 'source_page_names' or slug == 'excluded_site_pages'))
        kind = 'source_page_names' if reference_only else 'word_candidates'
        entries = []
        ignored_entries = []
        errors = []
        validator = rules.get('validator', {})
        required = rules.get('required', [])
        extractors = rules.get('extractors', [])
        for page in pages:
            covered.add(page['html'])
            evidence = {key: page.get(key, '') for key in ('title', 'url', 'html')}
            if reference_only or slug == 'unclassified':
                candidates = [(page.get('title', ''), None)]
            else:
                try:
                    if not required or not extractors:
                        raise TraversalError('required selectors or extractors are empty')
                    html = local_html(directory, page).read_text(encoding='utf-8')
                    document = document_for_rules(html, required + extractors)
                    if not all(document.select(selector) for selector in required):
                        raise TraversalError('required page structure missing')
                    candidates = []
                    for index, selector in enumerate(extractors):
                        candidates.extend((word, index) for word in extractor_candidates(document, selector, page))
                    if not candidates:
                        raise TraversalError('extractors matched no candidates')
                except (TraversalError, OSError, ValueError, TypeError) as exc:
                    errors.append({**evidence, 'reason': str(exc)})
                    continue
            for word, extractor in candidates:
                if is_ignored(word, validator):
                    ignored_entries.append({**evidence, 'word': word, 'extractor': extractor,
                                            'reason': 'explicitly ignored after review'})
                    continue
                reasons = [] if reference_only else suspicious_reasons(word, slug, validator)
                entries.append({**evidence, 'word': word, 'extractor': extractor, 'reasons': reasons})
        words = sorted({row['word'] for row in entries})
        flags = {}
        for row in entries:
            if not reference_only:
                membership[row['word']].add(slug)
            if not row['reasons']:
                continue
            flag = flags.setdefault(row['word'], {'category': slug, 'word': row['word'], 'reasons': [], 'sources': []})
            flag['reasons'] = list(dict.fromkeys(flag['reasons'] + row['reasons']))
            source = {key: row[key] for key in ('title', 'url', 'html')}
            if source not in flag['sources']:
                flag['sources'].append(source)
        suspicious.extend(flags.values())
        page_errors.extend({'category': slug, **error} for error in errors)
        ignored.extend({'category': slug, **row} for row in ignored_entries)
        rejected = sorted({row['word'] for row in entries if not reference_only and slug != 'unclassified'
                           and rejection_reason(row['word'], validator)})
        report = {'category': slug, 'label': group['category'], 'kind': kind,
                  'rules_action': rules.get('action'), 'source_pages': len(pages),
                  'unique_entries': len(words), 'suspicious_entries': len(flags),
                  'rejected_entries': len(rejected), 'page_errors': len(errors),
                  'ignored_entries': len({row['word'] for row in ignored_entries}),
                  'dump': slug + '.txt', 'details': slug + '.json'}
        summaries.append(report)
        (destination / (slug + '.txt')).write_text('\n'.join(words) + ('\n' if words else ''), encoding='utf-8')
        write_json(destination / (slug + '.json'), {**report, 'entries': entries, 'ignored': ignored_entries, 'errors': errors})
        combined.extend([f"{group['category']} ({slug}; {kind}; {len(words)} unique entries)", *words, ''])
        print(f"{slug}: {len(words)} entries, {len(flags)} suspicious, {len(errors)} page errors", flush=True)
    suspicious.sort(key=lambda row: (row['category'], row['word']))
    reason_counts = Counter(reason for row in suspicious for reason in row['reasons'])
    duplicates = [{'word': word, 'categories': sorted(categories)} for word, categories in sorted(membership.items())
                  if len(categories) > 1]
    summary = {'notice': 'Mechanical checks and review heuristics only; no approvals or final dictionary merge.',
               'category_count': len(summaries), 'covered_source_pages': len(covered),
               'expected_source_pages': manifest['source_page_count'],
               'coverage_complete': len(covered) == manifest['source_page_count'],
               'category_entries': sum(group['unique_entries'] for group in summaries),
               'unique_word_candidates': len(membership), 'suspicious_category_words': len(suspicious),
               'unique_suspicious_words': len({row['word'] for row in suspicious}),
               'page_errors': len(page_errors), 'cross_category_duplicates': len(duplicates),
               'ignored_category_words': sum(group['ignored_entries'] for group in summaries),
               'reason_counts': dict(reason_counts.most_common()), 'groups': summaries}
    write_json(destination / 'index.json', summary)
    write_json(destination / 'suspicious-words.json', {'words': suspicious})
    write_json(destination / 'page-errors.json', {'errors': page_errors})
    write_json(destination / 'ignored-words.json', {'words': ignored})
    write_json(destination / 'cross-category-duplicates.json', {'notice': 'Informational; overlap can be intentional.', 'words': duplicates})
    (destination / 'all-categories.txt').write_text('\n'.join(combined) + '\n', encoding='utf-8')
    with (destination / 'suspicious-words.tsv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.writer(stream, delimiter='\t')
        writer.writerow(['category', 'word', 'reasons', 'source_urls'])
        for row in suspicious:
            writer.writerow([row['category'], row['word'], '; '.join(row['reasons']),
                             ' | '.join(source['url'] for source in row['sources'])])
    lines = ['Category validation report', summary['notice'], '',
             f"Categories: {len(summaries)}; unique word candidates: {len(membership)}",
             f"Suspicious category/word pairs: {len(suspicious)}; page errors: {len(page_errors)}",
             f"Source coverage: {len(covered)}/{manifest['source_page_count']}", '', 'Category counts:']
    lines.extend(f"{group['category']}: {group['unique_entries']} entries; {group['suspicious_entries']} suspicious; "
                 f"{group['page_errors']} page errors; {group['kind']}" for group in summaries)
    lines.extend(['', 'Flag counts:'])
    lines.extend(f'{reason}: {count}' for reason, count in reason_counts.most_common())
    lines.extend(['', 'Suspicious entries:'])
    for row in suspicious:
        lines.extend([f"[{row['category']}] {row['word']}", '  ' + '; '.join(row['reasons']),
                      '  ' + ' | '.join(source['url'] for source in row['sources'])])
    lines.extend(['', 'Page errors:'])
    lines.extend(f"[{row['category']}] {row['title']}: {row['reason']} | {row['url']}" for row in page_errors)
    (destination / 'validation-report.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return summary
