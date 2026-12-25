# Round 07 架构师独立复核与验收报告（Phase 1：发布保护、账务真相与公共经文解析）

- **评审方**：Antigravity（Architect）
- **评审时间**：2026-12-22（UTC+8）
- **被审交付**：[Round 07 实施报告](round-07-report.md)（`U1.1`–`U1.5`）
- **最终裁定**：**`ACCEPTED`（验收通过，正式放行进入 Round 08 / Phase 2）**

---

## 一、全量只读冻结区与构建基线核验

架构师在隔离临时目录（`D:\AntigravityTemp\translation-kb-v2\verify_r07`）独立复跑了全部校验与摘要核对，结论全部通过：

| 检查项 | 架构师实测结果 | 状态 |
| --- | --- | :-: |
| `bible-style.sqlite3` SHA-256 | `69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B`（与基线完全一致） | **PASS** |
| `data/scripture-canon.sqlite3` SHA-256 | `5B76BEA580F0D9841D679D0EB498C9E280DCDE55EA5A05C327E6F4D84859B1C2`（与基线完全一致） | **PASS** |
| `sources/exemplars/seed-exemplars.tsv` SHA-256 | `E94E2B41644D01A344E5557BCF3F814F9AC1D75B314AADA30111F1E1238DE3B4`（与基线完全一致） | **PASS** |
| `sources/guides/*.md`（5 文件） | 与 `round05-baseline-20261221` 逐文件比对 `ok=5 bad=0` | **PASS** |
| 旧入口与冻结文件（9 文件） | 与 `round05-baseline-20261221` 逐文件比对 `ok=9 bad=0` | **PASS** |
| `_collab/deliveries/round-06-evidence/SHA256SUMS.txt` | 逐文件验签 `ok=30 bad=0`（只读快照零触碰） | **PASS** |
| D 盘只读恢复锚点 `round05-baseline-20261221` | `MANIFEST_SHA256.txt` 逐文件验签 `ok=174 bad=0` | **PASS** |
| `data/knowledge-rules.sqlite3`（授权同步重编） | SHA-256 `DCE58FE1C958BA92CE5817EE303A61CE9DDE1ED6B52C4FABB6AA0787B68C2C5A`；`build_knowledge --check` 退出 `0`（`kb_meta=23`、`translation_memory=0`、`style_exemplars=29`） | **PASS** |
| `python -B -m maintenance.validate_v2` | 退出 `0`，`ran=242, errors=0, failures=0, skipped=0` | **PASS** |
| `python -B -m maintenance.validate` | 退出 `0`，`Ran 242 tests in 60.080s OK` | **PASS** |
| 变更文件边界核对（对比 Round 05 锚点） | 新增 5 文件、修改 24 文件，与 `round-07-report.md` 逐一吻合，无任何越界修改或残留临时文件 | **PASS** |

---

## 二、架构师独立对抗探针复验（U1.1–U1.4）

除重跑 Codex 的 242 项测试外，架构师编写并运行了独立对抗探针（测试完毕已清理临时目录），逐包核实核心行为：

1. **`U1.1`（R01 网页强绑定与防重键）—— PASS**
   - 同原文建两份独立作业 `job1` / `job2`，实测 `req1["request_id"] != req2["request_id"]`，非循环摘要绑定生效；
   - 将 `job2` 的 `request_id` 粘贴导入 `job1` 被明确拒收（`答复 request_id 与当前请求不符`）；
   - 嵌套层级重复键（`{"seg_no":1,"zh":"A","zh":"..."}`）被明确拒收（`JSON 含重复键`）。
2. **`U1.2`（R02/R07 待审硬阻断与按段修订闭环）—— PASS**
   - 初译段携带 `[?待审：动词语气]` 时，`run_gate` 自动将段 2 升格进 `high_rewrite`；
   - 精译仍残留 `[?待审：仍存疑]` 时：`cli.py pipeline verify --strict` 返回退出码 **`2`**；默认 `export_final` 阻断（`定稿未验证或仍有待审事项`）；`cat_exchange.export_tmx(..., allow_warnings=True)` 依然硬阻断（`定稿未验证或仍有待审事项`）；`flywheel.harvest_patches` 阻断（`仍有待审事项，不能提炼范例`）；
   - 经 `reopen_segments` → `resolve_segment` → `verify --strict`（退出码 **`0`**）→ `export_final` 全链路闭环通过。
   - 损坏结构伪 `v0` 作业库被拒迁（`旧作业表结构不符`）且不留垃圾备份文件。
3. **`U1.3`（R03/R04/R05 + R14 公共经文解析底座）—— PASS**
   - 公共解析器：`请读约翰一书1:5` → `[('1JO', 1, 5, 5)]`；`I John 1:5` → `[('1JO', 1, 5, 5)]`；`参看《约伯记》1:1与《约拿书》1:1以及《约翰福音》1:1` → `[('JOB', 1, 1, 1), ('JON', 1, 1, 1), ('JOH', 1, 1, 1)]`；`约 1:05 到场` → `[]` 并产出 `possible_time` 歧义记录；
   - 经卷身份：`Read John 1:5.` vs `请读约翰一书1:5。` 报 `SCRIPTURE_BOOK_MISMATCH (critical)`；`Read I John 1:5.` vs `请读约一1:5。` 零误报通过；
   - 校勘分型：`The [scribe] saw <lacuna> and †corrupt†.` 丢失记号报 `EDITORIAL_MARKER_LOST (critical)`；脚注 `[1]`、Markdown 链接与 HTML 标签 `<em>` 不再误报 `EDITORIAL_MARKER_LOST`；
   - 短外文与整段照抄：`The lantern glowed.` 照抄报 `UNTRANSLATED_ENGLISH`；
   - 结构守恒：删去 `# Chapter 1` 与 `John 3:16` 后，`cli.py gate --strict --json` 返回退出码 **`2`** 并报双条 `STRUCTURE_MISMATCH`；
   - 真实 Lori 语料经 `lookup.chapter` + `revision.chinese_chapter` 核验 `119/125` 对齐（仅余历史旧稿 `63, 76, 90, 94, 126, 138` 留待 `U2.2` 诊断），第 128 章 `aligned=True`。
