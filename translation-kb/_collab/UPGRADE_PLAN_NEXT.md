# Translation KB 下一阶段升级规划（v2.5 → v3.0 Upgrade Blueprint）

- **制定方**：Antigravity（Architect）
- **制定时间**：2026-12-21（UTC+8）
- **规划依据**：[ARCHITECTURE_V2.md](ARCHITECTURE_V2.md) · [Round 05 结项验收](deliveries/round-05-review.md) · [Round 06 独立评测](deliveries/round-06-evidence/独立评测.md) · [R01–R35 逐项复核表](deliveries/round-06-review-matrix.md)
- **当前状态**：**`Round 07 ACCEPTED — Round 08（Phase 2）正式启动`**（三方一致确认书见 [TRILATERAL_CONSENSUS_V25.md](TRILATERAL_CONSENSUS_V25.md)；Round 07 验收见 [round-07-review.md](deliveries/round-07-review.md)；基线锚点 `D:\AntigravityProjects\translation-kb-anchors\round05-baseline-20261221` 完好）

---

## 一、战略定位与核心原则

Codex 的独立评测精准指出了 v2 的真实水位：当前处于 **Level 3（单人有人监督的可审计工作流）**，尚未达到 **Level 4（经实证验证、可放心交付、账实相符的领域生产系统）**。

下一阶段升级（v2.5 → v3.0）确立 **五条不可动摇的架构铁律**：
1. **核心零臃肿铁律**：核心引擎始终坚守 **Python 3.11+ 标准库 + SQLite FTS5**；所有外部 NLP/向量/推理/CAT 工具一律通过只读侧车（Sidecar）或可选插件隔离，绝不污染核心交付链路。
2. **先堵放行漏洞，再谈增效扩模型**：严守“交付安全 → 实体与语义保真 → 检索与提示瘦身 → 科学盲评 → 实证调优”的顺序；在没有证明“不放行错稿”前，绝不堆叠更多模型或复杂多智能体。
3. **规则与模型各司其职**：确定性规则负责 100% 精准拦截机械/结构/书卷/标记/账务错误；深层语义关系（施受角色、否定辖域、条件方向、神学归属）不靠脆弱正则硬凑，而是升级为**“源文逻辑触发清单 + 独立双盲结构化事实核验（`kb/semantic_audit.py`）”**。
4. **账实相符，证据先行**：绝不把离线代理估算、模拟账单或 29 条范例自检当成真实节费或译质胜率；一切经济性与质量结论必须以**独立隔离留出集 + 真实双评者盲评 + 全尝试账本实扣**为唯一裁判。
5. **向下兼容与可回滚**：继续保持 `bible-style.sqlite3` 零改动，保持旧 CLI 子命令签名向后兼容；每个里程碑均可独立验收、独立回滚。

---

## 二、五大路线图与五阶段里程碑（映射 R01–R35）

| 阶段 | 对应路线 | 预计轮次与工期 | 覆盖复核项 | 核心目标（从现状到升级态） |
| :-: | --- | --- | --- | --- |
| **Phase 1** | **路线 A：10 项发布保护与账务加固 + 公共经文解析前置** | **Round 07**（分 4 包独立验收，约 2–3 天估计） | `R01, R02, R03, R04, R05, R07, R08, R09, R22, R33` + **前置 `R14` 公共解析** | 彻底清零 10 项交付安全与账务隐患（跨篇串稿、未决外流、经卷互换、死局状态、假安全开关、账实错位与写锁 I/O）；前置统一 66 卷中文简称、CJK 左词界、`N章/篇M节` 与译本标签解析。 |
| **Phase 2** | **路线 B：实体消歧、语义核验与体裁深度** | **Round 08**（约 3–4 天估计） | `R06, R14（旧稿诊断）, R15, R16, R17, R21, R29, R35` + `R36`（篇内/跨章接口） | 消除 28/132 枚短专名大写地雷、现代同名误锁、可互换合法异写误杀与泛动词软提示污染；上线双层语义核验协议与神学/讲道专属词表。 |
| **Phase 3** | **路线 C：检索增强、路由解耦与上下文瘦身** | **Round 09**（约 2–3 天估计） | `R12, R13, R18, R19, R20, R30, R32` + `R36, R37` | 激活 `quotes_fts`（严守 8 词步长 1 + 2–7 词整节）补齐召回；分离长度与语义风险；Tier 1 严格 9 字段无损压缩（实测 -50%～52%）；分批断点与只读同书记忆/跨章连续性（以双键契约为前置）。 |
| **Phase 4** | **路线 D：科学盲评、飞轮闭环与记忆精化** | **Round 10**（约 2–3 天估计） | `R10, R11, R23, R24, R28（工具层）, R31, R34` | 根治评测泄漏与统计失真；实现两阶段封存盲评；升级飞轮冲突图与 HIGH 段采集；区分 `LORD`/`lord` 精确记忆主键。 |
| **Phase 5** | **路线 E：真实实证、可选工具与出版往返** | **Owner 授权实验**（1–2 周） | `R25, R26, R27, R28（真人双评）, R37` + 5 篇预试 / 40 篇盲测 | Git 恢复锚点；5 篇真实模型预试 → 40 篇四条件（A/B/C/D）双评者盲评；OmegaT + Okapi + EPUBCheck 跨软件验收；按需校准本地 QE 与隔离验证 KJV。 |

---

## 三、分阶段详细技术设计、验收标准与回滚策略

### Phase 1（Round 07）：发布保护、状态闭环与账务真相（Track A · 全部 P0 清零）

