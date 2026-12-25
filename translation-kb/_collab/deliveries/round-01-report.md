# Round 01 交付报告

- **轮次**　Round 01
- **执行方**　Codex（Executor）
- **完成时间**　2026-12-21 16:57（UTC+8）
- **关联交接单**　[HANDOFF.md](../HANDOFF.md)
- **验收状态**　提交 Antigravity 独立复核，尚未签发 ACCEPTED。

## 1. 任务完成总览

| 任务编号 | 状态 | 核心产物路径 | 核验结论 |
| --- | --- | --- | --- |
| T1.1 | DONE | `scripture.py`、`examples/lori-133.md` | 出处与人物分开处理。两包逐字节一致，审计见第 3 节。 |
| T1.2 | DONE | `kb/morphology.py`、`maintenance/import_kjv.py` | 双格式离线夹具通过，合成全卷 31,102 节。真实目标归档待核。 |
| T1.3 | DONE | `kb/qa_gate.py` | 6 类检查与可选 QE 回调，输出 qa-gate-v1，实测见第 4 节。 |
| T1.4 | DONE | `kb/config.py`、`config/` | 4 个体裁、5 个模型示例、4 条体裁路由。按任务单用 Python 3.14 内置 tomllib，版本边界见第 6 节。 |
| T1.5 | DONE | `kb/ledger.py`、`kb/providers.py`、两处旧入口 | 预留、结算、并发、限流、脱敏、离线适配、思考开关及跨模型续跑通过。 |
| T1.6 | DONE | `maintenance/tests/test_v2_*.py`、本报告 | 新增 51 项，合计 106 项。两条验收命令均退出 0。 |

## 2. 改动文件清单

以下路径相对 `translation-kb/`。本轮修改 5 个既有文件，新增 22 个文件，含协议要求的报告。

| 路径 | 变更与用途 |
| --- | --- |
| `scripture.py` | 修改。原文仍供经节解析，正文供词条与化用匹配，另剔除只换一行或无版本标识的独立出处。 |
| `examples/lori-133.md` | 修改。只删除一条误报及对应 Markdown 空行。 |
| `model_worker.py` | 修改。TRANSLATION_THINKING 默认 off，其他四档开启 enable_thinking，日志保留具体档位。 |
| `revision.py` | 修改。run 与 CLI 增加显式切换开关。保留首次 runner 锁和原表，自动轮次把配置模型写进 response.model。 |
| `_collab/HANDOFF.md` | 修改。仅球权、状态与末尾回执。 |
| `kb/morphology.py` | 新增。复用 FORMS，支持分词、复合词展开和安全词尾归一。 |
| `config/morphology.tsv` | 新增。古英语、英美拼写与可接受 -eth/-est 的动词表。 |
| `maintenance/import_kjv.py` | 新增。双格式解析、必填摘要、底本校验、独立事务及双 FTS5 索引。拒写旧库、重复 KJV 或无关库。 |
| `config/engkjv_chapters.tsv` | 新增。仅记录五处章末差异、对照版本和本地压缩文件摘要。 |
| `kb/qa_gate.py` | 新增。按正文段号输出 MQM 类别、严重度、证据、举手原因与升格段号，CLI 可读翻译包或原文。 |
| `config/qa_patterns.toml` | 新增。语域、否定、问句、白名单、定译、祈使排除与 QE 阈值。 |
| `kb/config.py` | 新增。校验字段、值域、凭证、模型引用和相邻路由文件。 |
| `config/profiles/prophetic.toml` | 新增。偏重新约，允许有依据的笔误修正。 |
| `config/profiles/ancient_lit.toml` | 新增。两约同权，禁止擅改底本。 |
| `config/profiles/sermon.toml` | 新增。保留排比、呼告与释经直引。 |
| `config/profiles/theology.toml` | 新增。重视术语、论证与异文。 |
| `config/models.example.toml` | 新增。只写环境变量名，模型与价格为示例，缺价不可视作免费。 |
| `config/routing.example.toml` | 新增。体裁路由、单次预算示例、默认 dry-run。 |
| `kb/ledger.py` | 新增。每库一个持久化总额度，BEGIN IMMEDIATE 锁定预留，缓存分价，合计向上取整至微元，重复结算拒绝。 |
| `kb/providers.py` | 新增。请求与响应、字面保护、三种协议构造、Mock、禁止重定向与离线预览。 |
| `maintenance/tests/test_v2_compat_fixes.py` | 新增。4 项，人物与出处、黄金包、思考日志、旧作业显式切换。 |
| `maintenance/tests/test_v2_morphology.py` | 新增。5 项，含白名单和复合词幂等性。 |
| `maintenance/tests/test_v2_import_kjv.py` | 新增。9 项，含多卷三底本、校验、事务回滚与全章边界。 |
| `maintenance/tests/test_v2_qa_gate.py` | 新增。14 项，涵盖各告警、段落升格、真实对照、回调及 CLI。 |
| `maintenance/tests/test_v2_config.py` | 新增。5 项，含错误类型、错引、明文及转义密钥拒绝。 |
| `maintenance/tests/test_v2_ledger_providers.py` | 新增。14 项，含并发争抢、缓存、冷却、断路、请求体及脱敏。 |
| `_collab/deliveries/round-01-report.md` | 新增。本轮审计与复核证据。 |

