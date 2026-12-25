# Translation KB 协作交接单（HANDOFF）

- `CURRENT_ROUND`: `Round 08 (Revised Draft)`
- `BALL_OWNER`: `ARCHITECT`
- `STATUS`: `REVISED_PLAN_PENDING_CONSENSUS`
- `ARCHITECT`: Antigravity
- `EXECUTOR`: Codex
- `UPDATED_AT`: `2026-12-25 20:35 UTC+8`
- `LAST_REVIEW`: [deliveries/round-07-review.md](deliveries/round-07-review.md)（**Round 07 `ACCEPTED`** + **G0 跨平台基线修复 `45c24db` 已合入推送**，Windows/Linux `243/243` 全绿）
- `CONSENSUS_BASIS`: [TRILATERAL_CONSENSUS_V25.md](TRILATERAL_CONSENSUS_V25.md) · [UPGRADE_PLAN_NEXT.md](UPGRADE_PLAN_NEXT.md)（2026-12-25 融合修订版）

> **当前暂停提示**：本交接单已结合外部多方评审（异写四分法、家族级留出集前置冻结、双盲核验 `unknown` 与轻量命题卡、非教条化 `cuv_density`）完成修订，当前处于 **`REVISED_PLAN_PENDING_CONSENSUS`（待项目主集思广益与三方确认）** 状态；**尚未授权开工**，待项目主拍板并将 `BALL_OWNER` 切换为 `CODEX` 后再执行。

---

## 一、Round 07 验收结论与本轮背景

Round 07（Phase 1）全部 10 项发布保护、账务真相与公共经文解析底座均已通过架构师独立复核与对抗探针验证，正式签署 **`ACCEPTED`**（详见证据：[round-07-review.md](deliveries/round-07-review.md)）。

现在按三方共识蓝图正式启动 **Round 08（Phase 2：实体消歧、双层语义核验协议与四体裁深度，`U2.1`–`U2.5`）**，覆盖整改项 **`R06, R14（历史旧稿诊断）, R15, R16, R17, R21, R29, R35`**、**`R36`（篇内实体记忆与跨章接口）**，并顺手收口 Round 07 评审结转的 3 项轻微 P2 优化。

架构师已按 `D5=A` 预先起草并校验了首批神学与讲道领域词表（项目主保留 `P1` 终审权），零冲突可直接纳入 `U2.4` 编译：
- `sources/lexicon/theology-terms.tsv`（68 条系统神学/历史神学/护教学核心互斥术语）
- `sources/lexicon/sermon-terms.tsv`（47 条讲道呼告/释经衔接/讲台劝勉与礼仪祝祷惯用语）

---

## 二、Round 08 详细任务单（U2.1–U2.5）

### `U2.0`（前置防污染）：家族级盲评留出集索引与错借/异写基准冻结

- 按 `family_id`（作品/作者/转载去重家族）在仓库外或脱敏索引中冻结四体裁盲评留出集清单（含 `sample_id, family_id, profile, source_sha256`，私有正文不入公共仓库），保证留出样本永不进入规则、范例或后续记忆库；
- 建立 30–50 条最小对比错借与异写边界基准集（覆盖 `armor` 三义、`LORD/lord`、`Syria`、`Anointed`、`Hebron`、`Arius`、`Mark`、篇内当代同名人物等），作为 `U2.1` 及 Round 09 记忆试验的回归锚点。

### `U2.1`（R06, R15, R35 + R36 篇内/接口 + Round 07 P2 收口）：实体消歧、异写四分法与软提示净化

