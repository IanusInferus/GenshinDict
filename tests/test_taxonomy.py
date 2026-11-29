import json
from pathlib import Path

import pytest

from genshin_dict.crawler import TraversalError
from genshin_dict.pipeline import Document, extract_group, extracted_value, read_json, rejection_reason, save_page, write_json
from genshin_dict.taxonomy import cluster_terms, match_group, release_date, wiki_categories, write_category_reports


TAXONOMY = Path(__file__).resolve().parents[1] / 'word-categories.json'


def article(title, category, body=''):
    return (f'<h1 id="firstHeading">{title}</h1><div class="mw-parser-output">{body}</div>'
            '<div id="mw-normal-catlinks"><ul><li>'
            f'<a href="/ys/分类:{category}">{category}</a></li></ul></div>')


def test_categories_ignore_navigation_and_preserve_unicode():
    source = '<a href="/ys/分类:角色">角色</a>' + article('材料', '任务道具')
    assert wiki_categories(source) == ['任务道具']
    assert wiki_categories(source) == Document(source).categories()


def test_release_date_requires_actual_field_not_story_dates():
    assert release_date('<p>实装日期2020年9月28日</p>') is None
    assert release_date('<th>实装日期</th><td>（版本）</td>') is None
    assert release_date('<th>实装日期</th><td>2026年2月30日</td>') is None
    assert release_date('<th>实装日期</th><td><b>2020年09月28日</b>（1.0版本）</td>') == '2020-09-28'


def test_taxonomy_boundaries_are_explicit():
    groups = {g['id']: g for g in read_json(TAXONOMY)['groups']}
    record = {'title': '冒险道具'}
    assert not match_group(groups['quests'], record, ['任务道具'], None, '2026-11-29')
    assert match_group(groups['other_items'], record, ['任务道具'], None, '2026-11-29')
    assert not match_group(groups['quests'], record, ['任务', '系列任务'], None, '2026-11-29')
    assert match_group(groups['quest_series'], record, ['任务', '系列任务'], None, '2026-11-29')
    assert not match_group(groups['player_characters'], record, ['角色'], '2026-12-01', '2026-11-29')
    assert match_group(groups['character_profiles_review'], record, ['角色'], '2026-12-01', '2026-11-29')
    assert not match_group(groups['npcs'], record, ['角色攻略'], None, '2026-11-29')


@pytest.mark.parametrize('category,title', [
    ('systems', '七圣召唤'), ('systems', '供奉'), ('systems', '幻想真境剧诗'),
    ('systems', '千星奇域'), ('systems', '声望'), ('systems', '尘歌壶'),
    ('terms', '元素反应'), ('terms', '古名'), ('terms', '圣遗物'), ('terms', '尼伯龙根'),
    ('systems', '元素能量学'), ('systems', '队伍加成'),
    ('achievement_groups', '世外洞天·第一辑'), ('achievement_groups', '尘世巡游·第七辑'),
    *[('systems', title) for title in ['世界任务', '传说任务', '图鉴', '武器', '秘境', '突发事件', '纪游', '邮件']],
    *[('terms', title) for title in ['七天神像', '七龙王', '三奉行', '三月', '仙人', '亥珀波瑞亚', '伊斯塔露', '兰那罗', '凯瑟琳', '愚人众', '海灯节', '火', '神樱', '第三降临者', '若娜瓦', '赤王', '逐月节']],
    ('versions', '1.1版本「迫近的客星」更新专题'),
    ('guides', '温迪突破材料一览+塞西莉亚花全收集'),
])
def test_user_supplied_category_examples(category, title):
    definition = next(group for group in read_json(TAXONOMY)['groups'] if group['id'] == category)
    assert match_group(definition, {'title': title}, [], None, '2026-11-29')


def test_achievement_profiles_and_system_reclassification(tmp_path):
    dump, workspace = tmp_path / 'html', tmp_path / 'words'
    sources = [
        ('元素能量学', '术语', ''),
        ('队伍加成', '术语', ''),
        ('世外洞天·第一辑', '', '<h2>成就集内容</h2>'),
        ('尘世巡游·第七辑', '', '<h2>成就集内容</h2>'),
        ('英雄之旅', '', '<h2><span>成就集内容</span></h2>'),
        ('某本书·第一辑', '书籍', '<p>成就集内容</p>'),
    ]
    for index, (title, category, body) in enumerate(sources):
        save_page(dump, f'https://wiki.biligame.com/ys/{index}', article(title, category, body))
    cluster_terms(dump, workspace, TAXONOMY)
    groups = {g['term_category']: g for g in read_json(workspace / 'clusters.json')['groups']}
    assert groups['systems']['page_count'] == 2
    assert groups['terms']['page_count'] == 0
    assert groups['achievement_groups']['page_count'] == 3
    assert groups['books']['page_count'] == 1
    assert groups['unclassified']['page_count'] == 0
    folder = workspace / groups['achievement_groups']['id']
    records = read_json(folder / 'pages.json')['pages']
    assert all('page heading: 成就集内容' in p['classification_evidence'] for p in records)
    rules = read_json(folder / 'rules.json')
    rules['action'] = 'include'
    write_json(folder / 'rules.json', rules)
    assert {p['word'] for p in extract_group(dump, folder)['accepted']} == {'世外洞天·第一辑', '尘世巡游·第七辑', '英雄之旅'}


