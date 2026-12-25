# Round 05 最终交付报告

- **轮次**　Round 05
- **执行方**　Codex（Executor）
- **完成时间**　2026-12-21 19:35（UTC+8）
- **关联交接单**　[HANDOFF.md](../HANDOFF.md)
- **操作手册**　[README_V2.md](../../README_V2.md)
- **状态**　执行方自验通过，交 Antigravity 独立结项总验，尚未签发 ACCEPTED。

## 1. 任务完成总览

| 任务 | 状态 | 核心产物 | 验收结果 |
| --- | --- | --- | --- |
| T5.1 | DONE | 门控、分段、账本、传输与规则库 | Mark 祈使用法和「乃是」误报消除，Lori 128 对齐。缓存写入按单独费率预留与实扣，旧账本可续结。 |
| T5.2 | DONE | kb/flywheel.py | 终审补丁采集、回归检查、人工审批后预览及外部副本晋升全部走通。覆盖命中全部 29 条范例的错误规则。 |
| T5.3 | DONE | kb/cat_exchange.py | 全量 TBX 2,548 条。演练 TMX 30 个单元，首次导入 30，重放跳过 30。交付库记忆行数 0。 |
| T5.4 | DONE | cli.py、maintenance/validate_v2.py、README_V2.md | 新增两个命令组和一键总检，手册含网页、预算、盲评、可选组件及四类接入示例。 |
| T5.5 | DONE | 7 个测试文件及本报告 | 原 190 项加 28 项，共 218 项，全部终验命令退出 0。 |

## 2. 改动文件清单

以下路径相对 translation-kb。本轮共新增 8 个文件、修改 12 个既有文件，含交接单及报告。

| 文件 | 改动 |
| --- | --- |
| config/qa_patterns.toml | 仅调整 Mark 的后接排除列表和乃字词组中的「是」。 |
| data/knowledge-rules.sqlite3 | 由已授权的配置变化重编，与底稿逐行一致。 |
| kb/segmenter.py | 只在移除章节目后对剩余文字做译本标签匹配，评注留在正文。 |
| kb/config.py | 新增缓存写入价字段，沿用非负整数校验。 |
| kb/ledger.py | 新账本含 cache_write_rate，旧表缺列则事务内增列。预留取三类输入费率最高值，结算读写分开计价。 |
| kb/transport.py | 将 Anthropic cache_creation_input_tokens 传给账本。 |
| kb/flywheel.py | 新增。聚合已接受补丁，输出人读与机读候选，检查触发冲突、正则、黄金译文、回声和字段，隔离编译再晋升。 |
| kb/cat_exchange.py | 新增。TBX 及 TMX 导出、段落重组、导入校验与幂等写入。 |
| cli.py | 新增 flywheel 和 cat 及其六个动作，禁用缩写，保留旧命令。 |
| maintenance/validate_v2.py | 新增。校验三库、FTS5、四份体裁、模型与路由示例、五份指南和测试结果，支持 --json。 |
| README_V2.md | 新增。可复现实例，含外部作业与预算、备份、重编保护和非侵入接入方法。 |
| maintenance/tests/test_v2_qa_gate.py | 追加 Mark、乃是和 ex-sermon-003 正反例。 |
| maintenance/tests/test_v2_segmenter_intertext.py | 追加中文译本名、评注及 Lori 128 英中实稿对齐。 |
| maintenance/tests/test_v2_ledger_providers.py | 追加费率类型、2 倍预留、读写上限、旧表未结算票据和舍入。 |
| maintenance/tests/test_v2_transport_live_loopback.py | 增加 1.25 倍写入价的合成 Anthropic 回环账单。 |
| maintenance/tests/test_v2_flywheel.py | 新增。完整终审作业、审批保护、冲突、失败回滚、链接路径与 CLI。 |
| maintenance/tests/test_v2_cat_exchange.py | 新增。真实词表与范例、合成作业、XML 安全、别名保护、回滚和记忆库保护。 |
| maintenance/tests/test_v2_validate_v2.py | 新增。检查正常结果，以及错摘要、错误索引内容、配置与底稿漂移和空套件。 |
| _collab/deliveries/round-05-report.md | 新增。结项证据。 |
| _collab/HANDOFF.md | 仅顶部球权与状态、末尾回执。 |

### 禁动区核验

