# Round 02 交付报告

- **轮次**　Round 02
- **执行方**　Codex（Executor）
- **完成时间**　2026-12-21 17:27（UTC+8）
- **关联交接单**　[HANDOFF.md](../HANDOFF.md)
- **状态**　提交 Antigravity 独立复核。旧入口尚未切换。

## 1. 任务完成总览

| 任务 | 状态 | 核心产物 | 核验结论 |
| --- | --- | --- | --- |
| T2.1 | DONE | kb/qa_gate.py、config/qa_patterns.toml | 5 类误报精修，18 项门控测试通过。 |
| T2.2 | DONE | maintenance/extract_canon_names.py、sources/lexicon/ | 正典 1,052 条，古籍 1,061 条。17 个必查词均可检出，Hebron 地名无完整本地双证，未做硬锁。 |
| T2.3 | DONE | data/ 下两座独立 SQLite | 独立重建与交付件的 SHA-256 逐一相同。完整性均为 ok，外键问题均为 0。 |
| T2.4 | DONE | kb/lexicon.py | 双轨 Aho–Corasick，Lori 133 热扫描中位 3.47 ms，五项指定表达均命中，Mark 误报为 0。 |
| T2.5 | DONE | maintenance/tests/test_v2_*.py、本报告 | 基线 106 项，新增 29 项，完工两轮各 135 项通过，0 失败、0 跳过。 |

## 2. 改动文件清单

路径相对 `translation-kb/`。本轮修改 4 个既有文件，新增 21 个文件。

| 路径 | 用途 |
| --- | --- |
| kb/qa_gate.py | 修改。现代同名者按单次出现判别，同段另有明确圣经所指时仍报警。长度比先去行内译注，书卷序数按 WEB 卷名匹配。 |
| config/qa_patterns.toml | 修改。现代头衔、姓氏排除、Job 搭配、进行类表达和自然否定。 |
| maintenance/tests/test_v2_qa_gate.py | 修改。增加 4 个测试方法，覆盖交接单全部正反例及锁定优先级。 |
| maintenance/extract_canon_names.py | 新增。校验六个输入与旧库摘要，提取、双证复核、清洗古籍词和输出待审候选。 |
| sources/lexicon/canon-alignment-review.tsv | 新增。记录本轮选取的英中拼写、类别、别名、异写和适用边界，脚本仍须逐项核对经文。 |
| sources/lexicon/ancient-term-policy.tsv | 新增。普通词排除、多义词约束、职分拆分与任务单明确的译法。 |
| sources/lexicon/canon-proper-names.tsv | 新增。正典主词、频次、首证、主译及异译证据、来源分级。 |
| sources/lexicon/ancient-lit-terms.tsv | 新增。限定 ancient_lit 的词条，保留原词表及章节定位。 |
| maintenance/build_canon.py | 新增。验证底本和串珠摘要、逐条核对专名及异写证据、构建索引，可选 KJV。 |
| kb/canon.py | 新增。只读接口 verses、crossrefs、by_anchor、proper_names。 |
| data/scripture-canon.sqlite3 | 新增。双语经文、专名、FTS5、搭配和 TSK。 |
| maintenance/migrate_v1_to_v2.py | 新增。只读导出旧库，核对底稿与 DYDI 030 原句，支持 --check。 |
| sources/lexicon/bible-idioms.tsv | 新增。归并 435 条，保留旧来源 ID 和用法边界。 |
| sources/decisions/editorial-decisions.tsv | 新增。32 条独立裁决。 |
| sources/decisions/reviewed-exemplars.tsv | 新增。DYDI 030 五段英中样板。 |
| sources/syntax-transfer.tsv | 新增。迁入 12 条句法规则和边界。 |
| maintenance/build_knowledge.py | 新增。校验词义、来源、触发冲突及体裁，编译 13 张表，--check 内存重编逐行比对。 |
| data/knowledge-rules.sqlite3 | 新增。独立 v2.0 规则库，含版本、底稿摘要和构建校验值。 |
| kb/lexicon.py | 新增。词级自动机、局部及相邻句消歧、体裁权重、篇级裁决和同书用例。 |
| maintenance/tests/test_v2_extract_names.py | 新增 4 项，覆盖输入摘要、重现性、双证、冲突、古籍清洗及未核项隔离。 |
| maintenance/tests/test_v2_canon_build.py | 新增 6 项，覆盖全量复制、只读、索引、错误回滚、合成 KJV 与确定性重建。 |
| maintenance/tests/test_v2_knowledge_build.py | 新增 6 项，核对全部旧证据、去重、样板、裁决和异常输入。 |
| maintenance/tests/test_v2_lexicon_engine.py | 新增 9 项，含全词表逐词回查、大小写、最长跨度、体裁隔离和实际篇章性能。 |
| _collab/deliveries/round-02-report.md | 新增。本轮交付证据。 |
| _collab/HANDOFF.md | 修改。仅顶部球权与状态、末尾回执。 |

