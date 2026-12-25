# 跨模型多体裁翻译知识库 v2 顶层架构蓝图（ARCHITECTURE_V2）

> 文档定位：`translation-kb` 重构的唯一架构蓝图与技术契约。
> 编写角色：Antigravity（顶层架构师） · 适用范围：Round 01 – Round 05 全周期迭代

---

## 一、六大架构公理（所有设计与实现必须服从）

1. **忠实底线公理（信 > 达 > 雅 + 诺德忠诚原则）**：任何追求“和合本风格”的改写，不得改变说话者、受话者、施受关系、否定辖域、条件边界、时间与或然力度，不得因熟悉经文而擅补作者未写之句。
2. **体裁隔离公理（Profile Isolation）**：古代文献、现代先知话语、证道讲道集、神学灵修共享底层经文与专名引擎，但在风格宪法、校勘规则、底本权重、术语边界和模型路由阈值上严格隔离，永不互相污染。
3. **单一真相源公理（Single Source of Truth）**：消灭规则在多表、多脚本、多文档中的重复与漂移；所有可迭代知识均以可读文本（TSV / TOML / Markdown）作为 Git 审计底稿，经确定性校验后编译入 SQLite。
4. **确定性优先公理（Deterministic Before Probabilistic）**：凡可用 Python + SQLite 确定性完成的工作（专名锁定、直引锚定、互文差异暴露、漏译/否定/翻译腔/仿古词/占位符/数字核查），绝不指望小模型“自觉遵守”。
5. **成本帕累托公理（Sparse Patch + De-anchored Rewrite）**：放弃“小模型全译 → 大模型全篇重写”的伪省钱模式（输出 Token 不降反升且受锚定污染）。常规段走**小模型强约束初译 + 大模型稀疏补丁终审**（输出省 70%–85%）；高危核心段直接**绕过小模型由大模型破锚精译**。
6. **经验复利公理（Verified Flywheel）**：大模型终审与人工复评产出的每一条有效改稿，经冲突与回归检验后可沉淀回术语库、反翻译腔库与黄金 Few-shot 范例库，使知识库越用越厚、小模型初译通过率持续爬升。

---

## 二、目标目录布局（兼容旧入口 + 清晰分层）

