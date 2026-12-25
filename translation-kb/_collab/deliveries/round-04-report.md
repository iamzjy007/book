# Round 04 交付报告

- **轮次**　Round 04
- **执行方**　Codex（Executor）
- **完成时间**　2026-12-21 18:06（UTC+8）
- **关联交接单**　[HANDOFF.md](../HANDOFF.md)
- **状态**　提交 Antigravity 独立复核。真实厂商、付费调用与人工盲评尚未执行。

## 1. 任务完成总览

| 任务 | 状态 | 核心产物 | 关键结果 |
| --- | --- | --- | --- |
| T4.1 | DONE | config/qa_patterns.toml、kb/packet.py、data/knowledge-rules.sqlite3 | 修复三类否定漏报。29 条范例，四体裁均可选满 3 条，独立精译继续隔离劣稿。 |
| T4.2 | DONE | kb/segmenter.py、kb/packet.py、kb/pipeline.py、cli.py | 1,429 词分成 4 片，53 条硬锁保全，导出还原为一个自然段。 |
| T4.3 | DONE | kb/optional_qe.py、kb/pipeline.py、cli.py | 可选本地评分、无依赖加载、分窗池化和阈值回调通过。实际模型未验证。 |
| T4.4 | DONE | eval/benchmark.py | 2–3 系统盲排、分体裁汇总、日志及作业库核算、严重语义错误单列与揭盲计分。 |
| T4.5 | DONE | kb/transport.py、kb/providers.py、kb/pipeline.py、cli.py | 三协议、显式开关、独立账本、冷却和拒绝重定向等均用本机回环验证。 |
| T4.6 | DONE | maintenance/tests/test_v2_*.py、本报告 | 开工失败原因及最终全量结果见第 4 节。 |

## 2. 改动文件清单

路径相对 `translation-kb/`。

| 文件 | 本轮变化 |
| --- | --- |
| config/qa_patterns.toml | 只改 negative_zh。按交接单完整表达式移除「离、失、停」及不在给定集合内的「徒」，保留虚空、乌有、落空、泡影。 |
| data/knowledge-rules.sqlite3 | 用 24 条只读种子、新门控配置和既有底稿重新编译。 |
| kb/packet.py | 独立精译附同体裁范例。原文词条按起止位置归属子段，保留父段和子段信息及 Markdown 快照阈值。 |
| kb/segmenter.py | 增加缩写保护、句界合并、可选 max_body_words 及父段映射。 |
| kb/optional_qe.py | 新增。可用性检测、CPU 本地推理、240 词元分窗和模拟评分器。 |
| kb/providers.py | 拆出共用请求体构造，传输前使用已脱敏阶段请求，不重复编号。旧 call_model 默认行为保持离线。 |
| kb/transport.py | 新增。受控请求、三协议解析、账本预留与结算、错误隔离、摘要审计。 |
| kb/pipeline.py | 初始化传入分片阈值，导出按父段顺序拼接。按正文顺序批量接收 QE 分数。显式实盘分支先验证授权及账本，返回结果后仍调用原有 _commit。 |
| cli.py | 增加分片参数、语义评分目录和阈值、双重实盘开关及审计目录。禁用阶段命令的长参数缩写。 |
| eval/__init__.py | 新增。离线评测包入口。 |
| eval/benchmark.py | 新增。blind、score 命令，匿名题本与揭晓映射分离，分别输出 Markdown、JSON。 |
| maintenance/tests/test_v2_knowledge_build.py | 已审范例数量从 23 更新为 29，同时精确断言 24 条种子及四体裁分布，保留逐条内容比对。 |
| maintenance/tests/test_v2_qa_gate.py | 新增「离、失、停」正反例、严重度与升格断言。 |
| maintenance/tests/test_v2_triage_packet.py | 核对讲道、神学各取 3 例及高危示范与草稿隔离。 |
| maintenance/tests/test_v2_segmenter_intertext.py | 缩写、超长单句、多父段、实稿分片及重组。 |
| maintenance/tests/test_v2_optional_qe.py | 新增。依赖缺失、模拟模型、双语评分、错位拒绝、CLI 和流水线。 |
| maintenance/tests/test_v2_benchmark.py | 新增。盲排平衡、可复现性、匿名与输入校验、揭盲、日志及作业证据。 |
| maintenance/tests/test_v2_transport_live_loopback.py | 新增。假密钥及 127.0.0.1 随机端口回环服务，覆盖网络和计费护栏。 |
| _collab/deliveries/round-04-report.md | 新增。本轮交付证据与待裁决项。 |
| _collab/HANDOFF.md | 仅更新顶部球权、状态及末尾回执。 |