### 禁动区与旧库

```text
开工 SHA-256  69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B
完工 SHA-256  69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B
```

`git status --short` 中原有的 examples/lori-133.md、model_worker.py、revision.py、scripture.py 四项 M 和上级目录的七项 M 均在开工前就存在。git 仍将第一轮多个文件及 _collab、sources、config 目录列作未跟踪，因此另按路径、修改时间和文件摘要复查。本轮关键输出如下。

```text
?? data/
?? kb/canon.py
?? kb/lexicon.py
?? kb/qa_gate.py
?? maintenance/build_canon.py
?? maintenance/build_knowledge.py
?? maintenance/extract_canon_names.py
?? maintenance/migrate_v1_to_v2.py
?? sources/
```

未修改旧库、黄金包、指南、架构师种子、三份原始词表、合订本、EPUB、elijahlist 或原审核资料。未提交或推送。全程离线，未将词表或译稿交给外部服务，未调用 Jev 或真实模型。

## 3. 专项审计

### 3.1 专名准入与抽样

按 66 卷中 31,098 条 WEB 非空节位重算候选及汉字连续串共现。正式准入还须通过已选拼写表和双语经文核验。统计相似本身不授予词条正式身份。以下分组互斥。

| 准入依据 | 条数 | 说明 |
| --- | ---: | --- |
| scripture-terms | 169 | 已有审定专名保留原经节并重新验证。 |
| glossary+parallel | 95 | 两份 JSON 中至少一处有该译法，且同节英中均出现。 |
| reviewed+parallel | 786 | 对选定拼写复算跨节共现及停用词过滤，至少 3 节支持且覆盖至少半数出现节。 |
| handoff+parallel | 2 | 交接单点名的 Nephilim 与 Hebron，分别有 2 节和 7 节主译双证，限制见下文。 |

共 649 个人名、299 个地名、5 个人地同名、75 个族群、15 个称号、7 个节期、1 个其他专名和 1 个搭配。库中保存每项最多 5 个主译参考，总共 4,641 个，另有 10 个异译参考。所有保存的参考均在构建时验证。下表末列为同节中文支持数除以英文出现节数，含明确异译，不能据此推算翻译正确率。

| 检索正名 | 主译 | 异写或待核形式 | 首证 | 支持节 / 出现节 |
| --- | --- | --- | --- | ---: |
| Ammon | 亚扪 | — | GEN.19.38 | 97/98 |
| Baal | 巴力 | — | EXO.14.2 | 84/89 |
| Chaldeans | 迦勒底人 | — | 2KI.25.4 | 59/73 |
| Ephraim | 以法莲 | — | GEN.41.52 | 164/165 |
| Gilead | 基列 | — | GEN.31.21 | 123/123 |
| Goshen | 歌珊 | 歌珊地 | GEN.45.10 | 14/14 |
| Hebron | 希伯伦 | 希伯仑 | EXO.6.18 | 7/67 |
| LORD of Armies | 万军之耶和华 | — | 1SA.1.3 | 227/231 |
| Manasseh | 玛拿西 | — | GEN.41.51 | 133/134 |
| Nephilim | 伟人 | 拿非利人 | GEN.6.4 | 2/2 |
| Pharisees | 法利赛人 | — | MAT.3.7 | 81/86 |
| Philistines | 非利士人 | — | GEN.10.14 | 181/218 |
| Red Sea | 红海 | — | EXO.10.19 | 26/26 |
| Sadducees | 撒都该人 | — | MAT.3.7 | 13/14 |
| Sheol | 阴间 | — | GEN.37.35 | 62/63 |
| Syria | 亚兰 | 叙利亚 | JDG.10.6 | 66/67 |
| land flowing with milk and honey | 流奶与蜜之地 | — | EXO.3.8 | 15/15 |

