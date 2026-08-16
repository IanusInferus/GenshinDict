# 原神输入法词库

原神中的专有名词使用了很多生僻字，导致非常难以通过输入法输入，极其影响玩家之间的交流。因此我做了这个原神的词库。

![usage-comparison.png](usage-comparison.png)

## 使用流程

从[哔哩哔哩游戏《原神》WIKI](https://wiki.biligame.com/ys/%E9%A6%96%E9%A1%B5)
获取候选词条，经外部大语言模型筛选后，生成微软拼音和 Android 小企鹅输入法
（Fcitx5 for Android）词库。

整个流程分为四个独立阶段：

```text
WIKI → raw-words.txt → prepared-words.txt → 外部 LLM → filtered-words.txt → 最终输入法词库
```

语义判断由外部 LLM 完成。程序负责获取原始数据、保存进度、执行可确定的预处理，
以及将批准后的词条转换为目标格式。

## 环境准备

需要 Python 3.10 或更高版本。在项目目录中执行：

```powershell
python -m venv .venv
.venv\Scripts\pip install -e .
```

下文可以使用 `.venv\Scripts\genshin-dict` 代替
`python -m genshin_dict.cli`。

## 第一步：获取原始词条

```powershell
python -m genshin_dict.cli fetch --max-pages 30000
```

默认输出：

- `dist/raw-words.txt`：UTF-8 原始候选词条，每行一条，尚未进行语义筛选。
- `dist/page-cache.json`：继续执行所需的已访问页面、待访问页面和已收集词条。
- `dist/DATA-LICENSE.txt`：获取数据的来源、CC BY-NC-SA 4.0 条款及修改说明。

候选词条包括文章标题、链接文字，以及角色页中结构化的命之座和天赋名称。页面正文、
技能说明和数值不会作为整段候选文本收集。

程序只在以下时机保存缓存：

- 正常结束；
- 发生异常；
- 用户按下 Ctrl+C。

Ctrl+C 后，程序会保存缓存并写出当前的 `raw-words.txt`。再次运行相同命令会自动从
缓存继续：

```powershell
python -m genshin_dict.cli fetch --max-pages 30000
```

`--max-pages` 表示缓存中累计访问页面的上限。例如缓存已有 2,000 页，再以
`--max-pages 30000` 继续时，最多再处理到累计 30,000 页。

常用选项：

```powershell
# 忽略已有缓存并执行完整的重新获取
python -m genshin_dict.cli fetch --max-pages 30000 --fresh

# 增量刷新：已知页面只重新获取首页以下 4 层，新发现的分支不受层数限制
python -m genshin_dict.cli fetch --max-pages 30000 --fresh 4

# 调整请求间隔，单位为秒
python -m genshin_dict.cli fetch --max-pages 30000 --delay 0.3

# 指定输出目录和缓存文件
python -m genshin_dict.cli fetch --output my-dist --cache my-cache.json
```

`--fresh N` 需要已有的 `page-cache.json`，缓存中的页面被视为“已知页面”。首页深度为
0，首页直接链接的页面深度为 1。程序只重新获取深度不超过 N 的已知页面；如果在这些
页面中发现缓存里不存在的新 URL，该新页面及从它继续发现的整个分支均不受 N 限制。
原缓存中的词条会保留，新旧结果合并写回。`--fresh` 不带数字时则完全忽略旧缓存，
从空状态重新获取所有可达页面。

## 第二步：预处理 LLM 输入

页面获取完成后执行：

```powershell
python -m genshin_dict.cli prepare
```

该命令读取 `dist/raw-words.txt`，生成 UTF-8 文件
`dist/prepared-words.txt`。它只执行不需要语义判断的规则，包括：

- 移除数字层级、以 `.`、`·` 或 `、` 结尾的中文数字序号、`Ⅰ`～`Ⅵ`，以及
  `▌`、`◈`、`◆`、`★`、`⚝`、`〓`、`▶`、
  `+`、`-`、`=`、`●` 等结构前缀；
- 移除 `（数字）`，以及后接 `.` 或 `、` 的 `（中文数字）` 序号前缀；
- 按空白和路径分隔符拆分候选项；
- 去除文件命名空间和常见媒体扩展名；
- 排除 URL、`Data:` 数据记录、方括号数字索引、纯数字/日期、遮挡文本、单汉字、
  英文开头、测试元数据及明显宣传长句；
- 去重并按文本顺序排序。

它不会判断一个名称是否确属《原神》，也不会擅自处理有歧义的标点边界。此类判断仍由
外部 LLM 完成。

常用选项：

```powershell
# 指定原始输入与中间输出
python -m genshin_dict.cli prepare --words my-raw.txt `
  --destination my-prepared.txt
```

## 第三步：使用外部 LLM 筛选

本阶段不由程序调用任何模型或 API。使用任意大语言模型读取以下文件：

- `dist/prepared-words.txt`：完成确定性预处理后的待审核输入；
- `LLM_PROCESSING.md`：完整筛选、规范化和输出规则；

要求模型生成两个结果文件：

```text
dist/filtered-words.txt
dist/pronunciation-overrides.txt
```

`filtered-words.txt` 必须使用 UTF-8 编码，并满足：

- 每行一个最终批准的词条；
- 不含 Markdown 代码块、项目符号、编号或标题；
- 不含解释、分类、置信度、拼音或权重；
- 不含空行、重复项、文件扩展名或 MediaWiki 命名空间。

`pronunciation-overrides.txt` 也是 UTF-8 文本，但必须是稀疏的例外清单。模型只应输出
存在多音字、专名特殊读音，且通用拼音库可能选错读音的完整词条。不得为所有词条生成
拼音。如果没有需要覆盖的词条，仍应创建一个空文件。

原始文件较大，应采用确定性的连续分批处理。每一批都应向模型提供完整的
[LLM_PROCESSING.md](LLM_PROCESSING.md)，而不能只提供简短提示。合并各批结果后，再让
模型执行一次全局复核，用于跨批次去重、统一别名和拼写、移除通用栏目及检查残缺标点。

推荐给模型的简短任务入口如下；具体判断必须以 `LLM_PROCESSING.md` 为准：

```text
Read LLM_PROCESSING.md and follow its complete contract. Process the supplied
contiguous batch from prepared-words.txt. Return only approved dictionary entries,
one per line, without Markdown or explanations.
```

不要让模型在同一输出中同时提供解释和可用词表。如需审查报告，应要求模型另行生成，
不能混入 `filtered-words.txt`。

## 第四步：生成输入法词库

准备好 `dist/filtered-words.txt` 和 `dist/pronunciation-overrides.txt` 后执行：

```powershell
python -m genshin_dict.cli generate
```

生成阶段不会再次判断词条含义或修改批准后的内容，只会：

1. 忽略空行和以 `#` 开头的注释行；
2. 去除完全相同的重复行；
3. 按词条长度和文本顺序排序；
4. 生成拼音并应用人工读音覆盖；
5. 写出目标格式。

默认输出：

- `dist/genshin-words.txt`：UTF-8 最终标准词条清单；
- `dist/ChsPinyinEUDPv1.lex`：微软拼音“用户自定义短语”导入使用的
  `mschxudp` 二进制文件；
- `dist/genshin-microsoft-pinyin-source.txt`：UTF-16 可读中间词表，仅供检查，
  不能直接导入当前微软拼音；
- `dist/genshin-fcitx5-android.txt`：UTF-8 libime 文本词库，格式为
  `词条 全'拼 权重`。
- `dist/DATA-LICENSE.txt`：随词库分发的数据许可及署名说明。

常用选项：

```powershell
# 使用其他已筛选词表
python -m genshin_dict.cli generate --words reviewed-words.txt

# 调整 Fcitx 候选词权重
python -m genshin_dict.cli generate --weight 200

# 指定输出目录和读音覆盖文件
python -m genshin_dict.cli generate --output my-dist `
  --pronunciation-overrides my-pronunciations.txt
```

## LLM 读音覆盖

程序默认使用 `pypinyin` 生成无声调全拼。外部 LLM 只为多音字、专有名词特殊读音或
通用拼音库可能读错的词条生成 `dist/pronunciation-overrides.txt`。该文件在第三阶段
使用，不参与词条筛选。

格式为 `词条<Tab>全拼`，两列之间必须使用真正的 Tab 字符：

```text
重云<Tab>chong'yun
```

文件中的实际内容应类似：

```text
重云	chong'yun
```

拼音音节可以使用空格或英文单引号分隔；程序会统一转换为英文单引号。覆盖词条会作为
子串规则自动作用于所有包含它的更长词条。例如 `重云` 的覆盖也会修正 `重云的决心`
中的读音。多个规则重叠时优先使用较长、较具体的覆盖词条。模型应输出覆盖词条的全部
拼音，而不只是多音字对应的一个音节；拼音音节数必须与覆盖词条的字符数一致。

人工复核或修改 LLM 的读音覆盖后，无需重新获取页面，只需再次执行 `generate`。

## 导入词库

### 微软拼音

在 Windows 的微软拼音设置中打开“用户自定义短语”，导入
`dist/ChsPinyinEUDPv1.lex`，但导入速度非常慢。不要导入 `-source.txt`；它只是便于人工检查的
中间文件。

或者，使用 `dist/ChsPinyinEUDPv1.lex` 替换 `C:\Users\<用户名>\AppData\Roaming\Microsoft\InputMethod\Chs\ChsPinyinEUDPv1.lex`，如果已有其他自定义词条，请自行备份。替换前切换到其他输入法，避免文件锁定。如果需要清除词库，删除该文件即可。

### Android 小企鹅输入法

在 Android 上使用小企鹅输入法打开 `dist/genshin-fcitx5-android.txt`，或者在应用的
“拼音词库”设置中选择该文件。应用会将 libime 文本格式转换为内部词库。

## 文件职责

| 文件 | 维护者 | 用途 |
| --- | --- | --- |
| `dist/raw-words.txt` | 获取程序 | 未经语义处理的模型输入 |
| `dist/prepared-words.txt` | 预处理程序 | 清除机械噪声后的 LLM 输入 |
| `dist/page-cache.json` | 获取程序 | 中断后继续执行 |
| `LLM_PROCESSING.md` | 项目维护者 | LLM 的完整处理契约 |
| `dist/filtered-words.txt` | 外部 LLM/审核者 | 最终批准的生成输入 |
| `dist/pronunciation-overrides.txt` | 外部 LLM/审核者 | 稀疏的多音字及特殊读音覆盖 |
| `dist/genshin-words.txt` | 生成程序 | 标准最终词表 |
| `dist/ChsPinyinEUDPv1.lex` | 生成程序 | 微软拼音二进制导入文件 |
| `dist/genshin-microsoft-pinyin-source.txt` | 生成程序 | 可读的微软拼音中间词表 |
| `dist/genshin-fcitx5-android.txt` | 生成程序 | Fcitx5 Android 导入文件 |
| `dist/DATA-LICENSE.txt` | 获取/生成程序 | 数据来源及 CC BY-NC-SA 4.0 说明 |

## 数据来源与许可

项目程序代码采用 [BSD 3-Clause License](LICENSE)。原神 WIKI 声明其内容采用
CC BY-NC-SA 4.0 协议。重新分发获取或生成的数据时，请同时分发
`DATA-LICENSE.txt`，保留数据来源署名，并采用兼容的非商业性相同方式共享许可。