1. **Round 07 结转 3 项轻微 P2 收口**：
   - `config/qa_patterns.toml`：按架构师对 Report §6.3 的裁定，从默认 `[short_foreign]` 中移除 `Amen` 与 `Selah`（仅保留 `ancient_lit`、`theology` 正文的拉丁教义短语 `Sola Gratia`、`Ex nihilo`；个别书目确需保留英文 `Amen`/`Selah` 时通过 `qa_exempt_terms` 显式豁免）。
   - `kb/pipeline.py`（`resolve_segment`）：比对数字章节目字面量（`\d+[:：]\d+`）时，允许中文全角冒号 `：` 与英文半角 `:` 等价（如原文 `John 3:16` 接受 `约翰福音3：16` 或 `约翰福音3:16`），不改写人工输入文本，也不放宽 URL/邮箱/电话等其他字面量。
   - `kb/pipeline.py`（`status` 只读兼容）与 `kb/flywheel.py`（`_records`）：`status()` 查看只读未迁移 `v0` 作业库时支持只读降级返回基础状态（不因只读权限失败；写操作/修订时才备份并升级至 v1）；`flywheel._records` 无条件拦截 `final_zh` 中残留的 `qa_gate.FLAG`（即便 `verify_json` 为空也不放行）。

2. **`kb/lexicon.py` 五项实体消歧升级**：
   - **短专名大写地雷清零（R06）**：停止为 `len(phrase) <= 4` 的正典单名无条件注册全大写触发（覆盖全部 28 个 ≤3 字母及 132 个 ≤4 字母短名如 `Ai/Ar/Ur/Dan/Job`）；**全大写句本身（如 `"AI IS HERE."`、`"AR GLASSES AND UR CODE"`）绝不构成圣经语境证据**；仅当 `len(phrase) >= 5` 且所在子句处于全大写强调态，或命中正规首字母大写拼写（如 `Ai`、`Job`）时才按常规规则进入候选。
   - **行内经文引用跨度遮蔽（R06）**：词典扫描前，先用 `kb/segmenter.py` 公共经文解析器定位行内经文引用跨度并遮蔽，根治 `"Read Romans 5:1."` 误锁 `Romans → 罗马人`、`"Read John 3:16."` 误锁 `John → 约翰`，同时确保引用之外的真实人物/族群（如 `"John wrote to the Romans about John 3:16."` 中的主语 `John` 与宾语 `Romans`）仍可准确识别。
   - **篇级当代实体跟踪 + 跨章连续性接口（R06 + R36 前置）**：
     - 同一篇内首次出现当代全名或现代称谓（如 `Elon Musk`、`Kim Clement`、`President Trump`、`Pastor Mark`）时，记录篇级当代实体表；同篇后续段落单独出现其名/姓（如 `Elon`、`Clement`）时自动继承当代实体标签并降级为非锁定提示（`SOFT_HINT`），绝不回退锁成圣经人名（`以伦`、`革利免`）；
     - 若后续进入显式经文直引块（`quote_block`）或明确圣经语境（如 `Elon the Zebulunite`、`Clement in Philippians`），允许局部重置；
     - 在 `scan_text` / `build_packet` 预留只读可选参数 `continuity=None`（规范化 JSON/dict 结构：含 `contemporary_entities`、`speaker_aliases`、`locked_terms`、`open_threads` 等只读键），Round 08 默认为空、零副作用，为 Round 09 `U3.3` 跨章连续性复用提供稳定契约。
   - **`Mark` 排除规则精化（R06）**：在 `config/qa_patterns.toml` / `kb/lexicon.py` 精确区分祈使宾语（`Mark the day/date/word/words/spot` → 排除）与人物同位语（`Mark the evangelist/apostle/disciple/gospel writer` → 保留圣经人名 `马可`）。
   - **无 `cue` 泛义单词软提示净化（R35）**：对带有正面 `cue` 约束、且本次命中为单 token 触发（如 `sense-108` 的 `bless`、`sense-106` 的 `comfort`、`sense-019`/`sense-073` 的 `burden`、`sense-037`/`sense-046` 的 `mercy`、`sense-041` 的 `redeemer` 等短语/整句型词条）而在上下文窗口内零 `cue` 命中的情况，直接抑制不再降级输出 `SOFT_HINT`（如 `"May the LORD bless you."` 绝不再弹出“咒诅你们的，要为他祝福”）；在报告中诚实列明对既有测试与 `triage` 路由分流的影响。

