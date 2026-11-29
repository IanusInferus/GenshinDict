# Category review and pronunciation contract

Review local HTML and category rules. The program does not call an LLM; an
external model or a human can refine rules and inspect the evidence.

## Inputs and workflow

1. `dump` saves HTML and source metadata in `dist/html/`.
2. `cluster` uses `word-categories.json` and writes `dist/word-categories/`.
3. Inspect `pages.json`, `rules.json`, `preview.json` and the source HTML for each
   category. `examples` refreshes samples; `validate` dumps every category and
   identifies suspicious names and extraction errors.
4. Record approved normalization and exceptions in the rules. `ime-config.json`
   determines which categories contribute to the final IME vocabulary.
5. `wordset` re-extracts selected sources, normalizes names and writes the word
   set with provenance. `generate` exports Microsoft Pinyin and Fcitx dictionaries.

Read [WORD_CATEGORIES.md](WORD_CATEGORIES.md) for the taxonomy and selector schema,
and [README.md](README.md) for the complete category selections and commands.

## Word selection

Keep named game entities and concepts appropriate to their assigned categories.
Use exact category labels, known source titles and structured fields as evidence.
Titles, aliases and variants must be supported by source pages or their URLs.
Never infer a missing name from nearby guide prose.

Avoid site navigation, generic table headings, filenames, implementation records,
URLs, page paths, guide instructions and malformed fragments. Long or sentence-like
official names are valid; do not filter by word length. Single-ideograph names
remain in the word set and Microsoft dictionary; Fcitx alone omits them.

Use scoped selectors for embedded names. Character talent tabs must be scoped to
`天赋`; constellation names to `命之座`; artifact-piece names to their relic
fields. Do not collect all links, tab labels or whole page bodies. Card glossary
subpages contribute the term after `卡牌：词条解释/`. Preserve source-URL aliases
when the returned heading uses a canonical full name.

The final word-set normalization removes parentheses and their contents:
`旅行者（火）` becomes `旅行者`. Other bracket characters are removed while their
enclosed names are retained: `「公平」的哲学` becomes `公平的哲学`. Split geography
alternatives according to their configured slash rules; omit ruby pronunciation
annotations from names. Preserve exact approved whitespace and other reviewed
exceptions. Do not overwrite the source HTML to apply normalization.

## Review outputs

Use `ignore` for explicitly unwanted candidates, `reviewed_words` for accepted
names that otherwise trigger heuristics, and `allow_whitespace` for accepted
space-containing names. Ignored entries retain provenance in `ignored-words.json`.
Unclassified names stay in their own category and are omitted from suspicion
reports. Versions, guides and technical pages are source listings, not vocabulary.

Inspect flagged entries and page errors separately. Empty or incomplete local
sources do not justify inventing words. The word-set build reports empty sources
according to its configuration and stops on missing required structure or rejected
words. Semantic review does not happen automatically. Any discussion or audit
belongs in reports, not in `filtered-words.txt`.

## Pronunciation overrides

Preserve `dist/pronunciation-overrides.txt` as the UTF-8 source of reviewed reading
exceptions. Output an override only for an ambiguous, polyphonic or name-specific
reading that a general Pinyin library may choose incorrectly. Keep this a sparse
exception list, not a pronunciation dump for every word.

Each line contains the exact phrase, one literal Tab and complete tone-free Pinyin:

```text
重云<Tab>chong'yun
```

- Provide a full reading for the key, with exactly one syllable per character.
- Use lowercase ASCII letters, `v` for `ü`, and apostrophes or spaces between syllables.
- Substring rules apply to every selected word containing the key. Longer rules
  take precedence over overlapping shorter rules.
- For names, prefer a stable context-specific key such as `八重`, `平藏` or `久藏`
  when that substring carries the exceptional reading. Avoid a broad single-character
  key that would affect unrelated words.
- Do not include tone marks, tone numbers, Markdown, explanations or duplicate keys.
- Do not guess a reading without evidence from Genshin usage. Use an empty file if
  no override is needed.

The source file may retain rules for currently excluded categories. `wordset`
selects applicable keys into `dist/ime-pronunciation-overrides.txt` and reports
unused keys without changing the source file. `generate` validates that effective
keys match the selected words. Both dictionary formats use the same readings.

```powershell
python -m genshin_dict.cli wordset
python -m genshin_dict.cli generate --pronunciation-overrides dist/ime-pronunciation-overrides.txt
```
