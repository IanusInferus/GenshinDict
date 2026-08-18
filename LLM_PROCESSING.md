# LLM processing contract

The semantic filtering stage is intentionally performed outside the program so
that any capable LLM, interface, or human-review workflow can be used. A
deterministic preparation command removes mechanical noise before this stage.

## Observed input profile

`dist/raw-words.txt` was initially scanned on 2026-08-15 and has since grown
substantially through continued traversal. It contained 69,568 unique lines at
the latest documented refinement pass. The exact count may continue to change.
The input is not a conventional word list: it mixes useful names with
MediaWiki link labels, section headings, gallery filenames, paths, guide prose,
and fragments produced by nested page markup.

Recurring patterns found in this snapshot include:

- 6,137 lines with outline/table prefixes such as `1 `, `1.1.3 `, or a prefix
  glued directly to text, such as `1.1.10安柏·2020`;
- 977 image filenames ending in `.png`, `.gif`, and similar extensions;
- 665 slash-containing paths or alternatives, such as `温迪/家园` and
  `小艾咪/小艾米`;
- 2,956 colon-containing labels, including useful official terms, field labels,
  `图纸：...`, and the MediaWiki namespace `文件:...`;
- 668 year-bearing gallery or chronology labels;
- 480 lines containing parentheses, many of which are incomplete bilingual
  fragments such as `尼姆芙（Nymph`;
- 311 lines longer than 20 characters, ranging from official titles to complete
  guide instructions.

Do not treat any one of these patterns as an automatic keep or reject rule. Use
the semantic criteria below.

## Inputs

First run:

```powershell
python -m genshin_dict.cli prepare
```

Then read this UTF-8 file:

- `dist/prepared-words.txt`: one mechanically cleaned candidate per line.

`dist/raw-words.txt` remains the source of truth, but it is not the normal LLM
input. The preparation step removes deterministic prefixes and obvious invalid
data only. Apply every rule in this contract again during semantic review;
never assume that prepared candidates are automatically valid.

## Objective

Create a compact vocabulary of terms that a player would intentionally type
while discussing Genshin Impact. Favor precision over recall: omitting a
questionable navigation fragment is better than polluting an input-method
candidate list.

Keep canonical or established Genshin terms in categories such as:

- playable characters, important story figures, named NPCs, titles, aliases,
  nations, locations, organizations, tribes, species, and historical entities;
- weapons, artifact sets, materials, currencies, food, furnishings, books,
  namecards, outfits, creatures, enemies, bosses, domains, and other named
  inventory or encyclopedia entries;
- quests, chapters, achievements, events, wishes, cards, game modes, systems,
  mechanics, elemental reactions, stats, and commonly used gameplay terms;
- widely established community terms or nicknames when the raw input clearly
  presents them as such.

Official names may be long or sentence-like. Do not reject an official quest,
achievement, book, event, or item name merely because of its length or grammar.

## Reject

Reject entries whose primary meaning in context is:

- site navigation, account actions, editing help, contributor metadata,
  configuration, search controls, or generic UI text;
- generic section/table labels such as `介绍`, `备注`, `来源`, `概述`,
  `基本信息`, `活动时间`, `相关任务`, `玩法教学`, or `按元素分`;
- bare section numbers, version numbers, years, dates, counters, ordering labels,
  chronology ranges, or gallery indices;
- filenames, file namespaces, extensions, thumbnails, icon descriptions, and
  implementation or template artifacts rather than the named game concept;
- guide instructions, team recommendations, editorial questions, commentary,
  speculation, disclaimers, or complete prose copied from article bodies;
- generic one-character or everyday words with no clear value as a
  Genshin-specific candidate, such as a bare element abbreviation like `雷`;
- malformed fragments that cannot be normalized confidently without guessing;
- an article-specific subpage path when only the base entity is useful, such as
  `/家园`, `/语音`, `/故事`, `/攻略`, or `/幻想真境剧诗`.

## Ordered normalization and refinement rules

Apply these rules in order. The ordering is mandatory: identify structural
numbers and semantic boundaries before deleting punctuation, otherwise prefixes
such as `1.1.10` can become incorrectly glued to a valid name.