```text
translation-kb/
├── _collab/                        # 架构师(Antigravity) × 执行家(Codex) 协作区
│   ├── PROTOCOL.md                 # 协作协议、红线、收球规程
│   ├── HANDOFF.md                  # 当前轮次任务单与球权状态
│   ├── RESEARCH_SYNTHESIS.md       # 全球翻译学与开源生态调研汇总
│   ├── ARCHITECTURE_V2.md          # 本架构蓝图
│   └── deliveries/                 # 每轮交付报告 round-XX-report.md
│
├── config/                         # 声明式配置层（全部版本化，严禁含密钥！）
│   ├── models.example.toml         # 第三方模型清单与能力/单价/思考配置模板
│   ├── routing.example.toml        # 各体裁的异构路由策略与预算阈值模板
│   └── profiles/                   # 四大体裁 Profile 配置文件
│       ├── prophetic.toml          # 现代先知话语（Lori / DYDI / ElijahList 等）
│       ├── ancient_lit.toml        # 古代基督教文献（教父 / 典外 / 次经 / 殉道案录）
│       ├── sermon.toml             # 证道 / 讲道集（司布真 / 钟马田 / 当代讲道）
│       └── theology.toml           # 神学专著 / 灵修经典
│
├── data/                           # 权威只读库与可迭代知识库（双轨过渡期保留顶层旧库兼容）
│   ├── scripture-canon.sqlite3     # [库1] 只读圣经底本库（CUV + WEB + KJV + TSK + 全圣经专名）
│   └── knowledge-rules.sqlite3     # [库2] 可迭代翻译经验库（统一词库/句法/范例/裁决/TM）
│
├── sources/                        # 可读可审计的文本底稿（Git 追踪，编译进 SQLite）
│   ├── guides/                     # 模块化风格指南（取代重复漂移的 style-guide.md）
│   │   ├── core-constitution.md    # 通用核心宪法（~500字，用于 System Prompt Caching）
│   │   ├── prophetic-addon.md      # 现代先知话语增量规则
│   │   ├── ancient-lit-addon.md    # 古代文献校勘与体例增量规则
│   │   ├── sermon-addon.md         # 证道/讲道集朗读与修辞增量规则
│   │   └── theology-addon.md       # 神学专著术语与论证增量规则
│   ├── lexicon/                    # 分体裁/分领域 TSV 词库（全量专名、圣经惯用语、反翻译腔等）
│   ├── syntax-transfer.tsv         # 英汉句法转换与风险提示规则
│   ├── exemplars/                  # 按体裁与语气分类的黄金英中对照范例（Few-shot 库）
│   ├── decisions/                  # 用户复评裁决与作品级特例（TSV/JSONL，替代混杂的 rules.sql）
│   └── qa-lists/                   # 禁用仿古词、现代网感/商业腔、欧化翻译腔正则词表
│
├── kb/                             # 核心 Python 引擎（严格遵循纯 Python 3.11+ 标准库离线可用，内置 tomllib）
│   ├── __init__.py                 # 路径与版本常量
│   ├── config.py                   # Profile / Model / Routing TOML 加载与强校验
│   ├── morphology.py               # 现代英语 + KJV 古英语词形归一化 + 英美拼写统一
│   ├── canon.py                    # 多底本经文检索（CUV/WEB/KJV）、节号解析、专名底库
│   ├── lexicon.py                  # 统一词库检索 + Aho-Corasick 自动机 + 上下文消歧
│   ├── intertext.py                # 显式引文提取 + WEB/KJV 双通道 BM25/SW对齐 + TSK 串珠
│   ├── packet.py                   # 段落内联简报生成器 + 直引和合本预锚 + 动态黄金 Few-shot
│   ├── triage.py                   # 0-Token 段落难度与风险路由器（LOW / MED / HIGH）
│   ├── qa_gate.py                  # 6+1 项确定性门控（MQM 结构化输出 + echo_guard 整合）
│   ├── providers.py                # 统一多厂商模型适配层（DeepSeek/百炼/Gemini/Claude/GPT/Mock）
│   ├── ledger.py                   # 微元级事务预算账本与限流熔断（泛化自 bailian.py）
│   ├── pipeline.py                 # 异构四级状态机（prepare/draft/gate/polish/verify/export）
│   ├── flywheel.py                 # 终审 Patch 经验回流与冲突回归校验工具
│   ├── optional_qe.py              # 可选插件接口（接入本地 ONNX 双语相似度 / sqlite-vec）
│   └── ...                         # 过渡期保留旧模块薄兼容层（terms.py/wordstudy.py 等）
│
├── eval/                           # 标准化评测与盲测框架
│   ├── benchmark.py                # 跨模型、跨体裁配对盲评与 Token/成本统计
│   └── suites/                     # 语义对照题库（contrasts.json 升级版）与固定留出样本索引
│
├── maintenance/                    # 数据库构建、迁移、校验与全量单元测试
│   ├── build_canon.py              # 从公有领域离线包确定性构建 scripture-canon.sqlite3
│   ├── build_knowledge.py          # 从 sources/ 确定性编译校验 knowledge-rules.sqlite3
│   ├── migrate_v1_to_v2.py         # 非破坏性迁移脚本（旧 bible-style.sqlite3 -> v2）
│   ├── validate.py                 # 一键全量回归、完整性与向后兼容校验
│   └── tests/                      # 全部离线单元测试（零 API 消耗）
│
├── bible-style.sqlite3             # [过渡兼容] 现有运行库，Round 01-03 严禁破坏
├── lookup.py / check_terms.py / scripture.py / revision.py / model_worker.py  # 保持旧 CLI 兼容
└── cli.py                          # [新] 统一总入口（packet/gate/triage/run/flywheel/eval）
```