### 禁动区核查

开工与完工时的 `Get-FileHash bible-style.sqlite3 -Algorithm SHA256` 结果如下。

```text
前 69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B
后 69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B
```

`git status --short` 关键输出如下。开工时整个 `_collab/` 已未跟踪，普通 git diff 不会展示其中的回执和报告。未暂存、提交或推送。

```text
 M examples/lori-133.md
 M model_worker.py
 M revision.py
 M scripture.py
?? _collab/
?? config/
?? kb/config.py
?? kb/ledger.py
?? kb/morphology.py
?? kb/providers.py
?? kb/qa_gate.py
?? maintenance/import_kjv.py
```

另有上表六份新增测试。上级目录开工前已有 DYDI、Lori 英文合订本及对应中文 EPUB 共 4 项修改，另有 elijahlist 的 README.md、run.py、translate_worker.py 共 3 项修改及多项未跟踪文件。本轮只读参考，复查这些状态未变。未运行 `kb.book_usage`、`validate --books ..` 或任何真实模型任务，未改动已交付译稿、两份指南、审核资料或旧库。

## 3. 专项审计与关键 Diff

### 3.1 指南逐段差异

以仓库根目录 `../style-guide.md` 为左，`kb/style-guide.md` 为右。`translation-kb/style-guide.md` 不存在。运行 `git diff --no-index -U0 ../style-guide.md kb/style-guide.md` 得到 3 个差异块，退出 1 表示两文件有差异。下表覆盖全部变动，其余行相同。

| 根目录行及原文 | kb 行及原文 |
| --- | --- |
| 242 后无此段 | 243–244 新增「收到知识库生成的单篇翻译包时，先读本篇命中的惯用词及经节。按说话者、动作和受词决定可以借用哪些字。同书译例供比较，评阅者对该处的定译优先。若能使用知识库脚本，交付前运行 `check_terms.py` 核对本包与中文初稿；若由他人制包，可请对方把待核项交回续审。」及空行 |
| 285　2. **文末原文修正说明：** 仅在根据明确上下文修正重大疑错时添加，简述问题、修正和依据。 | 287　2. **本篇末尾原文修正说明：** 仅在根据明确上下文修正重大疑错时添加，简述问题、修正和依据。 |
| 286　3. **文末译者待核实问题：** 仅在原文仍存在影响译意的重大歧义时添加。 | 288　3. **本篇末尾译者待核实问题：** 仅在原文仍存在影响译意的重大歧义时添加。 |
| 286 后无此段 | 289–290 新增空行及「说明写在**该篇译文**内，标节符 `========================================================================` 之前，不集中到合订本末尾。格式为栏目名后接冒号，然后直接写内容；同篇多条可编号。需要术语解释时用「译者注：」，仍算本篇末尾栏目。」 |
| 288　文末说明只引用定位问题所必需的原文词句，不扩展为英文对照。没有相应情况时，不输出空栏目，也不另加“无问题”等说明。 | 292　栏目说明只引用定位问题所必需的原文词句，不扩展为英文对照。没有相应情况时，不输出空栏目，也不另加“无问题”等说明。 |