1. **Select formal terms.** Keep only stable Genshin names and established terms
   covered by the objective above. Reject navigation, headings, update-note
   scaffolding, chronology, prose, instructions, recommendations, editorial
   text, generic labels, and mission-like quotations with no stable formal term.
   Reject promotional or video-style headlines, especially clickbait sentences
   made of multiple exclamations, reviews, recommendations, pull advice, or
   skill commentary. For example, reject the complete sentence
   `【原神】全游戏最可爱萝莉！可莉！试玩评测！技能解析！不抽血亏！大招自动攻击！`.
   Do not turn such a sentence into candidates such as `全游戏最可爱萝莉`,
   `试玩评测`, `技能解析`, `不抽血亏`, or `大招自动攻击` merely by splitting
   punctuation. A formal name appearing inside it, such as `可莉`, may be kept
   only when that exact name has independent support elsewhere in the raw input.
   Reject every candidate that consists of exactly one Han character, even when
   that character is a recognizable abbreviation, element, surname, or label.
   Examples to reject include `1年前～半年前`, `一 全新角色`, `三 全新活动`,
   `奴家是猫，名字叫寝子`, and `“瑶瑶”无期`.
2. **Remove structural prefixes before punctuation.** Strip complete outline,
   table, gallery, and section prefixes such as `1 `, `1.1.10`, `4&5.`, and
   glued variants such as `100侦察骑士`. Strip Chinese-number outline prefixes
   matching `[一二三四五六七八九十]+[.·、]`, such as `一.`, `二·`, and `十二、`, only
   when the separator is present. Also strip full-width parenthesized outline
   prefixes matching `（\d）` or `（[一二三四五六七八九十]+）[.、]`, such as
   `（3）`, `（十二）.`, and `（九）、`. Also strip leading Roman numerals
   `Ⅰ`-`Ⅵ` and decorative markers such as `▌`, `◈`, `◆`, `★`, `⚝`, `〓`,
   `▶`, `+`, `-`, `=`, and `●`.
   Evaluate the remainder independently. Keep it only when it is a formal term.
   Final output must contain no entry beginning with an ASCII digit. Reject
   bare numbers, versions, dates, counters, numeric ranges, and ambiguous cases
   rather than retaining or guessing them.
3. **Recover explicit canonical names.** Do not lose a character, NPC, location,
   item, or other formal name merely because its occurrences have structural
   wrappers. Thus `1 重云`, `文件:长次.png`, and `1 鹿野院平藏` preserve
   `重云`, `长次`, and `鹿野院平藏`. Recovery must be directly supported by raw
   text and never inferred from masked or incomplete content.
4. **Split boundaries before deletion.** Treat whitespace and punctuation or
   symbols as possible boundaries. If they separate independent formal terms,
   split and judge each component separately; if they merely decorate one
   unambiguous formal name, remove them and join that name. Never concatenate
   unrelated fragments. `一心为人 晋升之路` yields `一心为人` and `晋升之路`;
   `「七圣召唤」热斗模式：自行巧局·第三期` yields `七圣召唤`, `热斗模式`,
   and `自行巧局`.
5. **Normalize presentation variants.** Remove file namespaces/extensions,
   subpage routes, gallery years, and suffixes such as `图鉴`, `一览`, `攻略`,
   `专题`, or `页面` only when a clear formal base remains. Normalize non-
   intrinsic trailing numbers, volumes, acts, issues, and phases: variants of
   `鹮巷物语一` become `鹮巷物语`; `龙裔的亲王斯库拉1` becomes
   `龙裔的亲王斯库拉`; and `鲸天之章第一幕` becomes `鲸天之章`.
   Treat a leading `图纸` as an acquisition/presentation prefix rather than part
   of the furnishing or item name. Remove `图纸`, an optional following colon,
   and enclosing title quotes when they wrap the complete name. For example,
   both `图纸不可久置的烈浆` and `图纸：「不可久置的烈浆」` yield only
   `不可久置的烈浆`. Apply the same rule to analogous blueprint records. Reject
   generic labels such as `图纸获取方式`; do not turn them into `获取方式`.
6. **Reject corrupted and meta content.** Reject masked `█` strings, malformed
   fragments, bilingual joke mashups such as `バーバラいっくよ～芭芭拉冲呀`
   and `いっしょうどうていしんくん一生童贞真君`, and wiki/test/implementation
   metadata such as `CSS嵌套测试`, `htmltable测试`, `table测试`, and
   `WIKI大事记`. Reject complete `Data:` namespace records and every fragment
   derived from them, including `Data:Avatar.json`, `Data:Map//稻妻.json`, and
   `Data:Map/point/100ia3kjjb`. Reject bracketed numeric indices such as `[102]`.
   Reject every candidate beginning with ASCII `A`-`Z` or `a`-`z`;
   do not strip the English prefix unless the Chinese term has independent raw
   support.
7. **Remove all forbidden characters.** Final filtered terms must contain no
   Unicode `P*` punctuation, whitespace, or any of `+`, `<`, `>`, `=`, `～`, `~`,
   `→`, `▶`, and `◆`. This includes dots, colons, brackets, quotes, commas, hyphens,
   underscores, `#`, `&`, middle dots, ellipses, bullets, dashes, exclamation
   marks, and question marks. Apply rule 4 before removal so unrelated text is
   not glued together.