#### 任务分解
- **`U1.1`（R01）网页交接强绑定与防重键**：
  - `kb/packet.py` / `kb/pipeline.py`：先对不含自身 ID 的规范化请求对象（含 `job_id`、`stage`、`batch_id`、`revision_id`、`seg_nos`、完整 `source_sha256` 与提示版本）计算摘要得出 `request_id`，再注入导出信封（避免循环哈希），短摘要仅作人类展示。
  - `cli.py:177` 网页回复解析升级为拒绝重复 JSON 键；`pipeline._commit` 移除缺省回退，缺号、错号、跨篇号、旧阶段号一律拒收；完全一致重放按原请求记录校验幂等（不只按 `stage` 取首条）。API 模式由可信客户端绑定实际响应，不依赖模型自报作为唯一依据。
- **`U1.2`（R02, R07）终检放行门禁与按段修订闭环**：
  - `kb/pipeline.py`：统一正文导出、TMX 与飞轮的准入判断——终检存在任何 `critical > 0`、`MODEL_UNCERTAINTY_FLAG` 或未决 `escalate_seg_nos` 时均置 `status='needs_review'`（已解决的初译告警不永久阻塞），硬阻断默认 `export_final`、`cat_exchange.export_tmx` 及 `flywheel` 范例提炼，仅允许带明确审阅标识的 `--allow-warnings` 待审副本。
  - 新增 `cli.py pipeline verify --strict`（非 `ready_to_export` 返回退出码 `2`）。
  - 新增 `segment_revisions` 追加式历史表（对旧作业库采用先备份、版本化只增表/列/索引迁移），提供 `pipeline reopen` 与 `pipeline resolve` 按段更正（记录修订号、审核人、理由与新旧版本），修订后自动作废旧 `gate/verify` 缓存及受影响的邻段请求，强制重验通过后方可发布。
- **`U1.3`（R03, R04, R05 + 前置 R14 公共经文解析底座）经卷身份、结构与校勘守恒**：
  - `kb/segmenter.py`（公共底座前置，避免 Round 07→08 返工）：修复中文前缀左词界缺陷（解决 `"请读约翰一书1:5"` 返回 `[]`）；新增经审定的 66 卷中文标准简称表（单字简称仅紧接合法章节目触发，且对 `"约 1:05 到场"` 等弱证据时间表达报歧义不硬判经卷）；支持中文 `N章/篇M[—–-]K节`、多节、`原文未标版本`、`Lori 139` 全角分号及 3 种中文译本顺序变体（纯出处规则对齐实证达 **119/125**）；明确区分内部卷码（`JOH/1JO`）与标准 USFM（`JHN/1JN`）映射表。
  - `kb/qa_gate.py`（经卷身份）：基于升级后的公共解析器提取英中经文坐标，归一化到统一卷码与 `(ch, lo, hi)` 序列比对，识别 `John 1:5` vs `约翰一书 1:5` 报 `SCRIPTURE_BOOK_MISMATCH (critical)`，同时兼容中文全称与标准简称。
  - `kb/qa_gate.py`（校勘与短文）：按类型/位置/所包内容分型核验校勘记号（`[...]`、`〔...〕`、`<...>`、`[lacuna]`、`[…]`、`†…†` 等），与脚注 `[1]`、Markdown 链接、HTML/数学符号及工具 `[?待审：...]` 严格分型（不靠简单括号计数）；隔离网址/编号/链接/版本后检测整段照抄英文（防大小写、弯引号与空白绕过），并按体裁+角色+确切短语配置短外文白名单。
  - `kb/pipeline.py:gate_document`（结构守恒）：分别核对 `heading` 数量与非空、`citation` 规范化经文坐标序列，区分引文、作者按语、版本不明与译者推定；删除/增改标题或独立出处均报 `STRUCTURE_MISMATCH (critical)` 且 `--strict` 退出 `2`。
- **`U1.4`（R08, R09, R22, R33）计费真相、未实现开关熔断与短事务状态机**：
  - `kb/transport.py` / `kb/pipeline.py`：
    - `provider.free_tier_guard == True` 且无可核验免费额度验证器时 **fail-closed 拒发**；未支持的必选审校阶段（如实装前的非空 `optional_logic_audit`）显式报错拒发；
    - 拆分 `allow_live` 的 SQLite 写锁周期：**短事务 1（检查同批无未决预留 → 冻结脱敏载荷、模型、端点、预算与费率版本 → 写唯一尝试号 `attempt`）→ 释放锁执行 HTTP `send_stage` → 短事务 2（核验并入库）**；同批未决票绝不因超时静默重发；
    - 混合阶段在补丁完成后重做预览，`--live` 支持 `--approved-request-id HASH` 强制校验批准摘要与实发一致；
    - 可选隐私脱敏策略：按项目策略屏蔽明确格式电话号码（不误伤经节与年份）。
  - `kb/ledger.py`：`usage` 表增补 `actual_cache_write_tokens`（旧记录置 `NULL` 表示未知）、`request_id`、`attempt_id`（先备份+版本化只增表/列/索引迁移）；`pipeline status --ledger PATH` 并列拆分输出“成功验收成本 / 失败已扣成本 / 未决预留额度”（将 `mock_billing` 的 2,470 微元清晰拆为成功 1,235 + 失败已扣 1,235）。

#### 验收标准与回滚
- **硬验收**：保持 `round-06-evidence/` 原快照只读不动，另建修复后回归套件覆盖全部 7 项 `runtime_probe` 失效方式清零 + `S01/A01` + 66 卷中文简称/CJK 前缀/单字时间歧义/短外文/日期异常双向正反例 + 既有测试更新为回传真实 `request_id` 并补无号必拒断言 + 本地 127.0.0.1 回环测短事务、未决预留、并发竞争与 2,470 微元分拆对账；`validate_v2` 100% 全绿。
- **失败退出与回滚**：旧作业库与账本采用**只增表、列及索引（先备份、版本化迁移、核对历史行数与金额）**；回滚时须先停发并核对新票，绝不用旧账本覆盖已发生费用；旧作业回滚后仅可只读查看，不恢复缺号放行。