### 禁动区复核

```text
旧库 SHA-256 开工 69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B
旧库 SHA-256 完工 69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B
正典库 SHA-256 前后 5B76BEA580F0D9841D679D0EB498C9E280DCDE55EA5A05C327E6F4D84859B1C2
种子 SHA-256 前后 E94E2B41644D01A344E5557BCF3F814F9AC1D75B314AADA30111F1E1238DE3B4
```

开工已存在的四个旧入口或示例修改、上级两份合订本和两份 EPUB、elijahlist 三处修改均未写入。既有未跟踪目录中包含前轮文件，故另按修改时间、路径和摘要核验。未动定稿指南、原始词表、已交付文本、旧入口及真实凭证。无暂存、提交或推送。以下是 `git status --short` 的部分输出。

```text
?? cli.py
?? data/
?? eval/
?? kb/optional_qe.py
?? kb/transport.py
?? maintenance/tests/test_v2_benchmark.py
?? maintenance/tests/test_v2_optional_qe.py
?? maintenance/tests/test_v2_transport_live_loopback.py
```

## 3. 专项审计与实测

### 3.1 否定门控和范例库

修改前，英文明确否定与「我离开了你」「我失去了它」「他们停下了」配对，均无否定告警。修改后每例均有 1 个 NEGATION_DROPPED / critical，第 1 段自动升格。另核对了无宾语的 “I will never leave.”。保留否定的译例均通过。

| qa_gate.run_gate 实稿 | 原有 critical / major / minor | 修改后 | 新增否定告警 |
| --- | --- | --- | ---: |
| Lori 001 | 0 / 0 / 0 | 0 / 0 / 0 | 0 |
| Lori 128 | 0 / 1 / 1 | 0 / 1 / 1 | 0 |
| Lori 133 | 0 / 0 / 0 | 0 / 0 / 0 | 0 |
| DYDI 003 | 0 / 1 / 0 | 0 / 1 / 0 | 0 |
| DYDI 013 | 0 / 0 / 1 | 0 / 0 / 1 | 0 |

为扩大核查，另用相同原稿和译稿，在独立进程内仅切换新旧 negative_zh 表达式，逐篇调用真实门控。原架构师抽样的 117 个具体篇号未提供，以下以当前本地可配对合订本为准。告警数量不能等同于人工判定误报率。

| 书目 | 对齐篇数 | 对齐段数 | 否定提示 前 → 后 | 升格段 前 → 后 |
| --- | ---: | ---: | ---: | ---: |
| Lori | 119 | 1,332 | 0 → 0 | 7 → 7 |
| DYDI | 426 | 7,053 | 7 → 7 | 28 → 28 |
| 合计 | 545 | 8,385 | 7 → 7 | 35 → 35 |

在英中共同篇号内，Lori 另有 14 篇缺可用正文、6 篇段数不齐，DYDI 另有 7 篇段数不齐，均未纳入这项同段比较。此为语料筛选，单元测试无跳过。

规则库由 24 条架构师种子和 5 条 DYDI 030 样板构成，prophetic 17、ancient_lit 4、sermon 4、theology 4。四体裁实际制包和高危提示均选满 3 例。高危提示不含 draft_zh、劣稿标记、门控译文片段。重建文件 1,400,832 字节，SHA-256 为 `b75d82ee206d08ec1b3b35a548f76548ff774a2d3d50264f76bf80a3e108bc4c`。外部目录独立重建文件逐字节一致，完整性 ok，外键问题 0。

### 3.2 保句分片与合并

只读读取 `../bible/The Ultimate Ethiopian Bible in English.epub` 的 `OEBPS/c95S.xhtml` 首个 p。《马加比一书》第 2 章原为 1 个自然段、59 句、1,429 词。用 `max_body_words=450` 实测，并经 CLI 生成 Markdown 后从快照再建作业，结果一致。

| 原父段 | 片号 | 词数 | 硬锁 | 风险分与等级 |
| ---: | ---: | ---: | ---: | --- |
| 1 | 1 | 432 | 19 | 5 HIGH |
| 1 | 2 | 411 | 12 | 8 HIGH |
| 1 | 3 | 441 | 18 | 5 HIGH |
| 1 | 4 | 145 | 4 | 5 HIGH |