> **临时与运行态路径约定**：单篇/批量运行态 `job.sqlite3`、微元账本 `ledger.sqlite3`、模型原始响应审计日志、临时构建产物一律写入用户指定的任务目录或 `D:\AntigravityTemp\translation-kb-v2\`，绝不写入 `translation-kb/` 源码树或 C 盘 Temp。

---

## 三、SQLite 三库分离与表结构重构设计

彻底打破过去把“静态圣经底本、人工规则、同书统计、单篇运行态”混在一起的做法，拆为 **3 类职责分明的 SQLite 数据库**：

### 库 1：`scripture-canon.sqlite3`（只读权威底本层，可 100% 重建）

| 表名 | 用途与核心字段 | 重构升级点 |
| --- | --- | --- |
| `sources` | `(edition, archive PRIMARY KEY, sha256, license, imported_at)` | 记录每个底本的完整溯源与开放许可（公有领域 / CC BY 4.0） |
| `books` | `(edition, code, usfm, name, testament, canon_group)` | 新增 `testament`（OT/NT/DC）与 `canon_group`（pentateuch/history/psalms/wisdom/prophets/gospels/paul/general/apocalypse/deuterocanon） |
| `verses` | `(edition, code, ch, first, last, text)` | 新增 **`engkjv`** 与 `cmn-cu89s`、`engwebp` 三底本并行，预留次经/RCUV 扩展位 |
| `quotes_fts` | FTS5 `(edition, text, text_norm)` | 同时索引 WEB 与 KJV，并存古英语归一化文本，支持精准长引与 KJV 腔召回 |
| `word_concordance_fts` | FTS5 `(edition, text_norm)` | 统一经过 `morphology.py` 归一化后入库，解决 `-eth/-est/thou/armour` 失配 |
| `word_keys` / `word_examples` | 统计搭配与稀有词倒排表 | 区分 `edition`，并支持按 `canon_group` 动态调权（古文献不再被新约权重压制） |
| `tsk_crossrefs` | `(src_code, src_ch, src_v, anchor_en, anchor_norm, target_refs)` | 将 `research/tsk-kjv.tsv.gz` 正式建立索引入库，毫秒级查询替代每次解压扫全表 |
| `proper_names_canon` | `(entity_id, en_canonical, en_variants_json, zh_cuv, zh_alt_json, kind, first_ref, freq, disambig_note, source_license)` | **全圣经 3,000+ 人名、地名、族群、节期、称号权威底座**（融合 STEPBible TIPNR 结构 + 本库双语 66 卷验证，含现代同名人物防误套提示） |

### 库 2：`knowledge-rules.sqlite3`（可迭代积累的经验与知识库，核心复利资产）

| 表名 | 用途与核心字段 | 重构升级点 |
| --- | --- | --- |
| `profiles` | `(profile_id, name, genre, guide_path, ot_weight, nt_weight, cuv_density, allow_typo_fix, high_risk_threshold, config_json)` | 体裁配置元数据，统一支撑先知话语 / 古代文献 / 证道集 / 神学著作 |
| `lexicon_entry` | `(id, profile_scope, category, constraint_level, preferred_zh, variants_json, note, boundary, evidence_grade, status, version, updated_at)` | **统一合并旧 `terms` + `word_senses` + `idiom` + `ALLUSIONS`**；核心字段 `constraint_level` 分为 `HARD_LOCK` / `CONTEXT_CHOICE` / `SOFT_HINT`；`status` 区分 `candidate/verified/locked/deprecated` |
| `lexicon_trigger` & `lexicon_trigger_token` | `(entry_id, pos, phrase, norm_phrase, case_sensitive)` | 支持大小写敏感（如 `My/Me/LORD` vs `lord`）与 Aho-Corasick 快速装载 |
| `lexicon_context` | `(entry_id, kind ['cue'/'exclude'], phrase, window_mode ['clause'/'adjacent'])` | 上下文正负消歧条件统一规范化 |
| `lexicon_ref` | `(entry_id, ref_type ['scripture'/'glossary'/'decision'], ref_key)` | 支持圣经出处、古文献术语表出处、用户复评裁决出处三类证据 |
| `syntax_transfer_rules` | `(id, profile_scope, layer, name, regex_en, transfer_principle, example_bad, example_good, severity)` | 升级旧 `syntax_patterns`：吸纳连淑能/思果英汉对比转换模式（如 `operate in X → 凭X行事`、一动多宾拆译、否定/条件辖域、无灵主语转换） |
| `qa_patterns` | `(id, profile_scope, category ['anti_archaic'/'anti_calque'/'anti_slang'], regex_zh, mqm_code, severity, suggestion)` | 数据驱动的确定性语言风格黑名单，按体裁启停 |
| `style_exemplars` | `(id, profile_id, tone, genre_tags, source_en, target_zh, bad_draft_zh, craft_notes, approved_by)` | **黄金 Few-shot 范例库**：按体裁与语气动态抽取 2–3 段注入，比长篇抽象禁令更能稳住小模型语感！ |
| `editorial_decisions` | `(id, scope_type ['chapter'/'book'/'profile'/'global'], book_id, chapter_ref, pattern_en, locked_zh, rationale, counter_example, status)` | 替代混杂的 `rules.sql`；将单篇局部特例与全局通用规则物理隔离，支持 `echo_guard` 自动加载锁定词 |
| `usage_stats` | `(book_id, entry_id, form_zh, count_paragraphs, first_ref, updated_at)` | 保留并升级同书一致性统计，不限于 `lori/dydi`，适配任意新书 |
| `translation_memory` | `(tm_id, profile_id, book_id, source_hash, source_en, target_zh, quote_type, verified_by, created_at)` | 轻量级 TMX 风格段落记忆，支持跨刊复用（如 ElijahList / Kim Clement 重刊）与直引复用 |
| `kb_meta` | `(key PRIMARY KEY, value)` | 记录 Schema 版本、各底稿 SHA-256 与构建版本 |

### 库 3：`runtime/job_<id>.sqlite3` & `runtime/ledger.sqlite3`（运行态与预算账本，与知识库彻底解耦）

- **`job_<id>.sqlite3`**：
  - `job(job_id, profile_id, book_id, chapter_id, source_sha256, kb_sha256, status, created_at)`
  - `segments(seg_no, raw_en, clean_en, is_quote_block, risk_level, risk_reasons_json, route_mode, inline_kb_json, draft_zh, draft_model, qa_report_json, final_zh, polish_model, status)`
  - `stage_runs(run_id, seg_range, stage, provider, model, thinking_level, prompt_tokens, cached_tokens, completion_tokens, cost_microyuan, latency_ms, status, error_msg, created_at)`
  - `patches(patch_id, seg_no, stage, model, mqm_category, severity, source_span, before_zh, after_zh, reading, reason, preserves, echo_guard_ok, accepted, flywheel_exported)`
- **`ledger.sqlite3`**（泛化自 `elijahlist/bailian.py`，跨厂商统一管账）：
  - `usage(id, provider, model, job_id, stage, est_tokens, actual_prompt_tokens, actual_cached_tokens, actual_completion_tokens, status, stamp)`
  - `costs(usage_id, reserved_microyuan, actual_microyuan)`
  - `provider_blocks(provider, model, reason, cooldown_until)`

---

## 四、四大核心基督教体裁 Profile 适配矩阵

| 维度 | `prophetic`（现代先知话语） | `ancient_lit`（古代基督教文献） | `sermon`（证道 / 讲道集） | `theology`（神学专著 / 灵修经典） |
| --- | --- | --- | --- | --- |
| **典型书目** | Lori / DYDI / ElijahList / Kim Clement | 教父著作 / 殉道案录 / 以诺书 / 禧年书 / 黑马牧人书 / 马加比书 | 司布真 / 钟马田 / 怀特腓 / 当代牧者讲道集 | 奥古斯丁 / 加尔文 / 巴刻 / 慕安德烈 / 宾克 |
| **理论定位（赖斯/纽马克）** | 表情型 + 诉求型（宣告体） | 信息型 + 历史文献（显性语义翻译） | 强诉求型 + 释经型（口语呼告+和合本讲台气） | 信息型 + 学术论证（概念严密+属灵庄重） |
| **经文底本检索权重** | NT > 诗篇/先知书；WEB + KJV 并重 | **取消 NT 偏置**；OT / 次经 / KJV 权重提升 | 全经均衡；优先识别讲员引用的 KJV/和合本整节 | 全经均衡；严核逻辑引证与释经精准度 |
| **专名传统** | 正典和合本优先；当代人名/政治人物常规音译 | 正典和合本 + 次经/教父汉语学术定译 + 希腊/拉丁官职与教会职分（`episcopus/proconsul/dominus`） | 正典和合本 + 历代圣徒/神学家通行译名 | 严守汉语基督教哲学/神学术语一致（如称义、成圣、代赎、预旨） |
| **和合本语感浓度** | 高（庄严宣告节奏，但不堆砌文言） | 中（朴素典雅书面语，严禁套和合本整句覆盖古籍原句） | 高（流畅宜朗读、保留排比递进与讲台呼告感） | 中高（清通凝练、句法精密、兼具书卷与灵修气） |
| **原文笔误/缺文处理** | 明显笔误可依上下文修正并文末注明“原文修正说明” | **严禁擅自改原文**；缺文标 `〔缺文〕`，校者拟补标 `〔拟补：…〕` | 口语转写口误可温和理顺，不改论点 | 保留版本异文与脚注，严禁意改论证 |
| **小模型初译安全边界** | 重点拦截美式口语误译、神称谓错乱、商业腔 | 重点拦截古英语虚拟/倒装误读、古代官职错译、擅补经文 | 重点拦截删减讲员修辞重复、把释经直引改散 | 重点拦截抽象神学概念混译、长论证因果反转 |
| **自动升格 `HIGH` 触发条件** | 神第一人称密集宣告 + 经文化用变体 / 疑错 / 俚语密集 | 古英语嵌套长句(>45词) / 拉丁希腊残句 / 校勘方括号 / 密集专名 | 连续排比高潮段 / 多处经文交织释经 | 关键教义定义句 / 双重否定与复杂让步论证 |

---

## 五、四级异构流水线与“防跑偏 + 低成本兜底”工作流

### 1. Stage 1：确定性预处理与风险路由（Python，0 Token）
- **段落切片与元信息剥离**：识别标题、日期、署名、编者按、经文出处块，保证 `author_prose` 干净（根治 `Mark 6:7` 误触）。
- **直引经文预锚**：明确标有章节目或整节直引的经文，直接从 `scripture-canon.sqlite3` 取出和合本对照块；若是异版英译（AMPC/NKJV）则同时保留英文差异提示。
- **段落内联简报（Inline Segment Briefing）**：彻底取代“篇首大汇总+硬截断”，**每个段落紧贴其自身命中的**：
  1. `[HARD_LOCK]` 本段必守专名与已裁定译法（不设 8 条截断上限）；
  2. `[CONTEXT_CHOICE]` 本段语境消歧后的 1–2 个圣经惯用语候选 + 一句话边界；
  3. `[INTERTEXT_DIFF]` 若命中平行经文，仅列“原段独有词 / 经文独有词 / 否定条件辖域词”（防幻觉补经）；
  4. 整篇 System Prefix 固定放 **500 字核心宪法 + 体裁增量 + 动态检索的 2–3 段同语气黄金 Few-shot**，最大化吃满 **Prompt Caching**。
- **0-Token 段落风险打分（`kb/triage.py`）**：综合句子长度、嵌套从句、否定/条件密度、互文未对齐比例、俚语/古语密度、神第一人称宣告标记，将每段分为 `LOW` / `MED` / `HIGH`。`HIGH` 段直接跳过小模型！

### 2. Stage 2：受约束初译（高性价比主力 / 小模型）
- **模型选择**：优先 `DeepSeek-V4 Pro` / `Qwen-Max`（高中文质素初译），大批量超低成本场景可用 `Gemini 4 Hydrogen` / `Qwen-MT Plus` / `DeepSeek-V4.1 Flash`。
- **防跑偏铁律**：
  - URL / Email / 经节编号在发送前自动占位符脱敏（`__KB_LIT_n__`），返回后确定性还原校验；
  - **强制“举手协议”**：要求模型遇到无法确定的俚语、疑似原文笔误或歧义神学表达时，严禁瞎猜，必须附行内标记 `[?待审：原因]`。

### 3. Stage 3：6+1 项确定性质量门控（Python，0 Token，`kb/qa_gate.py`）
对 Stage 2 输出的每段逐一过筛，输出标准 MQM 报告：
1. **专名硬锁核查**：`HARD_LOCK` 专名与已裁决词 100% 检出；
2. **惯用词与同书一致性核查**：继承并升级 `check_terms.py`；
3. **直引经文与回声保真核查**：集成 `echo_guard.py`，防误删和合本呼应，同时核查直引经节；
4. **结构与完整性门控**：段数一致、过短漏译（汉字/英文词 < 0.68）、过长擅补（> 2.6）、否定词丢失、疑问句丢失、数字/经节/引号/括号匹配、英文单词残留；
5. **语域黑名单门控**：吸收 `scan.py` 的 `ANCIENT`（伪文言）、`CALQUE`（欧化翻译腔）及新增商业/网感黑名单；
6. **`[?待审]` 举手捕获**；
7. **（+1 可选插件）本地 ONNX 双语语义相似度 QE**：复用 `semantic_scan.py` 思路，对语义相似度跌破阈值的段落自动标红！
- **自动升级规则**：任一段出现 `critical` 告警或 ≥ 2 个 `major` 告警，自动升级为 `HIGH` 送入大模型破锚重塑！

### 4. Stage 4：大模型异构终审兜底（单轮为主，开启深度思考）
- **模型配置**：
  - **默认终审定调**：`Claude Opus 5.5` 或 `Gemini 4 Neon (High)`（开启思考模式，彻底修复原 `enable_thinking = False` 缺陷）；
  - **出版级古籍/关键典籍双保险（可选）**：`Opus 5.5` 润色定调 + `GPT-6.3 Astra` / `Gemini 4 Carbon` 跑一轮纯语义逻辑 Diff 终检。
- **双轨执行模式（大幅省 Token + 根治锚定效应）**：
  - **轨道 A（`LOW/MED` 段 → 稀疏补丁模式 Patch Mode）**：大模型阅读完整上下文（英中对照 + Stage 3 报警清单），**只针对需要改进的句子输出精简 JSON Patch（含 MQM 类别与改后译文）**，已准确流畅的段落原样通过不重吐全文——**旗舰模型最昂贵的 Output Token 节省 70%–85%**；
  - **轨道 B（`HIGH` 段 → 破锚重塑模式 De-anchored Rewrite）**：对于直通或门控升格的 `HIGH` 段，大模型**不参考小模型烂句架**，仅对照原文 + 段落 KB + 前后衔接句独立精译，确保核心高潮段与疑难古文达到旗舰直译的最高上限！
- **终审回检**：所有 Patch 必须通过 `echo_guard` 与 `qa_gate` 二次校验才可落盘合成定稿。

### 5. Stage 5：经验回流飞轮（`kb/flywheel.py`）
- 每次任务完成后，自动聚合 Stage 4 大模型对小模型初稿做出的高频有效修正（例如小模型反复把 `deliver on promises` 译成“兑现应许”，大模型反复改为“成就应许”）；
- 自动生成待审候选包（`candidate` TSV / 黄金范例草案），并跑历史留出样本与 `contrasts.json` 冲击测试（确认不引发新误触）；
- 经架构师或用户一键批准后晋升为 `verified / locked`，写入 `sources/` 并重建 `knowledge-rules.sqlite3`。

---

## 六、第三方模型与异构路由声明式配置规范

配置全部外置到 `config/models.toml` 与 `config/routing.toml`（仓库仅提交 `*.example.toml` 模板，本地密钥**仅通过环境变量或仓库外凭证文件加载，严禁入库**）：

```toml
# config/models.example.toml（结构规范示例）
[providers.deepseek]
protocol = "openai_compatible"
base_url = "https://api.deepseek.com/v1"
api_key_env = "DEEPSEEK_API_KEY"
supports_prompt_cache = true