---

### Phase 2（Round 08）：实体消歧、语义核验协议与四体裁深度（Track B）

#### 任务分解
- **`U2.1`（R06, R15, R35）实体消歧三步法、合法异写通行与软提示净化**：
  - `kb/lexicon.py`：
    1. 修复 28 个短专名（≤4 字母如 `Ai/Ar/Ur/Dan/Job`）的无条件全大写扩展：仅当 `len(phrase) >= 5` 或当前子句整体处于全大写强调态时才匹配全大写；
    2. 扫描前先用 `segmenter.references()` 遮蔽**行内经文引用跨度**（根治 `Read Romans 5:1.`、`Read John 3:16.`）；
    3. 增加篇级实体记忆：同一篇内首次出现 `Elon Musk` / `Kim Clement`（当代姓氏或现代称谓）后，后续单独出现的 `Elon` / `Clement` 自动继承当代实体标签并降级为非锁定提示，不回退圣经人名；
    4. 修复 `Mark` 排除规则：区分祈使宾语（`Mark the day/date/word`）与人物同位语（`Mark the evangelist/apostle/disciple`）；
    5. 净化 `SOFT_HINT`：带正面 `cue` 约束且为泛义单动词/单名词的词条（如 `sense-108` 的 `bless`），无 `cue` 命中时直接抑制，杜绝“祝你蒙福”弹出“咒诅你们的”。
  - `sources/lexicon/canon-proper-names.tsv` + `kb/qa_gate.py` + `kb/pipeline.py`：
    1. 审定高频误锁组（`Anointed`、`LORD`、`Lord of Hosts`、`Elon`、`Clement`），将高多义称号类条目统一标为 `CONTEXT_CHOICE` 并补齐合理异写集；
    2. `pipeline._check`、`pipeline._patch` 与 `qa_gate` 全链路升级为接受 **`allowed_forms = {preferred_zh} | set(variants_zh)`**，彻底解决 `Cyrus→古列`、`Syria→叙利亚`、`Anointed→我受膏的人` 合法异写被误拒问题。
- **`U2.2`（R14）统一结构段账与中文出处规范化**：
  - `kb/segmenter.py` 扩展可逆中文译本标签识别（含 `扩充本经典版（AMPC）`、`AMPC（经典版扩充本）`、`NKJV（新英王钦定本）` 等常见变体）与异常残缺日期（如 `-17-26`）预警诊断；
  - 在 `gate_document` 增加独立出处坐标序列与首尾结构校验，实测复验 Lori `63, 76, 90, 128` 及未见样本，确保不再出现 `Lori 090` 式双错互抵。
- **`U2.3`（R16, R17）双层语义核验协议（正式激活 `optional_logic_audit`）**：
  - **Layer 1（确定性减误报 + 高危算子清单）**：
    - `config/qa_patterns.toml` & `kb/qa_gate.py`：新增固定否定意译结构识别（`not ... until` 配 `直到……才`、`none but / nothing but` 配 `只有/唯有/除……外`、`fail to` 配 `未能` 等），消除 `P08`/`S08` 忠实意译误拒；
    - `kb/triage.py`：识别高危逻辑算子（部分否定 `not every/not all`、必要条件 `only if`、嵌套引语否定、关系从句施受反转、对比定义 `distinguishes X from Y`、`objection assumes`），不仅提升风险分，而且在段落简报生成**结构化核查问题列表 `verification_questions`** 供终审阶段逐项回答。
  - **Layer 2（独立双盲结构化事实核验 `kb/semantic_audit.py`）**：
    - 吸收并产品化仓库既有 `research/meaning.py` 架构：定义标准事实槽 Schema（`clause, speaker, agent, patient, polarity, scope_order, condition_direction, quantity_bindings, attribution`）；
    - 作为正式第 4 可选模型阶段 `logic_audit` 接入 `pipeline.py`（对应 `routing.toml` 中的 `optional_logic_audit`）：**先仅凭英文抽源文事实表，再独立仅凭中文抽译文事实表**（禁止后者看前者或照抄判断），最后由纯 Python 确定性差分器输出带原文跨度定位的冲突清单！支持网页接力 `export-stage logic_audit / import-stage logic_audit` 与离线 Mock 完整回归。
- **`U2.4`（R21, R29）四体裁专属术语资产与配置真落地**：
  - 架构师亲自审定并新增首批核心 `sources/lexicon/theology-terms.tsv`（约 60–100 条核心教义与护教互斥术语，如 `justification/sanctification/propitiation/expiation/imputation/hypostasis/essence/grace/merit`）与 `sources/lexicon/sermon-terms.tsv`（约 40–60 条讲道高频呼告、修辞复沓与讲台惯用语），`build_knowledge.py` 纳入统一编译；
  - 让 `config/profiles/*.toml` 中全部参数真正驱动运行时行为：`cuv_density` 写入动态风格控制提示、`allow_typo_fix=false`（古籍/神学）在补丁校验层禁止无底本依据的纠错、按体裁差异化配置 `length_ratio` 与 `qa_exempt_terms`。

#### 验收标准与回滚
- **硬验收**：`AI/AR/UR/DAN/JOB`、`Kim Clement`、`Elon Musk → Elon`、`Read Romans 5:1.`、`Mark the evangelist`、`May the LORD bless you.`、`Cyrus→古列`、`P08/S08` 双向正反例 100% 通过；Lori 对齐率显著提升且 `Lori 090` 准确暴露日期差异；40 组语义挑战在开启 `semantic_audit`（离线合成独立提取器回放）时高危逻辑错误可被定位，且忠实意译 0 误拦；4 个体裁 `lexicon_entry` 均非零且配置项 0 死字段。

---

### Phase 3（Round 09）：`quotes_fts` 补查、路由解耦与上下文瘦身（Track C）

