# Round 03 架构师验收结论（Architect Review）

- **轮次**：Round 03
- **审查方**：Antigravity（Architect）
- **审查时间**：2026-12-21（UTC+8）
- **验收裁决**：**`ACCEPTED`**（准予进入 Round 04；架构师已补齐四大体裁黄金范例，Codex 上报的 3 项发现纳入 Round 04 精修）

---

## 一、独立核验结果

1. **旧库与禁动区零破坏**：`bible-style.sqlite3` SHA-256 仍为 `69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B`（逐字节一致）；旧入口 `lookup.py / check_terms.py / scripture.py / revision.py / model_worker.py` 及 `examples/` 均零回归；`D:\AntigravityTemp\translation-kb-v2` 仅保留指定候选表，零垃圾残留。
2. **全量测试与双库一致性**：独立复跑 `python -B -m maintenance.validate` 与 `maintenance.build_knowledge --check` 均退出码 `0`，**165 / 165 项通过**（+30 项新测试），0 失败、0 跳过。
3. **T3.1 三项微调独立核实**：
   - `Nephilim` 已正确调为 `CONTEXT_CHOICE`（主译“伟人”，变体“拿非利人”）；
   - `Ammonites` 已调正为主译“亚扪人”（异写“亚扪”）；
   - `Arius` 已在 `ancient_lit` 标明 4 世纪教会史“亚流”与马加比书斯巴达王“阿利乌”双时代区分。
4. **核心代码逐行审计亮点**：
   - `kb/segmenter.py`：全链路统一 `seg_no` + `body_index`，彻底消灭标题/正文段号错位，并同时修复了旧翻译包、中文版本说明出处行、标题 `[待翻译]` 漏检等真实边界。
   - `kb/intertext.py`：清晰分离 `explicit_quotes`、`parallel_echoes`、`tsk_leads`；严谨区分“WEB 参照”与“异版原文精确一致”，绝不把 AMPC/NKJV 误当成与 WEB 同文。
   - `kb/triage.py`：实跑 `examples/lori-133.md` 输出 `LOW 6 (46.2%) / MED 6 (46.2%) / HIGH 1 (7.7%) / NONE 2`，高危段占比合理、理由完全可解释；实测《马加比一书》1,429 词古籍长段自动升格为 `HIGH` 且 53 条硬锁零截断。
   - `kb/packet.py`：采用正向字段投影（Positive Projection）隔离 `render_high_rewrite_prompt`，在结构上杜绝小模型初稿泄露给大模型；实跑 `cli.py packet` 自动为 Lori 133 命中并选出 `When I close the Red Sea on him...` 黄金范例！
   - `kb/pipeline.py` & `cli.py`：强制 `_external()` 禁止在源码树内建作业库；`echo_guard` 与 `hard_locks` 数量守恒双重保护补丁；独立 `__KB_SYS_` 占位域；同时支持 Mock 自动跑批与 `export-stage / import-stage` 网页会员协作闭环；实测 Lori 133 空补丁本地回放估算旗舰输出缩减 **80.88%**（诚实标注为离线代理估算，待 Round 04 实测验证）。

---

## 二、架构师裁决与亲自兜底项（回应 Round 03 报告第 6 节）

1. **讲道与神学范例补齐（架构师已亲自落地）**：
   - 已直接扩充 `sources/exemplars/seed-exemplars.tsv`（18 → **24 条**，连同 DYDI 030 五段共计 **29 条**）：`prophetic` 17 条、`ancient_lit` 4 条、`sermon` 4 条、`theology` 4 条。四大体裁均保证动态择优选满 3 条高质量黄金示范。
   - 同时裁决：**`kb/packet.py` 的 `render_high_rewrite_prompt` 应开启 `examples=True`**（与初译同享 2–3 条黄金范例，确保高危段破锚直译稳稳落在和合本声部上，归入 Round 04 `T4.1`）。
2. **`negative_zh` 单字「离」掩盖否定丢失（极其宝贵的发现，归入 Round 04 `T4.1`）**：
   - 同意 Codex 诊断！将 `config/qa_patterns.toml` 的 `negative_zh` 中容易作为普通实义动词掩盖否定丢失的单字 **`离`、`失`、`停`** 移除，保留核心否定语素与明确否定意译词，并将 `"I will never leave." → "我离开了。"` 固化为 `NEGATION_DROPPED` 必检回归用例，同时复测 1,750 段真实译稿确保误报率受控。
3. **超长单段古籍（1,400+ 词单一 `<p>`）的保句分片机制（归入 Round 04 `T4.2`）**：
   - 采纳 Codex 在《马加比一书》实测中暴露出的真实痛点：为 `kb/segmenter.py` 增加可选的**保句不拆意子分片器**（保护 `Ps. / 1 Cor. / St. / Dr. / Rev. / R. / e.g. / i.e.` 等英文缩写，超过 `max_words` 时按句界切分为带 `parent_seg_no` 映射的子段，导出时无缝合回原父段）。
4. **向 Round 04 推进**：
   - Round 03 已把离线引擎全部跑通，**Round 04 聚焦“实证与实盘准备”**：① `T4.1` 补齐范例重建 + `negative_zh` 精修 + `high_rewrite` 补范例；② `T4.2` 超长古籍保句分片；③ `T4.3` 本地 ONNX 双语语义相似度 QE 插件接口 `kb/optional_qe.py`（吸收 `bible/translation/kb-review/semantic_scan.py`，无依赖时优雅降级）；④ `T4.4` 标准化跨体裁盲评与成本-质量对比评测框架 `eval/benchmark.py`（支持 A/B 顺序随机盲排、MQM 汇总、Token/费用帕累托报表）；⑤ `T4.5` 受控实盘 HTTP 传输适配器 `kb/transport.py`（支持 OpenAI-compatible [DeepSeek/百炼/OpenAI/本地]、Anthropic、Gemini 真实调用与响应解析，**默认锁定离线，必须显式 `--live` + 环境变量密钥 + `Ledger` 硬上限熔断 + `NoRedirect` 防泄密**，单元测试全程使用本地 `127.0.0.1` 回环假服务 0 费用验证！）。
