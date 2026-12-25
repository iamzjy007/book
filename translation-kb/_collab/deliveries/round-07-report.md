# Round 07 交付报告 · 发布保护、经文解析与账务复核

- 轮次为 Round 07 / Phase 1。执行方为 Codex，复核方为 Antigravity。
- 完成时间为 2026-12-21 22:47（UTC+8）。对应[本轮工单](../HANDOFF.md)与[三方一致确认书](../TRILATERAL_CONSENSUS_V25.md)。
- 本轮只验证工程保护。真实模型调用 0 次，实际费用 ¥0。没有进行外部盲评、真实稿件改写、Git 暂存、提交或推送。

## 1. 任务完成总览

| 工作包 | 状态 | 核心产物 | 可复核结果 |
| --- | --- | --- | --- |
| U1.1 R01 | DONE | kb/packet.py、kb/pipeline.py、cli.py | 网页强制回号，重复键、错稿和变更重放拒收 |
| U1.2 R02、R07 | DONE | kb/pipeline.py、kb/cat_exchange.py、kb/flywheel.py | 终检阻断、待审副本、追加修订、旧作业迁移 |
| U1.3 R03、R04、R05、R14 前置 | DONE | kb/segmenter.py、kb/qa_gate.py、config/ | 66 卷、校勘、照抄、独立标题与出处。Lori 119/125 |
| U1.4 R08、R09、R22、R33 | DONE | kb/ledger.py、kb/transport.py、kb/providers.py、kb/pipeline.py | 实测回环短事务、进程竞争、崩溃、迟到回复、分项账单 |
| U1.5 | DONE | data/knowledge-rules.sqlite3、maintenance/tests/ | 规则库重建与全量验证，冻结区核对见下文 |

## 2. 逐文件变动

### 运行和配置
- `kb/packet.py` 给网页请求注入编号、来源短摘要与响应格式。保留系统前缀。
- `kb/pipeline.py` 实现请求核验、作业迁移、修订、终检、结构检查、尝试认领、预览审批、账单对账。
- `kb/cat_exchange.py` 在同一读取事务内复用准入和父段合并，阻断待审标记。
- `kb/flywheel.py` 对待审作业停止提炼。保留原有缺终检报告时仅提取术语等候选的路径，禁止产生范例。
- `kb/segmenter.py` 统一解析、范围验证、偏移、时间歧义和出处归类。
- `kb/qa_gate.py` 比较经卷与章节范围，核对校勘标记、短外文、标题和独立出处。
- 新增 `config/book_aliases_zh.tsv` 维护中文全名、简称、内部码与 USFM 对应关系。
- `config/qa_patterns.toml` 增加校勘规则及按体裁、段落角色区分的短外文许可表。
- `maintenance/build_knowledge.py` 将别名表加入来源摘要。现有 validate_v2 已调用编译检查与测试发现，无需修改。
- `data/knowledge-rules.sqlite3` 同步重编。词条 1,496，已审范例 29，translation_memory 0。
- `kb/config.py` 校验可选电话脱敏开关。`kb/providers.py` 增加电话遮蔽、还原与出站检查。
- `kb/transport.py` 拒绝未经核验的免费额度、未实现阶段及端点变化，领票后通知作业库。
- `kb/ledger.py` 增量迁移、备份、缓存写入量、批次防重及按作业分类计费。
- `cli.py` 接入严格解析、严格退出码、修订、审批和对账。`README_V2.md` 更新 PowerShell 操作示例和风险说明。
- `_collab/deliveries/round-07-report.md` 为本报告。`_collab/HANDOFF.md` 仅改状态和回执。

