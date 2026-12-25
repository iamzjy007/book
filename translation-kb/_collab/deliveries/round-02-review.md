# Round 02 架构师验收结论（Architect Review）

- **轮次**：Round 02
- **审查方**：Antigravity（Architect）
- **审查时间**：2026-12-21（UTC+8）
- **验收裁决**：**`ACCEPTED`**（准予进入 Round 03；3 项极微词条微调顺手纳入 `T3.1`）

---

## 一、独立核验结果

1. **旧库与禁动区零破坏**：`bible-style.sqlite3` SHA-256 仍为 `69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B`（逐字节一致）；三份只读古籍原始词表、指南、种子范例与既有译稿零触碰。
2. **双库完整性与确定性重建**：独立核验 `data/scripture-canon.sqlite3` 与 `data/knowledge-rules.sqlite3`，均返回 `PRAGMA integrity_check = ok`、`PRAGMA foreign_key_check = 0`，`build_knowledge --check` 逐表逐行校验通过，全量 135 项测试 0 失败、0 跳过。
3. **数据纯度抽检结果**：
   - `sources/lexicon/canon-proper-names.tsv`：**1,052 条**双证圣经专名，单字专名仅 3 个合法族长（`Dan/Ham/Shem`），全部 17 项强制词条均可命中；仅检出 1 条复数族群漏“人”字（`Ammonites → 亚扪`），交 `T3.1` 修正。
   - `sources/lexicon/ancient-lit-terms.tsv`：**1,061 条**古籍/教父/典外词条，架构师自动扫描 `preferred_zh` 含括号/斜杠/分号等注释残留数 = **0 条（零脏数据）**！
   - `sources/lexicon/bible-idioms.tsv`：483 条四层旧词表无损归并为 **435 条**，零重复冲突。
   - `tsk_crossrefs`：**63,663 行**正式入库，索引查询实测 `< 0.5 ms`。
4. **真实 1,750 段 FPR 复测（T2.1 成效验证）**：
   - **Lori（53 篇 664 段）**：误升格率从 0.75% 降至 **0.45%（3/664 段）**，`CALQUE_PHRASING` 与 `NEGATION_DROPPED` 误报清零；
   - **DYDI（64 篇 1,086 段）**：误升格率从 0.83% 降至 **0.64%（7/1,086 段）**，`CALQUE_PHRASING` 与 `OVER_TRANSLATION` 误报清零。
5. **纯标准库 Aho-Corasick 实测（`kb/lexicon.py`）**：
   - 词元级自动机彻底杜绝子串误伤，Lori 133 平均扫描耗时 **3.61 ms**（优于 50 ms 目标 14 倍）；
   - `lori-133` 精准命中 `nephilim`、`Goshen`、`Red Sea`、`LORD of HOST`、`land of milk and honey`、`Haman`，零误触 `Mark`；
   - 构造古籍混杂测试段（含 `Mattathias/Antiochus/Epiphanes/proconsul/episcopus/Christianus/presbyter/dominus/Alexandria` 与先知词 `MY Girl/In Crowd`），`profile="ancient_lit"` 精准命中全部古籍术语且对 `MY Girl/In Crowd` **零污染**。

---

## 二、架构师正式裁决（回应 Round 02 报告第 6 节）

1. **`Hebron` 地名底本残字**：认可绝不造假硬锁的做法，保持 `Hebron` 为 `CONTEXT_CHOICE`（人名双证“希伯伦”，地名附底本残字说明并提示依印本和合本作“希伯仑”），待后续引入无残字权威底本后再升级。
2. **`Nephilim` 与 `Ammonites` 与单数 `LORD of HOST`（交 `T3.1` 收口）**：
   - **`Nephilim`**：鉴于现代先知话语/神学语境高频使用音译“拿非利人”（如 `Lori 128` 实稿），裁决将其由 `HARD_LOCK` 调为 `CONTEXT_CHOICE`（`zh_cuv=伟人`，`variants_zh=["拿非利人"]`，边界说明和合本正典与现代神学音译区分）；
   - **`Ammonites`**：在 `canon-alignment-review.tsv` 中调正为 `亚扪人`（保留 `亚扪` 为异写变体，核对双语节位）；
   - **单数 `LORD of HOST`**：保留当前触发与复核提示，不擅改原文。
3. **31 组古籍 A/B 译法差异裁决**：
   - 经逐项审查，31 组差异本质上是次经/旧约传统音译与希腊罗马教父/教会史传统音译的合法并存（部分甚至属同名不同人物，如 `Arius` 在马加比书为斯巴达王“阿利乌”，在 4 世纪教会史为尼西亚会议争议人物“亚流”）。
   - **裁决**：除已锁定 `Antiochus → 安提阿古`（保留 `安条克` 异写）外，31 组整体维持 `CONTEXT_CHOICE` 并完整保留来源作品边界，绝不反改现有译稿；另在 `ancient-term-policy.tsv` 中明确标注 `Arius` 的双时代区分（教会史“亚流” / 马加比书“阿利乌”）。
4. **2,211 项待审候选表**：抽检确认含大量统计噪声（如“的儿子”“谢拉的曾孙”），严禁批量入库；保留 `D:\AntigravityTemp\translation-kb-v2\canon_names_review_candidates.tsv` 供后续按需挑选少量高价值词（如 `Abba → 阿爸`、`Achor → 亚割谷`）经飞轮晋升。
5. **段号对齐统一契约（采纳 Codex 第 6.3 节极佳建议）**：Round 03 正式引入统一分段模块 `kb/segmenter.py`，全链路共用 `seg_no` 与 `body_index`，彻底消除检索器与门控之间的段号错位风险。
