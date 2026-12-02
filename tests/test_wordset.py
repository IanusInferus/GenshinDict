from pathlib import Path

import pytest

from genshin_dict.crawler import TraversalError
from genshin_dict.exporters import is_single_ideograph, pinyin_for, write_fcitx, write_microsoft_dat_from_fcitx
from genshin_dict.pipeline import Document, extracted_value, read_json, save_page, write_json
from genshin_dict.taxonomy import cluster_terms
from genshin_dict.wordset import BRACKETS, build_word_set, normalize_word, word_variants


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('source,expected', [
    ('安娜·费奥·雪奈', {'安娜·费奥·雪奈', '安娜', '费奥', '雪奈'}),
    ('甲.乙・丙･丁．戊', {'甲.乙・丙･丁．戊', '甲', '乙', '丙', '丁', '戊'}),
    ('·甲·· 乙·', {'·甲·· 乙·', '甲', '乙'}),
    ('甲·甲', {'甲·甲', '甲'}),
    ('普通名称', {'普通名称'}),
])
def test_dot_separated_word_variants(source, expected):
    assert word_variants(source) == expected


@pytest.mark.parametrize('source,expected', [
    ('旅行者（火）', '旅行者'),
    ('旅行者(水)', '旅行者'),
    ('「博士」（剧情怪物）', '博士'),
    ('「公平」的哲学', '公平的哲学'),
    ('世界（旧（临时））树', '世界树'),
    ('【名字】', '名字'),
])
def test_ime_bracket_normalization(source, expected):
    assert normalize_word(source, {}) == expected


def test_empty_or_unbalanced_normalization_is_rejected():
    with pytest.raises(TraversalError, match='empty word'):
        normalize_word('（火）', {})
    with pytest.raises(TraversalError, match='Unmatched parenthesis'):
        normalize_word('旅行者（火', {})


def test_extraction_excludes_ruby_reading_annotations():
    node = Document('<h3>踏<ruby><rb>鞴</rb><rp>（</rp><rt>bèi</rt><rp>）</rp></ruby>砂</h3>').nodes[0]
    assert extracted_value(node, {'tag': 'h3'}) == '踏鞴砂'


def test_export_codes_remove_punctuation_and_read_digit_sequences():
    assert pinyin_for('455特饮') == "si'wu'wu'te'yin"
    assert pinyin_for('…这才是摇滚！') == "zhe'cai'shi'yao'gun"
    assert pinyin_for('前·重云', {'重云': "chong'yun"}) == "qian'chong'yun"


def test_fcitx_excludes_only_single_ideographs_and_uses_rank_100(tmp_path):
    path = tmp_path / 'fcitx.txt'
    assert is_single_ideograph('𠀀')
    assert is_single_ideograph('〇')
    assert not is_single_ideograph('A')
    assert write_fcitx(['琴', '魈', '𠀀', '纳西妲', 'A'], path) == 2
    assert path.read_text(encoding='utf-8') == "纳西妲 na'xi'da 100\nA a 100\n"
    assert write_fcitx(['琴', '魈'], path) == 0
    assert path.read_text(encoding='utf-8') == ''


def test_fcitx_filter_does_not_remove_microsoft_single_character_entries(tmp_path):
    from argparse import Namespace
    import struct
    from genshin_dict.cli import generate_phase

    words = tmp_path / 'words.txt'
    overrides = tmp_path / 'overrides.txt'
    words.write_text('琴\n纳西妲\n', encoding='utf-8')
    overrides.write_text('', encoding='utf-8')
    assert generate_phase(Namespace(words=words, output=tmp_path, weight=100,
                                    pronunciation_overrides=overrides)) == 2
    assert (tmp_path / 'genshin-fcitx5-android.txt').read_text(encoding='utf-8') == "纳西妲 na'xi'da 100\n"
    data = (tmp_path / 'ChsPinyinEUDPv1.lex').read_bytes()
    assert struct.unpack_from('<I', data, 28)[0] == 2
    assert '琴'.encode('utf-16le') in data


def test_redirect_alias_and_third_descender_survive_wordset_and_exports(tmp_path):
    from urllib.parse import quote
    import struct

    dump, workspace, output = tmp_path / 'html', tmp_path / 'categories', tmp_path / 'output'
    full_name = '安娜丝塔夏·费奥多罗夫娜·雪奈茨娜娅'
    profile = (f'<h1 id="firstHeading">{full_name}</h1>'
               '<div id="mw-normal-catlinks"><a href="/ys/分类:角色">角色</a></div>')
    for title in [full_name, '安娜丝塔夏']:
        save_page(dump, 'https://wiki.biligame.com/ys/' + quote(title), profile)
    save_page(dump, 'https://wiki.biligame.com/ys/' + quote('第三降临者'),
              '<h1 id="firstHeading">第三降临者</h1>')
    cluster_terms(dump, workspace, ROOT / 'word-categories.json')
    build_word_set(dump, workspace, ROOT / 'ime-config.json', output)
    words = (output / 'filtered-words.txt').read_text(encoding='utf-8').splitlines()
    assert set(words) == {full_name, '安娜丝塔夏', '费奥多罗夫娜', '雪奈茨娜娅', '第三降临者', '诺伊'}
    sources = read_json(output / 'filtered-words.sources.json')['sources']
    alias = next(row for row in sources if row['word'] == row['original_word'] == '安娜丝塔夏')
    assert alias['url'].endswith(quote('安娜丝塔夏'))
    part = next(row for row in sources if row['word'] == '费奥多罗夫娜')
    assert part['original_word'] == full_name
    assert part['category'] == 'character_profiles_review'
    category_words = (output / 'ime-word-set/character_profiles_review.txt').read_text(encoding='utf-8').splitlines()
    assert set(category_words) == set(words) - {'第三降临者', '诺伊'}
    fcitx = output / 'fcitx.txt'
    microsoft = output / 'dictionary.lex'
    write_fcitx(words, fcitx)
    write_microsoft_dat_from_fcitx(fcitx, microsoft)
    exported = {row.rsplit(' ', 2)[0] for row in fcitx.read_text(encoding='utf-8').splitlines()}
    assert exported == set(words)
    assert struct.unpack_from('<I', microsoft.read_bytes(), 28)[0] == 6