- **Hebron** 的地名证据有缺口。创 23:2 是「就是希伯 」，书 10:3 是「希伯 王」，全本未检出连续的「希伯仑」。出 6:18、民 3:19 等完整写作人名「希伯伦」。检索结果给出语境选择，同时列出待审地名和说明，禁止自动按人名套译。若硬标准要求完整地名双证，该子项仍待可核底本。
- **Nephilim** 仅创 6:4 和民 13:33 两处，均作「伟人」。拿非利人来源为交接单的现代音译要求。WEB 使用 LORD of Armies 和 land flowing with milk and honey，另收 LORD of Hosts、Lord of hosts、LORD of HOST、Yahweh of Armies 及 land of milk and honey 等触发形式。单数 host 只提示复核，不改原文。
- **异写**　Cyrus 以「塞鲁士」为主、保留「古列」。Reuben 以「吕便」为主、保留「流便」。Sea of Galilee 在主译 3 处外，另列「加利利的海」2 处。可从底稿和库的 alt_refs_json 追查。
- **待审**　候选表另列 2,211 项，其中 1,847 项低频，364 项待核，包含普通词及暂不能确认的对应关系。未并入正式库。

### 3.2 古籍 JSON 差异清单

左栏 A 取自 `bible/translation/glossary.json`，右栏 B 取自 `bible/translation/history-patristics/glossary.json`。两份 terms 各 86 项且一致。分别聚合 terms 与全部 context_terms，A 有 556 个英文键，B 有 1,036 个，共有键 556 个。以下为全部 31 个译法集合不同的键。同形异人、地名与人名、不同作品的惯用译名均可造成差异。集合中的先后顺序不代表主译优先级，具体作品和段号见 ancient-lit-terms.tsv 的 boundary。

| 英文 | A | B |
| --- | --- | --- |
| Agrippinus | 亚基庇尼斯 | 亚基庇尼斯、阿格里皮努斯 |
| Albinus | 亚庇努斯 | 亚庇努斯、阿尔比努斯 |
| Antigonus | 安提吉纳 | 安提古、安提吉纳 |
| Antiochus | 安提阿古 | 安提阿古、安条克 |
| Apollonius | 亚波罗尼 | 亚波罗尼、阿波罗尼乌斯 |
| Arius | 阿利乌 | 亚流、阿利乌、阿里乌斯 |
| Arsinoe | 亚里斯露 | 亚里斯露、阿尔西诺厄 |
| Castor | 迦斯托 | 卡斯托耳、迦斯托 |
| Dorotheus | 多若底 | 多罗提乌斯、多若底 |
| Dositheus | 多西修斯 | 多西修斯、多西提乌斯 |
| Eleutherus | 以流特罗河 | 以流特罗河、伊流特鲁 |
| Enoch | 以挪士、以诺 | 以挪士、以诺、哈诺 |
| Fortunatus | 福徒拿都 | 福尔图纳图斯、福徒拿都 |
| Gorgias | 葛基亚 | 葛基亚、高尔吉亚 |
| Heliopolis | 安城 | 安城、赫利奥波利斯 |
| Jehoiakim | 约雅敬、约雅金 | 约雅敬、约雅斤、约雅金 |
| Josiah | 约西亚 | 约西亚、约阿施 |
| Juliana | 尤利安娜 | 尤利亚娜、尤利安娜 |
| Lucius | 吕西乌、路求 | 卢基乌斯、吕西乌、路求 |
| Marcellus | 马撒来斯 | 马尔凯鲁斯、马撒来斯 |
| Maximilla | 马克西米娜 | 马克西米娜、马克西米拉 |
| Menelaus | 门尼老斯 | 墨涅拉俄斯、门尼老斯 |
| Mithridates | 米提利达 | 米提利达、米特里达提 |
| Narcissus | 拿其数 | 拿其数、纳尔基索 |
| Numenius | 努美尼 | 努梅尼乌斯、努美尼 |
| Philopator | 斐利奥贝提 | 斐利奥贝提、菲洛帕托耳 |
| Ptolemais | 多利买港 | 多利买、多利买港、托勒密城、托勒迈城 |
| Raguel | 拉吉尔 | 拉吉尔、流珥 |
| Seleucus | 西流古 | 塞琉古、西流古 |
| Serapion | 瑟拉皮恩 | 塞拉皮翁、瑟拉皮恩 |
| Theodotus | 狄奥多提 | 忒奥多图斯、提奥多图斯、狄奥多提 |

合入第三份 `christian-text-translations/GLOSSARY.md` 后，古籍共 1,061 条、1,062 个原词拼写。Coele Syria 和 Coele-Syria 同译归一。932 条 HARD_LOCK，129 条 CONTEXT_CHOICE。God、Lord、Christ、Jesus 等未重复收入古籍专名。dominus、martyr、presbyter、disciplina、religio、διαθήκη 均按语境选择。Antiochus 依交接单锁定安提阿古，安条克保留为有具体出处的异写。不得据此反改现有译稿。

