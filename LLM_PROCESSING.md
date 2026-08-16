# LLM processing contract

The semantic filtering stage is intentionally performed outside the program so
that any capable LLM, interface, or human-review workflow can be used.

## Observed input profile

`dist/raw-words.txt` was scanned on 2026-08-15. It contained 23,395 unique
lines. The input is not a conventional word list: it mixes useful names with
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

Read this UTF-8 file:

- `dist/raw-words.txt`: one raw wiki article title or link label per line;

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

## Permitted normalization

The filtered list is not required to reproduce a raw line byte-for-byte. Apply
only conservative transformations whose intended result is unambiguous:

1. Remove outline/table prefixes: `4.2 超激化` becomes `超激化` and
   `1.1.10安柏·2020` is evaluated after removing `1.1.10`.
2. Remove leading debris such as `#` or `/` when the remainder is a complete,
   useful term.
3. Remove a file extension or the `文件:` namespace only when the remaining
   basename itself is clearly a canonical game term. Reject descriptive asset
   filenames such as positions, icons, animations, or unreleased-avatar notes.
4. Remove presentation suffixes such as `图鉴`, `一览`, `攻略`, `专题`, or
   `页面` only when the remainder is independently meaningful.
5. For gallery labels such as `安柏·2020`, remove the year only if the result is
   the canonical entity `安柏`. Do not retain the gallery label itself.
6. For a path such as `温迪/家园`, normally keep only `温迪`; discard the route
   component. For slash-separated genuine aliases, split and keep each alias
   only if each is independently useful and unambiguous.
7. For incomplete bilingual annotations such as `尼姆芙（Nymph`, keep the
   complete Chinese name `尼姆芙` when obvious. Do not repair or complete
   missing Chinese title punctuation by guessing.
8. Preserve punctuation that belongs to an official name, including `·`, `「」`,
   `：`, `！`, and `？`. Remove punctuation only when it is structural debris.
9. Prefer the canonical Simplified Chinese spelling when equivalent variants
   occur. Do not translate or romanize terms.

Never attach category names to terms, synthesize unseen aliases, rewrite an
official title, or infer a missing half of a truncated name. A normalized term
must be directly and confidently derivable from its input line.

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

- the phrase must occur exactly in `filtered-words.txt`;
- include full-phrase Pinyin, not merely the ambiguous character's syllable;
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
`raw-words.txt`. Save contract-compliant filtered words and sparse pronunciation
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