### 3.2 黄金包完整差异

修复前两包与生成器均一致，单独输入 Mark 6:7 AMPC、John 3:16 NKJV 均误出人名。修复后原有引经保留，正文 Mark visited us、John said 仍命中。独立出处和标题不再触发人物或标题化用。重新生成后，Lori 133 为 10,112 字节，DYDI 003 为 7,755 字节。边界由 test_packet_bytes 固化。

```diff
diff --git a/translation-kb/examples/lori-133.md b/translation-kb/examples/lori-133.md
index dae9783..1fcdf66 100644
--- a/translation-kb/examples/lori-133.md
+++ b/translation-kb/examples/lori-133.md
@@ -57,8 +57,6 @@
 
 - Jesus → 耶稣（人名，马太福音 1:1）
 
-- Mark → 马可（人名，使徒行传 12:12）
-
 马可福音 6:7　耶稣叫了十二个门徒来，差遣他们两个两个地出去，也赐给他们权柄，制伏污鬼；
 
 ## 本篇句法复核
```

### 3.3 Python 中的固定词条与规则

按交付时工作区行号盘点根入口、kb、maintenance、research。范围为影响译文、检索、校验、编辑与路由的常量、词表、例外及判断规则。测试中的预期译句只作断言，未计入运行规则。已从 SQLite、TSV、TOML 读取的正文不重复列作 Python 硬编码。