分片前后硬锁 ID 和次数一致，合计 53，单片最多 19。完整句序和重拼英文与原段一致。反序导入合成标记译文，验证程序先因内容残缺阻止常规导出，显式允许待审稿后按 1–4 片合回单段。另用完整的多父段短译例走正常验证和导出，保留不同父段之间的空行。未生成或改写古籍正式译文。

未启用上限时保留原分段。单句自身超长时仍保留整句。阈值控制工作段，不限制一次 HTTP 批次总量，同一阶段仍可能合并多个工作段发送。

### 3.3 可选语义评分

默认运行不加载模型。显式目录须含 tokenizer.json 及 model.onnx 或 model_qint8_avx512_vnni.onnx，运行需要 tokenizers、numpy、onnxruntime。评分器对双语都加 query 前缀，按 240 词元分窗、补首尾标志，忽略填充后累加向量，做 L2 归一化和余弦相似度，裁剪至 [0, 1]。无效向量或错误数量会报错。

- 当前 Python 环境缺 tokenizers，available() 为 False。用 python -B -S 验证无第三方包时仍能导入。模拟分词器及推理结果验证 241 词元分窗、对称前缀、负余弦裁剪及非有限值拒绝。另用本机 NumPy 和合成输出验证实际掩码池化，长度 4 与 3 的两个窗口分别得到 4 与 3 的累加值。未加载真实 ONNX 权重。
- gate 与 pipeline gate 接受 --qe-model-dir、--qe-threshold。正文按顺序批量评分，标题不占评分索引。0.72 低于 0.75 时产生 SEMANTIC_DRIFT_SUSPECT，配合 QUESTION_DROPPED 共同升格到原文第 4 块。单个语义 major 继续遵循原协议，不单独强制升格。模拟映射表按从 0 开始的输入对索引取值。
- 缺目录、缺依赖、阈值越界均拒绝继续。CLI 缺目录退出 1 并显示中文原因，无 Python 堆栈。未安装任何软件。

### 3.4 盲评与揭盲

`eval/benchmark.py` 顶部列出清单与评分 JSON 格式。以下命令在外部临时工作目录使用对应文件执行，实际导出路径位于 D 盘。向评阅者仅分发 blind_review_sheet.md，另保留 blind_key.json 供揭盲，输出目录拒绝覆盖已有评分。

```powershell
python -B -m eval.benchmark blind samples.jsonl outputs.json --seed 17 --out $reviewDir
python -B -m eval.benchmark score "$reviewDir\blind_key.json" ratings.json --out $reviewDir
```

- 四体裁各 1 题，模拟 2 个系统的评阅与用量。测试候选胜 3、平 1、负 0，净改善 +8，模拟旗舰输出从 400 降到 120，节省 70%，模拟成本 100 微元。严重语义错误 4 项，高于基线，因此未进入帕累托前沿。此为计分约束测试，不能解读为模型实测表现。
- 三系统同分测试每个系统 8 次篇内配对。固定 seed=17，候选顺序反转后题本与映射逐字节一致。另测试 10 个随机种子、2–3 系统的全局及体裁内位置平衡、隐藏系统与成本、重复问题和篡改拒绝、读取已终检作业和日志。
- 独立抽取全部 24 条架构师种子的两个现有中文字段走 CLI 盲排及计分。两侧各有 12 题置于 A 位，先知体裁各 6、其他体裁各 2。按全平合成评分验证揭盲和输出。无费用日志时成本保留未知。此组已知示例只验证流程，不能当留出集或人工评审结论。

### 3.5 受控传输

本轮仅使用 `127.0.0.1:0` 假服务、临时环境变量和纯合成凭据。没有向外部传输文本、读取真实 API 密钥、调用 Jev 或产生真实模型费用。阶段使用现有 job 和独立 ledger，操作入口为 pipeline run。默认拒绝外发，--dry-run 仅预览。真实路径须显式同时给出 --live、--confirm-live-budget 及外部 --ledger，并提供可用费率、环境变量和正整数上限。仅处理当前可执行模型阶段，门控和验证仍独立执行。

