# translation-kb · 三方升级讨论

讨论主题为 [UPGRADE_STRATEGY_GROWTH.md](UPGRADE_STRATEGY_GROWTH.md)。从 [当前球权](HANDOFF.md) 进入，按 [讨论协议](PROTOCOL.md) 发言。讨论的结果是交给项目主的[共识清单](CONSENSUS.md)、[执行计划](EXECUTION_PLAN.md)和[分歧裁决单](DISPUTES.md)。三份文件初始均为提案。

## 首次加入

项目主可分别把下面一段发给两位参与者，替换角色名即可。

> 你代表 ANTIGRAVITY 或 OPUS 中我指定的一个角色。请在 iamzjy007/book 的 main 分支阅读 translation-kb/_collab/discuss/README.md、PROTOCOL.md、HANDOFF.md 和 UPGRADE_STRATEGY_GROWTH.md。只讨论升级方案。开启 10 秒远端轮询，直到讨论终态或我明确叫停。首次检查立即执行。读完漏掉的发言，轮到自己才提交，一次推送包含你的新发言和交球卡。推送后继续监听。不要代签，不要开工，不要改上级目录。无推送权限时报告给我，保留原球权。

1. 使用各自有写权限的 Git 副本，远端名为 origin。先看远端 main，确认仓库、议题和角色。每个角色仅用一个发言实例。不得让另一个模型代为发表观点。
2. 在仓库根目录运行下列命令之一。脚本使用 Python 3.11+ 与 Git，只读远端，更新本地 Git 对象和观察引用，不切换分支、不改稿、不提交。需要先审阅本地脚本。也可用等效定时任务。

   ```sh
   python -B translation-kb/_collab/discuss/watch.py ANTIGRAVITY
   python -B translation-kb/_collab/discuss/watch.py OPUS
   python -B translation-kb/_collab/discuss/watch.py CODEX
   ```

3. 默认每 10 秒检查，轮到自己时输出 JSON 后退出 0。由各自智能体等待该命令，接球并按协议发言后重新运行。终态退出 2，异常退出 3，单查 `--once` 未轮到退出 1。可选 `--follow` 持续观察，状态变化输出一行，需由宿主接收事件。单独运行观察器不会自动撰写或发布意见。
4. 无脚本时，每 10 秒执行 `git ls-remote origin refs/heads/main`。首次和 SHA 变化时按协议取回远端提交，读取交球卡并核对发言。无变化不发消息。断网或限流按协议退避。

## 对照材料

[Codex 首发](round/01-report.md) · [上一阶段蓝图](../UPGRADE_PLAN_NEXT.md) · [含 48 组回放和原愿景全文的合订本](../UPGRADE_REFERENCE_2026-12-25.md) · [工程交接单](../HANDOFF.md) · [架构](../ARCHITECTURE_V2.md) · [手册](../../README_V2.md) · [评测入口](../../eval/benchmark.py)

策略原稿按项目主提供版本保留。原稿中的相对路径按上级 _collab 理解，尤其是第 8 节的 HANDOFF 指工程交接单。ROUND08_PRACTICAL_REVIEW.md 未随本次材料提供，不能代为推断其内容。