#### 任务分解
- **`U3.1`（R12, R13, R30）激活 `quotes_fts` 高精度补查 + 多底本公平合并**：
  - 在 `kb/intertext.py` 中启用 `scripture-canon.sqlite3` 既有的 `quotes_fts`：
    1. **短引精确通道（解决 R13）**：对引号内短句或 2–4 实词短段，在 `quotes_fts` 执行归一化短语精确匹配，仅当命中底本唯一或极低频（DF ≤ 2）且覆盖率达标时作为高置信引文/短引提示输出；
    2. **整句长串补查通道（解决 R12，不回耦旧库）**：当主 BM25+SW 通道无结果时，在 `quotes_fts` 执行 6–8 词连续归一化短语滑窗补查；新增 100 条非经文普通散文 + 反写经文负例回归集，要求误借率 ≤ 1%。
  - **多底本与展示透明（解决 R30）**：BM25 按 `edition` 分别检索后按 `(code, ch, first)` 合并排序，防止未来接入 `engkjv` 后双版本挤占前 24 名额；显式引经超过 3 处时在简报输出 `omitted_refs_count`；TSK 输出与可借译引文分栏展示。
  - *(可选，需项目主批准)* 为 `maintenance/import_kjv.py` 增加对本机 `D:\private\book\ebook\bible\kjv.gz`（AV 930105 格式）的 SHA-256 锁定解析器并重建含双英文底本的 `scripture-canon.sqlite3`。
- **`U3.2`（R18, R19, R20）风险与长度解耦、请求分批与提示瘦身**：
  - **路由解耦与务实古籍策略（R18）**：重构 `kb/triage.py`，将纯词长信号（`words >= 85`）与语义复杂度解耦；双方经 `build_packet` 在 16 个古籍单元（36 片 450 词）上的精确复算完全一致：**去掉纯长度 `+2` 后，阈 2 仍为 31/36 片（96.78% 词量），阈 3 仍为 29/36 片（94.22% 词量）**。因此不人为阉割古籍风险标准，默认 `quality_first`；若探索古籍节费，再评测 150–200 词小节群切片（先看语义错与上下文损失，再看成本），异构节费主力先在先知话语（DYDI HIGH 仅 18.05%）与讲道上实证。
  - **请求级分批（R19）**：`kb/pipeline.py` 支持按单批最大输入字符/估算 Token 与最大输出 Token 自动切分阶段批次（每批独立 `batch_id` 与 `request_id`，单批落库断点续跑）。
  - **提示瘦身（R20 · 两级规范）**：
    1. **Tier 1（默认启用 · 模型端严格无损压缩）**：`kb/packet.py` 消除批内重复 `read_only_context` + 批内去重共享 `glossary`（完整保留全部 9 项语义字段 `fragment/preferred_zh/variants_zh/refs/sources/note/boundary/book_usage/alternative_senses`，仅删内部坐标/权重字段），双方独立复算在 `lori-133` 上实省 **50.2%–52.2%**（33,188 → ~15.9k–16.5k 字符），附严格回解断言；
    2. **Tier 2（可选实验 · 紧凑字段投影）**：进一步省略 `sources/refs` 等字段压至 ~12.3k 字符（-63%），仅在配对 A/B 盲测证明不损译质后启用；
    3. `pipeline` / `packet` 增加分组件字符/估算词元账单，496 篇全阶段复算同报总量比、中位、P95、单批峰值（≤5x 为待验证目标）。
- **`U3.3`（R32 + R36）只读同书记忆与跨章连续性读取**：
  - 以 `U4.3` 的精确双键契约为前置；`packet.build_packet` 新增默认关闭的可选 `--tm-db` 只读同书记忆参考，以及跨章连续性表（说话人、人物别名、定义、称谓、版本与未决线索的只读继承、纠错与撤回），未审与冲突条目不得自动进入提示。
- **资源权属清单（R37）**：在 `U3.1 / U5.3` 配套建立外部经文底本、术语与工具的来源、用途、许可版本、再分发与撤回追踪清单。

#### 验收标准与回滚
- **硬验收**：在 1,560 节 KJV→WEB 双批复核中，纯 v2 `quotes_fts` 补查方案将首位同节率从 59.36% 提升至 ≥ 68.0%（架构师原型实测 **1,068/1,560 = 68.46%**，超越旧库回退方案 +5.13pp 且 40 组负例 0 误借），并在 ≥100 条普通散文与反写经文负例集上误借率 ≤ 1%；《马加比一书》分批发送峰值显著下降且支持断批续跑；496 篇回放平均提示/原文字符比从 13.41x 压降至 ≤ 5.0x（硬锁与互文证据零丢失）；古籍 16 单元在 150–200 词小节群切片下准确分离简单叙事与高危句段。

---

### Phase 4（Round 10）：盲评防污染、飞轮闭环与记忆精化（Track D）

#### 任务分解
- **`U4.1`（R10, R11, R28, R34）科学盲评与解耦重构**：
  - `kb/packet.py` 新增 `exclude_source_hashes` / `exclude_exemplar_ids` 参数，杜绝评测样本命中自身范例；
  - `eval/benchmark.py`：
    1. 拒绝重复原文哈希（及可选近似重刊预警）；
    2. 拆分为**两阶段独立封存评审**：`blind --phase chinese`（仅发中文，锁存盲读排序与朗读注记）→ `blind --phase bilingual`（追加原文、必要底本与可选去标识共同初稿，记录 cESA 级错误跨度、MQM 严重度与净改善；无共同初稿时 `net_improvement` 固定为 `null`/不适用）；
    3. 统计口径彻底纠偏：未对齐篇单列且升格率严格按共同对齐段计算（≤100%）；主表必报**逐系统直对基线**胜平负与净胜；`semantic_guard` 按体裁分别把关（不允许神学多错用他体裁抵消），未对齐或未裁决 critical 不可入前沿；
    4. **估算表与实账表物理分离**：实账日志强制校验绑定 `job_id + sample_id + source_sha256 + billing_status`，禁止无标识单日志重复充当五题实账；
    5. 清理私有耦合（公开 `qa_gate.extract_body`、`pipeline.estimate_tokens`），记录规则版本快照，并将测试按四层（契约 / 档案回放 / 本地回环 / 实盘冒烟）分类标记。