4. **`U1.4`（R08/R09/R22/R33 计费真相、开关熔断与短事务）—— PASS**
   - `ancient_lit` 带非空 `optional_logic_audit` 干跑即 fail-closed（`尚未启用 logic_audit 阶段，请显式清空 optional_logic_audit`）；
   - `free_tier_guard = true` 实盘 fail-closed（`free_tier_guard 尚无法核实免费额度，拒绝实盘`）；
   - `--approved-request-id` 失配在发包前即拒发（`approved-request-id 与当前请求不符，请重新预览`）；
   - 本地 `127.0.0.1` 回环实测 Anthropic 缓存写入拆分计费（1000 普通输入 + 400 缓存读 + 200 缓存写 + 300 输出 = 精确 **2,050 微元/次**）：
     - 两次 HTTP 发送期间外部独立连接 `BEGIN IMMEDIATE` 均即时成功（`lock_free_during_http = [true, true]`），证实 SQLite 写锁已在网络 I/O 前彻底释放；
     - 第 1 次返回非 JSON 扣款 2,050、第 2 次验收成功扣款 2,050；`status` 不带账本明示 `billing_scope = "accepted_stages_only"`，带 `--ledger` 精确对账输出 `accepted_cost_microyuan=2050`、`failed_settled_cost_microyuan=2050`、`pending_reserved_microyuan=0`、`total_ledger_settled_microyuan=4100`。

---

## 三、架构师裁定（回应 Report §6 及 3 项轻微 P2 打磨，并入 Round 08 `U2.1`）

以下 3 项均为不影响 Round 07 安全性的轻量优化，不阻断本轮验收，统一纳入 Round 08 `U2.1` 顺手收口：

1. **回应 Codex §6.3（`Amen` / `Selah` 短外文白名单边界裁定）**：
   - 架构师探针实测 `"Amen." → "Amen."`（`prophetic`）与 `"Selah." → "Selah."`（`theology`）当前无告警放行。
   - **裁定**：在中文基督教文献与和合本传统中，`Amen` 应译为“阿们”、`Selah` 应译为“细拉”，不同于无固定汉字对译的拉丁教义短语（`Sola Gratia`、`Ex nihilo`）。Round 08 请将 `Amen`、`Selah` 从 `config/qa_patterns.toml` 默认 `[short_foreign]` 中移除（仅保留 `ancient_lit`/`theology` 正文的拉丁教义短语 `Sola Gratia`、`Ex nihilo`；个别书目若确需保留原文拼写，走体裁或项目 `qa_exempt_terms` 显式豁免）。
2. **`resolve_segment` 全角冒号兼容（探针实测发现）**：
   - 探针实测原文含 `Read John 3:16.` 时，人工在 `resolve_segment` 输入中文全角冒号 `请读约翰福音3：16。` 会因 `_LITERAL` 仅匹配 ASCII `:` 而报 `修订译文的字面量与原文不一致`。
   - **要求**：Round 08 在 `resolve_segment` 比对数字章节目字面量（`\d+[:：]\d+`）时，允许全角 `：` 与半角 `:` 等价（不改动存储原文，亦不放宽 URL/邮箱/电话字面量）。
3. **只读 `v0` 旧作业查看与 `flywheel` 无条件标记防护**：
   - 当前 `pipeline._open` 在 `status(v0_job)` 只读调用时会打开写连接执行迁移；若文件或目录为只读则失败。Round 08 可为只读 `status()` 增加对未迁移 `v0` 作业的只读降级读取（真正写入/修订时再触发备份与迁移），并在 `kb/flywheel.py:_records` 中对 `qa_gate.FLAG` 做无条件检查（即使 `verify_json` 为空也不漏过未决标记）。

---

## 四、结论与下一轮授权

- **Round 07（Phase 1）验收结论**：**`ACCEPTED`**。10 项发布保护与账务加固 + 公共经文解析底座已全部扎实落地，零冻结区漂移，242/242 测试全绿。
- **架构师已为 Round 08 `U2.4` 预置首批领域词表初稿**（依据 `D5=A` 由架构师起草、项目主保留 `P1` 终审权）：
  - [theology-terms.tsv](../../sources/lexicon/theology-terms.tsv)（68 条系统神学/历史神学/护教学核心互斥术语）
  - [sermon-terms.tsv](../../sources/lexicon/sermon-terms.tsv)（47 条讲道呼告/释经衔接/讲台劝勉与礼仪祝祷惯用语）
- **下一轮指令**：已在 [HANDOFF.md](../HANDOFF.md) 正式下发 **Round 08（Phase 2：实体消歧、双层语义核验协议与四体裁深化，`U2.1`–`U2.5`）**，交棒 Codex 执行。