### 3.3 四层词表及裁决迁移

| 输入层 | 原记录 | 并入既有词条 | 独立保留 |
| --- | ---: | ---: | ---: |
| idiom | 354 | 0 | 354 |
| word_senses | 108 | 41 | 67 |
| terms 搭配 | 17 | 6 | 11 |
| ALLUSIONS | 3 | 1 | 2 |
| echo_guard 并列定译 | 1 | 0 | 1 |
| 合计 | 483 | 48 | 435 |

合并检查触发形式和共同经节，保留原 ID、变体、参考、线索、排除语境、注释与边界。41 条词义合并包含 39 个主触发重叠和 2 个相符别名。有不同语境的同形词继续分义，例如 armor 的属灵与实物两义。按体裁、归一触发、大小写和上下文组合检查，重复冲突 0 个。旧 Python 常量按只读要求保留，v2 使用迁入后的数据。

- 规则库 1,496 条，含 435 条共用条目和 1,061 条古籍条目，另有 2,121 项触发、4,288 个触发词元、1,452 项语境、2,089 项引用。
- 原 37 条规则拆成 32 条裁决（全局 6、作品 6、单篇 20、纯体裁 0）与 5 条 DYDI 030 样板。18 条种子加 5 条样板共 23 条。12 条句法、4 个体裁、3 类语域规则已入库。完整门控配置留在 kb_meta。5,231 条旧同书用例归入 260 组。translation_memory 保持空表。
- 经文库 132 条卷记录、62,124 条经文记录、两套 FTS5 索引各 31,098 行、15,533 个词键、122,069 个词例。TSK 归档与解压正文均校验 SHA-256，许可记录为 CC BY 4.0，来源为 CrossReferences.org。63,663 行串珠、24,685 个不同归一锚词。经节与锚词查询计划均使用索引。

### 3.4 门控与真实篇章核查

修改前可重现 Noah Harari、Stephen Miller、Job loss 的 critical 误报，行内译注抬高字长比，1 Corinthians 13 误报数字，进行到恰好、取决于误报翻译腔，以及尽归虚空误报否定丢失。修正后显式 locked_terms、真实章号变化、普通数字丢失、正常否定检查仍有效。

| 样本 | 正文段数 | 完工结果 |
| --- | ---: | --- |
| Lori 001 | 22 | 0 项，尽归虚空不再报警。 |
| Lori 128 | 12 | Stephen 降为 minor，另 1 条惯用词提示，无升格。 |
| Lori 133 | 12 | 0 项，未升格。 |
| DYDI 013 | 15 | Noah 降为 minor，未报译注导致的扩写，无升格。 |
| DYDI 431 | 32 | 第 1 段仍有双重否定转肯定提示，第 11 段 Philip 为单独呼语，无姓氏或头衔，保留两项复核。 |

以上按当前文件抽取，未重跑上一轮架构师的 1,750 段抽样，不推断总体误报率。

## 4. 验收命令实跑记录

工作目录为 `translation-kb`。全量验证在 Windows PowerShell 5.1.19041.1682、Python 3.14.2 下执行，启用 UTF-8，临时路径限于子进程。原测试中有 127.0.0.1 模拟服务，未访问外网，无真实 API 消耗。

| 命令 | 退出码 | 输出或核验结论 |
| --- | ---: | --- |
| 开工前 `python -B -m maintenance.validate` | 0 | 106 tests，8.632 s，OK。 |
| `python -B -m maintenance.extract_canon_names` | 0 | 正典 1,052，古籍 1,061，待审 2,211。独立重新提取，两份正式 TSV 字节相同。 |
| `python -B -m maintenance.migrate_v1_to_v2` 及加 `--check` | 0 | 483 → 435，32 裁决、5 样板、12 句法。 |
| `python -B -m maintenance.build_canon` | 0 | 默认 CUV + WEB + TSK + 专名，未合入真实 KJV。 |
| `python -B -m maintenance.build_knowledge` 及加 `--check` | 0 | 13 张表，逐表逐行及 schema 校验通过，版本 v2.0。 |
| `python -B -m maintenance.build_canon --out <临时库>` 与 `python -B -m maintenance.build_knowledge --output <临时库>` | 0 | 独立重建两库，分别与实际交付件字节一致。 |
| `python -B -m unittest maintenance.tests.test_v2_lexicon_engine -v` | 0 | 最终 9 项通过。首次 8 项中 1 项失败，原因及复验见下。 |
| 完工后 `python -B -m maintenance.validate` | 0 | Ran 135 tests in 27.435s，OK。旧库 354 惯用词，双语各 66 卷，31,098 英文非空节位。 |
| `python -B -m unittest discover -s maintenance/tests -p "test_*.py" -v` | 0 | Ran 135 tests in 28.083s，OK，0 失败、0 错误、0 跳过。 |
| `git diff --check -- .` | 0 | 已跟踪文件无空白错误，新增文件另行审阅。 |

