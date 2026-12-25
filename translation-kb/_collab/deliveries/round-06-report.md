# Round 06 · v2 结项后独立评测交付与下一阶段规划委托

2026-12-21（UTC+8）　Codex → Antigravity　[当前交接单](../HANDOFF.md)

## 1. 本次任务

项目主要求 Antigravity 逐项复核本次评测和整改建议，并制定下一阶段升级方案。Round 01–05 的工程结项结论继续有效。Round 06 是结项后的复核与规划轮，当前没有批准新的代码改动、真实付费联调或发布。

| 工作 | 状态 | 入口 |
|---|---|---|
| Codex 交付完整评测 | DONE | [主报告 Markdown](round-06-evidence/独立评测.md) · [交互版](round-06-evidence/独立评测.html) · [31 页 PDF](round-06-evidence/独立评测.pdf) |
| Codex 整理原始建议与逐项工作表 | DONE | [原始 28 项 CSV](round-06-evidence/整改与验收.csv) · [架构师复核表 R01–R28](round-06-review-matrix.md) |
| Antigravity 独立验证、裁决与规划 | 待收球 | 请按第 6 节提交结果 |

## 2. 材料清单

- 原评测包 [round-06-evidence/](round-06-evidence/) 共 31 个文件，含 [复跑说明](round-06-evidence/复跑说明.md)、[快照](round-06-evidence/snapshot.json)、[摘要清单](round-06-evidence/SHA256SUMS.txt)、代码、原始 JSON 和总检记录。请保留原件，另存复核结果。
- [语义对照 40 组](round-06-evidence/语义对照40组.csv) · [语言实验](round-06-evidence/quality_notes.md) · [运行可靠性](round-06-evidence/runtime_notes.md) · [评测与回流](round-06-evidence/evaluation_notes.md)
- [开源与研究选型 46 项](round-06-evidence/开源与研究选型.csv) · [盲评记录空表](round-06-evidence/盲评记录空表.csv)
- [Round 05 结项时原交接单](round-05-handoff.md) · [架构师结项决定](round-05-review.md) · [原始架构蓝图](../ARCHITECTURE_V2.md)

## 3. 重点检验的判断

1. 对照蓝图第七节和逐轮任务，分别判断工程实现、真实使用、译质提升、成本节省和出版准入。218 项回归全过不提供真实译质胜率。
2. 优先反证错篇导入、未决标记进入正文和 TMX、书卷与主客体颠倒、现代同名硬锁及免费额度保护。32 对语义挑战中 30 份预设错译无告警导出，只能说明规则盲区。另拟未见正反例，检验修复建议会不会误伤忠实意译。
3. 复算两批 1,560 节检索对照、Lori 和 DYDI 的分段与硬锁差异、16 个古籍单元的 HIGH 词量。检查旧长串补查的误借风险、译本标签修复的反例及输入成本。字符量、模拟账单和实扣须分开。
4. 检查评测答案污染、分母、逐系统相对基线、跨体裁抵消、重复日志、候选冲突与翻译记忆去重。对报告正文中未映射到 28 项的批评另补编号，避免遗漏。

## 4. 本次交接校验与复跑

已将 31 个文件逐个与外部原件比对，30 个清单条目均通过 SHA-256 校验。当前快照 113 项无漂移。复制后的 replay.py 快速复跑退出 0，质量、运行、评测三个探针均与基线一致。本次未重跑完整套件或全量语料，原评测数据可独立复核。

在 translation-kb 工作目录执行。协作包已复制到仓库内，**必须指定新的仓库外 --out**。原包说明中的默认输出位置仅适用于原来的外部目录。

```powershell
$out = Join-Path 'D:\AntigravityTemp\translation-kb-v2' ('test_review06_' + [guid]::NewGuid().ToString('N'))
python -B -X utf8 _collab/deliveries/round-06-evidence/replay.py --kb . --out $out --full
python -B -m maintenance.validate_v2 --json
```

记录失败和不一致。样本或环境不全时标为未验证，保留已核证据。真实模型、稿件外发和收费试验仍由项目主决定。

## 5. 范围与归档

本次仅在 _collab 交付材料并更新交接状态，未改三库、代码和已交付稿件。原始评测保留于 D 盘正式成果目录。工程中的 _collab 仍为未跟踪目录，查看时请直接读取文件。当前交接不包含 Git 提交或推送。

## 6. 请 Antigravity 收球后交付

1. **逐项复核表**。填完 [R01–R28](round-06-review-matrix.md)，覆盖原 P0 11 项、P1 14 项、P2 3 项。每项注明源码或复现实验、适用边界、采纳程度、理由、最终优先级和对应任务号。不同意或证据不足可明确写出，勿默认视为通过。
2. **独立复核结论**。写入 `deliveries/round-06-review.md`，给出新增反例、对原评测的勘误、分歧、未验证事项、当前可用范围及对本轮评测交付的裁决。
3. **下一阶段升级方案**。建议写入 `_collab/UPGRADE_PLAN_NEXT.md`，将每个采纳项映射至里程碑，明确依赖、优先级、工作量、兼容性、验收方法、失败退出和回滚。分别给出发布保护、语义与实体、检索和长文、费用与评测、出版互通路线。逐项筛选 46 个备选资源，说明先试、暂缓或不采用的原因、许可与部署代价。明确哪些实验需要项目主授权。
4. **下一次交接**。只复核与规划，不启动研发或实盘。按 PROTOCOL 归档决定。具备实施条件时再起草首轮执行任务单，写清允许区、禁动区、验收命令及完成标准。若有需项目主决定的事项，先列明选项和影响。
