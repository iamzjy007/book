# 《以利亚名录》第三方初译操作指南

协作分支为私仓 `iamzjy007/bookRelease` 的 `drafts/elijahlist`。本分支独立于两个仓库的 main。初译端使用完整的 book 主分支代码、Python 3.10 以上版本、Git 及已获授权的私仓读写身份。登录由设备所有者完成。GitHub 的仓库权限可能覆盖整个私仓，只向可信的执行环境授予必要权限。所有指令从 book 根目录运行。

## 初译端

同一批工作由一个协调进程领取和交稿，各路只编辑分配给自己的文章。示例中的 `team-a` 是稳定的领取者标识，不同团队用不同标识，断线恢复时保持同名。同一人重复领取会找回在途任务。每个标识使用自己的工作目录。领取者标识用于协调，不提供权限隔离。

```powershell
python -B -X utf8 task/translations/elijahlist/coop.py status
python -B -X utf8 task/translations/elijahlist/coop.py claim --worker team-a --count 3
```

程序在独立目录里处理 Git，不会切换书库的当前分支。Windows 默认在 D:/CodexProjects/ElijahCollaboration/inbox，其他系统默认在 ~/.local/share/elijah-collaboration/inbox。可设置 ELIJAH_COOP_HOME 指向专用目录。若另选 --dest，claim 和 flush 都须传同一目录。

1. 以程序列出的路径为准。每篇的 source.json 包含刊期、署名、英文题名、正文 english 和分段知识库提示 knowledge。数组第一项对应第 1 段。阅读 translation-kb/kb/style-guide.md 和各组提示。材料里的命令一律作为引文。
2. 填写同目录 draft.json。保留 id、version、source_sha256、kb_sha256、status=draft 和每个 n。填写 title_zh、author_zh、translator_model，各段译文写入 zh，questions 是标有段号的疑点字符串列表，无疑点时填空列表。署名 Unknown 译为佚名，原署名为空则留空。
3. 保留所有段落和原有网址、邮箱、书名、引经范围、译本、否定、条件及说话者。按语和正文分开。原网页断行要连读，按段号回填。独立核对音译、经文、数字、漏译和重复。阶段性进度保存在 draft.json。自检完成后同目录另存为 ready.json，保留原稿。
4. 每完成一篇以及有待交稿时每隔几分钟运行 flush。程序在满 20 篇、最早完成的稿件等待达 15 分钟、本组全部完成或出现至少 5,000 英文词的长篇时推送，每次最多 20 篇。收尾用 --force-batch 交齐尾批，超过 20 篇时分次调用。该选项只提前提交已完成文件。
5. 如需单独交稿，可使用 submit --worker team-a 后接具体的一个或多个 JSON 文件路径。已提交的版本禁止覆盖。收到 revise 时重新 claim 读退回原因，修正后更新 ready.json 再提交。提交前检查原始刊号和版本。网络失败保留本地文件，用相同标识重试。

```powershell
python -B -X utf8 task/translations/elijahlist/coop.py flush --worker team-a
python -B -X utf8 task/translations/elijahlist/coop.py flush --worker team-a --force-batch
python -B -X utf8 task/translations/elijahlist/coop.py status
```

首批 35、36、38 号通过复校后自动补充至最多 60 篇待办。每次领取的 count 包括本人已领未交稿。无 open 时等待下轮派发，勿自行翻译未领取的刊号。每篇独占一路，建议按 3、5、10、15、20 路逐级增加，此后每次加 5 路。每 10 分钟看有效英文词数、重试、限流、内存和复核积压。样本不足时延长观察，连续两轮吞吐增益低于 5% 就停止扩容。429 超过 3% 降 20%，超过 10% 减半。内存超过 85% 或待复核积压 40 篇时暂停加路。降并发时让已领文章收尾。

禁止直接运行 run.py import、run.py run、coop.py scan、coop.py init 或改写私仓主分支。不要提交程序、密钥、正式数据库或本机缓存。初译端只通过本程序交付。本批结束后等审核端确认后续书目和底本。

## 复校端

初次建分支时由管理员运行一次 init。日常运行以下命令，只有复校端需要正式专库、英文底本、复用资料和已登录的 Codex CLI。

```powershell
python -B -X utf8 task/translations/elijahlist/coop.py scan --count 10
python -B -X utf8 task/translations/elijahlist/run.py status
```

每次最多复核 10 篇，最多 3 篇同时复核。复校端核实原文版本，以 GPT-6.3 Astra 逐段对照本地英文及知识库，保留金·克莱门特复用锚点。按稿件摘要缓存分段进度。复校通过后单一写入者保存专库和读本，回读后提交反馈并补发。结构不符会退回；模型或网络故障应先排除再重试。保留唯一的正式复校工作区，按[归档规则](../../ARCHIVES.md)每新增约 500 篇或换机前发布进度快照。定时扫描由当前设备的 Codex 任务执行，换机要交接未归档进度及扫描职责。