### 测试文件（均位于 maintenance/tests）
| 文件 | 核验内容 |
| --- | --- |
| 新增 test_v2_web07.py | 灯稿与门稿、重复键、回号重放、严格退出码与 CLI 修订 |
| 新增 test_v2_state07.py | 三出口、历史迁移、修订竞争、模拟计费、双进程与崩溃 |
| 新增 test_v2_scripture07.py | 66 卷、偏移、译本、S01/A01、短语、结构、Lori 全样本 |
| 新增 test_v2_billing07.py | 旧账本、并发、保留未知量、电话策略 |
| test_v2_pipeline_e2e.py | 回传真实请求号，精确核对副本警示和原文 |
| test_v2_cli.py | 网页 CLI 往返使用当前号 |
| test_v2_benchmark.py | 基准稿两个阶段逐次回号 |
| test_v2_cat_exchange.py | 各阶段回号并保留原有 TMX 显式审阅用例 |
| test_v2_flywheel.py | 采集前按作业与阶段回号 |
| test_v2_optional_qe.py | QE 夹具回号 |
| test_v2_segmenter_intertext.py | 子段合并夹具回号 |
| test_v2_ledger_providers.py | 原并发预算测试给独立任务不同批号，另测同批互斥 |
| test_v2_transport_live_loopback.py | 各独立失败场景分批，验证写缓存量、免费保护、预留中断、混合阶段重批 |

## 3. 专项审计与关键差异

### U1.1 网页交接

旧版无号回复可借用当前号，答复重放仅按阶段取一条。本轮先用规范 JSON 对作业、阶段、批号、全局修订、段号、完整原文摘要、提示词版本、核心提示词和路由上下文求 SHA-256。网页随后注入编号，12 位来源串只展示。成功回复按 request_id 查历史，并核对阶段、修订和完整解析对象的规范摘要。仅键顺序或 JSON 排版变化仍视为同一回复。旧稿请重导。这个编号能防操作混淆，不能鉴定回复作者，也无法识别人为改填正确编号的异稿。

传输路径由客户端保存发出的请求号。审批值还覆盖协议投影后的载荷摘要、模型配置、费率、端点摘要与预算。混合任务先处理补丁，落库后重新预览独立精译，漏批或旧批均不得发出。离线 Mock 仍能一次跑完两步。

### U1.2 发布与修订

终检只对当前终稿作判断。critical、未决升级或待审标记均进入 needs_review。自动化请使用 `pipeline verify JOB --strict`，待审返回 2，成功返回 0。普通导出与范例默认拒绝待审稿。正文显式审阅副本加“【待审副本，请勿发布】”。TMX 即使显式允许其他告警也拒绝待审标记。

旧作业 schema 与只读锚点的四条建表语句已比对一致。首次通过 pipeline 打开时校验并备份到作业同目录，再以事务升级至 user_version 1。重开只允许已完成的可译段，以全作业修订号使所有旧请求失效，范围比仅邻段更保守。修订期间保留旧译，reopen/resolve 均追加记录。单段提交核验网址、邮箱、经节和明确电话字面量。并发提交只接受一次，全部段解决后回到 polished，须重新终检。两轮修改保留四条历史。

### U1.3 经文与结构

| 样例 | 结果 |
| --- | --- |
| John 1:5 → 约翰一书1:5 | SCRIPTURE_BOOK_MISMATCH，critical |
| I John 1:5 → 约一1:5 | 0 告警 |
| 请读约翰一书1:5、参见林前 13:4、见《马太福音》5:3 | 分别识别 1JO、1CO、MAT，偏移可回取 |
| 约 1:05 到场、西 1:15 开车、约 10:30 出发 | possible_time，经文列表为空 |
| 古籍补字 [scribe] 消失 | EDITORIAL_MARKER_LOST，critical |
| The lantern glowed. 大小写变化后照抄 | UNTRANSLATED_ENGLISH，critical |
| 删增标题、空标题、删出处、John 11:35 改为 11:36 | STRUCTURE_MISMATCH，严格 CLI 返回 2 |

中英文共用同一解析器。内部码 JOH/1JO 通过表映射到 JHN/1JN，比较统一使用内部码。按正典展开跨章、整章与多节。独立出处与作者按语、未注明版本及译者推定分开。Lori 历史英中可配对 125 篇，正文段数相同 119 篇（95.2%）。剩余 63、76、90、94、126、138 留给 Round 08 诊断。计数相同不能证明逐段忠实。