8. **Prune descriptive supersets globally.** After collecting formal candidates,
   compare the complete list for substring containment. If a formal term occurs
   contiguously inside a longer candidate and removing that term leaves only
   ordinary descriptive, action, state, UI, dialogue, media, or metadata words,
   reject the longer candidate and keep the formal term. Apply this even when
   the longer string is grammatical or resembles a label. For example, from
   `奥黛塔`, `奥黛塔入队动作`, `奥黛塔站立动作`, and `奥黛塔语音`, preserve
   only `奥黛塔`. Common removable remainders include words such as `入队`,
   `站立`, `动作`, `语音`, `对话`, `剧情`, `演示`, `展示`, `介绍`, and similar
   ordinary descriptors. Do not remove a longer candidate when its remainder
   creates a separately established canonical proper name rather than a merely
   descriptive extension.
9. **Reject procedural and contextual records.** Reject task objectives,
   instructions, acquisition conditions, dialogue-state labels, guide titles,
   review or analysis headlines, and editorial questions. Strong indicators
   include:

   - an imperative or procedural beginning such as `前往`, `寻找`, `交付`,
     `制作`, `操作`, `使用`, `依据`, `跟随`, `陪同`, `调查`, `收集`, `打开`,
     `进入`, `返回`, `查看`, or `与...对话`;
   - a contextual ending such as `活动期间对话`, `完成后对话`, `白天对话`,
     `夜晚对话`, `新增对话`, `剧情`, `状态`, or a condition built around
     `完成...后`, `获得...时`, `解锁...后`, or `需要完成...`;
   - editorial words such as `攻略`, `解析`, `评测`, `详解`, `总结`, `汇总`,
     `测试`, `猜测`, `考据`, `分析`, `教程`, `推荐`, `配装`, `路线`, or a
     question such as `怎么`, `如何`, `为什么`, `要不要`, or `有没有`;
   - statistics or guide measurements involving counts, minutes, percentages,
     farming totals, damage tests, or level-dependent recommendations;
   - version-preview and site records such as `原神55版本前瞻直播总结`.

   Do not automatically discard a formal item embedded in a procedural record.
   Remove the action, quality modifier, quantity, and task scaffolding, then keep
   only a canonical item name that is independently supported elsewhere in the
   candidate set. Thus `制作美味的翡玉什锦袋` yields only `翡玉什锦袋`, and
   `交付惊雷精油` yields only `惊雷精油`. These are two separate output lines;
   never join them with `、`. If the formal boundary is uncertain or lacks
   independent support, reject the complete procedural record without extracting
   a guessed term.
10. **Handle mechanical suffix records by meaning.** For `系列任务`, remove the
   suffix and retain the base only when it is an independently established
   official quest or quest-series name. For `任务道具`, retain the base only
   when it is independently established as the canonical item name. Records
   ending in `解说词`, `前瞻直播总结`, or `叠层情况` are normally editorial or
   implementation labels and must be rejected as a whole. For records ending in
   `活动期间对话`, `完成后对话`, `白天对话`, or `夜晚对话`, retain only an
   independently supported event name; otherwise reject the whole record.
11. **Reject concatenated context and entity lists.** Reject breadcrumbs that
   concatenate chapter, quest, phase, location, and condition text, such as
   `第五章第二幕黑石湮落白石下中过去与未来跟随玛薇卡后`. When one line
   visibly concatenates several same-type entities, split them only if every
   exact entity boundary is certain and independently supported. Otherwise
   reject the line; never keep the concatenation or invent boundaries.
12. **Apply length-sensitive review, not a blind length cutoff.** Review every
   candidate of 15 or more characters strictly. Candidates of 20 or more
   characters are rejected by default unless they can be positively verified as
   one complete official quest, achievement, book, event, item, or other proper
   name and contain no procedural, conditional, version, dialogue, guide, or
   editorial scaffolding. Length alone must not reject a verified official name.
13. **Canonicalize and deduplicate.** Prefer canonical Simplified Chinese, never
   translate, romanize, invent aliases, or complete missing text. Emit one term
   per line, deduplicate, apply rule 8 across the merged global list, and
   ordinal-sort.
14. **Validate hard invariants.** Reject the output if any entry is blank,
   duplicated, contains whitespace, begins with an ASCII letter or digit,
   contains `█`, Unicode `P*`, or a forbidden symbol, or retains a structural
   prefix. Reject any entry consisting of exactly one Han character. Confirm
   that no descriptive superset prohibited by rule 8 remains.
   Every pronunciation-override key must occur as a contiguous substring of at
   least one final term. It does not need to be a standalone final term.

