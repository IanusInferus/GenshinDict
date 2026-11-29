from pathlib import Path

import pytest

from genshin_dict.audit import dump_and_validate, suspicious_reasons
from genshin_dict.pipeline import Document, extract_group, extracted_values, is_ignored, read_json, rejection_reason, save_page, write_json
from genshin_dict.taxonomy import cluster_terms


TAXONOMY = Path(__file__).resolve().parents[1] / 'word-categories.json'


def definitions():
    return {group['id']: group for group in read_json(TAXONOMY)['groups']}


@pytest.mark.parametrize('source,expected', [
    ('沙之眼/圣显厅', ['沙之眼', '圣显厅']),
    ('神弃殿阁/「神的棋盘」', ['神弃殿阁', '神的棋盘']),
    ('舍身步道／陷坑', ['舍身步道', '陷坑']),
    ('「回声之子」', ['「回声之子」']),
])
def test_split_place_headings_preserve_names(source, expected):
    selector = definitions()['place_landmarks']['extractors'][1]
    node = Document(f'<h3>{source}</h3>').nodes[0]
    assert extracted_values(node, selector) == expected


@pytest.mark.parametrize('source,expected', [('戎世（NPC)', '戎世（NPC）'), ('卡利贝尔（NPC)', '卡利贝尔（NPC）')])
def test_npc_brackets_are_normalized_in_extracted_values(source, expected):
    selector = definitions()['npcs']['extractors'][0]
    node = Document(f'<h1>{source}</h1>').nodes[0]
    assert extracted_values(node, selector) == [expected]
    assert node.text() == source


def test_reviewed_names_keep_spaces_and_are_not_flagged():
    groups = definitions()
    for category, word in [
        ('character_profiles_review', '戴因斯雷布'),
        ('events', '「狐行花坂 漫步世间」'),
        ('other_items', '稻叶藤三郎久藏 绝笔'),
    ]:
        validator = groups[category]['validator']
        assert rejection_reason(word, validator) is None
        assert suspicious_reasons(word, category, validator) == []
    validator = groups['monsters']['validator']
    assert is_ignored('？？？', validator)
    assert not suspicious_reasons('？？？', 'monsters', validator)
    assert rejection_reason('未审核 的空格', groups['other_items']['validator']) == 'contains whitespace'


def test_review_rules_work_in_extraction_and_full_dump(tmp_path):
    dump, workspace = tmp_path / 'html', tmp_path / 'categories'
    def article(title, category, body=''):
        return (f'<h1 id="firstHeading">{title}</h1><div class="mw-parser-output">{body}</div>'
                f'<div id="mw-normal-catlinks"><a href="/ys/分类:{category}">{category}</a></div>')
    source = article('须弥·地理', '', ''.join(f'<h3>{name}</h3>' for name in [
        '蒙德城', '传说中的天蛇船', '议事厅', '地下酒窖', '私人寝室',
        '沙之眼/圣显厅', '神弃殿阁/「神的棋盘」', '舍身步道/陷坑', '目录', '在镜璧之山前', '？？？']))
    save_page(dump, 'https://wiki.biligame.com/ys/places', source)
    save_page(dump, 'https://wiki.biligame.com/ys/npc', article('卡利贝尔（NPC)', 'NPC'))
    save_page(dump, 'https://wiki.biligame.com/ys/unknown-monster', article('？？？', '怪物'))
    cluster_terms(dump, workspace, TAXONOMY)
    groups = {group['term_category']: group for group in read_json(workspace / 'clusters.json')['groups']}
    folder = workspace / groups['place_landmarks']['id']
    rules = read_json(folder / 'rules.json')
    rules['action'] = 'include'
    write_json(folder / 'rules.json', rules)
    result = extract_group(dump, folder)
    words = {row['word'] for row in result['accepted']}
    assert {'蒙德城', '传说中的天蛇船', '议事厅', '地下酒窖', '私人寝室', '圣显厅', '神的棋盘', '陷坑'} <= words
    assert not any('/' in word for word in words)
    assert {row['word'] for row in result['ignored']} == {'目录', '在镜璧之山前', '？？？'}
    assert result['rejected'] == result['errors'] == []
    report = dump_and_validate(dump, workspace, tmp_path / 'reports')
    assert report['suspicious_category_words'] == report['page_errors'] == 0
    assert (tmp_path / 'reports/monsters.txt').read_text(encoding='utf-8') == ''
    assert (tmp_path / 'reports/npcs.txt').read_text(encoding='utf-8') == '卡利贝尔（NPC）\n'
    ignored = read_json(tmp_path / 'reports/ignored-words.json')['words']
    assert any(row['category'] == 'monsters' and row['word'] == '？？？' for row in ignored)