```text
bible-style.sqlite3
前 69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B
后 69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B
data/scripture-canon.sqlite3
前 5B76BEA580F0D9841D679D0EB498C9E280DCDE55EA5A05C327E6F4D84859B1C2
后 5B76BEA580F0D9841D679D0EB498C9E280DCDE55EA5A05C327E6F4D84859B1C2
sources/exemplars/seed-exemplars.tsv
前 E94E2B41644D01A344E5557BCF3F814F9AC1D75B314AADA30111F1E1238DE3B4
后 E94E2B41644D01A344E5557BCF3F814F9AC1D75B314AADA30111F1E1238DE3B4
data/knowledge-rules.sqlite3（授权重编）
前 B75D82EE206D08EC1B3B35A548F76548FF774A2D3D50264F76BF80A3E108BC4C
后 4FDC39DBBCC634C8975E89F33767B8DB11FC0BD6734E99D0120901F9DF63FB20
```

开工前已有 11 项已跟踪文件修改，其中仓库上层为两份英文合订本、两份中文 EPUB 及 elijahlist 的三个文件。本目录中四个 M 仍为此前状态。普通 git diff 不显示原先就未跟踪的 v2 文件，已另按本轮修改时间、路径和摘要核查。以下为 git status --short 关键输出。

```text
 M examples/lori-133.md
 M model_worker.py
 M revision.py
 M scripture.py
?? README_V2.md
?? kb/cat_exchange.py
?? kb/flywheel.py
?? maintenance/validate_v2.py
?? maintenance/tests/test_v2_cat_exchange.py
?? maintenance/tests/test_v2_flywheel.py
?? maintenance/tests/test_v2_validate_v2.py
```

旧入口、README.md、已有译稿、工程内 sources/ 和其他项目均未写入。未执行 git add、commit 或 push。未读真实密钥文件，未调用外部模型或 Jev。回环只用临时假服务，真实费用为 0。

## 3. 专项审计与演练

### 3.1 四项裁决

| 用例 | 开工时 | 完工后 |
| --- | --- | --- |
| Mark well the apostle's word. / Mark this truth carefully. | 均误报缺失「马可」 | 两例均无该告警 |
| Mark wrote the Gospel. / According to Mark, ... | 缺人名应提示 | 仍检出「马可」，John Mark 亦受保护 |
| 「这原不是出于人，乃是出于神。」 | 误报仿古 | 无此告警，乃以、乃当、乃如、夫惟、盖因仍检出 |
| ex-sermon-003 审定译文 | 同时误报 Mark 与乃是 | 两项均消失 |
| Lori 128 第 15 块 | 中文独立出处为 body，aligned=False | 新英王钦定本（NKJV）识别为 citation，body_index 为空，aligned=True |

Lori 128 完工后为 0 critical、1 major、1 minor，升格为空。含「这是主在受难前的重要教导」等评注的文字仍为正文。中文标签测试覆盖全部指定译本，以及英文代码、括号和普通文字边界。

缓存写入单价省略时按普通输入价。实测 70 普通输入、20 缓存读取、10 缓存创建、15 输出，按每 Token 等价 1、0.5、1.25、2 微元计算，合计 122.5 微元统一向上取整至 123。未配置写入价时同一回环用量仍为 120。另测 2 倍写入预留、读写合计超出输入时拒绝结算、旧库增列后 NULL 回退和未结算票据续结，均通过。

### 3.2 从补丁到可编译副本

1. 在外部演练目录以 `The lantern glowed.` 建真实作业库，通过本地网页回复导入「灯亮了。」并接受 major 补丁，把「亮」改为「发亮」。终检通过，导出「灯发亮了。」。未向真实网页提交内容。
2. 采集 1 个已接受补丁，生成 1 个 decision 和 1 个 exemplar。默认 approved=false，检查均为 READY_FOR_REVIEW，扫描的审定范例为 29 条。显式标记已导出后，换空目录再采集为 0 条。
3. 仅对两条演练候选模拟审批。预览后在完整外部 sources 副本执行 --apply，内存编译通过。重建该副本并运行 --check，裁决从 32 增至 33，范例由 29 增至 30。仓库交付库保持 32 和 29。
4. 定向回归另测两个作业共 6 个补丁的分组，获得 1 条词汇、1 条决策、1 条语域及 2 条范例候选。重复触发进入 CONFLICT_REVIEW。覆盖所有审定译文的惩罚规则命中 29/29，得到 REGRESSION_HITS_EXEMPLAR 并阻断。拒绝未批准项、非布尔批准值、重复审批字段、无效正则、伪造初稿、受保护目标和链接。另测编译失败及第二次替换失败，原文件保持不变。

### 3.3 CAT 互通