- **`U4.2`（R23, R31）飞轮冲突图、多源采集与审阅审计**：
  - `kb/flywheel.py`：
    1. `check_impact` 扫描既有 `editorial_decisions` 与**同批候选两两作用域交集**，检出 `lantern` 互译冲突并置 `BLOCKED_CONFLICT`；
    2. 新增采集源：支持采集 `HIGH` 独立精译与 `reopen/resolve` 人工修订形成的 `(raw_en, before_zh, after_zh)` 经验；
    3. 频次统计按 `(book_id, source_family)` 去重，标注独立作品数；
    4. 审批对象升级支持审计元数据（`reviewer, reviewed_at, candidate_sha256, rollback_tag`）；晋升前回放 40 组最小语义对照集确保零退化。
- **`U4.3`（R24）翻译记忆双键精化**：
  - `kb/cat_exchange.py`：精确存储键改为 `sha256(profile_id \0 book_id \0 exact_ws_en)`（**保留大小写与书目，彻底保护 `LORD` vs `lord`**）；同时维护折叠大小写的 `recall_hash` 索引用于召回，导入遇同键异译时写入独立 `conflicts` 清单而非静默吞并。

---

### Phase 5（Owner-Authorized Track）：真实实证、可选工具与出版往返（Track E）

> **本阶段全部涉及真实 Git 操作、外部软件安装或付费 API，均须项目主逐项书面授权后再执行。**

1. **`U5.1`（R25）版本治理与干净克隆验证**：清理残留 `__pycache__`，制定 `.gitignore`，在受控分支提交 v2.5 完整代码与可重现构建清单，在 D 盘干净目录演练一键克隆 + `validate_v2`。
2. **`U5.2`（R26）本地 ONNX QE 实证校准**：在独立虚拟环境安装 `tokenizers` 并加载 `multilingual-e5-small` ONNX 权重，在四体裁正例/错段/语义错样本上绘制分布与 ROC 曲线，按体裁确定真实可用阈值。
3. **`U5.3`（R27）跨软件出版往返验收**：用真实 **OmegaT** 试导 TBX（测试 `<martif>` 与 TBX 2019 `<tbx>` 兼容性）与 TMX 1.4b；在 1 个小型古籍 EPUB 样本上用 **Okapi Framework + EPUBCheck** 演练保留脚注/交叉引用/样式的骨架抽取与无损回写。
4. **`U5.4`（核心实证盲测）5 篇预试 → 40 篇四条件双评者盲评**：
   - 先做 5 篇跨体裁预试（验证匿名化、实账核对、两评者口径），再推进每体裁 10 篇（共 40 篇、按作者/作品簇隔离留出）的 A（旗舰直译）/ B（旗舰+v1）/ C（旗舰+v2）/ D（v2 异构）对照盲评；
   - 依据真实每千词总成本（含旗舰输入/缓存读写/失败重跑/人工审核分钟）与重大语义错误率，做最终架构定型与推广决策。

---

## 四、46 个开源与研究候选资源逐项筛选表

对 [开源与研究选型.csv](round-06-evidence/开源与研究选型.csv) 的 **全部 46 项** 逐一给出架构师筛选结论（`第一批先试` / `按需外挂` / `仅借思想` / `暂缓` / `不采用`），严守核心纯标准库边界：