[providers.bailian]
protocol = "openai_compatible"
base_url_env = "BAILIAN_BASE_URL"
api_key_env = "BAILIAN_API_KEY"
free_tier_guard = true

[providers.anthropic]
protocol = "anthropic"
api_key_env = "ANTHROPIC_API_KEY"
supports_prompt_cache = true

[providers.gemini]
protocol = "gemini_or_openai_compatible"
api_key_env = "GEMINI_API_KEY"
supports_prompt_cache = true

[providers.openai]
protocol = "openai_compatible"
api_key_env = "OPENAI_API_KEY"
supports_prompt_cache = true

[models.deepseek_v4_pro]
provider = "deepseek"
model_id = "deepseek-v4-pro"
role_tags = ["draft_strong"]
thinking = "off"
input_microyuan_per_1m = 9500000      # 示意单价，按实盘维护
cached_input_microyuan_per_1m = 300000
output_microyuan_per_1m = 28500000
max_output_tokens = 4096

[models.qwen_max]
provider = "bailian"
model_id = "qwen4-max"
role_tags = ["draft_strong"]
thinking = "off"
response_format = "json_object"
max_output_tokens = 4096

[models.opus_5_5]
provider = "anthropic"
model_id = "claude-opus-5-5"
role_tags = ["polish_voice", "high_rewrite"]
thinking = "high"
max_output_tokens = 4096

