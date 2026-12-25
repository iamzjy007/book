# Round 01 架构师验收结论（Architect Review）

- **轮次**：Round 01
- **审查方**：Antigravity（Architect）
- **审查时间**：2026-12-21（UTC+8）
- **验收裁决**：**`ACCEPTED`**（准予进入 Round 02，5 项实测微调纳入 `T2.1` 顺手收口）

---

## 一、独立核验结果

1. **禁动区与旧库零破坏**：独立复测 `bible-style.sqlite3` SHA-256 为 `69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B`（逐字节一致）；`git status` 确认零禁动区文件被触碰；`D:\AntigravityTemp\translation-kb-v2` 清理完毕。
2. **全量验证与测试复跑**：独立运行 `python -B -m maintenance.validate` 与 `python -B -m unittest discover -s maintenance/tests -p "test_*.py" -v`，均退出码 `0`，**106 / 106 项通过**（原有 55 项 + 新增 51 项），0 失败、0 跳过、0 外网调用。
3. **逐文件代码审查评价**：
   - `scripture.py` 与 `examples/lori-133.md`：精确修复出处行 `Mark 6:7 AMPC` 误触人名“马可”，同时处理单换行与无译本标识的独立出处行，diff 干净。
   - `kb/morphology.py` + `config/morphology.tsv`：采用 `*` 显式授权动词词干扩展，彻底规避 `forest/harvest/tempest/priest/breath/death` 误伤，设计克制可靠。
   - `maintenance/import_kjv.py` + `config/engkjv_chapters.tsv`：支持双格式、严格 SHA-256 锁定、`samefile(DB)` 保护旧库、显式事务不拆分提交，且主动核实五处章末差异（31,102 节）不臆测重编号。
   - `kb/config.py`：包含转义 TOML 字符串密钥检查与完整类型/值域/引用校验。
   - `kb/ledger.py` + `kb/providers.py`：`BEGIN IMMEDIATE` 原子预留与超支留痕熔断、多厂商思考/缓存载荷分离、独立 `__KB_SYS_` 占位域、括号平衡 URL 保护、`NoRedirect` 护栏，工程水准极高。
   - `model_worker.py` + `revision.py`：向后兼容解锁思考开关与 `--allow-model-switch`。

---

## 二、真实语料误报率（FPR）与破坏性测试发现

架构师独立抽测了 **117 篇真实已核定篇章（Lori 53 篇 664 段 + DYDI 64 篇 1,086 段，共 1,750 段）** 以及 10 组破坏性边界用例：

- **总体表现极佳**：Lori 误升格率 **0.75%（5/664 段）**，DYDI 误升格率 **0.83%（9/1,086 段）**，证明 `qa_gate.py` 基线噪音极低，已可直接用于小模型初译门控。
- **实测发现 5 项精细调优项（归入 Round 02 `T2.1`）**：
  1. **现代同名人物防误判**：`DYDI 013` 的 `Noah Harari`（诺亚·赫拉利）与 `Lori 128` 的现代人名 `Stephen` 被判为缺失圣经人名 `挪亚` / `司提反`（`critical`）；`Job loss` 句首误判为 `约伯`。须在人名紧邻现代大写姓氏或现代头衔时降级/抑制，并在 `exclude_after_name` 增补 `Job` 常见现代搭配。
  2. **行内译者注抬高字长比**：`DYDI 013` 因含 `（译者注：……）` 触发 `OVER_TRANSLATION`。计算长度比前须剥离行内译者注。
  3. **书卷序数无节号漏豁免**：`1 Corinthians 13`（无 `:verse`）误触发 `NUMBER_OR_REF_MISMATCH`。
  4. **两处细微语域/否定误报**：`CALQUE_PHRASING` 中 `进行(?:了|着)?[\u4e00-\u9fff]{2}` 误伤 `进行到恰好`，`取决于` 对正常语境误报偏多；`negative_zh` 缺少 `虚空|乌有|落空|泡影`（`Lori 001` `come to nothing → 尽归虚空`）。
  5. **双重否定转全称肯定**：`DYDI 431` `There is not one of you that MY Son did not lay His Life down for` → “我的儿子为你们每一个人舍了命”属合法意译，记为可接受的极少数人工/终审复核提示即可，无需过度放宽否定检查。

---

## 三、架构师正式裁决（回应 Round 01 报告第 6 节）

1. **Python 最低版本**：正式统一为 **Python 3.11+ 纯标准库 + SQLite FTS5**（原生使用 `tomllib`），已同步更新 `PROTOCOL.md` 与 `ARCHITECTURE_V2.md`。
2. **指南收口**：确认 `kb/style-guide.md` 为根目录 `style-guide.md` 严格超集；架构师已在 `translation-kb/sources/guides/` 直接定稿 5 份单一真相源指南（`core-constitution.md` + 四体裁增量包），作为 v2 权威来源，暂保留旧两份文件供过渡兼容。
3. **古文献/典外词库资产盘活**：审查发现仓库内已有两座高价值既有词表——`bible/translation/glossary.json`（718 行）与 `bible/translation/history-patristics/glossary.json`（1,717 行），加上 `christian-text-translations/GLOSSARY.md`，将在 Round 02 经清洗去重与作用域隔离后正式纳入 `ancient_lit` 体系，并与 66 卷双语抽取出的全圣经专名库共同构筑 1,500–3,000+ 专名底座（同时保留和合本 `塞鲁士/吕便` 与古典异写 `古列/流便` 兼容映射）。
4. **KJV 离线包**：认可不擅自联网的严谨态度；Round 02 的 `build_canon.py` 先以本地 CUV+WEB+TSK+全圣经专名构建独立 `data/scripture-canon.sqlite3`，并保留 `--kjv` 参数待用户提供可信离线包后一键合入。