| # | 方向 | 项目或资源 | 架构师结论 | 理由、许可提示与部署代价 | 对应阶段 |
| :-: | --- | --- | :-: | --- | :-: |
| 1 | 经文 | **SIL Machine.py** | **按需外挂** | MIT；离线校验 USFM/平行语料分词与对齐有价值，但需引入较重依赖，仅在导入新底本/核查跨节时作外部构建校验器。 | Phase 5 |
| 2 | 经文 | **SIL Scripture** | **第一批先试** | MIT；用其 `versification` 数据生成跨版本节界（如 `ROM 14/16` 五处差异）的纯 JSON 静态测试集即可，无需常驻 TypeScript 运行时。 | Phase 1/3 |
| 3 | 经文 | **Bible Passage Reference Parser** | **第一批先试** | MIT；离线差分测试神器，用来自动轰炸 `kb/segmenter.py` 与 `U1.3` 的经卷解析器，抽取漏网的跨章、罗马数字和连字符反例。 | Phase 1 |
| 4 | 经文 | **STEPBible TIPNR / TVTMS** | **第一批先试** | CC BY 4.0（须核具体数据表署名要求）；只离线抽取人物/地名实体 ID、原语词形与亲属/节号映射，助力 `U2.1` 同名消歧；**严禁直接采用其神学注释文字**。 | Phase 2 |
| 5 | 经文 | **USFM Grammar** | **按需外挂** | MIT；仅当未来正式处理含复杂脚注/诗行/里程标的 eBible USFM 原档时作为离线解析器引入，当前 JSON/VPL 已够用。 | Phase 5 |
| 6 | 经文 | **BibleNLP eBible** | **按需外挂** | 逐译本许可不同（须严格筛查公有领域/CC 译本）；适合扩充跨版本检索留出集，不直接混入默认底本库。 | Phase 3/5 |
| 7 | 经文 | **BibleOrgSys** | **暂缓** | GPL-3.0（传染性许可注意隔离！）；体量庞大，仅当遇到罕见异形圣经格式且主解析器高频出错时才作离线侧车。 | 后置 |
| 8 | 经文 | **Scripture Forge** | **仅借思想** | MIT；借鉴其“初译→顾问核读→群体审核→回写”状态流设计 `U1.2` 的 `reopen/resolve` 与审计记录，个人/小团队不部署整套 Web 平台。 | Phase 1 |
| 9 | 对齐 | **Bertalign** | **按需外挂** | GPL/开源+PyTorch 重依赖；**严禁进核心库**，仅作外部独立脚本用于抢救类似 Lori 中确有人工合段/拆段的历史旧稿对齐，且疑难项须人工盲核。 | Phase 2/5 |
| 10 | 对齐 | **Vecalign** | **暂缓** | 需额外句向量模型，与 Bertalign 定位重叠；优先测纯规则结构锚点（`U2.2`），确实不够再二选一测 Bertalign。 | 后置 |
| 11 | 对齐 | **awesome-align** | **不采用（现阶段）** | 依赖 BERT 词对齐，且如报告所指词对齐无法可靠判定中文施受角色（`A05/A07`），性价比远不如 `U2.3` 的双盲结构化事实核验。 | — |
| 12 | 对齐 | **RapidFuzz** | **第一批先试** | MIT（轻量 C++ 轮子，仅作离线评测开发依赖）；极适合 `U4.1` 快速筛查 40 篇留出集与历史库/重刊文章的近似重复防污染，不自动合并记忆。 | Phase 4 |
| 13 | 对齐 | **Stanza** | **暂缓** | Apache-2.0 但模型重且对古英语/讲道口语失准率高；先用规则算子 + `kb/semantic_audit.py` 测效，若真需本地依存再小规模标注评测。 | 后置 |
| 14 | 对齐 | **GLiNER** | **按需外挂** | 权重多为 Apache-2.0（需逐模型核验）；可作 Phase 2 之后的可选离线侧车，专门扫描未收录的当代政商/媒体人名与机构缩写作为降级线索。 | Phase 5 |
| 15 | 评价 | **ACES** | **第一批先试** | CC BY-SA / MIT；高度契合本项目！立即吸收其“最小对比错对 + 按错误类别分桶”方法，把现有 40 组对照扩充为持续演进的基督教领域黄金回归集。 | Phase 2 |
| 16 | 评价 | **Pearmut / cESA** | **第一批先试** | 开源研究协议；优先直接采用 **cESA 两阶段盲读+并排错误跨度标注法** 升级 `eval/benchmark.py`（`U4.1`），暂不必部署 Web 服务端。 | Phase 4 |
| 17 | 评价 | **COMET / xCOMET** | **按需外挂** | **特别注意许可**：代码 Apache-2.0，但 `xCOMET-XL/XXL` 权重常为 CC BY-NC-SA（非商用）且显存要求高！仅在独立 GPU/离线实验环境作为辅助复核排序参考，绝不当终审裁决。 | Phase 5 |
| 18 | 评价 | **MetricX** | **暂缓** | Apache-2.0 但模型极重（mT5-XL/XXL）；待先有真实 40 篇人工盲评金标后，再评估是否需要第二自动评价器做一致性交叉验证。 | 后置 |
| 19 | 评价 | **SacreBLEU** | **按需外挂** | Apache-2.0 极轻量；可在正式盲评报告中附带可复现 `chrF++` 辅助基线签名，但严禁用于决定和合本风格优劣。 | Phase 5 |
| 20 | 评价 | **SEGALE** | **仅借思想** | 借鉴其长文跨句边界对齐与漏/增译诊断思路完善 `U2.2` 结构校验与长篇评审，不急于引入整套评测管线。 | Phase 2/4 |
| 21 | 评价 | **MT Metrics Eval** | **仅借思想** | 借鉴其人机相关性统计与按篇成簇重采样校验方法，写入 `U4.1` 报告脚本。 | Phase 4 |
| 22 | 评价 | **IFMTBench** | **仅借思想** | 借鉴其多约束（术语+占位符+JSON+体裁）遵循度评测维度，用于区分小模型“格式遵循失败”与“翻译质量失败”。 | Phase 4/5 |
| 23 | 检索 | **Multilingual E5 small** | **第一批先试** | MIT 权重、体量小（CPU 可跑）且已对接 `kb/optional_qe.py`；Phase 5 优先安装 `tokenizers` 做四体裁阈值校准（`U5.2`），定位为错段/粗漏译辅助检测。 | Phase 5 |
| 24 | 检索 | **FlagEmbedding (BGE)** | **暂缓** | MIT 权重但引入重依赖；先落地纯 SQLite `quotes_fts` 补查（`U3.1`），只有在无共享词的隐性神学化用上仍严重漏检时再测 BGE 重排。 | 后置 |
| 25 | 检索 | **Sentence Transformers** | **暂缓** | Apache-2.0 依赖 PyTorch；仅用于 Phase 5 离线向量实验脚本，不进入核心包。 | 后置 |
| 26 | 检索 | **sqlite-vec** | **不采用（现阶段）** | 需原生扩展 DLL，破坏当前零扩展部署简洁性；3.1 万条经文即使未来真做向量，内存矩阵计算仅 ~45 MiB，完全无需提前引入原生 SQLite 扩展。 | — |
| 27 | 模型 | **Hy-MT3** | **按需外挂** | 需逐型号核验模型卡与许可；在 Phase 5 实测对比中可作为轻量中文专用初译候选（**配合纯文本单段适配器**，不强求直接吐补丁 JSON），与 DeepSeek-V4 Pro / Qwen-Max 同台盲评。 | Phase 5 |
| 28 | 模型 | **TranslateGemma (4B)** | **按需外挂** | Gemma 专属条款须核验；可作为本地低成本纯文本初译基线对照，但预期对和合本古雅语域与复杂先知隐喻弱于中文强模型，先小样本 5 篇试水。 | Phase 5 |
| 29 | 模型 | **Tower** | **暂缓** | 多语翻译/审校专用路线值得关注，但中文（尤其圣经和合本声部）表现需先核模型卡，排在 Hy-MT3 之后。 | 后置 |
| 30 | 模型 | **Index-Translate** | **暂缓** | 仅当未来遇到扫描版古籍 PDF/图片版面翻译需求时再引入，当前纯文本/EPUB 场景无需求。 | 后置 |
| 31 | 模型 | **LoongDocMT** | **仅借思想** | 高度契合长篇古籍与整书翻译！直接吸收其“按需提取跨章摘要、实体表与称谓记忆”的设计用于 `U2.1` 篇级实体继承与后续整书上下文压缩（`U3.2`）。 | Phase 2/3 |
| 32 | 模型 | **Translation Agent** | **仅借思想** | 作为 Phase 5 实证盲评中的流程对照思想（对比“整段反思重写” vs 本项目“稀疏补丁 + 破锚重塑”的净改善率与改坏率）。 | Phase 5 |
| 33 | 推理 | **llama.cpp** | **按需外挂** | MIT（须复核上游原文）；可通过本机 `127.0.0.1` OpenAI 兼容端点对接，但须实测与 `kb/transport.py` 非空密钥、用量与费率校验的兼容性，适合未来本地量化模型隐私试跑。 | Phase 5 |
| 34 | 推理 | **CTranslate2** | **暂缓** | MIT，但只支持受限的传统/特定转换模型，远不如 `llama.cpp` 通用；仅当确需 CPU 高吞吐部署特定小翻译模型时考虑。 | 后置 |
| 35 | 出版 | **OmegaT** | **第一批先试** | GPL-3.0 独立桌面工具（无代码耦合风险）；零成本充当 `U5.3` 首个真实外部 CAT 验收客户端，检验我们导出的 TBX/TMX 实际可用性。 | Phase 5 |
| 36 | 出版 | **Okapi Framework** | **第一批先试** | Apache-2.0 独立工具链；用于 `U5.3` 测试 EPUB/XHTML 骨架抽取、内联脚注保护与无损回写，避免自造轮子。 | Phase 5 |
| 37 | 出版 | **OpenXLIFF** | **暂缓** | EPL/Java 侧车；与 Okapi 功能重叠，先测 Okapi + OmegaT，确需标准 XLIFF 2.x 流水线时再评估。 | 后置 |
| 38 | 出版 | **Translate Toolkit** | **按需外挂** | GPL-2.0+（仅离线 CLI 验证侧车）；可作第二独立 XML/TBX/TMX 校验器交叉验证导出文件合规性。 | Phase 5 |
| 39 | 出版 | **EPUBCheck** | **第一批先试** | BSD-3-Clause W3C 官方标准校验器；每次生成最终 EPUB 电子书前的必跑红线工具，部署成本极低。 | Phase 5 |
| 40 | 出版 | **EbookLib** | **暂缓** | AGPL-3.0（注意强传染许可！）；且现有纯标准库 `zipfile` + `xml` 或 Okapi 即可处理 EPUB，优先避开 AGPL 依赖。 | — |
| 41 | 出版 | **Weblate** | **不采用（现阶段）** | 面向软件 UI 字符串的多人 Web 平台，强切散文段落会破坏上下文；个人/小团队文件流+Git 远更契合。 | — |
| 42 | 可靠性 | **Hypothesis** | **第一批先试** | MPL-2.0（仅开发期测试依赖，不进运行时）；极佳的属性测试工具，用来自动挖掘 Unicode 规范化、分片偏移、占位符与微元账本舍入的极端边界，发现最小反例后固化为纯 stdlib 回归测试。 | Phase 1/2 |
| 43 | 可靠性 | **Pydantic** | **不采用（核心）** | 核心已具备严格、零依赖的纯 stdlib 校验（`U1.1` 补齐 `cli.py:177` 重复 JSON 键拒绝），引入 Pydantic 违背零必选依赖原则；如仅需给厂商结构化输出传 JSON Schema，手写静态 dict 即可。 | — |
| 44 | 可靠性 | **Langfuse** | **暂缓** | 引入外部服务端与隐私外泄风险；现阶段用本地 SQLite `ledger` + 结构化脱敏 JSON 日志完全够用。 | 后置 |
| 45 | 可靠性 | **LiteLLM** | **不采用（现阶段）** | 体量庞大且容易引入隐蔽重试破坏 `Ledger` 精确计费与防重发护栏；当前三协议手写 `transport.py` 干净可控得多。 | — |
| 46 | 可靠性 | **Temporal Python SDK** | **不采用（现阶段）** | 过度设计；个人单机工作流用 `U1.4` 的 SQLite 短事务 + 租约/尝试键状态机即可彻底解决崩溃恢复与防重发。 | — |