## Ambiguous cases

- `图纸：孔雀木「遍知」告示牌`: keep the canonical furnishing name if that is
  the intended dictionary scope; remove `图纸：` only if it describes the
  acquisition item rather than being part of the official item name.
- `BOSS攻略-无相之火技能解析与应对`: keep `无相之火` only when it can be
  directly isolated as the named enemy; reject the guide title.
- `小艾咪/小艾米`: these appear to be aliases or spelling variants. Keep only
  forms recognized as established usage; do not automatically preserve both.
- `雪融有踪·重云(冰`: treat the dangling parenthesis as malformed metadata.
  Keep a smaller term only when its canonical boundary is certain.
- achievement-like sentences such as `这也算四风守护？`: keep them when they
  are official achievement, quest, book, or event titles; reject them when they
  are guide prose or dialogue fragments.
- plain category words such as `书籍`, `元素`, `探索`, or `角色`: normally
  reject them unless there is a strong input-method use case specific to the
  game.

When uncertain, reject the entry and optionally place it in a separate review
file. Never place review notes in the final filtered list.

## Filtered-word output contract

Write `dist/filtered-words.txt` as UTF-8 plain text:

- exactly one approved phrase per line;
- no Markdown fences, bullets, numbering, headings, explanations, comments,
  categories, confidence scores, Pinyin, or weights;
- no empty lines, leading/trailing whitespace, section-number prefixes, file
  extensions, or MediaWiki namespaces;
- no entry consisting of exactly one Han character;
- no duplicate lines;
- stable ordinal sorting is recommended but not required.

Before returning the file, perform a final validation pass and remove accidental
prose, truncated brackets or quotation marks, filenames, paths, and near-
duplicate presentation variants.

## Pronunciation-override output contract

In addition to the filtered word list, write
`dist/pronunciation-overrides.txt` as UTF-8 text. This file is consumed only by
the final generation phase.

Output an override only when an approved complete phrase has a genuinely
ambiguous, polyphonic, or name-specific reading for which a general-purpose
Pinyin library could reasonably choose the wrong pronunciation. Do not emit
pronunciations for every approved word. In particular, omit ordinary
single-reading words, straightforward transliterations, and phrases whose
context makes the standard reading unambiguous.

Each override must contain the exact approved phrase, one literal Tab, and its
complete tone-free Pinyin with apostrophes between every syllable:

```text
重云<Tab>chong'yun
```

Rules:

- the phrase must occur as a contiguous substring of at least one term in
  `filtered-words.txt`, but does not need to occur as a standalone term;
- generation applies its pronunciation as a substring rule to every retained
  term that contains it;
- for Japanese personal names, remove an unrelated family-name or given-name
  portion from the override key when the shorter stable substring carries the
  same ambiguous reading and may occur by itself. For example, prefer `久藏`
  over `稻叶久藏`, `八重` over `八重神子`, and `平藏` over `鹿野院平藏`;
- do not shorten such a key to only one Han character. A single-character
  override would affect unrelated words, so retain enough of the surrounding
  name to make a key of at least two Han characters. Thus keep `五百藏`,
  `才藏`, or `林藏` rather than globally overriding `藏`;
- include full-phrase Pinyin, not merely the ambiguous character's syllable;
- provide exactly one syllable per character in the override phrase;
- use lowercase ASCII letters, `v` for `ü`, and apostrophes as separators;
- do not include tone marks, tone numbers, explanations, confidence, Markdown,
  or inline comments;
- include no duplicate phrase keys;
- if no approved phrase needs an override, create an empty file.

Treat this as a sparse exception list. Uncertainty alone is not a reason to
guess: omit an entry if the intended reading cannot be established confidently
from Genshin usage.

## Recommended batching workflow

The file is large enough that it should be processed in deterministic batches.
For every batch, provide this entire contract and a fixed contiguous range from
`prepared-words.txt`. Save contract-compliant filtered words and sparse pronunciation
override candidates separately. Then merge the batch outputs and run a separate
final LLM review to:

1. deduplicate normalized terms across batches;
2. resolve spelling and alias inconsistencies;
3. remove generic headings that appeared meaningful without neighboring context;
4. validate punctuation and incomplete fragments;
5. emit only the final one-entry-per-line list.

The final review must also remove override entries for rejected words, resolve
conflicting readings, and ensure the override list remains sparse.

Do not ask a model to return both explanations and usable output in the same
response. If explanations or rejected-item audits are desired, request them as a
separate artifact.

## Generate dictionaries

After both `dist/filtered-words.txt` and
`dist/pronunciation-overrides.txt` are ready, run:

```powershell
python -m genshin_dict.cli generate
```
