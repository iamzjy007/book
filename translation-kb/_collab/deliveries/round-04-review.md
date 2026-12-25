# Round 04 架构师验收结论（Architect Review）

- **轮次**：Round 04
- **审查方**：Antigravity（Architect）
- **审查时间**：2026-12-21（UTC+8）
- **验收裁决**：**`ACCEPTED`**（准予进入 **Round 05 最终收口轮**；Codex 在盲排试跑中发现的 3 处真实语料边界及 Anthropic 缓存写入溢价计费全部正式裁决并纳入 Round 05 `T5.1`）

---

## 一、独立核验结果

1. **旧库、正典库与禁动区零破坏**：
   - `bible-style.sqlite3` SHA-256 仍为 `69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B`（逐字节未变）；
   - `data/scripture-canon.sqlite3` SHA-256 仍为 `5B76BEA580F0D9841D679D0EB498C9E280DCDE55EA5A05C327E6F4D84859B1C2`（零改动）；
   - `sources/exemplars/seed-exemplars.tsv` SHA-256 仍为 `E94E2B41644D01A344E5557BCF3F814F9AC1D75B314AADA30111F1E1238DE3B4`（只读未动）；
   - `data/knowledge-rules.sqlite3` 重建后 SHA-256 为 `B75D82EE206D08EC1B3B35A548F76548FF774A2D3D50264F76BF80A3E108BC4C`，独立复跑 `python -B -m maintenance.build_knowledge --check` 退出码 `0`（`style_exemplars = 29`，13 张表逐行一致）。
   - `git status --short translation-kb` 与 `D:\AntigravityTemp\translation-kb-v2` 核查通过：零禁动区改动，临时目录仅保留既定候选审阅表 `canon_names_review_candidates.tsv`（141,156 字节）。
2. **全量回归与无第三方包隔离验证**：
   - 独立复跑 `python -B -m maintenance.validate` 退出码 `0`，**190 / 190 项通过**（+25 项新测试），0 失败、0 错误、0 跳过；
   - 独立复跑 `python -B -m unittest discover -s maintenance/tests -p "test_*.py"` 退出码 `0`，**190 / 190 项通过**；
   - 独立复跑 `python -B -S -c "import kb.optional_qe as qe; print('available=', qe.available())"` 退出码 `0`，输出 `available= False`，验证零第三方依赖优雅降级。
3. **架构师专项探针与逐行代码审计亮点**：
   - **T4.1（否定门控 & 范例隔离）**：独立探针验证 `"I will never leave you." → "我离开了你。"`、`"...not lose..." → "...失去了..."`、`"...did not stop." → "...停下了。"` 均准确触发 `NEGATION_DROPPED / critical / auto_escalate=True`；Codex 更在 545 篇 8,385 段对齐实稿中证实此次收缩实现 **0 新增误报**（Lori 0→0、DYDI 7→7、升格段 35→35）。四大体裁制包及 `render_high_rewrite_prompt` 均选满 3 条同体裁范例且仍保持正向投影，零 `draft_zh` 泄露。
   - **T4.2（保句分片与无缝重组）**：`kb/segmenter.py` 的 `_sentence_spans` 严谨保护圣经/古籍缩写与单字母缩写；`kb/packet.py` 的 `_assign_fragments` 用 `bisect_right` 精确重映原文词条起止偏移，跨句边界不静默吞错；`kb/pipeline.py` 的 `export_final` 校验 `parent_seg_no`/`sub_index` 连续性并无缝拼回原自然段。
   - **T4.3（本地 ONNX QE 插件）**：`kb/optional_qe.py` 实现对称 `query: ` 前缀、240-token 分窗池化、`[0, 1]` 裁剪与严格非有限值拒绝，默认不加载权重，单条 `SEMANTIC_DRIFT_SUSPECT (major)` 严守“双 major 才升格”既有规则。
   - **T4.4（跨体裁盲评框架）**：`eval/benchmark.py` 采用循环拉丁分块分层平衡随机排布，强制拒收标签泄露、`blind_key.json` 隔离存储、严重语义错误单列不可被语感高分抵消，帕累托前沿判定严谨。
   - **T4.5（受控实盘传输层 — 重点表扬）**：`kb/transport.py` 与 `cli.py` 工程安全水准极高——禁用环境变量代理（`ProxyHandler({})`）与重定向（`NoRedirect`）、仅放行 HTTPS 或本机回环、拒绝重复键 JSON、拒绝密钥回显泄露、过滤 Anthropic `thinking` 与 Gemini `thought` 思考块、仅按白名单记录 SHA-256 脱敏审计摘要、超时/未知异常保留预留额度不误退、401/403 永久封锁、429 遵从 `Retry-After` 冷却；特别赞赏 Codex 主动发现并封堵了 `argparse` 默认允许 `--li` / `--confirm` 缩写绕过开关的隐蔽漏洞（在阶段子命令启用 `allow_abbrev=False` 经独立探针验证退回码 2）！

