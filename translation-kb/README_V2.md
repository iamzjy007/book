# 翻译知识库 v2（v2.5 → v3.0）：设计思路、演进规划与操作手册

> **文档定位**：本手册分为上下两篇——**上篇（第 0 节）** 完整阐述本知识库的设计理念、当前真实水位（v2.5 + G0 跨平台基线已验收，243/243 全绿）、融合多方外部评审后的四阶段演进规划（v2.5 → v3.0）及待集思广益的开放议题；**下篇（第 1–9 节）** 为经实测验证的离线查询、网页接力、受控 API、盲评、经验回流、CAT 交换与底本维护完整操作手册。

---

## 目录

- **上篇：设计思路、当前水位与演进规划（集思广益与方向评审）**
  - [0.1 为什么做 v2：核心痛点与架构破局思路](#01-为什么做-v2核心痛点与架构破局思路)
  - [0.2 六大架构公理与三库分层设计](#02-六大架构公理与三库分层设计)
  - [0.3 当前真实水位与已完成基线（v2.5 · Round 01–07）](#03-当前真实水位与已完成基线v25--round-0107)
  - [0.4 后续演进规划路径（v2.5 → v3.0 四阶段蓝图）](#04-后续演进规划路径v25--v30-四阶段蓝图)
  - [0.5 外部开源与研究生态筛选策略（46 项评估结论）](#05-外部开源与研究生态筛选策略46-项评估结论)
  - [0.6 待集思广益的 6 项开放议题与关联文档索引](#06-待集思广益的-6-项开放议题与关联文档索引)
- **下篇：完整操作手册（实操与维护）**
  - [1. 运行环境与数据位置](#1-运行环境与数据位置)
  - [2. 离线查询与制包](#2-离线查询与制包)
  - [3. 工作流 A：网页接力](#3-工作流-a-网页接力)
  - [4. 工作流 B：受控 API](#4-工作流-b-受控-api)
  - [5. 盲评与本地语义评分](#5-盲评与本地语义评分)
  - [6. 经验回流](#6-经验回流)
  - [7. CAT 交换](#7-cat-交换)
  - [8. 跨项目接入](#8-跨项目接入)
  - [9. 检查与底本维护](#9-检查与底本维护)

---

# 上篇：设计思路、当前水位与演进规划

## 0.1 为什么做 v2：核心痛点与架构破局思路

翻译基督教英文文献（现代先知话语、古代教父/典外文献、证道讲道集、神学专著）面临三重天然张力：
1. **和合本语感与严格忠实原意的张力**：熟读圣经的读者需要扑面而来的和合本韵律与约定俗成的人名、地名、圣经惯用语，但绝不能以“熟悉感”为代价篡改说话者、施受关系、否定辖域、条件边界，更不能凭记忆把原文没写的半句经文擅自补齐。
2. **旗舰大模型额度与长篇一致性的张力**：直接用顶级旗舰模型（如 Claude Opus 5.5 / Gemini 4 Neon / GPT-6.3 Astra）全篇硬译，额度消耗极快，且跨章跨书的专名、异写与同书惯例仍会漂移。
3. **“伪省钱”两步法的陷阱**：如果简单让小模型全篇直译、再把整篇译稿丢给旗舰大模型全文重写，不仅旗舰最昂贵的 **Output Token 毫无节省**，而且旗舰模型会被小模型生硬的欧化句架“锚定污染”，最终质量往往反而不如旗舰直译。

因此，本知识库确立了一套**“确定性知识底座 + 风险分级异构路由 + 双轨终审 + 经验复利飞轮”**的整体框架：

```text
英文单篇/章节
  │
  ▼ [Stage 1 · Python + SQLite · 0 Token 确定性预处理]
  ├─ 段落切片与元信息/出处剥离（防把圣经卷名如 Mark 6:7 误当正文人名）
  ├─ 段落内联简报：按段精确挂接 [HARD_LOCK] 专名/裁决 + [CONTEXT_CHOICE] 语境惯用语 + [INTERTEXT_DIFF] 互文差异
  ├─ 显式直引经文预锚和合本对照；System Prefix 固定核心宪法 + 体裁增量 + 动态黄金 Few-shot（吃满 Prompt Caching）
  └─ 0-Token 风险路由器（LOW / MED / HIGH）
        │
        ├── LOW / MED 段 ──► [Stage 2 · 高性价比主力模型受约束初译]（占位符脱敏 + 疑点强制举手 [?待审：原因]）
        │                          │
        │                          ▼ [Stage 3 · 6+1 确定性 QA 门控 · 0 Token]
        │                          ├─ 通过 / 轻微告警 ──► [Stage 4 轨道 A · 旗舰模型「稀疏补丁 Patch」终审]（仅输出需改句子 JSON，省旗舰输出）
        │                          └─ 严重告警 / 举手 ──► 自动升格 ──┐
        │                                                           ▼
        └── HIGH 核心高危段 ──────── 绕过小模型，杜绝锚定污染 ──► [Stage 4 轨道 B · 旗舰模型「破锚独立精译」]
                                                                    │
                                                                    ▼ [可选 Stage 4.5 · 双盲语义逻辑核验（Round 08 规划）]
                                                                    ▼ [终检放行门禁 verify --strict + 按段修订闭环]
                                                                    ▼ [Stage 5 · 经验飞轮沉淀回词表/裁决/黄金范例]
```

## 0.2 六大架构公理与三库分层设计

所有模块设计、规则演进与外部工具选型均服从以下六条原则（完整技术契约见 [_collab/ARCHITECTURE_V2.md](_collab/ARCHITECTURE_V2.md)）：

1. **忠实底线公理（信 > 达 > 雅）**：一切和合本化润色不得改变说话者、受话者、施受关系、否定辖域、条件方向、时态力度或校勘层次；绝不因熟悉经文擅补原文未写之词。
2. **四体裁严格隔离公理**：`prophetic`（先知话语）、`ancient_lit`（古代文献/教父/典外）、`sermon`（证道讲道集）、`theology`（神学专著/灵修）共享底层经文与专名引擎，但在风格宪法、底本权重、笔误政策、术语边界、风险阈值上严格隔离，互不污染。
3. **单一真相源公理（Single Source of Truth）**：所有可迭代知识均以可读文本（`sources/` 下的 TSV / Markdown、`config/` 下的 TOML）作为 Git 审计底稿，经校验后确定性编译入 SQLite，杜绝多处维护与口径漂移。
4. **确定性优先公理**：凡可用 Python + SQLite 确定性拦截的问题（专名硬锁、经卷身份互换、校勘记号丢失、标题/出处删漏、占位符、伪文言/欧化腔/商业腔、预算与账实对账），绝不赌模型“自觉遵守”。
5. **成本帕累托与诚实实证公理**：常规段走“稀疏补丁”，高危段走“破锚精译”；但**绝不把离线估算当真实节费**——任何路线定型必须以隔离留出集上的真实双评者盲评 + 全尝试账本实扣为最终裁判。
6. **核心轻量、外挂隔离公理**：核心引擎坚守 **Python 3.11+ 标准库 + SQLite FTS5**，零重型必选依赖；凡对翻译质量确有实益的开源工具、模型权重与语料（如本地 ONNX QE、OmegaT、Okapi、STEPBible、开源小模型等）均持开放态度，通过可选侧车/独立虚拟环境挂载，确保核心随时可脱离独立运行。

**三库物理分离**：
- **正典只读层** `data/scripture-canon.sqlite3`：CUV（和合本）+ WEB（可选 KJV）+ FTS5 全文索引 + 63,663 条 TSK 串珠 + 1,052 条双语核验正典专名（100% 可从底本重建）。
- **规则经验层** `data/knowledge-rules.sqlite3`：四体裁配置、1,496 条规则词条（含 435 条圣经惯用语 + 1,061 条古代文献术语）、12 条句法转换规则、29 条黄金范例、32 条审定裁决、260 条同书用量统计；交付库的 `translation_memory` 强制为空，个人记忆库放仓库外独立维护。
- **运行与账本层**（严格位于工程外）：每篇一份 `job.sqlite3`（冻结原文与知识库指纹，支持断点续跑与按段修订历史），每批预算池共用一本 `ledger.sqlite3`（微元级事务预留/实扣/对账）。
- **历史兼容层** `bible-style.sqlite3`：只读冻结，保持旧版 v1 入口（`README.md` / `lookup.py` / `check_terms.py` / `revision.py` 等）完整可用。

## 0.3 当前真实水位与已完成基线（v2.5 + G0 · Round 01–07）

本仓库当前已推进至 **v2.5 + G0 跨平台基线（Round 01–07 + G0 全部完成并验收，提交 `45c24db`）**，一键总检 `maintenance.validate_v2` 与 `maintenance.validate` **243/243 测试全绿**。

**诚实水位评估**：
- 已跨越原型期，达到 **Level 3+（跨平台可复现、发布保护闭环、账实相符、可审计的单人/小团队离线工作流）**；
- **尚未达到 Level 4（经实证定型的领域生产系统）**——当前仍待落地异写四分法消歧、双盲事实核验与命题卡、`quotes_fts` 见证差异卡、可撤销防错借记忆、两阶段防污染盲评（见下节 Phase 2–4），且尚未完成真实 5→40 篇跨体裁双评者盲评（Phase 5）。

**已完成的关键里程碑**：

| 阶段 | 完成内容 | 核验状态 |
| --- | --- | --- |
| **Round 01–05（v2.0 工程底座）** | 三库分离架构；1,052 条双语审定正典专名 + 1,496 条规则词条 + 63,663 条 TSK 串珠 + 29 条四体裁范例；Aho-Corasick 词表扫描、古英语词形归一化、0-Token 风险路由、段落内联简报；网页接力 + 受控三协议 API（OpenAI 兼容 / Anthropic / Gemini）状态机；微元预算账本；经验回流飞轮；TBX-Basic / TMX 1.4b 交换；可选本地 ONNX QE 插件。 | 已验收（218 测试） |
| **Round 06 / 06-B（独立红队评测与三方对齐）** | 对 496 篇真语料（Lori 139 + DYDI 357）、16 个古籍单元、1,560+734 节跨版本经文、40 组四体裁语义挑战及 46 项外部开源资源开展全面独立评测，逐项复验收敛为 **37 项整改追踪（R01–R37）** 与三方一致确认书（[_collab/TRILATERAL_CONSENSUS_V25.md](_collab/TRILATERAL_CONSENSUS_V25.md)）。 | 已收敛（0 分歧，30 个只读快照锁定） |
| **Round 07（Phase 1 · 发布保护、账务真相与公共经文解析）** | 清零 10 项高危发布与计费隐患：① 网页交接非循环 `request_id` 强绑定 + 拒收嵌套重复 JSON 键；② `[?待审：...]` 强制升格并硬阻断默认导出、TMX 与飞轮，新增 `verify --strict`（退出码 `2`）与 `reopen/resolve` 按段修订审计闭环；③ 公共中英文经文解析器（66 卷中文标准简称 + CJK 前缀 + 单字时间歧义保护 + `SCRIPTURE_BOOK_MISMATCH (critical)` + 校勘记号分型 + 标题/出处结构守恒，Lori 纯规则对齐 **119/125**）；④ `free_tier_guard` 与未实现阶段 fail-closed、`--approved-request-id` 发前锁死、网络发送前释放 SQLite 写锁、Anthropic 缓存写入拆分计费与 `status --ledger` 四分项精确对账。 | **已验收（242/242 全绿）** |
| **G0（跨平台可复现基线修复 · `45c24db`）** | 吸收外部 Linux 复测反馈：用 `.gitattributes` 锁定 `sources/**`、`config/**`、`maintenance/sources/**` 为 LF 字节并重编 `knowledge-rules.sqlite3`（解决 Windows CRLF vs Linux LF 哈希漂移）；新增 `kb.scratch_dir()` 替换全部 23 处硬编码 D 盘临时路径；补齐 `.resolve().as_uri()` 相对路径防护与跨平台回归测试。 | **已验收（243/243 全绿）** |
| **Phase 2 预置领域词表（待编译与项目主终审）** | 已按体裁预先起草并校验零冲突的 [sources/lexicon/theology-terms.tsv](sources/lexicon/theology-terms.tsv)（68 条系统神学/历史神学/护教学核心互斥术语）与 [sources/lexicon/sermon-terms.tsv](sources/lexicon/sermon-terms.tsv)（47 条讲道呼告/释经衔接/讲台劝勉与祝祷用语），待方向定型与终审后纳入 Phase 2 编译。 | 已起草校验（0 冲突，待终审） |

## 0.4 后续演进规划路径（v2.5 → v3.0 融合修订版四阶段蓝图）

本规划在三方共识（`R01–R37`）基础上，融合吸收了多方外部架构评审的核心精华（**异写四分法、家族级留出集前置冻结、`off→shadow→review→draft` 可撤销防错借判例记忆、见证差异卡、主动学习与“无须改动”负反馈、破除“小模型初译”教条**），同时坚决砍掉 20+ 张大表/微服务/盲目微调等过度工程项（完整技术设计见 [_collab/UPGRADE_PLAN_NEXT.md](_collab/UPGRADE_PLAN_NEXT.md)）：

| 阶段 | 核心主题 | 覆盖整改项 | 关键改进与硬验收目标 | 实盘费用 |
| :-: | --- | --- | --- | :-: |
| **Phase 2（Round 08）** | **异写四分法消歧、双盲事实账本、留出集前置冻结与四体裁深化** | `R06, R14（诊断）, R15, R16, R17, R21, R29, R35` + `R36`（接口）+ 留出集冻结 | ① **前置冻结家族级（`family_id`）盲评留出集**与 30–50 条错借/异写基准正反例，杜绝后续泄漏；② 消灭 ≤4 字母短专名全大写地雷（`AI/AR/UR/DAN/JOB`）、遮蔽行内经文引用（`Read Romans 5:1.`）、篇级当代实体跟踪（`Elon Musk → Elon`）与 `R36` 跨章接口、精化 `Mark` 排除、抑制无 `cue` 泛动词提示（`bless`）；③ **升级为“异写四分法”**（仅 `ORTHOGRAPHIC` 同所指拼写异体如 `塞鲁士/古列` 自动放行，`EDITION_BOUND` 如 `Syria`、`CONTEXT_SENSE` 如 `Anointed`/`LORD`、`NOT_EQUIVALENT` 如 `Hebron`/`Arius` 严禁无条件互换）；④ 历史旧稿（Lori 剩余 6 章及残缺日期 `-17-26`）结构化诊断；⑤ **双层语义核验 + 轻量命题卡**：Layer 1 英中成对否定意译例外（修通 `P08`/`S08`）+ 逻辑算子 `verification_questions`；Layer 2 严格物理双盲 **`kb/semantic_audit.py`** 激活 Stage 4 `optional_logic_audit`（显式支持 `unknown → 人工`、高危/算子段默认跑 + 普通段抽样，不迷信两模型一致即真值）；⑥ 编译 `theology-terms.tsv` 与 `sermon-terms.tsv`，消灭 `config/profiles/*.toml` 死字段（明确 `cuv_density` 仅作实验语域参数而非质量打分）。 | ¥0（纯离线） |
| **Phase 3（Round 09）** | **`quotes_fts` 见证差异卡、路由解耦、提示瘦身与可撤销判例记忆** | `R12, R13, R18, R19, R20, R30, R32` + `R36, R37` + 安全记忆核心 | ① 纯 v2 激活 `quotes_fts`（8 词步长 1 + 2–7 词整节完全相等；原型实测 KJV→WEB 首位同节率 **59.36% → 68.46%**）+ 按版合并 + **轻量经文/异版差异卡**（显式区分作者/AMPC/KJV/WEB/和合本差异，防擅补覆盖）；② 本机 `kjv.gz` SHA-256 锁定适配器与隔离三底本副本 + `R37` 资源权属清单；③ 长度与语义解耦（古籍默认“质量优先”，异构节费先在先知话语/讲道实证）、请求级分批断点、**Tier 1 严格无损 9 字段提示压缩（实省 50.2%–52.2%）**；④ **外置可撤销防错借判例记忆（`memory.sqlite3`）**：`off → shadow → review → draft` 四档灰度 + 5 维冲突拦截（`transfer_check`：说话人/施受/情态/否定/条件/引文冲突禁整句复用，最多 `phrase_only`）+ 改一词默认仅本处生效、跨篇复用必附正反例 + 即时撤回遮罩与 `evidence_use` 影响反查（承载 `R36` 跨章连续性）。 | ¥0（纯离线） |
| **Phase 4（Round 10）** | **两阶段盲评、主动学习审校队列、负反馈飞轮与双键记忆** | `R10, R11, R23, R24, R28（工具层）, R31, R34` | ① 联动 Phase 2 冻结留出集，支持排除评测样本哈希与自身范例；② `eval/benchmark.py` 升级为 **cESA 两阶段封存盲评**（第一阶段纯中文盲读分评自然度与**朗读可理解度**，第二阶段双语标错跨度、错借率、净修复与**人工修订分钟数**），估算表与实账表物理分离；③ 飞轮新增同批冲突图（`supports/contradicts/narrows_scope/supersedes`）、**“无须改动”负反馈记录**（防奖励过度改字）与**“风险×不确定度×影响面”主动学习人工审核优先队列**；④ 翻译记忆改为 **`LORD` vs `lord` 精确大小写+书目存储键**与折叠召回键分离。 | ¥0（纯离线） |
| **Phase 5（授权实证）** | **真实盲评定型（破除路线教条）、可选侧车与出版往返** | `R25, R26, R27, R28（真人双评）, R37` | ① 先做 30–50 条离线错借风险实验，再做 **5 篇网页会员零费用预试 → 40 篇分阶段双评者盲评**（先固定模型测 `无记忆 / review / draft`，再同源同预算公平对比旗舰直译与异构/记忆路线）——以**忠实度 + 自然度 + 朗读度 + 含重试与人工修订分钟数的每千词总成本**定型，哪个体裁旗舰直译更稳省时就用旗舰直译，不拘泥教条；② 独立虚拟环境实测 `multilingual-e5-small` ONNX 四体裁阈值校准；③ 真实外部出版往返：**OmegaT**（TBX/TMX）+ **Okapi Framework + EPUBCheck**（古籍 EPUB 无损往返）；④ 按需评测开源小模型初译对照。 | 预试 ¥0；API 实盘须另批上限 |

> **防过度工程红线（现阶段坚决不做）**：不一次性重构 20+ 张大表或拆微服务；未证实召回（而非误借）为主要瓶颈前不上向量库；不将 Docling / CollateX / Bertalign / COMET 塞入核心运行时；没有数百篇干净双审语料前不做模型微调/蒸馏；不建多人 Web 平台。

## 0.5 外部开源与研究生态筛选策略（46 项评估结论）

针对独立评测调研的 **46 个** 经文、对齐、评价、检索、开源模型、出版与工程可靠性项目（明细见 [_collab/deliveries/round-06-evidence/开源与研究选型.csv](_collab/deliveries/round-06-evidence/开源与研究选型.csv) 与 [_collab/UPGRADE_PLAN_NEXT.md](_collab/UPGRADE_PLAN_NEXT.md) 第四节），我们采用**“质量优先开放接入 + 核心纯标准库可脱离”**的五档分级策略：

- **第一批先试（11 项，0 项侵入核心运行时）**：`SIL Scripture`（跨版本节界差分集）、`Bible Passage Reference Parser`（经文解析器对抗轰炸）、`STEPBible TIPNR/TVTMS`（仅离线抽实体与原语映射，不抄其神学注释）、`RapidFuzz`（留出集近似重复去污染）、`ACES`（最小语义对比错对法）、`Pearmut/cESA`（两阶段盲评协议）、`Multilingual E5 small`（ONNX 四体裁语义偏移校准）、`OmegaT`（TBX/TMX 外部验收）、`Okapi Framework`（EPUB/XHTML 骨架往返）、`EPUBCheck`（电子书红线校验）、`Hypothesis`（开发期属性测试，反例固化为纯 stdlib 回归）。
- **按需外挂（11 项，独立侧车/虚拟环境）**：`SIL Machine.py`、`USFM Grammar`、`BibleNLP eBible`、`Bertalign`（仅用于抢救确有人工拆合段的历史旧稿）、`GLiNER`（当代人名/机构降级线索）、`COMET/xCOMET`（注意权重非商用条款，仅作实验参考）、`SacreBLEU`（辅助基线签名）、`Hy-MT3`、`TranslateGemma (4B)`、`llama.cpp`（本机回环实测）、`Translate Toolkit`。
- **仅借思想（6 项）**：`Scripture Forge`（顾问核读状态流）、`SEGALE`（长文边界诊断）、`MT Metrics Eval`（成簇重采样统计）、`IFMTBench`（区分格式遵循与翻译质量）、`LoongDocMT`（跨章摘要与实体记忆）、`Translation Agent`（流程对照思想）。
- **暂缓（12 项）**：`BibleOrgSys`（GPL-3.0）、`Vecalign`、`Stanza`、`MetricX`、`FlagEmbedding (BGE)`、`Sentence Transformers`、`Tower`、`Index-Translate`、`CTranslate2`、`OpenXLIFF`、`EbookLib`（AGPL-3.0）、`Langfuse`。
- **不进核心（6 项）**：`awesome-align`、`sqlite-vec`（3.1 万节内存矩阵仅 ~45 MiB，无需引入原生 DLL 扩展）、`Weblate`、`Pydantic`、`LiteLLM`、`Temporal Python SDK`。

## 0.6 待集思广益的 6 项开放议题与关联文档索引

在正式按下 Round 08 及后续轮次的实施开关前，欢迎从神学、圣经翻译学、中文修辞与 AI 工程多角度围绕以下 6 个核心问题提出改进建议：

1. **神学与讲道首批 115 条术语表的译名与宗派中立性**：请审阅 [theology-terms.tsv](sources/lexicon/theology-terms.tsv)（68 条）与 [sermon-terms.tsv](sources/lexicon/sermon-terms.tsv)（47 条）——例如 `expiation`（除罪）vs `propitiation`（挽回祭）、`imputation`（归算）vs `infusion`（注入）、`catholic`（大公）vs 天主教、改革宗/阿民念交叉术语（`prevenient grace`、`irresistible grace`）的边界措辞是否足够忠实且不偏袒特定宗派？还缺哪些高频漏网核心词？
2. **异写四分法与高频多义称号的边界细则**：现已将原“异写一律放行”升级为四分法——仅 `ORTHOGRAPHIC`（同所指拼写异体如 `塞鲁士/古列`、`吕便/流便`）自动放行，`EDITION_BOUND`（`Syria → 亚兰/叙利亚`）、`CONTEXT_SENSE`（`LORD`、`Anointed`、`Lord of Hosts`）与 `NOT_EQUIVALENT`（`Hebron`、`Arius`）保留语境与人工边界。具体词条归类是否还有遗漏或需调整？
3. **双层语义核验与可撤销记忆的启动范围**：`kb/semantic_audit.py` 拟仅对高危段/逻辑算子段默认跑 + 普通段抽样（显式保留 `unknown → 人工`）；外置记忆 `memory.sqlite3` 拟按 `off → shadow → review → draft` 四档灰度推进。对先知话语/古籍/讲道/神学分别应从哪一档起步？
4. **四大体裁的语域与朗读验收维度**：`cuv_density`（`0.60 / 0.75 / 0.90`）已明确仅作实验性提示参数，真实评估拆为**忠实度、中文自然度、朗读可理解度**三项独立分；除这三项外，是否还需增加“属灵庄重感”或“经文呼应自然度”专项指标？
5. **圣经底本扩展优先级**：Phase 3 计划先以隔离副本方式导入本机 `kjv.gz`（形成 CUV + WEB + KJV 三底本对照）。后续是否值得进一步纳入公有领域/合法授权的 **次经底本（面向古文献）**、**和合本修订版（RCUV）/ 新译本对照** 或 **NKJV/AMPC 差异索引**？
6. **5→40 篇真实盲评的样本设计与初译模型选型**：在 Phase 5 真实四条件（A/B/C/D）盲评中，初译主力优先对比哪些组合（如 `DeepSeek-V4 Pro`、`Qwen-Max`、`Gemini 4 Hydrogen`、本地开源 `Hy-MT3` / `TranslateGemma`），以及中文盲读评分表是否还需要增设专门的“属灵庄重感 / 朗读顺畅度”子项？

**关联深度设计文档索引**：
- 顶层架构与六大公理：[_collab/ARCHITECTURE_V2.md](_collab/ARCHITECTURE_V2.md)
- 五阶段升级蓝图与 46 项工具评估：[_collab/UPGRADE_PLAN_NEXT.md](_collab/UPGRADE_PLAN_NEXT.md)
- 三方一致确认书（R01–R37 治理决议）：[_collab/TRILATERAL_CONSENSUS_V25.md](_collab/TRILATERAL_CONSENSUS_V25.md)
- 独立红队评测主报告：[_collab/deliveries/round-06-evidence/独立评测.md](_collab/deliveries/round-06-evidence/独立评测.md)
- 40 组四体裁语义挑战集：[_collab/deliveries/round-06-evidence/语义对照40组.csv](_collab/deliveries/round-06-evidence/语义对照40组.csv)
- Round 07 验收报告（最新基线）：[_collab/deliveries/round-07-review.md](_collab/deliveries/round-07-review.md)
- 下一轮（Round 08）待执行任务单草案：[_collab/HANDOFF.md](_collab/HANDOFF.md)

---

# 下篇：完整操作手册（实操与维护）

已有单篇英文稿时，先用 `packet` 查看逐段依据。需要保留初稿、终审和费用记录时，用 `pipeline` 建立独立作业。下文用一盏灯的单句例子串起网页接力、盲评、经验回流和翻译记忆导入。示例中文回复均为本地演示数据。

## 1. 运行环境与数据位置

使用 Windows PowerShell 5.1 或更新版本、Python 3.11+ 和带 FTS5 的 SQLite。核心流程只用标准库。所有命令从本目录执行，文本用 UTF-8。旧版用法保留在 [README.md](README.md)。

| 数据层 | 位置 | 保存内容 |
| --- | --- | --- |
| 正典 | `data/scripture-canon.sqlite3` | 和合本、WEB、可选 KJV、经文全文索引、正典专名、TSK 串珠。 |
| 规则 | `data/knowledge-rules.sqlite3` | 体裁、词义、句法、裁决、范例和同书用例。交付库的 translation_memory 必须为空。 |
| 运行 | 工程外的 `job.sqlite3`、`ledger.sqlite3` | 一篇一份作业库。一个预算池共用一本账。另建外部记忆库保存个人积累。 |

`bible-style.sqlite3` 是兼容旧流程和复核经文的只读依据。作业会冻结原文及知识库版本，保留原作业数据库可断点续跑。重编规则库不会改变旧作业中的简报。

| 体裁 | 适用范围 | 高危阈值 |
| --- | --- | ---: |
| prophetic | 现代先知话语、Lori、DYDI、Elijah List | 3 |
| ancient_lit | 古代文献、典外和教父著作，保留缺文、异写与官职区别 | 2 |
| sermon | 讲道、排比、呼告、释经直引 | 3 |
| theology | 神学论述与灵修，注意术语、因果及否定辖域 | 2 |

### 新建外部工作目录

在同一个 PowerShell 窗口运行以下示例。每次初始化生成新目录，便于保留已完成作业。续跑时直接把 `$work` 和 `$job` 指回原来的路径，不再执行 init。导出命令拒绝覆盖同名文件。任何命令返回非零时先查看错误，避免用残缺结果继续。

```powershell
Set-Location -LiteralPath 'D:\private\book\ebook\bible\prophet\github\book\translation-kb'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$root = 'D:\CodexProjects\translation-v2'
$work = Join-Path $root ([guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work -ErrorAction Stop | Out-Null
$source = Join-Path $work 'source.md'
$job = Join-Path $work 'job.sqlite3'
$utf8 = New-Object System.Text.UTF8Encoding($false)
[IO.File]::WriteAllText($source, 'The lantern glowed.', $utf8)
```

## 2. 离线查询与制包

```powershell
python -B cli.py canon --ref "诗篇 23:1-3"
python -B cli.py canon --tsk GEN.1.1
python -B cli.py canon --name Goshen
python -B cli.py lexicon examples/lori-133.md --profile prophetic --book lori --json
python -B cli.py triage examples/lori-133.md --book lori
python -B cli.py packet examples/lori-133.md --book lori --out "$work\lori-133.md"
python -B cli.py gate ../Daily_Words_The_Lords_Glory_with_Lori.txt ../Daily_Words_The_Lords_Glory_with_Lori_zh.txt --chapter 128 --book lori --json
```

`lexicon` 返回硬锁、语境选择和软提示。先判断所指，再采用中文。互文中的 `source_only` 提醒检查遗漏，`verse_only` 提醒不要补入作者未写之词，串珠仅供查证。异版标识并不保证 WEB 与原引文一致。

`triage` 给出每段分数与原因。标题可译，日期、纯分隔和独立出处直接保留。LOW、MED 通常先初译再做局部补丁，HIGH 直接独立精译。正文段号 `body_index` 跳过标题和出处，提交译稿与修改时始终用请求中的 `seg_no`。

`packet` 可读单篇、旧翻译包或带篇号的合订本。多篇须加 `--chapter N`。加 `--json` 可取机器可读简报。Markdown 末尾的原文快照含摘要，不要手改。长篇可加 `--max-body-words 450`，仅在自然句界切分正文，超长单句保持完整。子段独立计分，导出时恢复原段。该值不限制整批请求的总 Token 数。

`gate` 直接比对已有译文，不写入作业。加 `--strict` 后有告警或段数不齐时退出 2，输入错误退出 1。单段一条 critical、至少两条 major，或模型主动标注 `[?待审：原因]` 时进入独立精译。

## 3. 工作流 A 网页接力

本流程使用网页会员手动收发，不调用计费 API。发送前确认稿件可交给相应服务，网页端的会员额度及隐私规则由该服务管理。作业、候选文件和回复仍含正文，应保存在私有目录。

首次通过 pipeline 打开旧作业时，即使只是查看 status，也会先校验结构，在同目录创建带随机后缀的 .bak，再追加修订和尝试记录所需的表与字段。旧账本在启用新版记账时同样先备份，单独查询 status --ledger 不升级账本。请预留磁盘空间，妥善保管含原文的备份。旧作业发布前重新执行 verify --strict。

### 初译与门控

```powershell
python -B cli.py pipeline init $job $source --profile prophetic --book demo --chapter 1
python -B cli.py pipeline export-stage $job draft --out "$work\draft.md"
$request = python -B cli.py pipeline export-stage $job draft --json | ConvertFrom-Json
$draft = '{"request_id":"' + $request.request_id + '","segments":[{"seg_no":1,"zh":"灯亮了。"}]}'
[IO.File]::WriteAllText("$work\draft.json", $draft, $utf8)
python -B cli.py pipeline import-stage $job draft "$work\draft.json"
python -B cli.py pipeline gate $job
python -B cli.py pipeline status $job
```

真实使用时将 draft.md 交给网页模型，直接保存其原始 JSON 回复至 draft.json，跳过示例中生成模拟回复的三行。每个请求段只回一次，保留全部占位符，不加说明或代码围栏。

Round 07 起，纯文本提示和 JSON 信封都含完整的 request_id。网页回复必须原样回传该字段。短来源摘要仅供核对。缺号、错号、跨篇、旧阶段、旧修订和任意层级重复 JSON 键均拒收。旧导出请重新生成，不要给旧回复手工补号。同一修订已成功的请求和完全相同的回复可安全重放，改动内容须走修订流程。API 和 Mock 由发送客户端绑定请求。

### 未升格段只提交必要补丁

```powershell
python -B cli.py pipeline export-stage $job polish_patch --out "$work\patch.md"
$request = python -B cli.py pipeline export-stage $job polish_patch --json | ConvertFrom-Json
$patch = '{"request_id":"' + $request.request_id + '","patches":[{"seg_no":1,"source_span":"glowed","before_zh":"亮","after_zh":"发亮","mqm_category":"Accuracy/Mistranslation","severity":"major","reading":"灯正在发光","reason":"保留发光的动作","preserves":"主语仍是灯"}]}'
[IO.File]::WriteAllText("$work\patch.json", $patch, $utf8)
python -B cli.py pipeline import-stage $job polish_patch "$work\patch.json"
python -B cli.py pipeline status $job
```

网页模型只需返回修改过的片段。无需修改可回 `{"request_id":"原请求的完整编号","patches":[]}`。英文证据必须可定位，中文待改文本在本段只出现一次，补丁不能重叠。修改触及受保护的专名或经文回声时整批回滚。按报错修正回复再导入，已接受阶段不用重做。

### 终检与导出

若 status 的 `pending.high_rewrite` 为空，灯的示例可直接终检。若有段号，先按下方独立精译步骤处理。

```powershell
python -B cli.py pipeline verify $job --strict
if ($LASTEXITCODE -ne 0) { throw '未通过终检' }
python -B cli.py pipeline export $job --out "$work\final.md"
python -B cli.py pipeline export $job --json --out "$work\final.json"
Get-Content -Encoding UTF8 -LiteralPath "$work\final.md"
```

预期得到「灯发亮了。」。终检仍有 critical、模型待审标记或未决升格段时，状态为 needs_review，默认阻断定稿、TMX 和范例提炼。已解决的初译告警不再阻断。仅为人工复核可加 `--allow-warnings` 导出待审稿。它不会填补未完成段落。JSON 结果另列说明、分段、告警、计费和估算的旗舰输出节省率，估算值可能为负。

### 按段修订与复验

自动化始终使用 pipeline verify --strict。可导出时退出 0，终检后仍待审时退出 2。省略严格参数时，终检正常完成即退出 0。执行错误另报 1。待审副本顶部带警示，禁止直接发布。以下可在灯的示例上继续运行。

```powershell
python -B cli.py pipeline reopen $job --segs 1 --reason "据原文复核动词" --reviewer "editor"
[IO.File]::WriteAllText("$work\seg1.txt", '灯发着光。', $utf8)
python -B cli.py pipeline resolve $job --seg 1 --file "$work\seg1.txt" --reason "保留发光动作" --reviewer "editor"
python -B cli.py pipeline verify $job --strict
if ($LASTEXITCODE -ne 0) { throw '修订稿未通过终检' }
python -B cli.py pipeline export $job --out "$work\revised.md"
```

可一次重开多段，如 --segs 1 3，然后逐段提交 UTF-8 非空单段译文，保留原文中的受保护字面量。重开会使旧验证和旧请求失效。每次重开和修正都追加历史，全部解决后仍须重新终检。

### 高危段和升格段

下面另建一篇只有高危段的示例。其初译队列为空，直接执行 gate。真实任务若两条终审路线均存在，先导入 polish_patch，再导出 high_rewrite，便于引用相邻定稿。独立精译只提供原文、同体裁范例、段落依据及已定邻句，禁止手动拼入待重写段的初稿。

```powershell
$high = Join-Path $work 'high.sqlite3'
$highSource = Join-Path $work 'high.md'
[IO.File]::WriteAllText($highSource, 'If you ask, I never said “Go”.', $utf8)
python -B cli.py pipeline init $high $highSource --profile prophetic
python -B cli.py pipeline gate $high
python -B cli.py pipeline export-stage $high high_rewrite --out "$work\rewrite.md"
$request = python -B cli.py pipeline export-stage $high high_rewrite --json | ConvertFrom-Json
$reply = '{"request_id":"' + $request.request_id + '","segments":[{"seg_no":1,"zh":"你若问我，我从没说过“去吧”。","notes":""}]}'
[IO.File]::WriteAllText("$work\rewrite.json", $reply, $utf8)
python -B cli.py pipeline import-stage $high high_rewrite "$work\rewrite.json"
python -B cli.py pipeline verify $high --strict
if ($LASTEXITCODE -ne 0) { throw '未通过终检' }
python -B cli.py pipeline export $high
```

## 4. 工作流 B 受控 API

### 默认先预览

```powershell
$apiJob = Join-Path $work 'api-demo.sqlite3'
$models = Join-Path $work 'models.toml'
$routes = Join-Path $work 'routing.toml'
$ledger = Join-Path $work 'ledger.sqlite3'
Copy-Item -LiteralPath config\models.example.toml -Destination $models
Copy-Item -LiteralPath config\routing.example.toml -Destination $routes
python -B cli.py pipeline init $apiJob $source --profile prophetic --book demo
python -B cli.py pipeline run $apiJob --models $models --routing $routes --ledger $ledger --dry-run
```

干跑只展示已遮蔽网址、邮箱和经节的当前请求，不联网、不开销额度，也不能证明端点、价格、余额或密钥有效。预览仍含原文。

- 两个配置文件放在同一外部目录，分别命名为 models.toml 和 routing.toml。模板中的模型名、计价和预算仅为示例。按实际可用能力修改每一条路由的首选模型，程序不会自动轮询备用模型。
- 按 `providers` 中的 `api_key_env` 和 `base_url_env` 设置当前进程的环境变量，值从本机凭证管理流程注入。只在文件中记录变量名。不要把密钥写入命令行、JSON 或仓库。外部端点必须使用 HTTPS，仅允许本机 127.0.0.1 或 localhost 使用 HTTP。禁用重定向和系统代理继承。
- 对每个会被调用的模型配置输入、输出和最大输出 Token。价格单位为每百万 Token 的整数微元，1 元为 1,000,000 微元。缓存读取、缓存写入省略时各自使用普通输入价。以下数值只演示 1.25 倍写入计价，填写到相应模型小节，避免重复键。

```toml
input_microyuan_per_1m = 1000000
cached_input_microyuan_per_1m = 500000
cache_write_input_microyuan_per_1m = 1250000
output_microyuan_per_1m = 2000000
max_output_tokens = 4096
```

若对应体裁的 optional_logic_audit 非空，当前版本拒绝运行，因为该步骤尚未实现（规划于 Phase 2 / Round 08 启用）。请等待功能上线，或在确认该作业无需逻辑审校后将外部路由的该项设为空数组。供应商 free_tier_guard 为 true 时，因无法核验免费余量，禁止实盘。可在外部 models.toml 的供应商小节设 mask_phone_numbers = true，额外遮蔽带国际码或区号的明确电话格式。仍应人工检查预览。

在 routing.toml 的 budget 中核准 `default_run_cap_microyuan`。同一 ledger 的上限必须一致。预留以输入、缓存读取、缓存写入三者最高单价和输出上界锁定额度。实扣把普通输入、缓存读取、缓存创建和输出分别计价，合计后向上取整到微元。Anthropic 若不同缓存期限价格不同，为所选模型配置相应费率。

### 仅在明确批准实际费用后运行

下一段会向已配置服务发送内容并可能计费。本轮仅用回环假服务验证。先用 1 篇走完再考虑批量运行。用下面的参数数组保存同一组连接与预算选项，逐阶段核对状态。每个待译文件使用独立 job，整批共用同一个 ledger。切勿通过更换账本绕过上限。

```powershell
$liveArgs = @('--models', $models, '--routing', $routes, '--ledger', $ledger, '--live', '--confirm-live-budget', '--audit-dir', "$work\audit")
$approved = Read-Host '输入已核准的初译预览 request_id'
if ($approved -cnotmatch '^[0-9a-f]{64}$') { throw '须提供完整请求号' }
python -B cli.py pipeline run $apiJob @liveArgs --approved-request-id $approved
if ($LASTEXITCODE -ne 0) { throw '初译未完成，请先对账' }
python -B cli.py pipeline gate $apiJob
if ($LASTEXITCODE -ne 0) { throw '门控失败，请核查作业' }
python -B cli.py pipeline run $apiJob --models $models --routing $routes --ledger $ledger --dry-run
```

检查预览后按原预算继续。建议每次实盘都用 --approved-request-id 指定刚核准的完整预览号，失配会拒发。混合阶段首次只发补丁，补丁落库后邻段上下文可能改变。此时必须再次用上一条 --dry-run 命令预览独立精译并指定新号。每个待发阶段单独执行下一段。

```powershell
$approved = Read-Host '输入已核准的当前终审阶段预览 request_id'
if ($approved -cnotmatch '^[0-9a-f]{64}$') { throw '须提供完整请求号' }
python -B cli.py pipeline run $apiJob @liveArgs --approved-request-id $approved
if ($LASTEXITCODE -ne 0) { throw '终审未完成，请先对账' }
python -B cli.py pipeline status $apiJob --ledger $ledger
```

确认全部阶段已完成后再终检。

```powershell
python -B cli.py pipeline verify $apiJob --strict
if ($LASTEXITCODE -ne 0) { throw '未通过终检' }
python -B cli.py pipeline export $apiJob --out "$work\api-final.md"
```

遇到 429 等待冷却再显式重试。401/403 会封锁对应模型，应先查授权。超时、跳转或用量不明会保留预留。按 ledger 的 usage.id 与 costs.usage_id 核对预留、实扣和厂商记录，不要盲目重发。计费确认后即使译文 JSON 无效也会记账。审计文件只含票号、状态、字节数和摘要。同批未决会阻断重发，须先人工对账。旧账本的 actual_cache_write_tokens 留空表示未知，新结算单独记录写入量。

status 不带 --ledger 时，billing_scope 为 accepted_stages_only，仅统计已验收阶段。指定原始账本后按作业核对四项微元金额。

| 字段 | 含义 |
| --- | --- |
| accepted_cost_microyuan | 成功验收 |
| failed_settled_cost_microyuan | 已扣款但未验收 |
| pending_reserved_microyuan | 未决占用 |
| total_ledger_settled_microyuan | 已结算合计，等于前两项之和 |

## 5. 盲评与本地语义评分

### 先读中文，再核对英文

完成第 3 节的灯例后，可运行以下单题演练。样本和各系统输出可用 JSON 数组或 JSONL。真实评测应分体裁选择未参与规则和范例编写的独立样本，给每篇相同的两个或三个系统。不要把演练结果当作质量或费用结论。

```powershell
$blind = Join-Path $work 'blind'
$samples = Join-Path $work 'samples.jsonl'
$outputs = Join-Path $work 'outputs.jsonl'
[IO.File]::WriteAllText($samples, '{"sample_id":"s1","profile":"prophetic","book":"demo","source_en":"The lantern glowed."}', $utf8)
$lines = @(
    '{"sample_id":"s1","system":"direct_flagship","zh":"灯亮了。"}'
    '{"sample_id":"s1","system":"hybrid","job_db":"job.sqlite3"}'
)
[IO.File]::WriteAllLines($outputs, $lines, $utf8)
python -B -m eval.benchmark blind $samples $outputs --seed 17 --out $blind
```

给评阅者的文件只有 `blind_review_sheet.md`。将 `blind_key.json` 单独保管。把题本末尾的 JSON 模板另存为 `$blind\ratings.json`，去掉代码围栏。每题每个候选的 rank 从 1 开始，相同名次表示平手。逐项填写严重语义错误、术语错误、翻译腔、有益及有害改动数。没有共同底稿时后两项填 0。完成后再揭盲。

```powershell
python -B -m eval.benchmark score "$blind\blind_key.json" "$blind\ratings.json" --out $blind
```

查看 `score_report.md` 与 `score_report.json`。先核严重语义错，再看胜平负、净改善、成本和旗舰输出节省率。严重错误多于基线的系统不能进入前沿。可在 zh 候选记录中增加 log 路径，指向逐阶段用量记录，或直接使用终检过的 job_db。路径相对输出清单解析。缺少用量时会标注估算，缺少成本或旗舰占比依据时该指标留空。

### 可选 ONNX 检查

仅在本机已具备 tokenizers、numpy、onnxruntime 时使用。可信本地模型目录须有 tokenizer.json 和 model.onnx 或 model_qint8_avx512_vnni.onnx。下面以 0.65 为例。低于阈值产生一条 major，需结合其他告警决定升格。若要让评分参与作业分流，在首次 gate 时带参数，已经保存的门控结果不会重复计算。

```powershell
$qe = Read-Host '本地模型目录'
python -B cli.py gate $source "$work\final.md" --qe-model-dir $qe --qe-threshold 0.65 --json
```

在作业中使用 `python -B cli.py pipeline gate $job --qe-model-dir $qe --qe-threshold 0.65`。未指定目录时不加载插件。缺少依赖时删去两个可选参数仍可运行确定性检查。

## 6. 经验回流

### 采集和检查

```powershell
$reviews = Join-Path $work 'reviews'
python -B cli.py flywheel harvest $job --out-dir $reviews --min-freq 1
$candidates = Join-Path $reviews 'flywheel-candidates.json'
python -B cli.py flywheel check $candidates
python -B cli.py flywheel check $candidates --json
```

对照 `flywheel-review.md` 阅读英文、原译、终稿、理由和作品范围。采集只取已接受且未标记导出的补丁。跨篇重复术语可成为 lexicon 候选，同类语域改动可成为 qa_pattern，其余保留为局部裁决。终检 critical 为 0 且有 major 或 critical 改动的段落，可另提为 exemplar。独立精译没有补丁记录时不会凭空生成经验。

- 多篇采集可将多个作业路径写在 harvest 后，`--min-freq 2` 过滤单次出现的候选。
- 默认不改作业库。仅在需要锁定采集进度时，另选空输出目录并加 `--mark-exported`。候选文件写入成功后才标记本次实际收录的补丁。
- READY_FOR_REVIEW 表示可审。CONFLICT_REVIEW 表示触发与已有词条重叠，须先判断是否为同义异写。BLOCKED_REGRESSION 禁止晋升。惩罚类正则命中任一黄金译文即阻断。
- 只允许把已审核的 decision 与 exemplar 追加到外部副本。lexicon 和 qa_pattern 需另行编辑审定。真实作业要另存候选 JSON，在明确批准的条目中把 approved 改为布尔值 true，按 `--ids` 点选。字符串 "true" 不算批准。不要修改证据或样本来强行过检。

### 用灯例验证外部副本

以下演示仅用于前面的两条合成候选。预览不写盘，显式 `--apply` 时先在隔离目录合成并通过全库内存编译。预期副本中裁决为 33 条、范例为 30 条。示例目录已存在时换新工作目录，不要覆盖原来的审核材料。

```powershell
$copy = Join-Path $work 'sources'
Copy-Item -LiteralPath .\sources -Destination $copy -Recurse
$reviewed = Join-Path $reviews 'approved-demo.json'
$demo = Get-Content -Raw -Encoding UTF8 -LiteralPath $candidates | ConvertFrom-Json
if ($demo.candidates.Count -ne 2 -or $demo.candidates[0].samples[0].raw_en -ne 'The lantern glowed.') {
    throw '这段演示只适用于上面的单句样例'
}
$demo.candidates[0].approved = $true
$demo.candidates[1].approved = $true
[IO.File]::WriteAllText($reviewed, ($demo | ConvertTo-Json -Depth 20), $utf8)
python -B cli.py flywheel promote $reviewed --sources-dir $copy
python -B cli.py flywheel promote $reviewed --sources-dir $copy --apply
python -B -m maintenance.build_knowledge --sources $copy --output "$work\trial.sqlite3"
python -B -m maintenance.build_knowledge --sources $copy --output "$work\trial.sqlite3" --check
```

指定单项时，可在 promote 后追加 `--ids 候选ID`，并使用 `--decisions-tsv` 或 `--exemplars-tsv` 指向明确的外部 TSV。不要指向仓库底稿、指南或 seed-exemplars.tsv。预览与应用都先做冲突检查。常规写入异常会尝试回滚，多个文件或多个数据库之间没有断电时的全局事务保证，正式操作前保留独立副本。

## 7. CAT 交换

TBX-Basic 用于传递术语、译名、异写和适用边界。TMX 1.4b 用于传递英中段落。先完成第 3 节再运行下列演示，记忆库副本路径须尚未存在。

```powershell
$terms = Join-Path $work 'terms.tbx'
$tmx = Join-Path $work 'translations.tmx'
$memory = Join-Path $work 'memory.sqlite3'
python -B cli.py cat export-tbx --out $terms --profile all --include-canon-names
python -B cli.py cat export-tmx --out $tmx --job $job --include-exemplars
if (Test-Path -LiteralPath $memory) { throw '记忆库已存在，停止复制' }
Copy-Item -LiteralPath data\knowledge-rules.sqlite3 -Destination $memory
python -B cli.py cat import-tmx $tmx $memory --profile prophetic --book demo --verified-by demo
python -B cli.py cat import-tmx $tmx $memory --profile prophetic --book demo --verified-by demo
```

- 全体裁 TBX 包含 1,496 条规则词条，加正典后共 2,548 条。指定单一体裁时包括通用词和该体裁专有词。英文触发与中文主译、可接受异写分别导出。
- 灯例加 29 条范例导出 30 个翻译单元。首次导入 inserted 为 30，再导入 skipped 为 30。分类属性存在时以文件中的体裁与书名为准。`--profile`、`--book` 提供缺省值。
- TMX 只取终检通过的作业，跳过分隔线和元信息，长段合回英中自然段。普通待审稿需显式 `--allow-warnings`。含模型未决标记的稿件请先修订并重新终检。去重键由体裁和归一化英文生成，同一体裁跨书去重，冲突时先到者保留。导出顺序为作业、已有记忆、可选范例。查看 duplicates、conflicts 和 invalid 再决定是否继续。
- 导入前拒绝含 DOCTYPE 或 ENTITY 的 XML。只接收纯文本英中句对，含内联标签的单元计为无效。请先在目标 CAT 软件用小样本试导入并核对术语属性。
- 个人记忆库必须与交付规则库分开。下一次只运行 import-tmx，不再复制。构建器会拒绝替换已有翻译记忆的库。CLI 导出默认读取交付库。如需把个人记忆再次导出，可用下列 Python 接口。

```powershell
python -B -c "import sys; from pathlib import Path; from kb.cat_exchange import export_tmx; print(export_tmx(Path(sys.argv[2]), kb_db=Path(sys.argv[1])))" $memory "$work\memory-export.tmx"
```

## 8. 跨项目接入

保留现有项目的输入、重试、发布和版本管理方式。通过只读提取单篇英文，在外部目录制包，终审后先保存为新文件，人工核对再决定是否接回原项目。用下列命令验证体裁选择。实际使用时将 `$source` 改为独立英文稿绝对路径，每项使用新输出路径。

```powershell
python -B cli.py packet $source --profile prophetic --book elijahlist --max-body-words 450 --out "$work\elijah.md"
python -B cli.py packet $source --profile ancient_lit --book patristics --max-body-words 450 --out "$work\ancient.md"
python -B cli.py packet $source --profile sermon --book sermons --max-body-words 350 --out "$work\sermon.md"
python -B cli.py packet $source --profile theology --book doctrine --max-body-words 400 --out "$work\theology.md"
```

| 项目 | 原文准备与接回方式 | 外部目录示例 |
| --- | --- | --- |
| task/translations/elijahlist/ | 按原文章 ID 取英文正文及经节，署名和刊期另存。用 prophetic，450 词起步。保留原项目审校及额度逻辑，v2 完成后按原 ID 对读，不写现有任务账本。 | `D:\CodexProjects\translation-v2\elijahlist\article-id\job.sqlite3` |
| christian-text-translations/ | 按底本、卷、章提取，保留缺文、页码和校勘标记。用 ancient_lit，450 词起步。核对官职和同名人物后再回贴。 | `D:\CodexProjects\translation-v2\patristics\work-chapter\job.sqlite3` |
| 讲道集 | 一篇讲章一份作业。用 sermon，350 词起步。保留呼告和重复，复查长段拆分后的排比节奏及原引译本。 | `D:\CodexProjects\translation-v2\sermons\sermon-id\job.sqlite3` |
| 神学著作 | 按章节划分，用 theology，400 词起步。人工核对否定辖域、教义术语与脚注。 | `D:\CodexProjects\translation-v2\theology\book-chapter\job.sqlite3` |

预算池可放在 `D:\CodexProjects\translation-v2\budgets\batch-id\ledger.sqlite3`。同一批使用相同绝对路径。需要在现有 Python 程序内只做分析时，从本目录导入 `kb.packet.build_packet(source, profile=..., book=..., max_body_words=...)`。需要保留历史时用 `kb.pipeline.init_job(job_path, source, profile=..., book=..., max_body_words=...)`。两者接收英文字符串，job_path 必须在工程外。无需改动各项目源文件。

## 9. 检查与底本维护

每日发布前、改动后从本目录运行一键总检。它核对兼容库摘要、正典库和 FTS5、规则库全部底稿、配置与风格指南，再发现并运行全量测试。需要本机 127.0.0.1 回环权限和 D 盘临时目录，不需要真实凭证。发生失败、错误、跳过或未发现测试时均返回非零。机器可读结果可加 `--json`。

```powershell
python -B -m maintenance.validate_v2
```

定位问题时分别执行以下检查。规则库与底稿不一致时先核对变动来源，避免直接覆盖积累了记忆的个人数据库。

```powershell
python -B -m maintenance.build_knowledge --check
python -B -m maintenance.validate
python -B -m unittest discover -s maintenance/tests -p "test_*.py" -v
```

### 可选 KJV 底本

仅用持有可信独立 SHA-256 的本地归档。默认库继续保留 WEB、和合本与 TSK。第一条导入命令只生成 KJV 试验库，第二条独立构建带 KJV 的完整正典副本。两者都不覆盖交付库。

```powershell
$kjv = Read-Host '可信 KJV.json 的绝对路径'
$sha = Read-Host '已独立核准的 SHA-256'
$pin = (Split-Path -Leaf $kjv) + '=' + $sha
python -B -m maintenance.import_kjv $kjv "$work\kjv-only.sqlite3" --sha256 $pin
python -B -m maintenance.build_canon --out "$work\canon-with-kjv.sqlite3" --kjv $kjv --kjv-sha256 $pin
```

使用 eBible 时，把 engkjv_vpl.zip 和 engkjv_usfm.zip 放在同一目录，以目录作为输入，并分别重复传入两个 `--sha256 文件名=摘要` 或两个 `--kjv-sha256 文件名=摘要`。节界冲突时停止并核对版本，切勿跳过校验。可通过 build_packet 的 canon_db 参数选择外部完整副本。此处命令已用合成全卷离线数据验证，真实归档、真实服务和第三方 CAT 客户端须各自核验。