@pytest.mark.parametrize('prefix', ['卡牌：词条解释/', '卡牌:词条解释/'])
def test_card_terms_extract_names_in_results_and_reports(tmp_path, prefix):
    dump, workspace = tmp_path / 'html', tmp_path / 'words'
    save_page(dump, 'https://wiki.biligame.com/ys/card-term', article(prefix + '安全运输护盾', '卡牌/词条解释'))
    save_page(dump, 'https://wiki.biligame.com/ys/card-index', article('卡牌一览', '卡牌/词条解释'))
    save_page(dump, 'https://wiki.biligame.com/ys/fire', article('火', ''))
    cluster_terms(dump, workspace, TAXONOMY)
    groups = {g['term_category']: g for g in read_json(workspace / 'clusters.json')['groups']}
    assert groups['card_terms']['page_count'] == 1
    assert groups['terms']['page_count'] == 1
    assert groups['unclassified']['page_count'] == 1
    folder = workspace / groups['card_terms']['id']
    assert read_json(folder / 'preview.json')['pages'][0]['unreviewed_candidates'] == ['安全运输护盾']
    examples = {g['term_category']: g for g in read_json(workspace / 'category-examples.json')['groups']}
    assert examples['card_terms']['examples'][0]['text'] == '安全运输护盾'
    assert examples['terms']['examples'][0]['text'] == '火'
    rules = read_json(folder / 'rules.json')
    rules['action'] = 'include'
    write_json(folder / 'rules.json', rules)
    result = extract_group(dump, folder)
    assert [r['word'] for r in result['accepted']] == ['安全运输护盾']
    assert result['accepted'][0]['url'].endswith('/card-term')
    assert not result['errors']


def test_word_length_is_not_validated_even_with_legacy_settings():
    validator = {'min_length': 1000, 'max_length': 0}
    for word in ['火', '雷', '琴', '魈', '长名称' * 100]:
        assert rejection_reason(word, validator) is None
    assert rejection_reason('', validator) == 'empty word'


def test_capture_pattern_requires_matching_heading_and_one_group():
    node = Document('<h1>卡牌一览</h1>').nodes[0]
    assert extracted_value(node, {'capture_pattern': '卡牌[：:]词条解释/(.+)'}) is None
    with pytest.raises(TraversalError, match='exactly one'):
        extracted_value(node, {'capture_pattern': '卡牌一览'})


def test_guide_fallback_and_source_only_reports(tmp_path):
    dump, workspace = tmp_path / 'html', tmp_path / 'words'
    sources = [
        ('七圣召唤', '教程'),
        ('元素反应', '机制攻略'),
        ('幻想真境剧诗/第八期', ''),
        ('1.1版本「迫近的客星」更新专题', '版本更新'),
        ('温迪突破材料一览+塞西莉亚花全收集', ''),
        ('攻略的传说任务', '任务'),
    ]
    for index, (title, category) in enumerate(sources):
        save_page(dump, f'https://wiki.biligame.com/ys/{index}', article(title, category))
    cluster_terms(dump, workspace, TAXONOMY)
    groups = {group['term_category']: group for group in read_json(workspace / 'clusters.json')['groups']}
    assert groups['systems']['page_count'] == 1
    assert groups['terms']['page_count'] == 1
    assert groups['versions']['page_count'] == 1
    assert groups['quests']['page_count'] == 1
    assert groups['guides']['page_count'] == 2
    assert groups['unclassified']['page_count'] == 0
    reports = {group['term_category']: group for group in read_json(workspace / 'category-examples.json')['groups']}
    assert reports['versions']['example_kind'] == 'source_page_names'
    assert reports['guides']['example_kind'] == 'source_page_names'
    assert reports['terms']['example_kind'] == 'unapproved_word_candidates'
    for category in ('versions', 'guides'):
        folder = workspace / groups[category]['id']
        assert read_json(folder / 'rules.json')['extractors'] == []
        assert read_json(folder / 'preview.json')['pages']
        assert reports[category]['examples']