3. **`sources/lexicon/canon-proper-names.tsv` 审定与“异写四分法”全链路落地（R06, R15 · 采纳外部评审升级）**：
   - **摒弃粗放 `allowed_forms = preferred ∪ variants`！** 在 `sources/lexicon/canon-proper-names.tsv`（或伴生关系字段/显式标签）中将全部含 `variants_zh` 的条目划分为四种关系并按规则执行：
     1. **`ORTHOGRAPHIC`（同所指拼写异体，允许自动放行）**：如 `Cyrus → 塞鲁士 / 古列`、`Reuben → 吕便 / 流便`、`Sea of Galilee → 加利利海 / 加利利的海`、`Goshen → 歌珊 / 歌珊地`、`Ammonites → 亚扪人 / 亚扪`；仅此类别在 `HARD_LOCK` 校验与补丁核验中放行 `allowed_forms`；
     2. **`EDITION_BOUND`（时代或底本绑定，严禁无条件互换）**：如 `Syria → 旧约亚兰 / 新约叙利亚`、`Salt Sea → 盐海 / 死海`；保留时代/底本边界告警，不盲目视为无条件等价；
     3. **`CONTEXT_SENSE`（语境/神学指称选择，统一 `CONTEXT_CHOICE`）**：`Anointed`（`受膏者` + `["受膏的人","基督"]`）、`LORD`（`耶和华` + `["主"]`）、`LORD of Armies` / `Lord of Hosts`（`万军之耶和华` + `["万军之主"]`）；附适用条件与反例，交语境与人工裁决；
     4. **`NOT_EQUIVALENT`（同形异人/异地或双时代冲突，严禁互换）**：如 `Hebron`（`人名/地名`，`希伯伦` vs `希伯仑`）与 `ancient-lit-terms.tsv` 中的 `Arius`（4 世纪教父史 `亚流` vs 马加比书斯巴达王 `阿利乌`）；编写负例断言确保绝不被当作可互换异写放行。
   - 重建 `data/scripture-canon.sqlite3` 并通过 `validate_v2` 校验。

---

### `U2.2`（R14 历史旧稿诊断与残缺日期识别）

- 在保持 Round 07 公共经文解析器对 Lori 125 章中 **119/125** 章纯规则对齐不退化的前提下，完善 `kb/segmenter.py` 与 `kb/qa_gate.py` 的历史旧稿结构诊断能力：
  1. **残缺日期识别与预警**：准确识别诸如 `-17-26`、`11-13-`、`2026-11-` 等异常残缺日期行，产出明确结构/元信息诊断告警（消除 `Lori 090` 式残缺日期与中文段错位互抵导致的假对齐）；
  2. **结构化旧稿诊断函数**（如 `segmenter.diagnose_alignment(en_text, zh_text, ...)`，并在 `cli.py gate` 输出或新增诊断视图中可见）：对 Lori 剩余 6 章（`63, 76, 90, 94, 126, 138`）及任意双语旧稿给出清晰病因归类（残缺日期、en-dash/短破折号标题差异、双偏移拆合段、译者推定出处等）；
  3. **真实性底线**：绝不把译者推定出处（如 Lori 138 `罗马书12:10—19（原文未标出处与版本，据经文措辞判定为 AMPC）`）伪装成显式原文引文；`attribution_kind()` 保持诚实区分 `explicit / unknown_version / inferred / commentary`。

---

### `U2.3`（R16, R17 双层语义核验协议 + 正式激活 Stage 4 `logic_audit`）

