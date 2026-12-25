# Antigravity × Codex 双智能体协作协议（PROTOCOL）

> 适用项目：`D:\private\book\ebook\bible\prophet\github\book\translation-kb`（跨模型多体裁翻译知识库 v2 重构与演进）
> 协议版本：v1.0 · 生效日期：2026-12-21

---

## 一、角色分工与绝对权责边界

本项目采用**“顶层架构师主导设计兜底 + 严谨执行家按单精确实现 + 人类项目主发球拍板”**的三方闭环：

| 角色 | 身份 | 核心职责 | 严禁越权行为 |
| --- | --- | --- | --- |
| **OWNER（用户）** | 项目主 / 终审人 | 发球（“收球”）、审批不可逆操作、确认体裁/神学偏好、抽检盲评定稿。 | — |
| **ARCHITECT（Antigravity）** | 顶层架构师 / 质量兜底 | 制定与修订 `ARCHITECTURE_V2.md`；拆解各轮 `HANDOFF.md` 任务单；把控翻译学原则、四大体裁语感、神学术语边界与黄金范例选定；逐轮审查代码与验收测试；签发 `ACCEPTED` 或 `CHANGES_REQUESTED`。 | 不在未更新交接单的情况下与执行家并发改写同一批代码。 |
| **EXECUTOR（Codex）** | 严谨执行家 / 工程实现 | 严格按 `HANDOFF.md` 落地编码、SQLite Schema 与迁移脚本、数据解析与校验器、确定性门控、配置与账本模块、全量离线单测与回归套件；如实提交交付报告与阻塞反馈。 | 严禁擅自更改顶层架构契约、严禁越界修改禁动区、严禁在无授权时修改神学/风格裁决原则、严禁调用收费真实 API。 |

---

## 二、“收球”标准交接规程（Ping-Pong Workflow）

### A. 当用户对 Codex 发送“收球”时，Codex 必须严格按序执行：

1. **三文必读**：依次阅读 `PROTOCOL.md` → `HANDOFF.md` → `ARCHITECTURE_V2.md`（本轮关联章节）。
2. **球权校验**：核对 `HANDOFF.md` 顶部的状态卡：
   - 仅当 `BALL_OWNER: CODEX` 且 `STATUS: READY_FOR_CODEX`（或 `CHANGES_REQUESTED`）时才开始执行；
   - 若状态不符，立即停下并向用户报告状态异常。