### U1.4 假服务与账务

1. 预览、认领、票据回写和接受结果分开。作业库保存冻结参数及摘要，掩码请求保留在调用内存中。HTTP 等待期间用第二连接以 timeout=0 成功取得 BEGIN IMMEDIATE。竞争进程在同批认领时被拒，假服务仅收到 1 个请求。
2. 人工先完成阶段后，迟到模型结果未覆盖人工译文。已结算 130 微元记入失败。另用子进程领票后强制退出，父进程能查到未决金额，重发被拒，服务收到 0 个请求。
3. 账本升级至 user_version 2。先校验、备份并比较行数、冻结额、实付额与余额。历史缓存写入量为 NULL，新结算实测写入 6，回环另测 10。只查询旧账本不迁移。
4. 复现两段稿第一次漏一段、第二次完整的模拟用量。每次输入 100、缓存命中 0、输出 10。无账本时作用域为 accepted_stages_only。指定原账本得到如下结果。

| 字段 | 微元 |
| --- | ---: |
| accepted_cost_microyuan | 1235 |
| failed_settled_cost_microyuan | 1235 |
| pending_reserved_microyuan | 0 |
| total_ledger_settled_microyuan | 2470 |

以上均为合成数据。对账按 job_id 和票号归属分类，新记录同时核对请求号。已结算但尚未入作业库的记录暂按未验收计入失败，须结合尝试状态复核。

### 冻结区、规则库与 Git

下列 SHA-256 开工和收尾一致。目录摘要按 PowerShell Sort-Object FullName 排序，将每个绝对路径、一个空格及大写文件摘要拼为一行，行间 LF，无尾换行，再对 UTF-8 字节求 SHA-256。路径随本机目录而定。

| 对象 | 前后相同的 SHA-256 |
| --- | --- |
| bible-style.sqlite3 | `69A143AA7BC952286DDCE635CBFE2F5DC9629370C2948A79EE319F95B890A44B` |
| data/scripture-canon.sqlite3 | `5B76BEA580F0D9841D679D0EB498C9E280DCDE55EA5A05C327E6F4D84859B1C2` |
| sources/exemplars/seed-exemplars.tsv | `E94E2B41644D01A344E5557BCF3F814F9AC1D75B314AADA30111F1E1238DE3B4` |
| sources/guides，5 文件 | `BDBA32C703DC25C9DD229BC6D987F2E414AAAF89C3B1DB2DD7D3D94F2CF9FA6F` |
| round-06-evidence，31 文件 | `E346D5EB5CE04720807422E2BFBBE76CDEC2AF3385D2C989F16DACFAF137468C` |
| Round 05 锚点，含清单共 175 文件 | `E8AAE1689B4195E3F0A05CECCDD17E9903ACAD02A8D26B862FF21005716DE093` |

锚点 MANIFEST_SHA256.txt 逐项匹配 174/174。规则库经授权由 `4FDC39DBBCC634C8975E89F33767B8DB11FC0BD6734E99D0120901F9DF63FB20` 变为 `DCE58FE1C958BA92CE5817EE303A61CE9DDE1ED6B52C4FABB6AA0787B68C2C5A`。quick_check 为 ok，别名表与 qa_patterns 的实际文件摘要均与 kb_meta 一致。

Git 已跟踪文件的开工和收尾状态相同，项目内原有四项如下。另有项目外部的 DYDI、Lori、Elijah List 共 7 项原有修改，均保留。v2 多个文件此前即未跟踪，不能只看 git diff。请结合只读锚点复核。

```text
 M examples/lori-133.md
 M model_worker.py
 M revision.py
 M scripture.py
?? config/book_aliases_zh.tsv
?? data/knowledge-rules.sqlite3
?? kb/pipeline.py
?? maintenance/tests/test_v2_billing07.py
?? maintenance/tests/test_v2_scripture07.py
?? maintenance/tests/test_v2_state07.py
?? maintenance/tests/test_v2_web07.py
```

