# Vocabulary categories

## Selected IME word set

The user-confirmed Yes/No choices are saved in [ime-config.json](ime-config.json);
the complete selection table is in [README.md](README.md#ime-词类选择与词集生成).
Sixteen categories are included. To rebuild from the local category sources:

```powershell
python -m genshin_dict.cli wordset --workspace dist/word-categories
python -m genshin_dict.cli generate --pronunciation-overrides dist/ime-pronunciation-overrides.txt
```

`wordset` applies those explicit inclusion decisions, re-extracts the selected
sources and writes the normalized, deduplicated `dist/filtered-words.txt` plus
source evidence and `dist/word-set-report.json`. It removes parentheses together
with their contents (`旅行者（火）` → `旅行者`), and removes other bracket
characters while keeping the names they enclose (`「公平」的哲学` → `公平的哲学`).
Ruby pronunciation annotations in source HTML are excluded from extracted names.
Character profiles requiring review also extract a differing article name from
the source URL. This preserves redirect aliases such as `安娜丝塔夏` alongside
the canonical full name, even when the returned HTML has no redirect notice.
The report records empty source pages rather than inventing entries for them;
missing required structure and rejected words stop the build.

`dist/ime-word-set/` contains the normalized per-category files. Source
pronunciation overrides are preserved; the applicable subset is written to
`dist/ime-pronunciation-overrides.txt`. Exported pinyin codes omit non-pronounced
punctuation and symbols while preserving the displayed names; numeric sequences
are read digit by digit. Both IME formats use the same pronunciation codes.
Fcitx output omits single-ideograph entries and defaults to rank `100`. The
normalized word set and Microsoft Pinyin output retain those entries.

The taxonomy in [word-categories.json](word-categories.json) groups **sources of
words**, rather than copying every MediaWiki category into the dictionary. It
was developed against 21,616 local pages on 2026-11-29. Classification is offline
and based on the downloaded evidence; it does not independently verify the wiki.

```powershell
python -m genshin_dict.cli cluster --taxonomy word-categories.json --workspace dist/word-categories
```

The generated `dist/word-categories/clusters.json` lists category IDs, parent
groups, source-page counts, unique page-title counts, descriptions and samples.
Each category directory contains `pages.json`, editable `rules.json`, and
`preview.json`. Page records retain classification evidence and original wiki
categories. Previews contain candidates from up to three source pages, without
validation or approval. Counts describe sources, not approved dictionary words;
redirects may download the same canonical profile under several URLs.

Clustering also writes `category-examples.txt` and `category-examples.json`, with
up to ten distinct examples per category and source URLs. Embedded-field examples
are spread across several source profiles. Examples pass mechanical validation
but still need semantic review. Version, guide, review and exclusion groups show
source page names rather than suggested vocabulary.

`unclassified-page-names.txt` contains every unique name assigned to
`unclassified`, sorted, one per line. `unclassified-pages.json` retains all of
those source records, including URLs and duplicate titles reached through different
URLs. The older `unmatched-page-names.txt` and `unmatched-pages.json` are still
written as compatibility copies. To regenerate these reports
from the existing category workspace without re-clustering:

```powershell
python -m genshin_dict.cli examples --workspace dist/word-categories --limit 10
```

## Core categories

| Vocabulary | Category IDs | Sources and extraction boundary |
| --- | --- | --- |
| Player character names | `player_characters` | Exact wiki category `角色`, with an implementation date on or before `as_of`; extract the profile heading. These dates are wiki evidence, not an independent release check. |
| Character profiles requiring review | `character_profiles_review` | The same profile category with missing or future dates; keep separate from playable characters. |
| NPC names | `npcs` | Exact category `NPC`; extract profile headings, initially preserving regional qualifiers. Lore-only figures without that category remain for review. |
| Monster names | `monsters` | Exact category `怪物`, including bosses, local legends and named variants; extract profile headings. |
| Character skill names | `character_skills` | Character profiles are shared sources. Extract talent tab labels only inside the `天赋` section; exclude illustration tabs and global navigation. |
| Constellation upgrades | `constellations` | Extract structured skill-image names only inside `命之座`. Constellation group names, such as `智慧主座`, need a separate infobox extractor. |
| Places | `place_regions`, `place_landmarks`, `domains` | Explicit major-region pages, named headings in regional geography articles, and exact category `秘境`. Geography article titles themselves are not place names. |
| Equipment | `weapons`, `artifact_sets`, `artifact_pieces` | Weapon and artifact-set headings; individual piece names come from structured fields inside set pages. Slot labels, set-effect descriptions and image filenames are excluded. |
| Materials | `materials` | Exact material, ingredient, specialty, cultivation and crafting categories; extract profile headings. The wiki also puts some progression counters here, which need review. |
| Other items | `other_items` | Gadgets, currencies, consumables, diagrams, quest objects and similar named inventory entries. Exact category matching prevents `任务道具` from being mistaken for a quest. |
| Mission names | `quests`, `quest_series` | Individual quests and named encounters, separated from series, chapters, hangouts and tribal chronicles. |
| System names | `systems` | Exact canonical system/mode titles, including 七圣召唤、供奉、幻想真境剧诗、千星奇域、声望、尘歌壶. Mode cycles and reference subpages are classified separately. |
| Terms | `terms` | Glossary categories and explicit gameplay/lore concepts, including 元素反应、古名、圣遗物、尼伯龙根. A guide mentioning a term does not become a term name. |
| Card terms | `card_terms` | Explanation subpages such as `卡牌：词条解释/安全运输护盾`; extract only `安全运输护盾`. Match the subpage title pattern to avoid index pages that inherit a glossary category. |
| Achievement groups | `achievement_groups` | Achievement collection names such as `世外洞天·第一辑` and `尘世巡游·第七辑`. The `成就集内容` heading identifies additional collection profiles, including unnumbered groups. Extract the collection's main heading. |

System names also include 世界任务、传说任务、图鉴、武器、秘境、突发事件、纪游、邮件.
元素能量学 and 队伍加成 belong to systems and are explicitly excluded from terms,
even when a source page has a generic glossary category.
The terms list explicitly includes 七天神像、七龙王、三奉行、三月、仙人、亥珀波瑞亚、
伊斯塔露、兰那罗、凯瑟琳、愚人众、海灯节、火、神樱、第三降临者、若娜瓦、赤王、逐月节.
Word length is not checked: single-character names such as `火`, `琴` and `魈`
are valid candidates without exceptions. General terms exclude card glossary
subpages, which have their own rules and review results.

Extractors can specify `capture_pattern`: a full-match regular expression with
exactly one capture group. The captured text is trimmed and validated as the word;
nonmatching headings produce no candidate. Card terms use
`卡牌[：:]词条解释/(.+)`, retaining the original source URL and HTML provenance.

NPC extractors use `normalize_parentheses: true` to make both parentheses Chinese
full-width characters, correcting headings such as `卡利贝尔（NPC)` while leaving
the downloaded HTML and source URLs intact. Geography selectors use
`split_pattern: "[/／]"` and `strip_split_quotes: true` to extract both place
names from slash-separated headings. Thus `神弃殿阁/「神的棋盘」` produces
`神弃殿阁` and `神的棋盘`; quotes on headings without a slash are preserved.

Review decisions are stored in each category's validator and in the taxonomy:
`ignore` omits explicitly ignored words from candidate lists; `reviewed_words`
suppresses repeated suspicion warnings for accepted names; `allow_whitespace`
permits the exact approved names containing spaces. Ignored words remain in
`ignored-words.json` and each category's JSON with their original sources.
The accepted event and item titles retain their spaces. The reviewed geography
headings include 传说中的天蛇船、议事厅、地下酒窖、私人寝室 and the names extracted
from slashes; other previously normal place names remain available.

## Versions and guides

`versions` groups version updates and preview features, including
`1.1版本「迫近的客星」更新专题`. `guides` groups walkthroughs, tutorials,
collection routes such as `温迪突破材料一览+塞西莉亚花全收集`, and gameplay
reference subpages. Guide matching is a fallback: it does not take already
classified named entities, systems, terms or version pages into the guide group.

These two groups display **source page names** in examples and previews. Their
extractor lists start empty so that guide titles and update-feature headings do
not automatically become dictionary words. To use vocabulary inside these pages,
define targeted extractors and validators and review the resulting words. Their
rules remain pending until an explicit include/exclude decision is made.

`as_of` is recorded in the taxonomy so that released versus future profile
classification is reproducible. Update it deliberately when refreshing the dump.

## Separate batches

These categories are useful but should be reviewed independently of the core
vocabulary:

| Category ID | Meaning |
| --- | --- |
| `wildlife` | Animals and fish, separate from hostile monsters |
| `food` | Prepared food and drinks, separate from ingredients |
| `furnishings` | Furnishings and furnishing sets |
| `books` | Books, readables and volumes |
| `cosmetics` | Character outfits, wings, namecards, avatars and related cosmetics |
| `ugc_cosmetics` | The large 奇偶装扮 / 千星奇域 outfit vocabulary |
| `cards` | Genius Invokation cards and accessories |
| `events` | Event names, separate from event quest names |

## Coverage and review

Every input page appears in at least one source group or in a review/exclusion
bucket. One page can supply several kinds of words: a character profile supplies
a character name, talent names and constellation names; an artifact page
supplies a set name and piece names.

`excluded_site_pages` holds technical `Data:` records, sandboxes and explicit
maintenance titles. It starts with `action: exclude`. `unclassified` contains the
remaining page names, including references, indexes, achievements, organizations
and lore figures. Existing `review_unclassified` workspaces are upgraded locally;
the old directory is retained and previous approvals are not transferred. These
entries are not silently discarded or assigned to
“other items.” Additional vocabulary categories can be introduced after examining
those sources.

All nonempty vocabulary groups start with `action: pending`. The selectors are
based on observed layouts and still need validation across the full group.
Particular review cases include:

- Generic or editorial headings in geography articles.
- NPC qualifiers, aliases, redirected pages and element-specific character forms.
- Missing skill sections or alternative character and artifact layouts.
- Progression counters labeled as materials, and large optional item groups.
- Achievement names and lore terms embedded in index pages rather than individual profiles.

Review the previews and source HTML, refine `rules.json`, and change the action
to `include` or `exclude`. Then use the existing extraction and review commands:

```powershell
python -m genshin_dict.cli extract --workspace dist/word-categories --category CATEGORY_ID
python -m genshin_dict.cli approve --workspace dist/word-categories --category CATEGORY_ID
python -m genshin_dict.cli merge --workspace dist/word-categories
```

`CATEGORY_ID` is the hashed ID listed alongside `term_category` in
`clusters.json`. Review accepted/rejected candidates and page errors before
approval. Empty taxonomy groups start excluded; every group, including exclusions,
requires approval before a full merge. Re-clustering preserves edited rules but
regenerates source memberships and previews. If taxonomy extractor definitions
change, reconcile those changes into any existing rules explicitly.

`cluster` defaults to `word-categories.json`; use `--taxonomy` to select another
taxonomy. Category commands default to `dist/word-categories/`.

## Full dumps and validation

```powershell
python -m genshin_dict.cli validate --workspace dist/word-categories
```

This command evaluates every vocabulary category, including pending rules, for
review. It leaves rule actions and approvals unchanged. Outputs are under
`dist/word-categories/dump/` (override with `--destination`):

- `all-categories.txt`: the full categorized dump, including suspicious entries.
- `CATEGORY.txt` and `CATEGORY.json`: every distinct candidate and its source
  evidence, validation reasons and extraction errors for that category.
- `validation-report.txt` and `index.json`: category counts, validation findings,
  source coverage, and the complete list of page errors.
- `suspicious-words.tsv` and `suspicious-words.json`: flagged names, reasons and
  source URLs for review.
- `page-errors.json`: missing required structures, selectors producing no
  candidates, and unreadable pages.
- `ignored-words.json`: explicitly ignored words and their source evidence.
- `cross-category-duplicates.json`: shared words across categories, reported as
  information because overlap may be intentional.

Versions, guides and excluded technical pages are dumped as **source page names**;
their titles are not treated as dictionary words. Unclassified page names are
retained in the dumps and omitted from suspicious-word reports. No candidate
is removed from these dumps because it looks suspicious.

The checks cover configured validation rules, filenames, wiki namespaces, paths,
generic headings, malformed brackets, invisible characters, numeric/date labels,
guide instructions and descriptive geography
headings. These checks identify review candidates; they do not prove semantic
correctness. Neither validators nor review heuristics use word-length limits;
legacy `min_length`, `max_length` and `allow_short` settings are ignored.
IME word sets are built by `wordset` from the saved category selections and
reviewed rules; its report records any skipped empty sources.
