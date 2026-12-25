# 任务交接单（HANDOFF）

```yaml
CURRENT_ROUND: Round 05
ROUND_TITLE: 最终收口——语料边界精修、经验飞轮闭环、TBX/TMX 标准互通、一键总检与全仓操作手册
BALL_OWNER: NONE (PROJECT COMPLETE)
STATUS: COMPLETED_AND_ACCEPTED
ISSUED_BY: Antigravity (Architect)
ISSUED_AT: 2026-12-21
PROTOCOL_VERSION: v1.0
PREVIOUS_ROUND_VERDICT: Round 04 ACCEPTED (见 deliveries/round-04-review.md)
FINAL_VERDICT: Round 05 ACCEPTED — Translation KB v2 全五轮重构圆满结项 (见 deliveries/round-05-review.md)
```

> **致 Codex（收球必读）**：Round 04 已通过架构师独立复核与 190/190 全量测试，**正式签发 `ACCEPTED`**（详见 [deliveries/round-04-review.md](deliveries/round-04-review.md)）。尤其表扬你在 `kb/transport.py` 中严密的防泄密与计费护栏，以及主动堵住 `argparse` 长参数缩写漏洞的工程敏锐度！
>
> **Round 05 是本次 v2 架构重构的最终收口轮（Final Capstone）**：
> 1. 落地 Round 04 审出的 4 项语料边界与计费精修（`T5.1`）；
> 2. 建成受控经验飞轮 `kb/flywheel.py`（补丁采集 → 冲击回归检验 → 受控晋升，`T5.2`）；
> 3. 建成纯标准库 CAT 开放标准互通模块 `kb/cat_exchange.py`（TBX 术语库 + TMX 1.4b 翻译记忆，`T5.3`）；
> 4. 补齐 `cli.py` 子命令、一键全量自检 `maintenance/validate_v2.py` 与面向真实日常使用的完整手册 `translation-kb/README_V2.md`（含 `elijahlist` / `christian-text-translations` / 讲道集的**非侵入式接入配方**，`T5.4`）；
> 5. 全量离线单测通过并提交终验报告 `deliveries/round-05-report.md`（`T5.5`）。
>
> **严正重申**：全程坚持 **Python 3.11+ 标准库 + SQLite FTS5**、**0 真实付费 API 调用**、**0 禁动区触碰**、**全程使用 `python -B` 避免污染 `__pycache__`**，临时文件全部置于 `D:\AntigravityTemp\translation-kb-v2\` 并在完工前清理完毕。

---

## 一、授权范围与禁动区（红线边界）

### 允许创建或修改的文件范围
- `translation-kb/config/qa_patterns.toml`（仅 `T5.1`：`Mark` 排除列表与 `ARCHAIC_REGISTER` 豁免「乃是」）
- `translation-kb/data/knowledge-rules.sqlite3`（仅 `T5.1` 重编并保持 `translation_memory = 0` 且 `--check` 退出码 `0`）
- `translation-kb/kb/segmenter.py`（仅 `T5.1`：中文独立出处行译本名识别）
- `translation-kb/kb/config.py`、`translation-kb/kb/ledger.py`、`translation-kb/kb/transport.py`（仅 `T5.1`：向后兼容的可选 `cache_write_input_microyuan_per_1m` 费率与 Anthropic 写入计费）
- `translation-kb/kb/flywheel.py`（新增：`T5.2` 经验飞轮采集、冲击回归检验与受控晋升引擎）
- `translation-kb/kb/cat_exchange.py`（新增：`T5.3` 纯标准库 TBX / TMX 导出与安全导入模块）
- `translation-kb/cli.py`（仅 `T5.4`：挂载 `flywheel` 与 `cat` 两个离线子命令）
- `translation-kb/maintenance/validate_v2.py`（新增：`T5.4` 一键 v2 全量健康自检入口）
- `translation-kb/README_V2.md`（新增：`T5.4` v2 完整操作手册与全仓非侵入式接入配方）
- `translation-kb/maintenance/tests/test_v2_*.py`（新增 `test_v2_flywheel.py`、`test_v2_cat_exchange.py`、`test_v2_validate_v2.py` 及在既有测试中追加 `T5.1` 回归用例）
- `translation-kb/_collab/deliveries/round-05-report.md`（本轮最终交付报告）
- `translation-kb/_collab/HANDOFF.md`（仅更新顶部状态卡与末尾回执）

### 严禁修改的禁动区（只读参考，禁止任何写入）
- `translation-kb/bible-style.sqlite3`（继续保持 SHA-256 = `69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B` 零改动！）
- `translation-kb/data/scripture-canon.sqlite3`（继续保持 SHA-256 = `5B76BEA580F0D9841D679D0EB498C9E280DCDE55EA5A05C327E6F4D84859B1C2` 零改动！）
- `translation-kb/sources/guides/**`、`translation-kb/sources/exemplars/seed-exemplars.tsv`（SHA-256 = `E94E2B41644D01A344E5557BCF3F814F9AC1D75B314AADA30111F1E1238DE3B4` 零改动！飞轮晋升测试必须写入外部临时副本，**禁止改写仓库内 `sources/` 底稿**！）
- `translation-kb/README.md` 与全部旧入口：`lookup.py`、`check_terms.py`、`scripture.py`、`revision.py`、`model_worker.py`、`examples/**`
- 仓库内所有其他项目与已交付资产：`task/translations/elijahlist/**`、`christian-text-translations/**`、`bible/translation/kb-review/**`、既有译稿与 EPUB、任何真实凭证文件
- 严禁执行 `git add / commit / push`

---

## 二、精确任务拆解（T5.1 – T5.5）

### T5.1：落地 Round 04 四项架构师裁决并重编规则库
1. **扩展 `Mark` 祈使/及物排除 (`config/qa_patterns.toml`)**：
   - 将 `[exclude_after_name]` 的 `Mark` 改为：
     `Mark = '\s+(?i:my|your|the|these|those|well|this|it|that|me|him|them|how|what)\b'`
   - 回归断言：`"Mark well the apostle's word."`、`"Mark this truth carefully."` 不再报 `PROPER_NAME_MISSING`；`"Mark wrote the Gospel."`、`"According to Mark, ..."` 仍准确检出 `马可`。
2. **豁免纯正和合本「乃是」(`config/qa_patterns.toml`)**：
   - 将 `[register]` 的 `ARCHAIC_REGISTER` 中 `乃[是以当如]` 改为 **`乃[以当如]`**（其余模式一字不动）。
   - 回归断言：`"这原不是出于人，乃是出于神。"` 及 `ex-sermon-003` 不再误报 `ARCHAIC_REGISTER`；`"乃当"` / `"乃如"` / `"夫惟"` / `"盖因"` 仍准确检出。
3. **中文独立经文出处行识别 (`kb/segmenter.py`)**：
   - 升级 `_kind()`：在检测到经文章节引用且移除引用本身后，除既有 `(原文引...)` 模式外，额外安全剥离常见中文圣经译本标签及其附带英文缩写括号（例如：`新英王钦定本`、`英王钦定本`、`钦定本`、`扩充版圣经`、`扩充版`、`扩大版圣经`、`扩大版`、`和合本修订版`、`和合本`、`新国际版`、`新译本`、`标准修订版`、`新美国标准版`、`当代译本`、`现代中文译本`、`吕振中译本`、`思高本`、`七十士译本`，以及可附带的 `[(（]?(?:NKJV|KJV|AMPC|AMP|NIV|ESV|WEB|NASB|NLT|NRSV|RSV|LXX|CUV|RCUV)[)）]?`）。
   - **反误伤硬约束**：若剩余文本含非译本标签的普通汉字评注（如 `"约翰福音15:1-12，这是主在受难前的重要教导。"`），**必须继续判为 `body`**，不可误吞为 `citation`！
   - 实稿验证：`Lori 128` 中的 `约翰福音15:1-12，新英王钦定本（NKJV）` 正确归类为 `citation`，且 `kb.pipeline.gate_document` 对 `Lori 128` 实稿实现 `aligned=True`（段数完全对齐）！
4. **向后兼容的 Anthropic 缓存写入溢价费率 (`kb/config.py` / `kb/ledger.py` / `kb/transport.py`)**：
   - `kb/config.py`：`RATES` 新增可选非负整数字段 `cache_write_input_microyuan_per_1m`（可省略，省略时等价于 `input_microyuan_per_1m`）。
   - `kb/ledger.py`：
     - `costs` 表兼容支持 `cache_write_rate INTEGER`（新建库含该列；打开旧账本时若缺该列则安全 `ALTER TABLE costs ADD COLUMN cache_write_rate INTEGER` 并在读取 `NULL` 时回退 `input_rate`，保证旧账本 100% 向前兼容）；
     - `reserve()` 预留上界使用 `max(normal, cache, cache_write)`，覆盖 1.25x / 2x 缓存写入溢价；
     - `settle(..., cache_write_tokens: int = 0)` 新增可选默认参数，校验 `cached_tokens + cache_write_tokens <= prompt_tokens`，按 `(prompt - cached - cache_write) * normal + cached * cache + cache_write * cache_write_rate + completion * output` 向上取整（微元）精确结算。
   - `kb/transport.py`：Anthropic 协议调用 `ledger.settle()` 时传入 `cache_write_tokens=usage.get("cache_creation_input_tokens", 0)`。
5. **重编 `data/knowledge-rules.sqlite3`**：
   - 运行 `python -B -m maintenance.build_knowledge` 与 `--check`，确认退出码 `0` 且 `style_exemplars = 29`、`translation_memory = 0`。

---

### T5.2：经验飞轮闭环引擎 `kb/flywheel.py`（采集 → 冲击回归检验 → 受控晋升）
落地 `ARCHITECTURE_V2.md` 规划的自进化经验飞轮，严守“**只从已接受的终审补丁提炼、必须过回归冲击检验、默认只读预览、严禁擅改构架师锁区**”铁律：
1. **`harvest_patches(job_dbs, *, out_dir, kb_db=None, min_freq=1, mark_exported=False) -> dict`**：
   - 校验所有 `job_dbs` 与 `out_dir` 均严格位于 `translation-kb/` 源码树外；
   - 读取各作业库中 `patches WHERE accepted=1 AND flywheel_exported=0`（联查 `segments` 与 `job` 获取 `profile_id`、`book_id`、`chapter_id`、`raw_en`、`draft_zh`、`final_zh`、`verify_json`）；
   - 按 `(profile_id, normalized(source_span), after_zh, mqm_category)` 聚合出现频次、涉及篇数及上下文样本，并按 `mqm_category` 自动分流为候选记录（均带唯一确定性 `candidate_id`、建议目标类型 `target_type` ∈ `{"decision", "lexicon", "qa_pattern", "exemplar"}`、默认 `approved: false`）：
     - `Terminology/*` → `lexicon`（高频）或 `decision`（单篇特例）；
     - `Style/Register` → `qa_pattern`（反翻译腔/禁用语域候选）或 `decision`；
     - `Accuracy/*` / `Intertext/*` / 其他 → `decision`；
     - 同时从 `verify_json` 为 `critical == 0` 且存在 `accepted=1`（`severity IN ('critical','major')`）补丁的段落自动提炼 `exemplar` 草案（含 `source_en = raw_en`、`target_zh = final_zh`、`bad_draft_zh = draft_zh`、`craft_notes` 汇总补丁理由）。
   - 仅当 `freq >= min_freq` 的候选进入输出；在 `out_dir` 原子写出 `flywheel-candidates.json` 与人类审阅清单 `flywheel-review.md`（若目标已存在则拒绝覆写）；
   - **幂等导出锁**：仅当显式传入 `mark_exported=True` 且外部候选文件原子落盘成功后，才在事务内将已采集的 `patch_id` 标记为 `flywheel_exported=1`。
2. **`check_impact(candidates_or_path, *, kb_db=None, canon_db=None) -> dict`**：
   - 离线加载 `data/knowledge-rules.sqlite3`（及 `data/scripture-canon.sqlite3`），对每条候选逐一运行 4 项确定性冲突与回归检验：
     1. **词表重复/冲突检查**：对 `lexicon` / `decision` 候选检查其触发短语是否与现有 `lexicon_trigger` 或 `proper_names` 在兼容 `profile_scope` 下重叠，标记 `CONFLICT_EXISTING_TRIGGER`（提示人工审定是否合并异写，非直接报错）或 `SAFE_NEW`；
     2. **正则与黄金范例防误伤检查**：对含 `pattern_en` 或 `regex_zh` 的候选，先验证正则合法且不匹配空串；若为 `qa_pattern`（惩罚/拦截类中文正则），必须扫描全库 **29 条 `style_exemplars` 的 `target_zh`**——**只要命中任意一条已审定黄金译文，立即标记 `REGRESSION_HITS_EXEMPLAR` 且设置 `blocked=True`**！
     3. **回声护栏复核**：对 `decision` / `lexicon` / `exemplar` 候选复核 `echo_guard.check_edit`，确保候选推荐本身不越权补全未引经文；
     4. **结构与完整性检查**：校验 `profile_id` 合法、非空字段齐全，输出逐条 `status`（`READY_FOR_REVIEW` / `CONFLICT_REVIEW` / `BLOCKED_REGRESSION`）、命中样本清单与汇总计数。
3. **`promote_candidates(candidates_path, *, sources_dir=None, decisions_tsv=None, exemplars_tsv=None, ids=None, dry_run=True) -> dict`**：
   - **强制前置门槛**：内部必须先调用 `check_impact()`；任何 `blocked == True` 或未明确标记 `approved == True` 的候选一律拒绝晋升；
   - **禁动区代码级硬锁**：明确拒绝写入 `sources/exemplars/seed-exemplars.tsv` 与 `sources/guides/**`（无论通过相对路径还是符号链接/绝对路径传入，均抛 `ValueError`）；默认目标仅限 `editorial-decisions.tsv`（`decision` 候选）与 `reviewed-exemplars.tsv`（`exemplar` 候选）；
   - **默认 `dry_run=True`**：只返回预计追加的行和冲击报告，不写磁盘；
   - **`dry_run=False` 原子编译校验**：先将拟修改的 TSV 在隔离副本目录合成后，调用 `maintenance.build_knowledge.compile_into(sqlite3.connect(":memory:"), staged_sources)` 做全库编译与外键/正则/唯一性验证；**只有内存全编 100% 通过**，才原子替换目标 TSV，失败则零修改！

---

### T5.3：开放 CAT 标准互通模块 `kb/cat_exchange.py`（纯标准库 TBX & TMX 1.4b）
采用纯 Python 标准库 `xml.etree.ElementTree` 实现与 OmegaT / MemoQ / Trados 等专业 CAT 生态的双向开放互通（零第三方 XML 依赖）：
1. **TBX 术语库导出 (`export_tbx(out_path, *, profile="all", include_canon_names=False, kb_db=None, canon_db=None) -> dict`)**：
   - 导出符合 **TBX-Basic (ISO 30042)** 结构的 UTF-8 XML（声明 `<?xml version="1.0" encoding="UTF-8"?>`，根元素 `<martif type="TBX-Basic" xml:lang="en">` + `<martifHeader>` + `<text><body><termEntry id="...">`）；
   - 每条术语包含 `<descrip type="profileScope">`、`<descrip type="constraintLevel">`、`<descrip type="note">`、`<descrip type="boundary">`、`<descrip type="sourceRef">`，以及 `<langSet xml:lang="en">`（全部触发词 `<tig><term>...</term></tig>`）与 `<langSet xml:lang="zh-Hans">`（主译 + 异写 `<termNote type="administrativeStatus">preferredTerm-admn-sts / admittedTerm-admn-sts</termNote>`）；
   - 当 `include_canon_names=True` 时，附加导出 `scripture-canon.sqlite3` 的 1,052 条双证圣经专名（清晰标注 `id="canon-..."` 与 `first_ref`）；
   - 强制 `out_path` 位于 `translation-kb/` 目录外且不覆盖已有文件（原子写入），返回导出条目数统计。
2. **TMX 1.4b 翻译记忆导出 (`export_tmx(out_path, *, job_dbs=(), kb_db=None, include_exemplars=False, allow_warnings=False) -> dict`)**：
   - 导出标准 **TMX 1.4b** UTF-8 XML（`<tmx version="1.4">`, `<header creationtool="translation-kb-v2" segtype="paragraph" o-tmf="sqlite" adminlang="en" srclang="en" datatype="plaintext"/>`, `<body><tu tuid="...">`）；
   - 支持合并导出：① 已终检通过的外部 `job.sqlite3`（自动复用 `parent_seg_no` 合并逻辑，将拆分长段合回完整自然段英中对，跳过 `divider`/`metadata`）；② `kb_db` 中的 `translation_memory` 表；③ 可选 `include_exemplars=True` 导出 `style_exemplars` 黄金句对；
   - 按 `source_hash` 去重，原子写入源码树外新文件（不覆盖已有文件）。
3. **TMX 1.4b 安全导入 (`import_tmx(tmx_path, target_kb_db, *, default_profile="prophetic", default_book="other", verified_by="tmx-import") -> dict`)**：
   - **安全 XML 解析**：读取文本后首先硬拒绝包含 `<!DOCTYPE`、`<!ENTITY` 的 XML（防 XXE / 实体炸弹），仅解析 `<tu>` / `<tuv>` / `<seg>` 与 `<prop>`；
   - **严禁误写交付库**：检查 `target_kb_db` 必须存在且含 `translation_memory` 表；**若 `target_kb_db` 指向仓库内交付库 `translation-kb/data/knowledge-rules.sqlite3`（或 `bible-style.sqlite3` / `scripture-canon.sqlite3`），拒绝默认直接覆写**（除非调用方指向源码树外的独立记忆库/副本，或在明确隔离测试路径下调用；仓库交付库始终保持 `translation_memory = 0` 以维持 `build_knowledge --check` 零差异！）；
   - 按 `source_hash = sha256(f"{profile}\0{normalized_en}")` 去重写入 `translation_memory`（`tm_id = "tm-" + source_hash[:16]`），重复项幂等跳过，返回 `{inserted, skipped, invalid}`；
   - 验证：将 TMX 导入到临时副本库后，确认 `maintenance.build_knowledge.build(副本路径)` 仍会如期触发 `"Refusing to replace a database containing translation memory"` 保护，绝不会静默擦除用户积累的记忆库！

---

### T5.4：CLI 整合、一键全量自检 `maintenance/validate_v2.py` 与操作手册 `README_V2.md`
1. **扩展 `cli.py`（保持 100% 向后兼容）**：
   - 新增 `flywheel` 子命令组（`allow_abbrev=False`）：
     - `python -B cli.py flywheel harvest JOB [JOB ...] --out-dir DIR [--min-freq N] [--mark-exported]`
     - `python -B cli.py flywheel check CANDIDATES_JSON [--json]`
     - `python -B cli.py flywheel promote CANDIDATES_JSON [--ids ID ...] [--apply] [--decisions-tsv PATH] [--exemplars-tsv PATH]`（默认干跑预览，须显式 `--apply` 才写盘且受禁动区保护）
   - 新增 `cat` 子命令组（`allow_abbrev=False`）：
     - `python -B cli.py cat export-tbx --out FILE [--profile PROFILE] [--include-canon-names]`
     - `python -B cli.py cat export-tmx --out FILE [--job JOB ...] [--include-exemplars] [--allow-warnings]`
     - `python -B cli.py cat import-tmx TMX_FILE TARGET_DB [--profile PROFILE] [--book BOOK] [--verified-by NAME]`
2. **新增一键全量自检 `maintenance/validate_v2.py`**：
   - 支持 `python -B -m maintenance.validate_v2`（可选 `--json`）：
     1. 校验旧库 `bible-style.sqlite3` SHA-256 精确等于 `LEGACY_SHA` 且 `integrity_check = ok`；
     2. 校验 `data/scripture-canon.sqlite3` 完整性、外键、`proper_names >= 1000`、`crossrefs > 60000`、CUV/WEB 各 66 卷且 FTS5 对齐；
     3. 调用 `maintenance.build_knowledge.check()` 校验 `data/knowledge-rules.sqlite3` 与全部底稿 100% 逐行一致；
     4. 校验 4 大体裁配置、示例模型/路由配置及 5 份 `sources/guides/*.md` 全部合法且无明文密钥；
     5. 运行全量 `unittest` 发现套件（覆盖全部 `test_*.py`，要求 0 失败、0 错误、0 跳过）；
     6. 汇总打印清晰结构化状态，全绿退出 `0`，任何一项失败非零退出。
3. **撰写完整操作手册 `translation-kb/README_V2.md`（不改动旧 `README.md`）**：
   - 结构精炼、命令全部实测可复制，涵盖：
     - ① v2 三库架构与四大体裁（`prophetic` / `ancient_lit` / `sermon` / `theology`）概览；
     - ② 离线快速上手（`canon` / `lexicon` / `triage` / `packet` / `gate`）；
     - ③ **工作流 A：0 API 费用网页会员接力翻译**（`pipeline init` → `export-stage` → `import-stage` → `gate` → `verify` → `export`）；
     - ④ **工作流 B：受控 API 实盘批量翻译**（外部 `models.toml`/`routing.toml` + 环境变量密钥 + `--dry-run` → `--live --confirm-live-budget --ledger` 预算熔断、缓存写入单价与异常对账）；
     - ⑤ 盲评对比（`eval.benchmark blind/score`）、可选本地 ONNX QE 与可选 KJV 底本导入（`import_kjv.py` + `build_canon.py --kjv`）；
     - ⑥ 经验飞轮（`flywheel harvest/check/promote`）与 CAT 互通（`cat export-tbx/export-tmx/import-tmx`）及记忆库防覆盖保护说明；
     - ⑦ **全仓多项目非侵入式接入配方（Recipes）**：清晰给出 `task/translations/elijahlist/`、`christian-text-translations/` 与讲道集/神学著作如何通过 `cli.py` 或 `kb.packet` / `kb.pipeline` 复用单一 v2 底座（含推荐 `--profile`、`--max-body-words`、外部作业库与外部账本路径范式，不修改那些项目文件）；
     - ⑧ 每日发布/改动后一键巡检命令（`python -B -m maintenance.validate_v2`）。

---

### T5.5：全量离线单测、真实飞轮演练与 Round 05 最终交付报告
1. **新增 / 补齐离线测试套件**（全部在 `D:\AntigravityTemp\translation-kb-v2\` 下创建临时库并清理，0 外网、0 真实费用）：
   - `test_v2_qa_gate.py`、`test_v2_segmenter_intertext.py`、`test_v2_ledger_providers.py`、`test_v2_transport_live_loopback.py`：补齐 `T5.1` 全部 4 项裁决的正反例（含 `Lori 128` 实稿 `gate_document` 对齐验证与 Anthropic 1.25x `cache_write_input_microyuan_per_1m` 精确结算及旧账本兼容验证）；
   - `test_v2_flywheel.py`：完整走通“外部合成终审 `job.sqlite3` → `harvest` → `check_impact`（拦截误伤黄金范例的坏规则 + 识别词表冲突）→ 外部临时 `sources/` 副本 `promote`（含默认干跑、未审拒收、禁动区拒绝、内存编译验证、晋升后零退化）”闭环 + CLI 测试；
   - `test_v2_cat_exchange.py`：验证 `export_tbx`（按体裁与含 `canon` 专名）、`export_tmx`（含分片合并后段落与 `exemplars`）、`import_tmx`（幂等去重、拒收 XXE/DOCTYPE、拒绝直接写交付库、导入副本后触发 `build_knowledge` 防覆盖保护）+ CLI 测试；
   - `test_v2_validate_v2.py`：验证 `maintenance.validate_v2` 各子检查及损坏配置/摘要不符的负例拦截。
2. **终验命令清单（全部须以 `python -B` 实跑退出码 `0`）**：
   - `python -B -m maintenance.validate`
   - `python -B -m maintenance.build_knowledge --check`
   - `python -B -m maintenance.validate_v2`
   - `python -B -m unittest discover -s maintenance/tests -p "test_*.py" -v`
   - `git status --short` 与三库 + 种子 SHA-256 核对（确保零禁动区改动、零临时文件残留）。
3. **提交最终交付报告**：写入 `translation-kb/_collab/deliveries/round-05-report.md`，将本文顶部状态卡改回 `BALL_OWNER: ARCHITECT` / `STATUS: READY_FOR_ARCHITECT_REVIEW`，在末尾填写回执交球给 Antigravity 做最终结项总验！

---

## 三、本轮验收硬标准（DoD）

| 序号 | 验收项 | 量化/硬指标 |
| :-: | --- | --- |
| 1 | 旧库、正典库与禁动区保护 | `bible-style.sqlite3`、`data/scripture-canon.sqlite3`、`seed-exemplars.tsv` SHA-256 零变动；禁动区 0 写入。 |
| 2 | T5.1 四项裁决精修 | `Mark well` 0 误报；「乃是」0 误报；`Lori 128` 实稿 `gate_document` `aligned=True`；Anthropic `cache_write` 费率精确结算且旧账本兼容；`build_knowledge --check` 退出码 `0`。 |
| 3 | T5.2 经验飞轮闭环 | 跑通 `harvest → check_impact → promote` 全链路；坏规则误伤 29 条范例 100% 被阻断；`seed-exemplars.tsv` / `guides/*.md` 写入被硬拦截；内存编译校验通过才落盘。 |
| 4 | T5.3 CAT 开放标准 | 生成良构 TBX-Basic 与 TMX 1.4b XML；TMX 安全导入幂等去重、拦截 DOCTYPE/XXE、保护交付库与非空记忆库。 |
| 5 | T5.4 总检与操作手册 | `python -B -m maintenance.validate_v2` 退出码 `0`；`README_V2.md` 覆盖全部核心工作流与多项目非侵入式接入配方。 |
| 6 | 全量回归与清洁收口 | `maintenance.validate` 与 `unittest discover` 100% 全绿（0 失败 0 错误 0 跳过）；临时文件清理干净；0 真实付费调用。 |

---

## 四、Codex 回执区（完工时填写）

- [Round 05 最终交付报告](deliveries/round-05-report.md) · [v2 操作手册](../README_V2.md)
- 四项裁决均已落地。Lori 128 已对齐，缓存写入溢价与旧账本兼容通过。经验回流仅晋升至外部副本，交付规则库仍为 29 条范例、0 条翻译记忆。
- 四条终验命令及总检 JSON 模式均退出 0。全量 218 项通过，0 失败、0 错误、0 跳过。TBX 全量 2,548 条，演练 TMX 首次导入 30 条，重复跳过 30 条。
- 旧库、正典库与范例种子 SHA-256 均未变。本轮临时产物已清理，0 真实 API 费用，未提交或推送。未联调的真实服务与 CAT 客户端等边界见报告第 6 节，待架构师结项总验。
