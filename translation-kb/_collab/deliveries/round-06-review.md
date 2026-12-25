# Round 06 · 架构师独立复核报告（Architect Review of Independent Evaluation）

- **轮次**：Round 06（结项后独立评测复核与下一阶段规划）
- **审查方**：Antigravity（Architect）
- **审查时间**：2026-12-21（UTC+8）
- **本轮评测交付裁决**：**`ACCEPTED`**（Codex 交付的独立评测包证据链完整、全部 8 组探针可逐字节复现、问题定位极具含金量；架构师已逐项完成独立复核、补充 7 项遗漏编号 `R29–R35`、修正若干架构方案分歧，并形成五阶段升级蓝图 [UPGRADE_PLAN_NEXT.md](../UPGRADE_PLAN_NEXT.md)，当前处于 **`AWAITING_OWNER_APPROVAL`**，未启动实施或实盘。）

---

## 一、独立复现与证据链核验

架构师在不改动任何源码、数据库或评测原件的前提下，对 [round-06-evidence/](round-06-evidence/) 进行了全量独立复现：

1. **交付包完整性**：校验 `SHA256SUMS.txt` **30 / 30 项全部一致**（0 篡改、0 缺失）。
2. **全量探针逐字节复跑**：执行 `python -B -X utf8 _collab/deliveries/round-06-evidence/replay.py --kb . --out <D盘新临时目录> --full`（耗时 4m25s，退出码 `0`）：
   - `snapshot.json` 113 项快照中，**112 项零漂移**，仅 `_collab/HANDOFF.md` 因 Codex 自身更新 Round 06 交接卡而变化；
   - **全部 8 项核心实验结果逐字节一致（8 / 8 `True`）**：`quality_cases`、`runtime_results`、`evaluation_results`、`retrieval_results`（792 节）、`retrieval_replication`（768 节）、`boundary_results`、`ancient_results`、`corpus_results`（558 篇两书全量回放）。
   - 复核核心统计完全重现：`v2` 926/1,560（59.36%）vs `v1` 924/1,560（59.23%）、`v2_then_exact` 988/1,560（63.33%）、496 篇两书提示/原文总字符比 **13.41x**（25,035,333 / 1,866,737 字符）、16 个古籍单元分片后 **11,563 / 11,670 词（99.08%）** 直送 HIGH。
