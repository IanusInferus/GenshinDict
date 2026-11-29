from pathlib import Path

from genshin_dict.audit import document_for_rules, dump_and_validate, suspicious_reasons
from genshin_dict.pipeline import digest, read_json, save_page, write_json
from genshin_dict.taxonomy import assign_unclassified, cluster_terms


TAXONOMY = Path(__file__).resolve().parents[1] / 'word-categories.json'


def article(title, category):
    return (f'<h1 id="firstHeading">{title}</h1>'
            '<div id="mw-normal-catlinks">'
            f'<a href="/ys/分类:{category}">{category}</a></div>')


def test_full_dump_keeps_suspicious_words_and_reports_sources(tmp_path):
    dump, workspace, output = tmp_path / 'html', tmp_path / 'categories', tmp_path / 'reports'
    sources = [
        ('good', article('天空之刃', '武器')),
        ('bad', article('文件:丘丘人.png', '怪物')),
        ('unknown', article('未知/页面', '')),
        ('guide', article('温迪全收集攻略', '')),
        ('card', article('卡牌：词条解释/安全运输护盾', '卡牌/词条解释')),
        ('missing', '<div id="mw-normal-catlinks"><a href="/ys/分类:怪物">怪物</a></div>'),
        ('fire', article('火', '')),
    ]
    for name, html in sources:
        save_page(dump, 'https://wiki.biligame.com/ys/' + name, html)
    cluster_terms(dump, workspace, TAXONOMY)
    rules_before = {path: path.read_bytes() for path in workspace.glob('*/rules.json')}
    report = dump_and_validate(dump, workspace, output)
    assert report['coverage_complete']
    assert report['covered_source_pages'] == len(sources)
    assert report['category_count'] == 32
    assert report['page_errors'] == 1
    assert (output / 'monsters.txt').read_text(encoding='utf-8') == '文件:丘丘人.png\n'
    assert (output / 'card_terms.txt').read_text(encoding='utf-8') == '安全运输护盾\n'
    assert (output / 'unclassified.txt').read_text(encoding='utf-8') == '未知/页面\n'
    assert (output / 'terms.txt').read_text(encoding='utf-8') == '火\n'
    flags = read_json(output / 'suspicious-words.json')['words']
    words = {row['word'] for row in flags}
    assert words == {'文件:丘丘人.png'}
    assert all(row['category'] != 'unclassified' for row in flags)
    assert read_json(output / 'unclassified.json')['suspicious_entries'] == 0
    assert all(row['sources'][0]['url'] and row['reasons'] for row in flags)
    groups = {group['category']: group for group in report['groups']}
    assert groups['guides']['kind'] == 'source_page_names'
    assert groups['guides']['unique_entries'] == 1
    assert '文件:丘丘人.png' in (output / 'all-categories.txt').read_text(encoding='utf-8')
    assert 'required page structure missing' in (output / 'validation-report.txt').read_text(encoding='utf-8')
    assert all(path.read_bytes() == content for path, content in rules_before.items())
    assert not list(workspace.glob('*/approval.json'))


def test_heading_fast_path_preserves_selector_behavior():
    selectors = [{'tag': 'h1', 'attrs': {'id': 'firstHeading'}}]
    source = '<script>huge body</script><h1 id="firstHeading">安全<span>运输护盾</span></h1>'
    assert document_for_rules(source, selectors).select(selectors[0])[0].text() == '安全运输护盾'
    assert not document_for_rules('<h1>wrong structure</h1>', selectors).select(selectors[0])
    section_selector = {'tag': 'span', 'attrs': {'class': 'tab-panel'}, 'section': '天赋'}
    source = '<h2>天赋</h2><span class="tab-panel">所闻遍计</span><h2>立绘</h2><span class="tab-panel">立绘</span>'
    assert [n.text() for n in document_for_rules(source, [section_selector]).select(section_selector)] == ['所闻遍计']


def test_heuristics_flag_fragments_without_rejecting_balanced_names():
    assert 'unbalanced or mismatched brackets' in suspicious_reasons('未完成（名称', 'items', {})
    assert not suspicious_reasons('「公平」的哲学', 'materials', {})
    assert not suspicious_reasons('火', 'terms', {})
    assert not suspicious_reasons('琴', 'player_characters', {})
    assert not suspicious_reasons('长名字' * 100, 'quests', {})
    assert not suspicious_reasons('长地点名称' * 10, 'place_landmarks', {})
    assert not suspicious_reasons('文件:未知/页面.png', 'unclassified', {})
    assert 'generic heading or gallery label' in suspicious_reasons('参考链接', 'place_landmarks', {})


def test_existing_unmatched_bucket_is_migrated_without_approval(tmp_path):
    legacy = digest(b'review_unclassified')[:16]
    new = digest(b'unclassified')[:16]
    write_json(tmp_path / 'clusters.json', {'mode': 'word-categories', 'groups': [
        {'id': legacy, 'term_category': 'review_unclassified', 'category': 'Unmatched', 'page_count': 1}
    ]})
    write_json(tmp_path / legacy / 'pages.json', {'category': 'Unmatched', 'pages': [
        {'title': '未知名称', 'url': 'https://wiki.biligame.com/ys/A', 'html': 'a' * 64 + '.html'}
    ]})
    write_json(tmp_path / legacy / 'rules.json', {'category': 'Unmatched', 'action': 'pending'})
    assign_unclassified(tmp_path)
    group = read_json(tmp_path / 'clusters.json')['groups'][0]
    assert group['term_category'] == 'unclassified' and group['id'] == new
    assert read_json(tmp_path / new / 'pages.json')['pages'][0]['title'] == '未知名称'
    assert read_json(tmp_path / new / 'rules.json')['action'] == 'pending'
    assert (tmp_path / legacy / 'pages.json').exists()
    assert not (tmp_path / new / 'approval.json').exists()
    assign_unclassified(tmp_path)
    assert read_json(tmp_path / new / 'pages.json')['pages'][0]['title'] == '未知名称'