| 文件与行号 | 固定内容和迁移边界 |
| --- | --- |
| scripture.py 13–17 | ALLUSIONS 三条。glory poured out of/on all flesh → 珥 2:28「浇灌凡有血气的」，goodness and mercy shall follow you/me … → 诗 23:6「恩惠慈爱随着我」，walk by faith → 林后 5:7「行事为人是凭着信心」。须连同对象、人称、语气限制迁入。 |
| scripture.py 19–41、76–116 | psalm、ps、matt、deut、exod、song of songs、revelations 别名，I–III 书名，章节目及范围。AMPC/NKJV 优先独立行，只列和合本，至多 2 处每处 3 节。无标注时按 8 词步长 4 找唯一长引。 |
| scripture.py 120–140、154–178、181–287 | 搭配去 the、义项优先、大小写匹配，Mark 后接 my/your/the/these/those 排除祈使，候选最多 8 条。查词依声明词式扩展，直接依据、同节最长措辞、新约优先，例句上限 6。 |
| kb/echo_guard.py 12–31、34–45 | 仅人名地名保护减次。every nation and tongue 固定「各国各方之民」，禁止改为「各国、各方言之民」「各国各方言之民」。与新 QA 数据应合并为一份裁决。 |
| kb/echo_guard.py 48–87 | and/or 与中文「、」「以及」「或是」「或者」「和与及或」计数，新增并列须并列复核。回声要求连续 4 汉字加另一处至少 4 字证据，超过 32 候选放弃。经文取舍须列经节、原文及理由。 |
| kb/wordstudy.py 11–16、20–62、64–89 | 诗篇、智慧书、保罗书信、新约、诗歌分组。FORMS 共 38 族、88 个变体，ANCHORS 36、STOP 113、WEAK_CLUES 83，保留原集合为当前检索依据。 |
| kb/wordstudy.py 106–148、151–166、214–242 | 搭配容许隔 2 虚词，3–300 次、跨 2 章、提升度至少 6，单词稀有度 4–90。词义验证 WEB/CUV 双证，and/but/yet 分句，线索窗口 ±12，短语与语境支持加权。 |
| kb/wordstudy.py 245–276、289–366、369–396、398–435 | 精确短语、NEAR 6、AND 顺序。候选邻词 ±10、经文 ±8、常见 16 加稀有 8、语域先验新约 3 诗歌 1。标题、AMPC/NKJV、See less 和相邻引文剥离；原函数也会过滤紧贴独立出处的前段，后续应核对无引号正文边界。 |
| kb/terms.py 13–14、42–104、111–148 | My/Me/Your/His 大小写敏感，分句窗口 ±10，~ 表示可借邻句，局部证据权重 2，邻句 1，同分歧义不硬判。多词和新约优先，确定提示 12 项后压缩，待辨 2 项。 |
| kb/term_store.py 16–41、183–208 | 英文数字和撇号分词、CODE.章.节格式。去空白及方括号后须逐节有中文依据，至少一处英文触发词连续匹配。 |
| kb/parallel_text.py 8–40、53–105 | 去停用和弱线索，局部比对 +3/−2/−1，前 24 候选，至少 13 分与 4 种锚词，84 词窗口步长 60。否定、条件、语气词表含 not、never、neither、nor、no、unless、until、if、only、may、must、might、shall、will、cannot 和缩写否定。 |
| kb/grammar.py 10–32、63–114 | 句法表达式来自 syntax-patterns.txt。标题、日期、URL、Video 排除，简报默认 3 项，复校最多 8 项，按阶段固定优先 parallel、purpose-chain、shared-object、beneficiary、register 或 ellipsis、negated-speech、condition、passive、voice、time、vocative。 |
| kb/book_usage.py 19–29、44–165、313–349 | Lori/DYDI 书目和文件名、日期及链接、出处与译注标签、无正文占位、尾引文过滤。两稿须篇号日期链接和段数对齐，单字不作同书证据，排除本篇及重刊，只取前三种。 |
| lookup.py 16–28、35–75、82–98 | Chapter、Date、无文字稿、作品代号和原文分隔规则。内嵌忠实优先、和合本语气、人称、否定、重复、先读后核、篇末栏目与交付约定。规则表按 all 和书名匹配。 |
| check_terms.py 17–39、42–79、82–112 | 包戳只认 lori/dydi/other，双语篇号、日期、AMPC/NKJV、尾注和题头过滤。孤立单字才计命中，逐段比较有据词项次数，上下文左 5 右 6。 |
| model_worker.py 12–35、revision.py 20–27、42–73、104–194、226–237 | 初译、审校提示和 JSON 证据约束，三阶段、六类别，用户复评按 Lori/DYDI 篇号，直引至少 4 汉字，可定位且不得重叠，三轮检查收敛、六轮上限、循环退审。日期、缺文与篇章分隔规则固定。 |
| maintenance/build_scripture.py 14–54、57–69、maintenance/validate.py 20–39、54–93 | WEB/CUV、66 卷、VPL 与 USFM 文件名与节界、专名双证、索引重建、同书 lori/dydi 和指定黄金篇号。保留为构建与验收约束。 |
| research/beads.py 16–34、53–67，research/evaluate_parallel.py 16–47 | 66 组卷码和 TSK 缩写、锚词顺序、串珠前 4 条，KJV 指纹、Revelation of John 及罗马数字映射，每卷抽 4、8 词步长 4。 |
| research/phrase_echo.py 9–57、research/meaning.py 7–30、research/contrast_trial.py 13–43 | 邻词 NEAR 4、候选上限 12、相邻节和频率平方根门槛。语义标注必须有谓词和原句证据，问号待辨。盲测排除 control 并平衡左右顺序。 |
| 新 kb/morphology.py 10–57、maintenance/import_kjv.py 23–46、56–119、122–185 | 旧 FORMS 复用与获准词干加后缀。导入协议固定 engkjv，卷名别名、USFM 前后材料排除、66 卷与章末规则。差异坐标和新增词形已放 TSV。 |
| 新 kb/qa_gate.py 21–115、125–240、243–286，kb/providers.py 22–58 | 结构标记、中文数字、长英文至少 5 词、配对符号、姓名大小写及单字降级、15/20 词门槛、严重度及段落升格。URL、邮箱、经节与占位符协议为程序约束。语域词、祈使排除、举手以外的语义线索在 TOML。 |
| 新 kb/config.py 6–17、72–150，kb/ledger.py 22–33、106–144，kb/providers.py 95–183 | 校验枚举、预算向上取整、429 默认冷却 60 秒、厂商思考和缓存字段，属于接口与计费规则。模型、路由和体裁参数已外置。 |