3. **临时文件核查**：复跑临时目录均在 `D:\AntigravityTemp\translation-kb-v2\` 下创建并于结束后自动清理，工作区三库零触碰。

---

## 二、架构师深度源码追查与新增反例（超越原评测的 6 项根因发现）

在复现 Codex 证据的基础上，架构师深入底层数据库与源码，额外挖出 **6 项直接指导下一版精准重构的根因证据与未见反例**：

1. **全库扫雷发现 28 枚短专名全大写地雷（深化 R06）**：
   - 定位根因在 `kb/lexicon.py:179-180` 无条件为所有单词条正典专名追加 `phrase.upper()`。
   - 查询 `scripture-canon.sqlite3` 发现共有 **28 个 ≤3 字母正典专名**被自动大写化为 `HARD_LOCK`：除 Codex 报告的 `Ai→AI（艾城）` 外，还潜伏着 **`Ar→AR（亚珥）`、`Ur→UR（吾珥）`、`Dan→DAN（但）`、`Job→JOB（约伯）`、`Ham→HAM（含）`、`Eli→ELI（以利）`、`Eve→EVE（夏娃）`、`Gad→GAD（迦得）`、`Ono→ONO（阿挪）`** 等！实测 `"DAN is an acronym."` 与 `"UR website URL."` 均被硬锁误杀。
   - 同时定位 `kb/lexicon.py:233` 仅用 `fullmatch` 遮蔽整行独立出处，未遮蔽行内经文跨度，直接导致 `"Read Romans 5:1." → 罗马人` 与 `"Read John 3:16." → 约翰`。
2. **`scripture-canon.sqlite3` 已有现成 `quotes_fts` 索引却被 `intertext.py` 闲置（重构 R12 & R13）**：
   - `intertext.py` 只查询 `word_concordance_fts` 并过滤掉停用词及 `<4` 实词短段，却从未启用 Round 02 已建好的 **`quotes_fts`**！
   - 架构师实测直接查 `quotes_fts`：`"jesus wept"` 毫秒级唯一命中 `JOH 11:35`，`"pray without ceasing"` 唯一命中 `1TH 5:17`，`"for god so loved"` 唯一命中 `JOH 3:16`。无需回耦旧库即可同时根治 `R12` 与 `R13`！
3. **13.41x 提示膨胀的精确字节构成拆账（量化 R20 降本空间）**：
   - 实测 `examples/lori-133.md` 初译提示 33,188 字符（原文正文 2,793 字符，11.88x）：
     - `system_prefix` 仅占 **6.2%**（2,065 字符，可缓存）；
     - `exemplars` 仅占 **3.2%**（1,071 字符）；
     - **`read_only_context` 占 20.6%**（6,841 字符，竟是原文的 2.45 倍！原因在于批内已连续存在的相邻段被重复塞进每段的 `previous/next`）；
     - **`inline_kb` 高达 63.4%**（21,053 字符！每条命中反复序列化 15+ 个含内部坐标与调试权重的完整字段）。
   - 仅消除批内重复上下文 + 使用紧凑短 ID 词表线上传输投影，即可在**零信息损失**下压减 **60–75%** 提示体积，直接改写 §12 的异构成本平衡点！
4. **定位 `Anointed`（40 次）与合法异写误拒的双重根因（深化 R15）**：
   - ① `proper_names_canon` 中 `Anointed`、`LORD` 等 `kind='称号'` 被一刀切置为 `HARD_LOCK`；
   - ② `kb/pipeline.py:208` 与 `:445` 传递锁定词给 `qa_gate` 及校验补丁时丢弃了 `variants_zh`！架构师实测未见反例 `"King Cyrus spoke to Syria." → "古列王对叙利亚人说话。"`，尽管「古列」与「叙利亚」均为本库已审异写，仍被 `qa_gate` 报出 2 条 `critical: PROPER_NAME_MISSING`！
5. **定位 `bless → 咒诅你们的，要为他祝福` 提示污染根源（新增 R35）**：
   - 查库确认 `sense-108` 含裸触发词 `bless`，当句中并无 `curse` 线索时，`kb/lexicon.py:268` 未抑制该条反而降级为 `SOFT_HINT` 送进模型，极易诱导小模型无中生有增译！
6. **未见反例验证 R04 修复边界（中文经卷简称防误伤）**：
   - 实测 `"Read 1 John 1:5." → "请读约翰福音 1:5。"` 确实 0 告警（证实 R04 严重性）；但同时指出 `"请读约一 1:5。"`、`"参林前 13:4"`、`"见罗 8:1"` 是中文圣经文献的高频合法简称，修复 R04 时**必须归一化到统一 USFM 卷码**（同时识别全称与中文简称），严禁做死板字符串对比导致误伤合法简称。
   - 另确认本机已存 `D:\private\book\ebook\bible\kjv.gz`（1.31 MB，Authorized Version Textfile 930105，31,102 节），如经项目主授权，可作为低成本高收益的真实 `engkjv` 底本来源。

---

## 三、对原评测的分歧、勘误与补充编号

架构师秉持独立审查原则，不对评测报告全盘盲从，现明确列出 **5 处关键技术分歧/勘误** 与 **7 项补编批评**：

1. **分歧 1（R16 / R17 语义纠错架构）**：完全认同 30/32 语义挑战静默导出的诊断，但**反对试图通过不断叠加复杂中文正则让 `qa_gate` 去解否定辖域与施受角色**（这必然导致 `P08`/`S08` 式的忠实意译误杀雪球）。正确架构是双层分工：确定性门控层只修固定意译结构误报（`not until → 直到……才`、`none but → 只有/唯有`）+ `triage` 高危逻辑算子触发核查问题；深层施受、量词与教义归属交由基于 `research/meaning.py` 产品化的 `kb/semantic_audit.py`（源/译分离双盲事实表抽取 + 确定性差分）在 `HIGH`/出版级 `logic_audit` 阶段裁决。
2. **分歧 2（R12 检索补查路径）**：完全认同 +3.97pp 的跨版召回价值，但**不赞成将 v2 重新耦合回旧 `bible-style.sqlite3` 通道**。应在 `scripture-canon.sqlite3` 内直接激活已建索引的 `quotes_fts` 统一承担整句补查（R12）与短引精确匹配（R13），保持架构纯粹。
3. **分歧 3（R14 旧稿对齐依赖边界）**：采纳中文译本别名规范化与出处坐标序列锚点校验，但**拒绝把 PyTorch/`Bertalign` 引入核心 `translation-kb`**（严守核心纯标准库与零重依赖部署优势）；Bertalign 仅保留为可选外部旧稿抢救脚本。
4. **勘误 4（R25 未跟踪文件归因）**：原报告将 47 个未跟踪 Python 文件列为交付风险；需如实说明这是 `PROTOCOL.md` 硬性禁止 AI 代理擅自 `git add/commit/push` 的合规结果，属于**项目主版本治理事项（`Owner-Ops`）**而非工程疏漏。
5. **勘误 5（R05 短句英文保护边界）**：原建议拦截三词整段英文，架构师补充硬边界——必须按体裁配置合法短外文白名单（如神学/古籍中的 `Sola Gratia`、`Ex nihilo`、`Amen`、拉丁短标题），避免误杀合意译文。
6. **补充 7 项未映射至 R01–R28 的正文批评（已编为 `R29–R35`）**：详见 [逐项复核表](round-06-review-matrix.md)，分别涵盖四体裁死配置（`R29`）、多底本 BM25 挤占与截断披露（`R30`）、飞轮漏采 HIGH 段与审批审计（`R31`）、记忆库未参与制包召回（`R32`）、实盘 HTTP 持写锁与未决预留双发（`R33`）、评测私有函数耦合与测试分层（`R34`）、以及泛动词软提示外溢污染（`R35`）。

---

## 四、当前可用范围与未验证事项（诚实边界）

与 Codex 评测主判断高度一致：**保留 v2 作为领域编辑底座，当前可放心用于人工监督下的离线查经、术语/互文制包与单篇网页接力，暂缓无人值守批量付费跑全书与自动发布成书。**

- **已充分验证（可信赖）**：三库只读分离与完整性、218 项离线回归契约、本地 127.0.0.1 三协议回环、全部 8 组 Round 06 压力与回放探针。
- **尚未验证（需待 Phase 5 经项目主授权实测）**：真实付费模型连通性与真实提示缓存命中率、5 篇跨体裁预试与 40 篇四条件（A/B/C/D）双评者盲评胜率与严重语义错误率、本机真实 ONNX `multilingual-e5-small` 四体裁分布、真实 OmegaT / Okapi / EPUBCheck 客户端无损往返、以及本机 `kjv.gz` 正式合库后的双英文排序表现。

---

## 五、下一步行动与项目主拍板入口

所有 35 项复核结论（`R01–R35`）、46 个开源/研究候选筛选及五阶段升级路线已完整归档至：
- [R01–R35 逐项复核表](round-06-review-matrix.md)
- [下一阶段升级规划 UPGRADE_PLAN_NEXT.md](../UPGRADE_PLAN_NEXT.md)（含 **5 项需项目主拍板的决策 D1–D5** 与 **Round 07 任务单草案**）

遵循 Round 06 `SCOPE: REVIEW_AND_PLAN_ONLY` 约束，当前已将球权移交项目主（`BALL_OWNER: OWNER` / `STATUS: AWAITING_OWNER_APPROVAL`），待项目主确认决策后立即激活下一轮实施。