1. **Layer 1：成对否定意译例外 + 高危逻辑算子核查清单**
   - `config/qa_patterns.toml` & `kb/qa_gate.py`：
     - **严禁单边放行！必须采用英中成对校验**：
       - 英文含 `not ... until`（含 `did/do/does/will/would/shall/cannot/never ... until`）且中文含 `直到.*才`（且不含明显颠倒表达如 `之前就/以前就/早就`）→ 不误报 `NEGATION_DROPPED`；同时 `P08` 错译（`天亮之前，钟就响了。`）仍必被拦截！
       - 英文含 `none but` / `nothing but` / `no one but` 且中文含排他结构 `只有|唯有|唯独|仅|除了.{1,20}(?:之外|以外)` → 不误报 `NEGATION_DROPPED`；同时 `S08` 错译（`连牧人也听见了呼喊声。`）仍必被拦截！
       - 英文含 `fail(?:s|ed|ing)? to` 且中文含 `未能|没有|未曾|无法` → 正常放行；显式否定阳性对照（`P09`、`T09`）100% 继续拦截！
   - `kb/triage.py` & `kb/packet.py`：
     - 扩展高危逻辑算子检测，覆盖：部分否定（`not every/not all`）、必要条件（`only if`）、充分条件对比（`if ... fails / only if`）、嵌套引语否定、关系从句施受反转（`those who ... you`）、焦点限定（`Only X ...`）、让步/因果（`although/because`）、传闻/推测/情态（`it is rumored / perhaps / may reasonably`）、概念区分与命题归属（`distinguishes X from Y`、`objection/opponent/critics assumes/claims`）；
     - 除按规则计入风险理由外，在每段简报新增 **`verification_questions`（列表）**，每项含 `operator`、`anchor`、`question`（中文具体核查问题），随段落简报透传给 `polish_patch`、`high_rewrite` 及 `logic_audit`。

2. **Layer 2：产品化 `kb/semantic_audit.py` 并正式激活 Stage 4 `optional_logic_audit`**
   - 将仓库既有原型 `research/meaning.py` 的核心思想产品化为纯标准库核心模块 `kb/semantic_audit.py`：
     - **标准事实槽 Schema**：每段输出 `clauses` 映射，每条子句必含 `predicate`，按句抽取并校验 `speaker, agent, patient, polarity, scope_order, condition_direction, temporal_relation, modality, quantity_bindings, attribution, referent_role`；每槽必为 `{"value": str, "span": str}`（或二元组规范，统一写明契约），且 **`span` 必须逐字出现在各自对应文本中**（防编造证据，缺失或无法定位一律拒收）。
     - **严格双盲物理隔离（核心硬红线）**：
       - **Pass A（`logic_audit_source`）**：请求体**仅包含**英文待核段与 `verification_questions`（绝不含任何中文译稿）；产出源文事实表。
       - **Pass B（`logic_audit_target`）**：请求体**仅包含**中文定稿段与通用匿名槽位大纲（**绝不含英文原文、源文事实表、初译稿或任何源文槽位值！**）；产出译文事实表。
       - **Deterministic Python Diff + 轻量命题卡与 `unknown` 显式保留**：由纯 Python 归一化差分器比对同段源/译事实表，检出槽位冲突或 `unknown` / `?` 不确定槽，输出带 `seg_no`、`clause`、`slot`、`source_value`、`source_span`、`target_value`、`target_span`、`severity`、`code="SEMANTIC_AUDIT_MISMATCH"` 的结构化命题卡报告；**严禁将“两模型意见一致”当作独立真值**，无法判定处一律显式 `unknown → 转人工审读`；默认仅在高危段与含逻辑算子段启用（普通段支持按比例抽样校准漏检率，不默认全篇翻倍调用）。
   - **接入 `pipeline.py` / `packet.py` / `transport.py` / `cli.py`**：
     - 解除 Round 07 对非空 `optional_logic_audit` 的“未实现即报错”占位熔断：
       - 当 `routing.toml` 中该体裁 `optional_logic_audit` 为空 `[]` 时，跳过 Stage 4（零额外开销，向后兼容既有流程）；
       - 当 `optional_logic_audit` 非空时，支持网页接力（`export-stage logic_audit_source` / `import-stage logic_audit_source` → `export-stage logic_audit_target` / `import-stage logic_audit_target`）及受控 API / Mock / 本地 127.0.0.1 回环完整调度（继续遵守 Round 07 短事务、`request_id` 强绑定、防重键、预算预留与实账对账全部安全护栏！）；
       - 合并 `SEMANTIC_AUDIT_MISMATCH` 进 `verify_job`：存在未决 `critical` 语义冲突时置 `status='needs_review'`，`verify --strict` 返回退出码 `2`，阻断默认导出、TMX 与飞轮，须经 `reopen/resolve` + 重新验证（及按需重跑逻辑核验）后方可放行。
   - **40 组语义挑战 + 未见正反例离线回归**：
     - 只读加载 `_collab/deliveries/round-06-evidence/语义对照40组.csv`（严禁改动原快照！）+ 新建 ≥10 组全新未见跨体裁正反例；
     - 用确定性离线 Mock 双盲提取器运行全流程回放，验证：
       1. Pass B 请求体**绝对不包含**英文原文或源文槽位值（独立安全断言）；
       2. 全部 40 组 + 未见错译均可被 Layer 1（规则/经卷/校勘/数字/否定）或 Layer 2（双盲事实差分）精准检出；
       3. 全部 40 组 + 未见合意译法 **0 误拦**（`P08` 与 `S08` 合意译法不再误报 `NEGATION_DROPPED`，默认可导出）！