## 4. 验收命令实跑记录

环境为 Windows PowerShell 5.1.19041.1682、Python 3.14.2、SQLite 3.50.4。工作目录为 `translation-kb`，子进程启用 UTF-8 和禁止字节码写入，清空测试进程的模型连接、密钥及用量日志参数。

| 命令 | 退出码 | 结果 |
| --- | --- | --- |
| 开工前 `python -B -m maintenance.validate` | 0 | 55 项，6.587 秒，OK。惯用词 354，双语各 66 卷，英文非空 31,098 节位。 |
| `python -B -m unittest maintenance.tests.test_v2_config maintenance.tests.test_v2_compat_fixes -v` | 0 | 9 项通过。 |
| `python -B -m unittest maintenance.tests.test_v2_morphology maintenance.tests.test_v2_import_kjv -v` | 0 | 最终 14 项通过。 |
| `python -B -m unittest maintenance.tests.test_v2_qa_gate -v` | 0 | 14 项通过。 |
| `python -B -m unittest maintenance.tests.test_v2_ledger_providers -v` | 0 | 14 项通过，6 线程争抢 15 次，预算只够 4 票，恰好 4 票成功。 |
| `python -B -m unittest maintenance.tests.test_v2_qa_gate maintenance.tests.test_v2_ledger_providers maintenance.tests.test_v2_config` | 0 | 33 项通过，覆盖补测发现的括号网址及 3,000人误报。 |
| `python -B -m kb.providers --model opus_5_5 --dry-run "Mark 6:7"` | 0 | 只构造脱敏请求。 |
| `python -B -m maintenance.import_kjv <临时KJV.json> <独立测试库> --sha256 KJV.json=<夹具摘要>` | 0 | 全卷合成 JSON，66 卷 1,189 章 31,102 节，统一填入 Thou walkest.。两表 text_norm 查询 walk 各 31,102，integrity_check 为 ok。 |
| 完工后 `python -B -m maintenance.validate` | 0 | Ran 106 tests in 8.577s，OK，0 失败 0 跳过。354 词、双语各 66 卷、31,098 英文非空节位，索引重建一致。 |
| `python -B -m unittest discover -s maintenance/tests -p "test_*.py" -v` | 0 | Ran 106 tests in 8.532s，OK，0 失败 0 错误 0 跳过。 |
| `git diff --check -- .` | 0 | 已跟踪变更无空白错误。Git 提醒 Windows 下若重签出部分 LF 可能转换为 CRLF，未改 Git 配置。 |

新增测试全部离线。旧 test_unattended_http_retry_and_resume 使用 127.0.0.1 回环 HTTP 假服务。未发出外网或真实模型请求，未调用 Jev，费用为 0。未用任何联网资源补齐底本。

### 门控实测