---

## 二、架构师裁决（逐项回应 Round 04 报告第 6 节）

经架构师独立复现验证（探针实测全部复现），现正式作出以下 **4 项裁决**，作为 **Round 05 `T5.1`** 首要精修项落地：

1. **裁决 1 — 扩展 `Mark` 祈使/及物动词排除（解决 `Mark well` 误报 `马可`）**：
   - 架构师复现确认 `"Mark well the apostle's word."` 误触发 `PROPER_NAME_MISSING`。
   - **裁决**：在 `config/qa_patterns.toml` 的 `[exclude_after_name]` 中将 `Mark` 扩展为：
     `Mark = '\s+(?i:my|your|the|these|those|well|this|it|that|me|him|them|how|what)\b'`。
     确保祈使/动词用法（`Mark well / Mark this / Mark how`）不再误报人名马可，同时保留 `"Mark wrote..."` / `"John Mark"` 的圣经人名必检能力。
2. **裁决 2 — 豁免纯正和合本虚词「乃是」（修正 `ARCHAIC_REGISTER` 误伤）**：
   - 架构师复现确认 `"这原不是出于人，乃是出于神。"` 及已审定的 `ex-sermon-003` 被误报 `ARCHAIC_REGISTER: 乃是`。
   - **裁决**：「乃是」在 1919 和合本中出现逾两百处（太 20:28、约 10:10、罗 5:3 等），属纯正庄重的和合本白话句式，绝非半文言生僻词！将 `config/qa_patterns.toml` 中 `ARCHAIC_REGISTER` 的 `乃[是以当如]` 精准改为 **`乃[以当如]`**（豁免「乃是」，继续拦截生硬文言「乃以／乃当／乃如」及其他既有模式）。
3. **裁决 3 — 增强中文独立经文出处识别（解决 `Lori 128` 对齐错位）**：
   - 架构师复现确认 `约翰福音15:1-12，新英王钦定本（NKJV）` 被 `segmenter._kind()` 误归类为 `body`。
   - **裁决**：在 `kb/segmenter.py:_kind()` 中增加对独立经文出处行中常见中文译本标签（如 `新英王钦定本|英王钦定本|钦定本|扩充版圣经|扩充版|扩大版圣经|扩大版|和合本修订版|和合本|新国际版|新译本|标准修订版|新美国标准版|当代译本|现代中文译本|吕振中译本|思高本|七十士译本` 及其英文版本缩写括号）的精确剥离，使此类纯出处行正确归类为 `citation`，同时严守边界——绝不把包含正文评注的段落（如 `"约翰福音15:1-12，这是主在受难前的重要教导。"`）误判为 `citation`。
4. **裁决 4 — 补齐可选 Anthropic 缓存写入溢价费率（精确计费闭环）**：
   - 采纳 Codex §6.3 提示：在 `config.py` / `ledger.py` / `transport.py` 中增加向后兼容的可选费率 `cache_write_input_microyuan_per_1m`（省略时默认等于 `input_microyuan_per_1m`，既有账本自动无缝兼容），并在 Anthropic 协议结算时将 `cache_creation_input_tokens` 按该单价精确入账，消除 1.25x/2x 缓存写入溢价误差。

---

## 三、向 Round 05（最终收口轮）推进

Round 01–04 已完整建成三库架构、Aho-Corasick 词表扫描、段落级互文分析、风险路由、四级异构流水线、本地 ONNX QE 插件、盲评评测套件及工业级受控传输层。**Round 05 为本轮重构的最终收口里程碑**，聚焦：
- `T5.1`：落实上述 4 项架构师裁决并重编规则库；
- `T5.2`：经验飞轮闭环 `kb/flywheel.py`（从终审补丁提取候选 → 冲击回归检验 → 受控晋升）；
- `T5.3`：开放 CAT 标准互通 `kb/cat_exchange.py`（纯标准库 TBX 术语库与 TMX 1.4b 翻译记忆导出/安全导入）；
- `T5.4`：扩展 `cli.py`（`flywheel` / `cat`）、交付一键全量巡检 `maintenance/validate_v2.py` 与完整操作及全仓非侵入式接入指南 `translation-kb/README_V2.md`；
- `T5.5`：补齐全部离线单测与 Round 05 最终交付报告，等待架构师结项总验。