首次检索测试把 12 个词中的 3 个同译人地名也降级，硬锁只有 9 条。修复为人地同名且译法有别时才保留选择，原 12 条断言通过。逐词回查另发现 R. Ishmael 的句点和三个带变音符的希腊词导致漏检，修复后针对全部 1,052 个正典主词及 1,061 个古籍触发逐条核对 ID，均可找回。

### 重建摘要

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| data/scripture-canon.sqlite3 | 48,824,320 | `7eca5d4b29e72a7e85afc16a2fbc3b9a3c9886fccfe5cae58a858d46911d4df3` |
| data/knowledge-rules.sqlite3 | 1,396,736 | `22af46bc6214cfdb74345fdfa05d76f4884e0a1625be1f0ba49bdebc9b6ea37a` |

实库和临时重建库各自执行 PRAGMA integrity_check 得到 ok，PRAGMA foreign_key_check 均为空。确定性针对本机同一 SQLite 版本、相同输入。无来源时间的构建字段留空。测试通过 --kjv 与 --kjv-sha256 合入全卷合成 JSON，三版本共 198 条卷记录，KJV 的 31,102 节均可由两套归一化索引检出。真实包及节界未验证。

### 性能与作用域

用 lookup.chapter 从上级合订本提取 Lori 133，以 perf_counter_ns 对 scan_text(source, book="lori") 单独计时。首次加载 39.36 ms，随后 101 次热调用结果如下。TSK 每次包含只读打开、读取与关闭。

| 操作 | 中位 ms | P95 ms | 最大 ms |
| --- | ---: | ---: | ---: |
| Lori 133 全文检索 | 3.475 | 3.552 | 3.898 |
| crossrefs("GEN", 1, 1) | 0.405 | 0.416 | 0.452 |
| by_anchor("beginning") | 0.488 | 0.560 | 0.590 |

按原文空行块计数，篇标题占号。Lori 133 共返回 8 个硬锁、28 个语境选择、6 个软提示。第 4 段匹配 nephilim 和 land of milk and honey，第 5 段匹配 Goshen，第 11 段匹配 Red Sea，第 13 段匹配 LORD of HOST。未误触 Mark。另用多词同段验证没有 8 条上限。ancient_lit 对新旧约均取权重 1.0，保留希腊语与拉丁职分，MY Girl 和 In Crowd 只在 prophetic 且 book=dydi 时应用。

## 5. 临时目录与清理核查

开工 D 盘可用 103,779,663,872 字节，写入成功。测试库及合成包均使用 `D:\AntigravityTemp\translation-kb-v2\test_*`，已清理并核对。空的 `D:\CodexTemp\book-collab-r02-01a297c5` 已清理。正式双库保留在 data/，旧备份、缓存及用户文件均未清理。

按交接单要求保留唯一待审表 `D:\AntigravityTemp\translation-kb-v2\canon_names_review_candidates.tsv`，141,156 字节。表中含候选英文、可能对应的汉字、频次、评分、参考经节及待审原因，供架构师抽检，不参与自动编译。

## 6. 遗留风险、阻塞项与建议

1. **优先裁决**　请核对地名 Hebron 的完整地名用字与可引用的本地底本。当前仅人名有完整双证。Nephilim 两节低频例外、单数 LORD of HOST 触发和第 3.2 节的 31 组译法差异也应复核。
2. **证据边界**　1,052 条是本轮实际入库条数，未据此声称达到蓝图远期 3,000 条或覆盖率 90%。同节出现不能判定所有上下文的真实所指。抽审候选应先核经文再更新可追溯底稿与摘要。未将词表差异回写三份原始文件。
3. **后续接入**　新库目前独立供查询，旧制包、门控和审校入口保持兼容。Round 03 若接入段落简报，应区分扫描器保留标题的段号与门控正文段号，避免错位。双重否定、单独现代姓名及同名异人仍需上下文判断。本轮未切换旧入口或启动下一轮。