- 用 `run_gate` 分别核对 research/contrasts.json 的 10 对候选。faithful 侧均无告警。foil 侧 rhythm 命中 CALQUE_PHRASING，两个 armor 对照命中 IDIOM_MISMATCH。另 7 组未报，包括否定辖域改变但中文仍含「不」的 negation。另对 faithful 刻意删去「没有」后触发 NEGATION_DROPPED，升格第 1 段。
- 逐对读取 Lori135-137_DYDI432-433.md 的 37 条英文摘录和原译、修订。DYDI 432「大师班」触发 MODERN_SLANG_OR_CORP，改为「进深的课」后消失。「所望之事」两稿均触发「盼望」惯用词提示，须结合引经语境判断。其余 35 条两侧均未报。摘录长短不等，不能据此推算整书误报率。
- 两份真实包与现有中文合订本按篇号只读抽取。Lori 133 正文 12 对 12，零告警。DYDI 003 正文 7 对 7，第 2 段有 1 条 IDIOM_MISMATCH，建议核对「凭爱心行事」，均未升格。
- 补充构造 Mark visited us. →「他来看我们。」命中 PROPER_NAME_MISSING，升格第 1 段。四段边界测试中第 1 段单一 major 不升格，第 2 段疑问丢失加商业腔升格，第 3、4 段中英文冒号的举手标记均直接升格，结果为 [2, 3, 4]。CLI 严格模式干净输入退出 0、有告警退出 2，损坏包退出 1，均为预期断言。

## 5. 临时目录与清理核查

开工 D 盘可用 103,461,974,016 字节，实测可写，工程及临时目录均无联接。临时库、合成 JSON、ZIP 和日志均在 `D:\AntigravityTemp\translation-kb-v2\test_*` 下，测试退出后清理。已复核本轮 test_round01_01a297c5 和 `D:\CodexTemp\book-collab-01a297c5-20261221` 无残留。原有备份、缓存、未跟踪初始化文件及用户改动均保留。无新增大文件或待续跑检查点。

## 6. 遗留风险、阻塞项与给架构师的建议

1. 本轮离线验收无阻塞。D 盘图书工程中未找到指定 ZIP 对或 scrollmapper KJV.json，仅有其他格式 kjv.gz 和串珠文件。只读核对本地 Textfile 930105 节号，不导入其经文。五处章末差异为 3JO 1、JOH 7、REV 12、ROM 14、ROM 16。初次用 WEB 章末生成的 31,103 节模拟结果已作废。现按本地见证的 31,102 节验证。取得正式包和独立可信 SHA-256 后，须逐版复核真实节界与许可。差异将中止导入，不自动重编号。
2. 交接单指定 3.14 内置 tomllib，协议同时提出 Python 3.10+。本轮 TOML 配置和门控需要 Python 3.11+ 的标准库，未引入第三方解析器。请裁决最低版本或 3.10 解析方案。四体裁数值为待校准起点，长度阈值依本轮任务单取 0.65 与 2.8，优先于蓝图示意值 0.68 与 2.6。
3. 门控为逐段提示。正文段数不同时只报结构及译文侧问题，避免错位推断。单字专名降级为 minor。否定辖域、施受关系及语义等价仍需审校。初稿使用已有裁决和惯用词核查，改稿前后回声保护仍由 revision 调用 echo_guard。QE 仅测回调，未安装模型。建议先复查上列两条真实惯用词提示，再决策体裁豁免。
4. 新模型适配只提供请求构造、dry-run 和本地 Mock，拒绝真实发送。旧 worker 的非 off 档均映射为开启思考，具体档位记入日志。模型切换参数放在 --worker 前，仅本次 run 生效，后续默认仍校验首次身份。记录的是 TRANSLATION_MODEL，厂商实际返回的别名另见原用量日志。未联调真实供应商。账本须按可计费上界预留，若确认账单已超预算，保留账单并抛错，无法撤回已发生的费用。
5. Round 02 建议由架构师先裁决指南共同正文、篇末栏目与四体裁增量，将 ALLUSIONS、Mark 祈使排除、定译和重复词形归入有来源的单一规则表。保留两份黄金包与本文实测反例，另行处理同书索引和合订本增量。本轮未启动后一轮工作。