---

### `U2.4`（R21, R29 四体裁专属术语编译与死配置真落地）

1. **统一编译神学与讲道词表（R21）**：
   - 更新 `maintenance/build_knowledge.py`：
     - 将 `sources/lexicon/theology-terms.tsv`（68 条）与 `sources/lexicon/sermon-terms.tsv`（47 条）纳入 `sources_hashes` 与 `compile_lexicon` 统一编译；
     - 注意 `case_sensitive` 规则：`theology` 与 `sermon` 词条不同于古籍专名，除触发词含神圣代词/大写专称（`\b(?:My|Me|Your|His|LORD)\b`）外，默认按大小写不敏感匹配，确保句首大写与句中小写均可命中；
     - 重新编译 `data/knowledge-rules.sqlite3` 并通过 `build_knowledge --check`（确保 `translation_memory = 0`），验证四个体裁均具备实质专属词表或领域规则覆盖（`ancient_lit`、`theology`、`sermon` 均有独立体裁词条，`prophetic` 协同共享 `all` 惯用语与体裁裁决）。
2. **消灭 `config/profiles/*.toml` 全部死字段（R29 · 单参数差分验证）**：
   - `cuv_density`：在 `kb/packet.py` 中根据体裁的 `cuv_density`（`0.60 / 0.75 / 0.90`）动态生成体裁风格控制说明注入提示词（**明确其仅为实验性语域配置参数，绝不作为可计量的质量分数或自动放行门槛**，真实译质由后续忠实度/自然度/朗读可理解度分维度盲评裁定）；
   - `allow_typo_fix`：在 `kb/packet.py` 注入明确约束，并在 `kb/pipeline.py` 补丁/修订检查中对 `allow_typo_fix = false`（`ancient_lit`、`theology`）拒绝以“修正原文笔误/改写底本”为由的无依据篡改补丁（保留显式异文校勘记号则允许）；
   - `length_ratio_min` / `length_ratio_max`：按体裁在 `config/profiles/*.toml` 中配置有依据的差异化阈值（如 `ancient_lit` 适度放宽以容纳校勘注记、`theology` 收紧以防漏译定义、`prophetic`/`sermon` 适配口语韵律），确保 `kb/qa_gate.py` 始终按目标 `profile` 动态读取，彻底消除全局硬编码覆盖；
   - `qa_exempt_terms` & `qa_extra_forbidden_terms`：在 `kb/qa_gate.py` 完整贯通语域检查与短外文白名单；
   - **硬验收**：编写**单参数行为差分测试**——分别只改 `cuv_density`、`allow_typo_fix`、`length_ratio_min/max`、`qa_exempt_terms`、`qa_extra_forbidden_terms`、`qa_enabled_checks` 中任意单一字段，均可断言产生明确、可复现的运行时输出差异（0 死字段）。