- 全量 TBX 读回 2,548 条，含 1,496 条词汇与 1,052 条正典词。仅 prophetic 时导出 435 条，ancient_lit 加通用词共 1,496 条。校验术语主次、体裁、出处与异写。
- 灯例作业与 29 个范例导出 30 条 TMX 翻译单元。外部记忆副本首次导入为 inserted=30、skipped=0、invalid=0，重复导入为 0、30、0。再从该副本导出为 30 条，冲突 0。另测长段子片合并、源文空格、元信息与分隔线排除。
- 拒绝含 DOCTYPE 或 ENTITY 的文档，含内联标签的非纯文本单元记为 invalid。目标须在源码树外并已有记忆表。交付库、别名路径、错误结构与写入异常均有负例。含记忆的副本触发原构建器防覆盖保护。
- PowerShell 5.1 跑通手册主要离线示例，包括查询、制包、网页常规及高危回复、API 预览、盲评与计分、飞轮、CAT 和四个体裁接入。演练根目录改为本轮专用 D 盘临时位置。KJV 两条命令用合成的 66 卷 31,102 节及对应摘要测试，独立三版本副本为 198 卷记录、93,226 节记录。没有改交付正典库。

## 4. 验收命令实跑记录

工作目录为 translation-kb。终验环境为 Windows PowerShell 5.1.19041.1682、Python 3.14.2，使用 -B。测试子进程启用 UTF-8，临时文件放 D 盘。完整测试数从 190 增至 218 项。

| 命令 | 退出码 | 关键结果 |
| --- | ---: | --- |
| 开工前 `python -B -m maintenance.validate` | 0 | 190 项，42.935 秒，OK。 |
| `python -B -m maintenance.build_knowledge` | 0 | 重编 13 张表，style_exemplars=29、translation_memory=0。 |
| `python -B -m unittest maintenance.tests.test_v2_qa_gate maintenance.tests.test_v2_segmenter_intertext maintenance.tests.test_v2_ledger_providers maintenance.tests.test_v2_transport_live_loopback` | 0 | 61 项通过。 |
| `python -B -m unittest maintenance.tests.test_v2_flywheel -v` | 0 | 9 项通过。 |
| `python -B -m unittest maintenance.tests.test_v2_cat_exchange -v` | 0 | 8 项通过。 |
| `python -B -m unittest maintenance.tests.test_v2_validate_v2 -v` | 0 | 6 项通过，含错误摘要、索引内容错位及配置损坏。 |
| `python -B -m maintenance.validate` | 0 | Ran 218 tests in 50.946s，OK。旧库 354 惯用词，双语各 66 卷、31,098 英文非空节位。 |
| `python -B -m maintenance.build_knowledge --check` | 0 | 库表与底稿逐行一致，1,496 词条、32 裁决、29 范例、0 记忆。 |
| `python -B -m maintenance.validate_v2` | 0 | legacy、canon、knowledge、config、tests 全部通过。1,052 条正典词、63,663 条串珠，31,098 行 FTS5 对齐。4 体裁、5 个模型、4 路由、5 份指南。218 项，失败、错误、跳过均为 0。 |
| `python -B -m maintenance.validate_v2 --json` | 0 | 机器读取 JSON 成功，ok=true，ran=218，failed_cases 为空。 |
| `python -B -m unittest discover -s maintenance/tests -p "test_*.py" -v` | 0 | Ran 218 tests in 50.896s，OK，0 失败、0 错误、0 跳过。 |
| `git status --short`、`git diff --check`、`Get-FileHash` | 0 | 已跟踪文件无空白错误，状态和摘要见第 2 节。 |

## 5. 临时目录与清理核查

开工 D 盘可用 103,716,347,904 字节，路径可写。测试作业、试验记忆库、盲评材料、合成 KJV、XML、候选文件和底稿副本均在本轮专用目录。批量清理命令被本机策略拒绝，随后核对清单，按明确文件名清理并仅删除空目录。已确认以下两处均不存在。

- `D:\AntigravityTemp\translation-kb-v2\test_round05_01a297c5`
- `D:\CodexTemp\book-collab-r05-01a297c5`

上一轮要求保留的 `D:\AntigravityTemp\translation-kb-v2\canon_names_review_candidates.tsv` 仍为 141,156 字节。本轮交付规则库 1,400,832 字节。未留下本轮临时库或额外的大文件。

## 6. 遗留风险、阻塞项与结项建议

- 本轮离线验收无阻塞。真实服务、真实计费、真实 KJV 包、本地 ONNX 权重和 OmegaT、MemoQ、Trados 客户端均未联调。XML 验收为本地结构、字段及往返校验，不代表厂商或 ISO 官方认证。
- 经验候选只能作为人工审阅依据。对疑义词、多义术语及新增惩罚规则需逐项裁决。审批写入仅在工程外演练，未将任何样例晋升到生产底稿。
- 发布采用各文件原子替换，普通异常可回滚。多文件或多作业库在断电时没有跨库总事务保证。正式使用前保留独立备份，按候选 ID 与导出标记对账。
- 请架构师按交接单独立验收，尤其核对缓存写入收费样例、审批边界和 CAT 目标软件导入效果。未授权切换其他项目、提交 Git、发布或实际付费运行。