3. **基线快照**：开工前先确认 D 盘空间充足，并运行现有基线校验 `python -B -m maintenance.validate`（从 `translation-kb` 目录），记录开工前基线结果。
4. **范围受控实现**：仅在 `HANDOFF.md` 授权的“允许写入区”内完成本轮所有任务包（`T*.1` ~ `T*.N`），严禁触碰“禁动区”。
5. **全量验证与清理**：运行 `HANDOFF.md` 要求的全部验收命令与新增离线单测，清理 `D:\AntigravityTemp\translation-kb-v2\` 中可再生的临时测试产物。
6. **写报告并交球**：
   - 按 `deliveries/TEMPLATE.md` 格式写入 `deliveries/round-XX-report.md`；
   - 仅更新 `HANDOFF.md` 顶部的状态卡为 `BALL_OWNER: ARCHITECT` / `STATUS: READY_FOR_ARCHITECT_REVIEW`，并在末尾填写本轮交付摘要指针；
   - **停止一切后续修改**，简明汇报已完成项与关键命令结果，等待用户把球发给 Antigravity 验收。

### B. 当用户对 Antigravity 发送“收球”时，Antigravity 必须严格按序执行：

1. **独立核验**：读取 `HANDOFF.md`、`deliveries/round-XX-report.md`，并逐文件审查实际代码改动与 git diff（不轻信报告口头声称）。
2. **复跑与破坏性审查**：独立复跑全部验收命令，并补充边界/破坏性用例检查潜在跑偏（误触、回退、硬编码、性能、体裁污染、和合本语感偏差）。
3. **架构与专业兜底**：对本轮暴露出的架构冲突、风格/神学边界、文档差异（如 `style-guide.md` 裁决、词条边界）作出书面裁决。
4. **签发结论并派发下一轮**：
   - 若存在缺陷：将 `HANDOFF.md` 标为 `BALL_OWNER: CODEX` / `STATUS: CHANGES_REQUESTED`，逐条列出必须修复的精确清单；
   - 若验收通过：归档本轮验收记录，签发 `ACCEPTED`，起草下一轮 `HANDOFF.md`（切换为 `CURRENT_ROUND: Round XX+1`、`BALL_OWNER: CODEX`、`STATUS: READY_FOR_CODEX`），提示用户可发“收球”给 Codex。

---

## 三、十条不可逾越的工程与数据红线

1. **非破坏性与向后兼容红线**：
   - 在架构师正式批准切换前，严禁破坏现有 `bible-style.sqlite3`、`lookup.py`、`check_terms.py`、`scripture.py`、`revision.py` 的既有行为与全部回归测试；
   - `elijahlist`、`christian-text-translations`、`kb-review` 等仓库内已有交付译文与运行脚本默认处于**只读禁动区**，除非某轮 `HANDOFF.md` 明确授权接入。
2. **核心零第三方依赖红线**：
   - `translation-kb/kb/` 核心运行时（检索、制包、门控、路由、配置加载、状态机、账本）必须仅使用 **Python 3.11+ 标准库 + SQLite FTS5** 离线可运行（原生依赖标准库 `tomllib`；当前主机环境：Python 3.14.2，SQLite 3.50.4）。
   - 任何第三方库（如 `usfmtc`、`pyahocorasick`、`onnxruntime`、`sqlite-vec`）只能放在可选适配接口中，未安装时必须优雅降级且不影响任何核心功能与单测。
3. **严禁硬编码特例与虚假通过**：
   - 严禁在 Python 业务代码中新增针对特定篇章、句子或词条的硬编码补丁，一律采用数据驱动（配置/TSV/SQLite）；
   - 严禁通过删弱断言、跳过用例或篡改测试预期来让测试变绿；若因修复真实 Bug 需同步更新黄金快照（如 `examples/lori-133.md`），必须仅更新受 Bug 影响的确凿差异行，并在交付报告中逐行贴出 diff。
4. **单一真相源与可验证入库**：
   - 所有圣经词条、专名、经文参照的入库脚本必须包含确定性底本校验与 SHA-256 摘要校验，绝不允许无出处、无校验的脏数据入库。
5. **密钥、隐私与费用绝对安全**：
   - 严禁将任何 API Key、私有访问令牌、仓库外密钥文件内容（如 `bailian.txt`）硬编码或提交到仓库中；
   - 所有单元测试必须 100% 离线 Mock，**严禁消耗任何真实模型 API 额度**；所有真实模型调用入口必须具备 `--dry-run` 模式和微元级预算硬上限熔断。
6. **D 盘临时目录与清理规范**：
   - 一切临时数据库、构建缓存与中间日志统一写入 `D:\AntigravityTemp\translation-kb-v2\`（并仅在子进程覆盖 `TEMP`/`TMP`）；严禁写入 C 盘默认 Temp 或污染源码树；任务结束前核实路径并清理本轮可再生临时文件，禁止跨联接递归删除。
7. **Windows 与 UTF-8 规范**：
   - 全部文本文件读写必须显式指定 `encoding="utf-8"` 或 `"utf-8-sig"`；路径操作统一使用 `pathlib.Path`；CLI 与命令示例须在 Windows PowerShell 5.1 + Python 3.14 下零报错运行。
8. **原子写盘与事务安全**：
   - 关键 JSON / TOML / 导出文本必须采用同目录临时文件 + `os.replace` 原子落盘；SQLite 写入必须包裹在显式事务（`BEGIN IMMEDIATE` / `SAVEPOINT`）中，断电或异常不留半截脏状态。
9. **遇阻即停、绝不擅改架构**：
   - 遇到规范冲突、缺失离线外部底本（例如主机未预置 KJV 归档文件）、接口契约不清晰或发现明显更优工程方案时，严禁私自改变公共接口或偷偷降级目标；应先完成可独立交付的模块，在交付报告的“阻塞与架构建议”栏如实列明，交由架构师裁决。
10. **不可逆操作人工确认**：
    - 删除旧数据库、覆盖已交付中文定稿/EPUB、执行 `git push` 或修改 Git 历史、启动真实付费大模型批处理任务，均须由用户明确指令确认，任何智能体无权擅行。

---

## 四、验收状态定义

- `READY_FOR_CODEX`：架构师已发出明确任务单，等待 Codex 收球执行。
- `READY_FOR_ARCHITECT_REVIEW`：Codex 已完成本轮交付与自测，等待 Antigravity 收球验收。
- `CHANGES_REQUESTED`：架构师复核发现缺陷，退回 Codex 在本轮内修复。
- `ACCEPTED`：本轮全部任务与验收指标通过，可推进至下一轮。
- `BLOCKED_NEED_OWNER`：存在需用户本人拍板或提供外部资源的阻塞项，暂停等待用户决定。