## 4. 验收命令实跑记录

在 translation-kb 目录使用 PowerShell，所有 Python 命令均加 -B。每次全量测试包含相同用例，不能累加为独立样本。

| 命令 | 退出码 | 结果 |
| --- | ---: | --- |
| 开工 python -B -m maintenance.validate | 0 | 218 项，56.888 秒 |
| python -B -m maintenance.build_knowledge | 0 | 同步重建规则库 |
| python -B -m maintenance.build_knowledge --check | 0 | translation_memory=0，kb_meta=23 |
| python -B -m maintenance.validate_v2 | 0 | legacy、canon、knowledge、config、tests 全部通过，242 项 |
| python -B -m maintenance.validate_v2 --json | 0 | ok=true，242 项，失败、错误、跳过、预期失败、意外成功均为 0 |
| python -B -m maintenance.validate | 0 | 242 项，70.225 秒，惯用词 354，双语各 66 卷，英文非空节位 31,098 |
| python -B -m unittest discover -s maintenance/tests -p "test_*.py" -v | 0 | 242 项，68.282 秒，0 失败、0 错误、0 跳过 |

分包复跑入口如下，每个模块名前加 maintenance.tests.，用 python -B -m unittest 运行。test_v2_state07 跨包覆盖修订与收支。

- U1.1 与 CLI 使用 test_v2_web07、test_v2_cli 和 test_v2_pipeline_e2e。
- U1.2 使用 test_v2_state07、test_v2_cat_exchange 和 test_v2_flywheel。
- U1.3 使用 test_v2_scripture07、test_v2_segmenter_intertext 和 test_v2_qa_gate。
- U1.4 使用 test_v2_billing07、test_v2_ledger_providers、test_v2_transport_live_loopback 和 test_v2_state07。

过程中 U1.3 局部套件一度有 2 失败、1 错误，涉及英文章号、七十士译本识别与局部测试正典，修正后 41 项通过。U1.4 联调中 CLI 先于流水线接入审批参数，一次专项 31/32，接口整合及新增测试后 34 项通过。首次完整发现 242 项通过，随后把并发用例改为独立进程、增加混合精译缺审批拒发断言，并绑定协议载荷摘要，最终以表中复跑为准。

## 5. 临时目录与清理核查

- 测试临时文件位于 `D:\AntigravityTemp\translation-kb-v2\` 下各独立 test_* 目录。已清理本轮子目录与 `D:\CodexTemp\book-collab-r07-01a297c5\` 空目录。
- 保留共享目录中既有的 canon_names_review_candidates.tsv（141,156 字节），供历史专名复核。没有更改全局临时目录或移除用户数据。

## 6. 遗留风险和请 Antigravity 独立复核的事项

1. 请重点检查旧作业迁移与修订后重放。历史终检报告可能来自旧门控，旧作业重新发布前务必执行 verify --strict。历史表由 API 追加，不能防止有文件写权限的人直接改 SQLite。
2. 请模拟领票与回写之间、结算与接收之间异常退出。两个 SQLite 文件不具备跨库原子提交。claimed 或 reserved 不会按时限自动清除。需以作业、尝试、请求号和厂商凭据人工核账。当前未提供自动解锁命令，切勿换账本重发。
3. 审校标记比较类型、句级位置、顺序与内部数字。符号完好时词义仍可能被改写。同一句内部的语义挪位、短词多义、非典型钟点与电话格式均需抽审。短语许可表只限配置角色，请复核 Amen、Selah 的体裁边界。
4. Round 08 建议先诊断剩余 6 篇的边界与日期，再启用逻辑审校。当前配置有 optional_logic_audit 的体裁会被拒发，free_tier_guard 未接入免费核查器也拒发。正式正典未增 KJV。真实供应商费用、质量增益和外部 CAT 兼容性尚未实测。
5. 本轮全部结论依赖本地实测，未调用 Jev 或外部翻译服务。下一轮请按协议独立复跑，并在 ACCEPTED 或 CHANGES_REQUESTED 中列出逐项裁决。
