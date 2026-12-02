# 原神输入法词库

原神中的专有名词使用了很多生僻字，导致非常难以通过输入法输入，极其影响玩家之间的交流。因此我做了这个原神的词库。

![usage-comparison.png](usage-comparison.png)

## 使用流程

从[哔哩哔哩游戏《原神》WIKI](https://wiki.biligame.com/ys/%E9%A6%96%E9%A1%B5)
保存本地 HTML，按页面类别生成并审核提取规则，再生成微软拼音和 Android 小企鹅输入法
（Fcitx5 for Android）词库。分类、提取和审核均可离线进行。

处理流程：

```text
WIKI → 本地 HTML → 词类与规则 → 验证及审核 → 类别选择和规范化 → IME 词库
```

程序生成规则模板；由人工或外部 LLM 根据本地页面完善每个类别的提取器和验证器。
类别选择保存在 `ime-config.json`，经审核的规则用于生成规范化词集。

## 环境准备

需要 Python 3.10 或更高版本。在项目目录中执行：

```powershell
python -m venv .venv
.venv\Scripts\pip install -e .
```

下文可以使用 `.venv\Scripts\genshin-dict` 代替
`python -m genshin_dict.cli`。

## IME 词类选择与词集生成

已确认的选择保存在 [`ime-config.json`](ime-config.json)。`Yes` 类别参与词集生成：

| 类别 | 纳入 IME | 示例 |
| --- | --- | --- |
| `player_characters` | Yes | 钟离、甘雨 |
| `character_profiles_review` | Yes | 戴因斯雷布、安娜丝塔夏 |
| `npcs` | No | 步云、季同 |
| `monsters` | Yes | 遗迹侦察者、嗜岩·兽境猎犬 |
| `character_skills` | Yes | 地心、天星 |
| `constellations` | No | 岩者，六合引之为骨、饮露 |
| `place_regions` | Yes | 须弥、挪德卡莱 |
| `place_landmarks` | Yes | 万火之瓯、圣显厅 |
| `domains` | Yes | 岩中幽谷、虹灵的净土 |
| `weapons` | Yes | 若水、和璞鸢 |
| `artifact_sets` | Yes | 如雷的盛怒、平息鸣雷的尊者 |
| `artifact_pieces` | Yes | 雷鸟的怜悯、雷灾的孑遗 |
| `materials` | Yes | 冰星果、悠古弦音的断章 |
| `other_items` | No | 奇特的水瓶、秋的礼物 |
| `quests` | No | 小生意、潺潺向前·其二 |
| `quest_series` | No | 正如那烈日、英雄的仪式（系列任务） |
| `wildlife` | Yes | 灰颈鹳、黑背猎犬 |
| `food` | Yes | 肉酱千层面、林间低语 |
| `furnishings` | No | 云端卫城火盆、辉木旋台制陶桌 |
| `books` | No | 松伽塔的初阵、白夜国馆藏 |
| `cosmetics` | No | 纱中幽兰、镇灵之母 |
| `ugc_cosmetics` | No | 蜜焙甜境、鳞锋战记颈饰·男 |
| `cards` | No | 卡牌：眼识殊明、卡牌：哥伦比娅 |
| `systems` | Yes | 尘歌壶、元素能量学 |
| `terms` | Yes | 第三降临者、梦之树 |
| `card_terms` | Yes | 安全运输护盾、激化领域 |
| `versions` | No | 1.1版本「迫近的客星」更新专题 |
| `guides` | No | 温迪突破材料一览+塞西莉亚花全收集、雷泽语音 |
| `events` | No | 「幻影心流」、「提瓦特忆画」 |
| `achievement_groups` | No | 世外洞天·第一辑、尘世巡游·第七辑 |
| `unclassified` | No | 委托、卡牌历史 |
| `excluded_site_pages`（技术页面） | No | Data:Map/point/14adog1f1xv |

示例用于说明各词类；实际词集会按下文规则规范化。版本、攻略和技术页面的示例为来源页面名称。

在本地 HTML 已完成分类、提取规则已审核后执行：

```powershell
python -m genshin_dict.cli wordset --workspace dist/word-categories
python -m genshin_dict.cli generate --pronunciation-overrides dist/ime-pronunciation-overrides.txt
```

`wordset` 按该配置更新类别的 include/exclude 决定，从本地 HTML 重新提取所选类别，
应用已记录的审核规则，规范化并去重。括号处理如下：

- 删除中英文圆括号及其内容：`旅行者（火）` → `旅行者`，`「博士」（剧情怪物）` → `博士`。
- 删除其他名称括号符号、保留其中的文字：`「公平」的哲学` → `公平的哲学`。
- 保留含点号的完整名称，并加入每个非空分段：`安娜丝塔夏·费奥多罗夫娜·雪奈茨娜娅` 同时生成 `安娜丝塔夏`、`费奥多罗夫娜`、`雪奈茨娜娅`；支持 `·`、`.`、`・`、`･`、`．`。
- 去重合并规范化后的名称，不进行词条长度筛选。

角色待审核分类同时保留来源 URL 中不同于正文标题的名称，例如 `安娜丝塔夏`
及其完整姓名，避免重定向页面的简称丢失。

手动补充词条保存在 [`dist/manual-words.txt`](dist/manual-words.txt)，每行一词，忽略空行和以 `#` 开头的注释。
`ime-config.json` 的 `manual_words_file` 指定该文件，路径相对于配置文件；未配置时不添加手动词条。
手动词条同样进行括号规范化、点号分段及去重，合并到最终词集和两种 IME 输出，
并单独保存到 `dist/ime-word-set/manual.txt`。修改后重新执行 `wordset` 和 `generate`。

输出包括：

- `dist/filtered-words.txt`：最终去重词集，每行一词。
- `dist/filtered-words.sources.json`：规范化前后的名称、类别及来源。
- `dist/ime-word-set/`：各类别的规范化词表；No 类别的文件为空。
- `dist/word-set-report.json`：类别数量、去重结果、规范化记录和无可提取内容的来源页。
- `dist/ime-pronunciation-overrides.txt`：从原始读音覆盖表中选出实际用于本次词集的规则。

原始 `dist/pronunciation-overrides.txt` 保留。随后 `generate` 输出微软拼音
`dist/ChsPinyinEUDPv1.lex` 和 Fcitx5 `dist/genshin-fcitx5-android.txt`。
Fcitx 输出跳过单个汉字的词条，默认权重（rank）为 `100`；微软拼音输出保留完整词集。
缺少必要页面结构或被验证器拒绝的词条会阻止构建；已配置为报告的空白来源页
记录在构建报告中。改变词类选择后，重新执行以上两条命令。

## 保存本地 HTML

```powershell
python -m genshin_dict.cli dump --max-pages 30000
```

HTML 保存到 `dist/html/<URL 的 SHA256>.html`，旁边的 JSON 记录来源 URL 和页面标题。
`dist/html/root.json` 的 `page` 指向起始页面的 JSON 文件，`url` 记录起始 URL。
标题优先使用 `firstHeading`，其次是 HTML `title`、普通 `h1` 或 URL 中的页面名称。

`dist/dump-cache.json` 保存已处理和待处理 URL。正常结束、异常或 Ctrl+C 时都会保存进度；
执行同一命令继续。`--max-pages` 是缓存中累计处理页面数的上限。
HTTP 404/410 页面跳过并记录为已处理，其他网络或写入失败保留待重试。
dump 阶段只保存 HTML 和遍历状态。已有本地页面缺少标题时，会从 HTML 补齐。

```powershell
# 重新抓取可达页面，保留已有本地 HTML
python -m genshin_dict.cli dump --max-pages 30000 --fresh

# 调整请求间隔，单位为秒
python -m genshin_dict.cli dump --delay 0.3
```

## 分类、提取与审核

```powershell
python -m genshin_dict.cli cluster
python -m genshin_dict.cli examples
python -m genshin_dict.cli validate
```

这些命令默认使用 `word-categories.json` 和 `dist/word-categories/`。
可通过 `--taxonomy` 选择其他分类配置，通过 `--workspace` 或 `--dump-dir` 指定目录。
分类和审核均读取本地 HTML，无需重新联网。分类范围和提取规则见
[WORD_CATEGORIES.md](WORD_CATEGORIES.md)，审核约定见 [LLM_PROCESSING.md](LLM_PROCESSING.md)。

主要文件：

- `dist/word-categories/clusters.json`：类别 ID、名称、来源数量和示例。
- `dist/word-categories/<ID>/pages.json`：来源页面、URL 和分类依据。
- `dist/word-categories/<ID>/rules.json`：提取器、验证器、忽略项和已确认的例外。
- `dist/word-categories/<ID>/preview.json`：当前规则的示例。
- `dist/word-categories/category-examples.txt`：各类别示例汇总。
- `dist/word-categories/unclassified-page-names.txt`：未进一步分类的页面名称。
- `dist/word-categories/dump/all-categories.txt`：完整类别词表。
- `dist/word-categories/dump/validation-report.txt`：检查结果和页面提取错误。
- `dist/word-categories/dump/suspicious-words.tsv`：可疑词、原因和来源；不包含 `unclassified`。
- `dist/word-categories/dump/ignored-words.json`：已明确忽略的词条及来源。

同一页面可以提供多种词条，例如角色名、天赋名，或圣遗物套装名和部件名。
新增页面后重新执行 `cluster`；它会更新来源分组，保留已有的 `rules.json`。
修改规则后重新执行 `examples` 和 `validate`，检查候选词及来源。
验证不检查词条长度；配置为忽略的词保留在审核记录中。

规则支持标签、精确属性、祖先范围 `within`、标题范围 `section`、
单捕获组 `capture_pattern`、URL 名称来源、斜杠拆分和括号规范化。
需要单独检查一个类别时，也可使用：

```powershell
python -m genshin_dict.cli extract --category CATEGORY_ID
```

确认类别和规则后，按上文执行 `wordset` 和 `generate`。

## 读音覆盖

`dist/pronunciation-overrides.txt` 是人工维护的读音例外源文件，保留原有内容。
它只需记录多音字或专名特殊读音，不必为全部词条生成拼音。文件使用 UTF-8，
每行格式为 `词条<Tab>完整无声调拼音`，中间为实际 Tab 字符：

```text
重云<Tab>chong'yun
```

拼音音节可使用空格或英文单引号分隔，程序会统一为英文单引号。
覆盖词条作为子串规则作用于更长的词条，重叠时优先使用较长的键。
例如 `重云` 的覆盖也会修正 `重云的决心`。音节数必须与覆盖键的字符数一致。

源文件可保留当前所选类别未使用的读音规则。`wordset` 只将适用的规则写入
`dist/ime-pronunciation-overrides.txt`，并在构建报告中记录未使用的键，不修改源文件。
没有例外时，源文件可以为空或省略。也可为 `wordset` 传入
`--pronunciation-overrides my-pronunciations.txt`。

修改读音覆盖后，重新执行 `wordset` 和 `generate` 即可，无需重新下载或分类。
导出默认使用 `pypinyin`，拼音编码跳过标点和符号，数字按各位读音处理；
显示名称仍保留相应内容。`generate --weight N` 可调整 Fcitx 的 rank，默认值为 `100`。

## 导入词库

### 微软拼音

在 Windows 的微软拼音设置中打开“用户自定义短语”，导入
`dist/ChsPinyinEUDPv1.lex`，但导入速度非常慢。

或者，使用 `dist/ChsPinyinEUDPv1.lex` 替换 `C:\Users\<用户名>\AppData\Roaming\Microsoft\InputMethod\Chs\ChsPinyinEUDPv1.lex`，如果已有其他自定义词条，请自行备份。替换前切换到其他输入法，避免文件锁定。如果需要清除词库，删除该文件即可。

### Android 小企鹅输入法

在 Android 上使用小企鹅输入法打开 `dist/genshin-fcitx5-android.txt`，或者在应用的
“拼音词库”设置中选择该文件。应用会将 libime 文本格式转换为内部词库。

### 其它输入法

推荐使用[深蓝词库转换](https://github.com/studyzy/imewlconverter)命令行版本进行转换（图形界面版似乎不太稳定）

例如，转换为搜狗拼音文本格式，可使用如下命令

    ImeWlConverterCmd genshin-fcitx5-android.txt -i self -o sgpy -F "213' nyyy" -O genshin-sougou.txt

## 文件职责

| 文件 | 用途 |
| --- | --- |
| `word-categories.json` | 词类、来源匹配和提取规则模板 |
| `ime-config.json` | 纳入 IME 的类别与规范化选择 |
| `dist/html/` | HTML 及来源、标题元数据 |
| `dist/dump-cache.json` | HTML 遍历的继续状态 |
| `dist/word-categories/` | 分类、审核、示例与验证报告 |
| `dist/pronunciation-overrides.txt` | 保留的人工读音覆盖源文件 |
| `dist/ime-pronunciation-overrides.txt` | 当前所选词集适用的读音覆盖 |
| `dist/filtered-words.txt` | 规范化并去重的完整词集 |
| `dist/filtered-words.sources.json` | 词条的原始名称、类别和来源 |
| `dist/word-set-report.json` | 类别选择、规范化、空白来源及读音覆盖报告 |
| `dist/ChsPinyinEUDPv1.lex` | 微软拼音词库，保留单汉字词条 |
| `dist/genshin-fcitx5-android.txt` | Fcitx5 词库，省略单汉字词条，默认 rank 100 |
| `dist/DATA-LICENSE.txt` | 数据来源及 CC BY-NC-SA 4.0 说明 |

## 数据来源与许可

项目程序代码采用 [BSD 3-Clause License](LICENSE)。原神 WIKI 声明其内容采用
CC BY-NC-SA 4.0 协议。重新分发获取或生成的数据时，请同时分发
`DATA-LICENSE.txt`，保留数据来源署名，并采用兼容的非商业性相同方式共享许可。