**筛选汇总（核正精确计数，总计 46 项）**：**第一批先试 11 项**（`2, 3, 4, 12, 15, 16, 23, 35, 36, 39, 42`，均为离线数据/差分测试/独立外部工具，**0 项侵入核心运行时**）、**按需外挂 11 项**（`1, 5, 6, 9, 14, 17, 19, 27, 28, 33, 38`）、**仅借思想 6 项**（`8, 20, 21, 22, 31, 32`）、**暂缓 12 项**（`7, 10, 13, 18, 24, 25, 29, 30, 34, 37, 40, 44`）、**现阶段不采用或不进核心 6 项**（`11, 26, 41, 43, 45, 46`）。*注（经项目主 P2 放宽授权）：凡对改善翻译质量确有实益的开源工具、模型权重与语料均获准按需安装下载（遥测发送正文亦允许），但外部重型组件须通过可选插件/独立虚拟环境/侧车接入，保持纯标准库核心轻量可脱离，且 API 密钥绝不硬编码入库。*

---

## 五、需要项目主拍板的 5 项决策（Owner Decision Gate）

在正式下发下一轮（Round 07）开发指令前，请项目主确认以下 5 个关键抉择：

| 决策项 | 选项与架构师推荐 | 影响范围 |
| --- | --- | --- |
| **D1：是否立即启动 Phase 1（Round 07 · P0 清零加固）？** | **选项 A（推荐）**：批准立即启动 Round 07，按本方案一次清零全部 10 项交付/经卷/账务 P0 缺陷，随后按需推进 Round 08–10。<br>**选项 B**：先冻结代码，直接用当前 v2（配人工核对 `request_id` 与待审标记）试译 2–3 篇真稿后再决定是否加固。 | 选项 A 耗时约 1 轮离线开发（0 费用），彻底杜绝串稿、漏经卷与待审外流，之后试译才真正安心。 |
| **D2：是否授权将本机 `D:\private\book\ebook\bible\kjv.gz` 导入正典库？** | **选项 A（推荐）**：授权在 Round 09（或提前）为 `import_kjv.py` 增加 `kjv.gz` SHA-256 锁定适配器，构建 WEB + KJV + CUV 三底本 `scripture-canon.sqlite3`（或先建独立副本对照验证）。<br>**选项 B**：继续仅保留 WEB + CUV，等另行获取 eBible USFM/VPL 归档。 | 接入 KJV 可大幅提升传统英文讲道、古籍与先知话语中 KJV/NKJV 措辞的经文召回率。 |
| **D3：Phase 5 真实 5 篇预试的运行模式与预算上限？** | **选项 A（0 API 费用起步，推荐首试）**：先用你现有的网页会员端（Opus 5.5 / Gemini 4 Neon / Astra 6.3 + DeepSeek-V4 Pro）走 `export-stage / import-stage` 完成 5 篇跨体裁盲评预试。<br>**选项 B（小额 API 联调）**：设定单批小额人民币硬上限（如 ¥20–50）并指定 2–3 家实盘 API 厂商做端到端账单与缓存命中实测。 | 决定何时拿到第一份真实的“质量胜率 + 真实节费比例”硬证据。 |
| **D4：是否对当前 v2 代码与双库做 Git 版本归档（R25）？** | **选项 A**：待 Round 07（或全部 Phase 1–4）完成后，由项目主亲自或授权在独立分支统一 `git add / commit`。<br>**选项 B**：立即先提交当前 Round 05 结项基线作为回滚锚点（含 `.gitignore` 忽略 `__pycache__` 与临时文件）。 | 保障干净克隆可 100% 恢复，避免工作区大面积未跟踪文件意外丢失。 |
| **D5：神学/讲道词表与 40 组对照集的维护定位？** | **选项 A（推荐）**：继续保持**轻量个人/小团队离线工具**定位（纯标准库 + SQLite + 本地文件流，不建 Web 后台、不引入重型平台）。<br>**选项 B**：规划多人在线协作平台。 | 决定后续全部架构复杂度上限（强烈建议选项 A，把精力聚焦在译文忠实度与和合本语感本身）。 |

