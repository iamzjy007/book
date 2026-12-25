# Round 03 交付报告

- **轮次**　Round 03
- **执行方**　Codex（Executor）
- **完成时间**　2026-12-21 17:50（UTC+8）
- **关联交接单**　[HANDOFF.md](../HANDOFF.md)
- **状态**　提交 Antigravity 独立复核，尚未签发 ACCEPTED。旧入口继续可用。

## 1. 任务完成总览

| 任务 | 状态 | 核心产物 | 验收摘要 |
| --- | --- | --- | --- |
| T3.1 | DONE | sources/lexicon/、data/ | 仅三条目标记录变更。双库独立重建与交付文件字节一致。 |
| T3.2 | DONE | kb/segmenter.py、kb/intertext.py | 原文块号及正文序号并存。按段查直引、归一化平行文本与串珠。 |
| T3.3 | DONE | kb/triage.py | 按体裁和句法逐段计分，保留分值、原因、路由与全篇分布。 |
| T3.4 | DONE | kb/packet.py | 稳定系统前缀、同体裁选例、内联依据、三角色提示词、Markdown。讲道库仅有 1 例，待架构师补齐。 |
| T3.5 | DONE | kb/pipeline.py、cli.py | 四阶段作业、离线 Mock、网页 JSON 交接、预算、回滚和终稿核验。未启用真实网络传输。 |
| T3.6 | DONE | maintenance/tests/test_v2_*.py、本报告 | 真实样稿抽验与模拟端到端统计见第 3 节，全量结果见第 4 节。 |

## 2. 改动文件清单

以下路径相对 `translation-kb/`。本轮另获项目主明确授权，允许更新两份构建脚本中与三项裁决有关的摘要，并让抽取器读取 Arius 的时代边界。所有输入校验仍然开启。

| 路径 | 改动 |
| --- | --- |
| sources/lexicon/canon-alignment-review.tsv | 修改 Nephilim 的语境标志和说明、Ammonites 的主译及异写。 |
| sources/lexicon/ancient-term-policy.tsv | 新增可选 boundary 列，声明 Arius 的主译、异写与人物区分。 |
| sources/lexicon/canon-proper-names.tsv | 重提后只变更上述两个正典词条。 |
| sources/lexicon/ancient-lit-terms.tsv | 重提后仅 Arius 的主译、异写顺序和边界变更。 |
| maintenance/extract_canon_names.py | 经授权更新两个输入 SHA-256 并读取可选边界说明。 |
| maintenance/build_canon.py | 经授权仅更新正典词表 SHA-256。 |
| data/scripture-canon.sqlite3 | 重新构建经文、专名及串珠库。 |
| data/knowledge-rules.sqlite3 | 重新构建词条、规则和范例库。 |
| kb/lexicon.py | 读取显式语境标志，复用统一分段，兼容原 paragraph，补充 seg_no、body_index 和可选 chapter。 |
| kb/segmenter.py | 新增。识别原稿或带摘要的旧翻译包、题头、日期、分隔、出处、引文与正文。 |
| kb/intertext.py | 新增。按段提取最多 3 个明确出处、2 个对齐候选、3 条串珠，标注异版、范围差异及独有词。 |
| kb/triage.py | 新增。读取 profiles 和 syntax_transfer_rules，计算路由与风险汇总。 |
| kb/packet.py | 新增。校验指南摘要，冻结底本与知识库版本，渲染初译、补丁、独立改写与网页简报。 |
| kb/pipeline.py | 新增。私有作业库、阶段状态、门控映射、受保护字面值、账本、补丁、核验、统计与导出。 |
| cli.py | 新增。canon、lexicon、triage、packet、gate、pipeline 六个命令，输出文件拒绝覆盖已有内容。 |
| maintenance/tests/test_v2_lexicon_engine.py | 新增三词与指定篇号回归测试，保留旧断言。 |
| maintenance/tests/test_v2_segmenter_intertext.py | 新增。分段、引经、合成 KJV、对齐差异、权重和串珠测试。 |
| maintenance/tests/test_v2_triage_packet.py | 新增。路由、两个实稿、缓存、范例及改写隔离测试。 |
| maintenance/tests/test_v2_pipeline_e2e.py | 新增。Mock 端到端、网页导入、拒绝越界、回滚续跑、预算及导出保护。 |
| maintenance/tests/test_v2_cli.py | 新增。实际启动 CLI 六命令，含网页闭环、篡改摘要拒绝和干跑不写库。 |
| _collab/deliveries/round-03-report.md | 新增。本轮报告。 |
| _collab/HANDOFF.md | 仅更新顶部球权、状态与末尾回执。 |