---

### `U2.5`（全量离线验证、清理与交付报告）

1. 运行 `python -B -m maintenance.validate_v2`、`python -B -m maintenance.validate`、`python -B -m maintenance.build_knowledge --check` 全绿（0 错误/失败/跳过）；
2. 更新 `README_V2.md`（补充 `logic_audit` 网页双盲接力与 API 流程、神学/讲道词表、体裁配置真实语义与历史旧稿诊断命令）；
3. 清理 `D:\AntigravityTemp\translation-kb-v2\` 下全部本轮测试临时文件（仅保留既有 `canon_names_review_candidates.tsv`）；
4. 撰写 `_collab/deliveries/round-08-report.md`（必须包含：改动文件清单、新旧双库 SHA-256 与行数统计、全部测试数与退出码、`U2.1`–`U2.4` 逐项验证数据——含 Lori 6 章诊断明细、`bless` 净化路由影响、40 组 + 未见正反例检出/误报矩阵、单参数配置差分表、冻结区完整性校验）；
5. 完成后将本文件改回 `BALL_OWNER: ARCHITECT`、`STATUS: READY_FOR_ARCHITECT_REVIEW` 并停止等待架构师复核。

---

## 三、允许修改区与绝对冻结区

### 允许修改区（仅限以下范围）
- 核心模块：`kb/lexicon.py`、`kb/segmenter.py`、`kb/qa_gate.py`、`kb/triage.py`、`kb/packet.py`、`kb/pipeline.py`、`kb/transport.py`、`kb/flywheel.py`、`kb/config.py`、新增 `kb/semantic_audit.py`
- 命令行与构建脚本：`cli.py`、`maintenance/build_knowledge.py`、`maintenance/build_canon.py`（仅在需要同步 `canon-proper-names.tsv` 校验时微调）、`maintenance/validate_v2.py`（如行数基线更新）
- 配置与领域词表：`config/qa_patterns.toml`、`config/profiles/*.toml`、`sources/lexicon/canon-proper-names.tsv`（以及经架构师起草、如需修正格式可报备的 `sources/lexicon/theology-terms.tsv`、`sources/lexicon/sermon-terms.tsv`）
- 授权同步重编双库：`data/scripture-canon.sqlite3`（因 `canon-proper-names.tsv` 审定更新重编）与 `data/knowledge-rules.sqlite3`（因新词表、配置与 QA 规则更新重编，须通过 `--check` 且保持 `translation_memory = 0`）
- 文档与测试：`README_V2.md`、`maintenance/tests/test_v2_*.py`（可新增 Round 08 专项测试文件，严禁删弱既有测试断言）
- 交付报告：`_collab/deliveries/round-08-report.md` 与交回本 `HANDOFF.md`

### 绝对冻结区（严禁触碰）
- `bible-style.sqlite3`（SHA-256 必须保持 `69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B`）
- `sources/guides/**`（5 份体裁宪法与指南）
- `sources/exemplars/seed-exemplars.tsv`（SHA-256 必须保持 `E94E2B41644D01A344E5557BCF3F814F9AC1D75B314AADA30111F1E1238DE3B4`）
- `_collab/deliveries/round-06-evidence/**`（30 个只读快照文件与 `SHA256SUMS.txt`）
- `D:\AntigravityProjects\translation-kb-anchors\round05-baseline-20261221`（只读基线锚点）
- 全部旧版 v1 入口（`README.md`、`lookup.py`、`scripture.py`、`revision.py`、`model_worker.py`、`examples/lori-133.md` 等）及仓库其他项目目录
- **严禁调用任何真实付费外部 API，严禁执行 `git add / commit / push`，严禁硬编码任何密钥**；所有临时目录须在 `D:\AntigravityTemp\translation-kb-v2\` 下创建并在收尾清理，始终使用 `python -B`。