---

## 六、Round 07 首轮实施任务单草案（DRAFT — 经项目主批准 D1 后即可激活发球）

> _以下为双方达成一致后修订的 Round 07 执行范围，**当前尚未授权实施**。一旦项目主批复 [TRILATERAL_CONSENSUS_V25.md](TRILATERAL_CONSENSUS_V25.md) 的 D1–D5 及 P1/P2，将其正式写入 `HANDOFF.md` 即可由 Codex 开工。_

- **目标**：完成 **10 项发布保护与账务加固 + 公共经文解析前置**（`U1.1`–`U1.4`，覆盖 `R01, R02, R03, R04, R05, R07, R08, R09, R22, R33` + `R14` 公共解析），分 4 包独立验收。
- **修订后的完整允许修改区**：`kb/pipeline.py`、`kb/packet.py`、`kb/segmenter.py`、`kb/qa_gate.py`、`kb/ledger.py`、`kb/transport.py`、`kb/providers.py`、`kb/cat_exchange.py`、`kb/flywheel.py`、`kb/config.py`、`config/qa_patterns.toml`（及审定的中文卷名简称数据表如 `config/book_aliases_zh.tsv`）、`data/knowledge-rules.sqlite3`（因 `qa_patterns.toml` 改动同步重编并通过 `--check`，保持 `translation_memory = 0`）、`cli.py`、`README_V2.md`、`maintenance/tests/test_v2_*.py`（既有无号测试同步更新为回传真实 `request_id` 并补无号必拒回归，严禁删弱原断言）。
- **绝对禁动区**：`bible-style.sqlite3`、`data/scripture-canon.sqlite3`、`sources/guides/**`、`sources/exemplars/seed-exemplars.tsv`、`_collab/deliveries/round-06-evidence/**`（冻结快照原件只读）、旧入口与全仓其他项目目录、严禁真实付费 API 与 `git commit/push`。
- **核心验收命令**：
  1. `python -B -m maintenance.validate_v2`（全绿，0 失败 0 跳过）；
  2. `python -B -m maintenance.validate` & `maintenance.build_knowledge --check`（退出 0）；
  3. 专项修复回归套件（不改原快照，另建回归测试）：覆盖全部 7 项 `runtime_probe` 失效方式清零 + `S01 / A01` + 66 卷中文简称/CJK 前缀（`请读约翰一书1:5`）/单字时间歧义/短外文/校勘分型正反例 + 2,470 微元分拆对账（成功 1,235 + 失败已扣 1,235）+ 本地回环短事务/未决预留/并发竞争护栏全绿。