def test_section_scoped_skills_exclude_gallery_and_global_navigation():
    source = ('<span class="tab-panel">全站导航</span><h2>立绘</h2>'
              '<span class="tab-panel">抽卡立绘</span><h2><span>天赋</span></h2>'
              '<span class="tab-panel">所闻遍计</span><h3>被动</h3>'
              '<span class="tab-panel">诸相随念净行</span><h2>技能升级材料</h2>'
              '<span class="tab-panel">不应提取</span>')
    doc = Document(source)
    selector = {'tag': 'span', 'attrs': {'class': 'tab-panel'}, 'section': '天赋'}
    assert [n.text() for n in doc.select(selector)] == ['所闻遍计', '诸相随念净行']


def test_term_clustering_accounts_for_every_page_and_keeps_rules(tmp_path):
    dump, workspace = tmp_path / 'html', tmp_path / 'words'
    pages = [
        ('纳西妲', '角色', '<table><tr><th>实装日期</th><td>2022年11月02日</td></tr></table>'
         '<h2>天赋</h2><span class="tab-panel">所闻遍计</span>'),
        ('未实装角色', '角色', ''),
        ('任务道具名', '任务道具', ''),
        ('某个任务', '任务', ''),
        ('Data:Map/point/example', '', ''),
        ('材料需要内容', '', ''),
        ('值得检查的未知名称', '', ''),
    ]
    for index, (title, category, body) in enumerate(pages):
        save_page(dump, f'https://wiki.biligame.com/ys/{index}', article(title, category, body))
    cluster_terms(dump, workspace, TAXONOMY)
    manifest = read_json(workspace / 'clusters.json')
    assert manifest['source_page_count'] == len(pages)
    groups = {g['term_category']: g for g in manifest['groups']}
    assert groups['player_characters']['page_count'] == 1
    assert groups['character_profiles_review']['page_count'] == 1
    assert groups['excluded_site_pages']['page_count'] == 2
    assert groups['unclassified']['page_count'] == 1
    seen = set()
    for group in groups.values():
        records = read_json(workspace / group['id'] / 'pages.json')['pages']
        seen.update(p['url'] for p in records)
        assert all(p['classification_evidence'] for p in records)
    assert len(seen) == len(pages)
    skill_folder = workspace / groups['character_skills']['id']
    assert read_json(skill_folder / 'preview.json')['pages'][0]['unreviewed_candidates'] == ['所闻遍计']
    rule_path = skill_folder / 'rules.json'
    rules = read_json(rule_path)
    rules['validator']['reject'] = ['所闻遍计']
    rule_path.write_text(json.dumps(rules), encoding='utf-8')
    cluster_terms(dump, workspace, TAXONOMY)
    assert read_json(rule_path)['validator']['reject'] == ['所闻遍计']


def test_examples_and_unmatched_reports_are_complete_and_traceable(tmp_path):
    dump, workspace = tmp_path / 'html', tmp_path / 'words'
    dated = '<table><tr><th>实装日期</th><td>2022年11月02日</td></tr></table>'
    talents = '<h2>天赋</h2>' + ''.join(f'<span class="tab-panel">{name}</span>' for name in
                                     ['技能甲', '技能乙', '技能丙', '技能丁'])
    save_page(dump, 'https://wiki.biligame.com/ys/A', article('角色甲', '角色', dated + talents))
    save_page(dump, 'https://wiki.biligame.com/ys/B', article('角色乙', '角色', dated + talents.replace('技能', '天赋')))
    for index, title in enumerate(['未知乙', '未知甲', '未知乙']):
        save_page(dump, f'https://wiki.biligame.com/ys/unknown{index}', article(title, '', ''))
    cluster_terms(dump, workspace, TAXONOMY)
    counts = write_category_reports(dump, workspace, limit=4)
    assert counts['unmatched_pages'] == 3
    assert counts['unique_unmatched_names'] == 2
    assert (workspace / 'unmatched-page-names.txt').read_text(encoding='utf-8') == '未知乙\n未知甲\n'
    unmatched = read_json(workspace / 'unmatched-pages.json')
    assert len(unmatched['pages']) == 3
    assert len({p['url'] for p in unmatched['pages']}) == 3
    manifest = read_json(workspace / 'clusters.json')
    examples = read_json(workspace / 'category-examples.json')['groups']
    assert {g['id'] for g in examples} == {g['id'] for g in manifest['groups']}
    skills = next(g for g in examples if g['term_category'] == 'character_skills')
    assert len(skills['examples']) == 4
    assert len({e['source_title'] for e in skills['examples']}) == 2
    assert all(e['url'] and e['html'] for e in skills['examples'])
    assert '技能甲' in (workspace / 'category-examples.txt').read_text(encoding='utf-8')
    assert next(g for g in examples if g['term_category'] == 'unclassified')['example_kind'] == 'source_page_names'
    with pytest.raises(TraversalError, match='positive'):
        write_category_reports(dump, workspace, limit=0)