[models.gemini_neon]
provider = "gemini"
model_id = "gemini-4-neon"
role_tags = ["polish_voice", "audit_logic", "high_rewrite"]
thinking = "high"
max_output_tokens = 4096

[models.gpt_6_3_astra]
provider = "openai"
model_id = "gpt-6.3-astra"
role_tags = ["audit_logic", "high_rewrite"]
thinking = "high"
max_output_tokens = 4096
```

```toml
# config/routing.example.toml（按体裁路由配置示例）
[budget]
default_run_cap_microyuan = 50000000  # 单次作业预算硬上限，超额熔断停止
dry_run_default = false

[routes.prophetic]
draft_low_med = ["deepseek_v4_pro", "qwen_max"]
high_direct_rewrite = ["opus_5_5", "gemini_neon"]
polish_patch = ["opus_5_5", "gemini_neon"]
optional_logic_audit = []             # 出版级再开启 ["gpt_6_3_astra"]

[routes.ancient_lit]
draft_low_med = ["deepseek_v4_pro", "qwen_max"]
high_direct_rewrite = ["gemini_neon", "opus_5_5"]
polish_patch = ["opus_5_5", "gemini_neon"]
optional_logic_audit = ["gpt_6_3_astra"]

[routes.sermon]
draft_low_med = ["deepseek_v4_pro", "qwen_max"]
high_direct_rewrite = ["opus_5_5", "gemini_neon"]
polish_patch = ["opus_5_5", "gemini_neon"]
optional_logic_audit = []
```

---

## 七、角色分工矩阵与五轮演进路线图

### 1. 架构师（Antigravity）vs 执行家（Codex）权责切分

| 任务性质 | 归属 | 典型内容 |
| --- | --- | --- |
| **严谨工程硬活（高确定性、可测试）** | **Codex** | SQLite Schema 实现与迁移脚本、KJV/TIPNR 数据解析与校验导入、Aho-Corasick 匹配器、6+1 确定性门控 `qa_gate.py`、多模型配置加载与微元账本 `ledger.py`、异构状态机 `pipeline.py`、CLI 兼容封装、全量离线单元测试与回归套件。 |
| **顶层设计与容易跑偏的高阶把关** | **Antigravity（兜底）** | 顶层架构与接口契约拍板、四大体裁风格宪法与和合本语感定调、黄金 Few-shot 范例筛选与校审、疑难神学术语/专名边界裁决、每轮 Code Review + 边界破坏性验收测试、A/B 盲评结果判读与下一轮路由调优。 |

### 2. 五轮迭代路线图（Round 01 – Round 05）

| 轮次 | 核心主题 | 关键交付物 | 硬验收指标 |
| :-: | --- | --- | --- |
| **Round 01** | **地基加固、缺陷止血与门控/配置解耦** | 修复 `Mark` 误触与 `style-guide` 差异审计；KJV 导入器 + 古英语归一化 `morphology.py`；6+1 门控 `qa_gate.py`（MQM 报告）；四体裁 TOML 配置骨架 `config.py`；通用账本 `ledger.py` + 多模型骨架 `providers.py`；修复 `enable_thinking` 硬编码并解锁 `revision.py` 异构接力。 | 原 `maintenance.validate` 100% 通过；新模块单测全绿；`lori-133` 不再误触人名马可；`qa_gate` 检出率覆盖专名/否定/短译/文言/翻译腔/举手标记。 |
| **Round 02** | **全圣经专名爆发、词表归一与体裁接入** | 基于双语 66 卷（及可选 STEPBible TIPNR）扩充 3,000+ 全圣经专名库；合并 `terms/word_senses/idiom/ALLUSIONS` 建 `knowledge-rules.sqlite3`（消除 39 处重叠）；Aho-Corasick 扫描器；四大体裁指南与 `ancient_lit` 接入 `christian-text-translations/GLOSSARY.md`。 | 专名覆盖率从 <5% 提升至 >90%（实测 `lori-133` 精准命中 `Nephilim/Goshen/Red Sea/LORD of Hosts`）；单篇扫描耗时 <50ms；词表零重复冲突。 |
| **Round 03** | **段落内联简报、风险路由与异构四级流水线** | `packet.py` 段落内联制包 + 直引预锚 + 动态黄金 Few-shot 注入；`triage.py` 段落风险分级器；`pipeline.py` 四级异构状态机（稀疏补丁 + `HIGH` 段破锚重塑 + 兼容网页聊天手动导出/导入）。 | Mock 端到端四级跑通；中断续跑幂等；Prompt 前缀缓存命中率设计 >70%；`HIGH` 段落正确绕过小模型。 |
| **Round 04** | **实证盲测、本地 ONNX QE 与串珠转正** | `eval/benchmark.py` 5 篇跨体裁（先知/古籍/证道）盲评对比套件；接入 `optional_qe.py`（吸收 `semantic_scan.py` 本地 ONNX 相似度）；`tsk-kjv.tsv.gz` 正式建表入库；依据实测校准路由阈值。 | 实测旗舰输出 Token 节省 ≥50%；严重语义错误数 ≤ 基线；盲读和合本语感胜+平率 ≥ 基线。 |
| **Round 05** | **经验飞轮、CAT 互通与全仓统一收口** | `flywheel.py` 终审补丁自动提取候选 + 冲击回归检验；TMX/TBX 标准导出导入；为 `elijahlist`、`christian-text-translations` 与新讲道集提供统一接入适配。 | 跑通一轮真实补丁回流闭环且回归测试零退化；全仓多项目共用单一 v2 底座。 |