### 禁动区核验

```text
bible-style.sqlite3 开工 69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B
bible-style.sqlite3 完工 69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B
```

`git status --short` 开工就存在的 M 包括 examples/lori-133.md、model_worker.py、revision.py、scripture.py，以及仓库上级目录 4 个合订本相关文件和 elijahlist 的 3 个文件。本轮未改动它们。原有 _collab/、data/、sources/ 和大部分 v2 代码仍为未跟踪状态，普通 git diff 不能完整反映本轮改动。因此另按时间、文件名、底稿差异和构建摘要复核。未改旧入口、架构师指南、种子、原译文、EPUB 或古籍词表。未暂存、提交或推送。

```text
?? cli.py
?? kb/intertext.py
?? kb/packet.py
?? kb/pipeline.py
?? kb/segmenter.py
?? kb/triage.py
?? maintenance/tests/test_v2_cli.py
?? maintenance/tests/test_v2_pipeline_e2e.py
?? maintenance/tests/test_v2_segmenter_intertext.py
?? maintenance/tests/test_v2_triage_packet.py
```

## 3. 专项审计与实跑证据

### 3.1 词条裁决及双库

| 词条 | 实际结果 |
| --- | --- |
| Nephilim | CONTEXT_CHOICE。正典「伟人」，现代先知或神学文本可按全书习惯用「拿非利人」。保留创 6:4 和民 13:33 两处双证。 |
| Ammonites | HARD_LOCK。主译「亚扪人」，异写「亚扪」。7 节同形英文中 6 处有完整主译，另 1 处为王上 11:1「亚扪女子」。 |
| Arius | ancient_lit 中为 CONTEXT_CHOICE。4 世纪教会史「亚流」，马加比书斯巴达王「阿利乌」，并保留「阿里乌斯」和原词表出处。 |

与提取前两份 TSV 逐行比较，1,052 条正典与 1,061 条古籍记录中仅此三项变化。Hebron 继续按语境处理，LORD of HOST 继续附复核提示。另写临时抽审表与原 2,211 项表逐字节一致。

| 数据库 | 字节 | 重建后 SHA-256 |
| --- | ---: | --- |
| scripture-canon.sqlite3 | 48,824,320 | `5b76bea580f0d9841d679d0eb498c9e280dcde55ea5a05c327e6f4d84859b1c2` |
| knowledge-rules.sqlite3 | 1,396,736 | `48ab6cc3436e3f46ae467328b2609f0d2b5d95d196f99d20bb70e3a6f1142e51` |

同一环境另建独立文件，分别与交付件摘要一致。两库 PRAGMA integrity_check 均为 ok，foreign_key_check 均为空。经文库 132 卷记录、62,124 节记录、31,098 个 WEB 索引节位、63,663 条 TSK。规则库 1,496 条词条、32 条裁决、23 条范例。kb_meta.build_sha256 为 `7958bfa43c1b9ef2d4df9693b6c28c0fc4561d6f6cc43a8c481175a6c53de321`。

### 3.2 真实材料与风险分布

| 样本 | 原文块 / 正文 | LOW / MED / HIGH / NONE | 硬锁 / 语境 / 软提示 / 句法 | 范例 |
| --- | --- | --- | --- | --- |
| Lori 133 | 15 / 11 | 6 / 6 / 1 / 2 | 7 / 29 / 6 / 6 | 3 个 prophetic |
| 《马加比一书》第 2 章首个 p | 1 / 1 | 0 / 0 / 1 / 0 | 53 / 2 / 3 / 4 | 3 个 ancient_lit |

- Lori 133 取自 examples/lori-133.md 中经 SHA-256 核对的原稿，并与合订本第 133 篇核对。标题 2 块单独翻译，不占正文号。第 4 块为正文 1，142 词及语境密集共 3 分，直接独立精译。第 14 块为正文 11，与第 15 块 Mark 6:7 AMPC 关联。提供可用 WEB 和和合本参照，未把 AMPC 当作已证实与 WEB 完全相同。12 块先初译，1 块直送，2 块确定性保留。HIGH 占可译块的 7.69%。
- 古籍用 `../bible/The Ultimate Ethiopian Bible in English.epub` 内 `OEBPS/c95S.xhtml` 的首个 p，直接读取 XHTML，不解包到源码树。该段 1,429 词，包含 86 词长句。互文范围差异、长度、多重否定、嵌套、语境密度和声部切换累计 9 分，整段直接独立精译。53 条硬锁无截断，含 Mattathias「马他提亚」。JDG.20.20 为检索线索，仅供核对。
- 同体裁系统前缀跨文章稳定。两例的 system_sha256 分别为 `2496ef134335f1d2795bfd280af5524f9d262e867c868c3535e47c31caf445dc` 和 `19d505df755dad54b047c2985c58be4c77f890dcce5145808b1a3e584c52e32e`。未测试真实厂商缓存命中率。