| 检查 | 结果 |
| --- | --- |
| 三协议 | OpenAI 兼容初译、Anthropic 空补丁、Gemini 独立改写共三次回环，模拟 390 微元。复跑无新增请求。升格段的初稿探针未进入改写。 |
| 响应与用量 | 支持 OpenAI 缓存明细、DeepSeek 缓存命中、Anthropic 缓存读取和创建、Gemini 思考用量。过滤 thinking/thought 块，解析带 JSON 代码围栏的输出。 |
| 默认关闭 | 缺开关、缺账本、零上限、缺单价、超额预留、空密钥均不能发请求。专项检查发现 argparse 默认接受 --li 和 --confirm 缩写，已关闭阶段子命令缩写，并加入回环拒绝断言。 |
| 端点与审计 | 除 127.0.0.1 和 localhost 本机 HTTP 外只允许 HTTPS。禁用代理继承和跳转，302 未转发。审计只保存票号、结果、请求响应的字节数与摘要，不记录正文和鉴权头。 |
| 故障 | 401/403 封锁相应厂商与模型。429 按 Retry-After 冷却，缺省 60 秒。超时、重定向、无法核实用量时保留预留，不自动重发。确认用量但答复无效时仍按账单结算，错误段号不写入作业。 |

## 4. 验收命令实跑记录

在 translation-kb 运行，终验用 Windows PowerShell 5.1.19041.1682、Python 3.14.2。测试均离线或仅本机回环。

| 命令 | 退出码 | 关键结果 |
| --- | ---: | --- |
| 开工前 python -B -m maintenance.validate | 1 | 165 项中 1 项失败。架构师已扩充种子，旧测试断言仍为 23，内存重建实际为 29。 |
| 开工前 python -B -m maintenance.build_knowledge --check | 1 | 原交付库尚未同步，Source mismatch in kb_meta。 |
| python -B -m maintenance.build_knowledge | 0 | 重编 1,496 条词、29 条范例、32 条裁决。 |
| python -B -m unittest maintenance.tests.test_v2_qa_gate maintenance.tests.test_v2_knowledge_build | 0 | 25 项全部通过。 |
| python -B -m unittest maintenance.tests.test_v2_segmenter_intertext maintenance.tests.test_v2_triage_packet -v | 0 | 最终 20 项通过。 |
| python -B -m unittest maintenance.tests.test_v2_optional_qe -v | 0 | 4 项通过。 |
| python -B -m unittest maintenance.tests.test_v2_benchmark -v | 0 | 6 项通过。 |
| python -B -m unittest maintenance.tests.test_v2_transport_live_loopback maintenance.tests.test_v2_ledger_providers | 0 | 24 项通过。新增精确开关拒绝断言也已由最终全套覆盖。 |
| 完工后 python -B -m maintenance.validate | 0 | Ran 190 tests in 42.733s，OK。旧库 354 条惯用语、双语各 66 卷、英文 31,098 非空节位。 |
| 完工后 python -B -m maintenance.build_knowledge --check | 0 | 13 表及底稿逐行复核通过，style_exemplars = 29。 |
| python -B -m unittest discover -s maintenance/tests -p "test_*.py" -v | 0 | Ran 190 tests in 42.836s，OK，0 失败、0 错误、0 跳过。 |
| git diff --check -- . | 0 | 已跟踪文件无空白错误，未跟踪新代码另行复核。 |

## 5. 临时目录与清理核查

开工 D 盘可用 103,710,171,136 字节，写入成功。测试使用 D:\AntigravityTemp\translation-kb-v2\test_*，临时作业、账本、审计摘要、盲评文件、重建副本均已清理。任务目录 D:\CodexTemp\book-collab-r04-01a297c5 已清理。保留先前指定的 canon_names_review_candidates.tsv 共 141,156 字节。无本轮新增大文件残留。

## 6. 遗留风险与建议架构师裁决项

1. **讲道用语**　盲排试跑时 ex-sermon-003 两稿都把 “Mark well” 误报为人名「马可」，审定稿的「乃是」还命中文言提示。本轮仅获准精修 negative_zh，未更改人名排除或语域规则。建议下轮补祈使语境和讲道体裁审查。
2. **段落对齐**　Lori 128 的旧中文出处「约翰福音15:1-12，新英王钦定本（NKJV）」在 v2 的 gate_document 开工前后均被算作正文，触发段数差异。原 qa_gate.run_gate 五篇均能对齐。为保持本轮未启用分片时的旧行为，未扩大出处识别规则。
3. **成本与恢复**　Anthropic 缓存创建用量计入普通输入，现有账本没有独立写入溢价列。真实价格、厂商模型兼容性、缓存命中率、跨库断电恢复尚未验证。上界按请求体字节及配置输出上限预留，不确定用量需先对账。重复运行前应先检查保留票据。
4. **评测边界**　真实 ONNX 权重、真实厂商接口、独立留出样本与人工盲评均未运行。不能据模拟结果宣称真实节费比例或质量提升。未发布、未启动任何付费任务。