def test_selected_word_set_excludes_categories_and_merges_normalized_names(tmp_path):
    dump, workspace, output = tmp_path / 'html', tmp_path / 'categories', tmp_path / 'output'
    def article(title, category, body=''):
        return (f'<h1 id="firstHeading">{title}</h1><div class="mw-parser-output">{body}</div>'
                f'<div id="mw-normal-catlinks"><a href="/ys/分类:{category}">{category}</a></div>')
    profile = ('<table><tr><th>实装日期</th><td>2020年9月28日</td></tr></table>'
               '<h2>天赋</h2><span class="tab-panel">普通攻击·斩</span>')
    pages = [
        article('旅行者（火）', '角色', profile),
        article('旅行者（水）', '角色', profile),
        article('琴', '角色', profile),
        article('某位居民', 'NPC'),
        article('某个任务', '任务'),
        article('「雾切之回光」', '武器'),
        article('「公平」的哲学', '材料'),
        article('霜月·地理', ''),
    ]
    for index, html in enumerate(pages):
        save_page(dump, f'https://wiki.biligame.com/ys/{index}', html)
    cluster_terms(dump, workspace, ROOT / 'word-categories.json')
    report = build_word_set(dump, workspace, ROOT / 'ime-config.json', output)
    words = (output / 'filtered-words.txt').read_text(encoding='utf-8').splitlines()
    assert words == sorted({'旅行者', '琴', '普通攻击·斩', '普通攻击', '斩', '雾切之回光', '公平的哲学', '诺伊'})
    assert not any(char in BRACKETS for word in words for char in word)
    assert report['included_categories'] == 16
    assert report['unique_words'] == 8
    assert report['skipped_empty_sources'][0]['title'] == '霜月·地理'
    sources = read_json(output / 'filtered-words.sources.json')['sources']
    assert {row['original_word'] for row in sources if row['word'] == '旅行者'} == {'旅行者（火）', '旅行者（水）'}
    assert (output / 'ime-word-set/npcs.txt').read_text(encoding='utf-8') == ''
    assert (output / 'ime-word-set/quests.txt').read_text(encoding='utf-8') == ''
    assert len(read_json(output / 'word-set-report.json')['groups']) == 32
    # Changed taxonomy coverage requires a new explicit category decision.
    config = read_json(ROOT / 'ime-config.json')
    del config['categories']['monsters']
    write_json(tmp_path / 'incomplete.json', config)
    with pytest.raises(TraversalError, match='every category'):
        build_word_set(dump, workspace, tmp_path / 'incomplete.json', output)
    assert (output / 'filtered-words.txt').read_text(encoding='utf-8').splitlines() == words


def test_manual_words_merge_with_sources_and_fail_before_replacing_output(tmp_path):
    dump, workspace, output = tmp_path / 'html', tmp_path / 'categories', tmp_path / 'output'
    save_page(dump, 'https://wiki.biligame.com/ys/term', '<h1 id="firstHeading">第三降临者</h1>')
    cluster_terms(dump, workspace, ROOT / 'word-categories.json')
    config = read_json(ROOT / 'ime-config.json')
    config_path = tmp_path / 'config.json'
    write_json(config_path, config)
    manual = tmp_path / 'dist/manual-words.txt'
    manual.parent.mkdir()
    manual.write_text('\ufeff# Custom vocabulary\n\n 诺伊 \n诺伊\n第三降临者\n「甲」·乙（旧）\n', encoding='utf-8')
    report = build_word_set(dump, workspace, config_path, output)
    expected = {'诺伊', '第三降临者', '甲·乙', '甲', '乙'}
    word_path = output / 'filtered-words.txt'
    assert word_path.read_text(encoding='utf-8').splitlines() == sorted(expected)
    assert (output / 'ime-word-set/manual.txt').read_text(encoding='utf-8').splitlines() == sorted(expected)
    assert report['manual_unique_words'] == report['unique_words'] == 5
    sources = read_json(output / 'filtered-words.sources.json')['sources']
    row = next(row for row in sources if row['word'] == '诺伊')
    assert row['category'] == 'manual'
    assert row['source_file'] == str(manual)
    assert row['line'] == 3
    original_output = word_path.read_bytes()
    manual.write_text('invalid word\n', encoding='utf-8')
    with pytest.raises(TraversalError, match='whitespace'):
        build_word_set(dump, workspace, config_path, output)
    assert word_path.read_bytes() == original_output
    config['manual_words_file'] = 'missing.txt'
    write_json(config_path, config)
    with pytest.raises(FileNotFoundError):
        build_word_set(dump, workspace, config_path, output)
    assert word_path.read_bytes() == original_output
    del config['manual_words_file']
    write_json(config_path, config)
    build_word_set(dump, workspace, config_path, output)
    assert word_path.read_text(encoding='utf-8') == '第三降临者\n'
    assert (output / 'ime-word-set/manual.txt').read_text(encoding='utf-8') == ''