### 3.3 端到端 Mock 与网页导入

模拟样例共 7 块。标题和正文合计 5 个可译段，日期和分隔线 2 个直通段。LOW 4、MED 0、HIGH 1、NONE 2。第 5 块起初即 HIGH，不派给初译。正文第 2 段对应原文第 4 块，故意删除否定且加入举手标记，真实门控返回 NEGATION_DROPPED 和 MODEL_UNCERTAINTY_FLAG。升格队列为 [4]，最终独立精译请求为 [4, 5]。初始 HIGH 与另行升格各占可译段的 20%。

| 模拟阶段 | 原文段号 | 配置模型 | 输入 Token | 其中缓存 | 输出 Token | 模拟微元 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| draft | 1、3、4、6 | deepseek-v4-pro | 100 | 10 | 20 | 135 |
| polish_patch | 1、3、6 | claude-opus-5-5 | 120 | 10 | 20 | 155 |
| high_rewrite | 4、5 | claude-opus-5-5 | 150 | 10 | 20 | 185 |
| 合计 | 接受 1 条补丁 | 本地 Mock | 370 | 30 | 60 | 475 |

表中 usage 和定价均由测试夹具提供，只用于验证账本计费，真实请求和真实费用均为 0。实际模拟定价按每百万 Token 输入 1,000,000、缓存输入 500,000、输出 2,000,000 微元。另测额度只有 1 微元时在回调之前熔断。未配置价格的示例模型接入账本时拒绝按免费处理。

- **隔离与恢复**　独立精译提示词不含 draft_zh 字段、坏译文、举手原因或初稿暗记，只取已通过上一轨的相邻定稿。第 3 段合法补丁保留人名。另组先改第 1 段、再试图破坏第 2 段「西奈」时，echo_guard 拒绝，整批零落盘。重叠、原文依据错误、越界、重复段号、过期请求、缺失字面占位符均受测。中断后只重试独立精译，已接受补丁仍为 1 条。终检存在 critical 时进入 needs_review，默认拒绝导出。
- **真实材料本地回放**　只读使用 Lori 133 已有中文对应段模拟网页回复。12 个初译段，0 条补丁，第 4 块独立精译。终检 0 个 critical、1 个惯用词提示，0 升格。对照原文段号，Lori 133 在正文 11 / 原文 14 处有惯用词提示，DYDI 003 在正文 2 / 原文 3 处有惯用词提示。两篇均能剥离版本说明与篇末栏目。
- **输出量估算**　以相同的字符与词元规则估计 JSON 长度，中文按字、英文数字按连续片段、标点单计。用 1 减去补丁和独立精译回复的估算总量除以全篇译文 JSON 估算量。模拟短稿为 399 / 380，估算多输出 5.0%。Lori 133 复用既有译文、空补丁回放为 269 / 1,407，估算少输出 80.88%。两组不代表厂商分词、账单或质量实测，不据此承诺节省 60%。

## 4. 验收命令实跑记录

工作目录为 `translation-kb`，全量命令由 Windows PowerShell 5.1.19041.1682 执行，Python 3.14.2，子进程启用 UTF-8、禁止写字节码。旧回归使用 127.0.0.1 模拟服务，未调用外网、Jev 或真实付费 API。

| 命令 | 退出码 | 结果 |
| --- | ---: | --- |
| 开工 `python -B -m maintenance.validate` | 0 | 135 tests，27.927 s，OK。 |
| `python -B -m maintenance.extract_canon_names --review <临时表>` | 0 | 1,052 正典、1,061 古籍、2,211 待审，三条定向修改。 |
| `python -B -m maintenance.build_canon` | 0 | 见 3.1。 |
| `python -B -m maintenance.build_knowledge` | 0 | 重建 13 张表。 |
| `python -B -m maintenance.build_knowledge --check` | 0 | 两次复验均通过，逐行一致。另用 build_canon 和 build 函数在临时目录独立重建两库并比对。 |
| `python -B -m unittest maintenance.tests.test_v2_lexicon_engine` | 0 | 10 项。 |
| `python -B -m unittest maintenance.tests.test_v2_triage_packet -v` | 0 | 7 项。 |
| `python -B -m unittest maintenance.tests.test_v2_cli -v` | 0 | 5 项，实跑六个子命令。 |
| `python -B -m unittest maintenance.tests.test_v2_pipeline_e2e -v` | 1 → 0 | 首次 7 项中 3 项失败，查明测试材料问题后重跑 7 项通过。随后另增标题保护用例。 |
| `python -B -m unittest maintenance.tests.test_v2_segmenter_intertext maintenance.tests.test_v2_pipeline_e2e` | 0 | 9 项分段互文加 8 项流程，共 17 项通过。 |
| 完工 `python -B -m maintenance.validate` | 0 | Ran 165 tests in 36.695s，OK。旧库惯用词 354，双语各 66 卷，WEB 非空 31,098 节位。 |
| `python -B -m unittest discover -s maintenance/tests -p "test_*.py" -v` | 0 | Ran 165 tests in 36.551s，OK，0 失败、0 错误、0 跳过。 |
| `git diff --check -- .` | 0 | 已跟踪文件无空白错误。另审阅新增代码、输出和逐文件范围。 |

首次 Mock 失败有两项原因。原负例含「离开」，冻结的旧门控把「离」视为否定语素，因而未判丢失否定。改用缺少任何否定语素的「我走了」「他已经走了」测试相同严重度和阻断要求，原漏报留作下一轮裁决。原隔离探针「拿不准」也出现在架构师固定指南中，改用唯一暗记「专属疑点甲」并保留对草稿字段、译句和暗记的独立断言。实稿另发现带中文版本说明的出处和译注尾栏造成错位，现已回归。标题原来能带着 [待翻译] 被导出，现按 seg_no 升格及终检，标题不占用正文序号。

### 复核入口

```powershell
python -B cli.py canon --ref "诗篇 23:1-3"
python -B cli.py canon --tsk "GEN.1.1"
python -B cli.py canon --name "Goshen"
python -B cli.py lexicon examples/lori-133.md --book lori --json
python -B cli.py triage examples/lori-133.md --profile prophetic --json
python -B cli.py packet examples/lori-133.md --book lori --chapter 133 --json
python -B cli.py gate examples/lori-133.md ../Daily_Words_The_Lords_Glory_with_Lori_zh.txt --json
python -B cli.py pipeline --help
```

网页流程用源码目录外的独立作业路径。依次执行 pipeline init、export-stage/import-stage draft、gate，再依 status 的 pending 列表处理 polish_patch 和 high_rewrite，最后 verify、export。导出请求带 --json 可取得 request_id，回复带该值时会核对。无改动的补丁可回 {"patches":[]}。run --dry-run 只预览当前请求，run 未显式干跑时拒绝真实调用。网页步骤仅在本机模拟，未上传任何译稿。

## 5. 临时目录与清理核查

D 盘开工可用 103,725,019,136 字节，写入及真实路径已核实。测试使用 `D:\AntigravityTemp\translation-kb-v2\test_*`，临时作业、独立重建库、模拟账本、导出文件、比对副本已清理。`D:\CodexTemp\book-collab-r03-01a297c5` 已清理。保留架构师指定的旧候选表 `D:\AntigravityTemp\translation-kb-v2\canon_names_review_candidates.tsv`，141,156 字节，内容未变。大文件只保留正式双库及原有资产。

## 6. 遗留风险与架构师裁决项

1. **讲道范例数量**　现有 23 条范例按体裁为 prophetic 17、ancient_lit 3、sermon 1、theology 2。讲道只能选到 1 条，未重复或跨体裁填充。请架构师补充至少 1 条审定讲道范例。
2. **否定范围**　旧 negative_zh 的「离」可能掩盖否定丢失。建议保留 “I will never leave.” 对照「我离开了」作为边界反例，另核单字线索的取舍。旧门控与语域配置本轮冻结，未改旧规则。
3. **计费与恢复边界**　当前运行仅开放回调 Mock、网页手动导入和干跑。已完成的阶段整批跳过，失败批次整体回滚，账本独立记录。真实厂商网络、缓存、并发限流、真实 Token 以及跨库断电恢复未实测。不要把未提交的半批视为已完成。
4. **经文与段长**　真实 KJV 归档尚缺，只用合成夹具验证双通道。长引用超过 8 节返回有标注的节选。古籍章节可能整章只有一个 XHTML 段，53 个硬锁会增加请求长度，后续若分片需保留原段映射。未启用下一轮盲评或真实模型联调。
