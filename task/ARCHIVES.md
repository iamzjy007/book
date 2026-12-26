# 获取和翻译任务的私有归档

## 电脑与仓库

把 `iamzjy007/book` 和私有的 `iamzjy007/bookRelease` 检出到同一父目录。其他布局可以在本机设置 `BOOK_RELEASE_DIR` 为私仓的绝对路径。下列命令在 `book` 根目录运行。Python 使用标准库。取得尚未缓存的附件或发布附件时，需要已登录 GitHub 的 `gh`。可用 `BOOK_GH` 指定其绝对路径。

| 位置 | 内容 |
|---|---|
| `book/task/catalog`、`book/translation-kb` | 书目研究、翻译知识库及其现有数据库 |
| `book/task/sources`、`book/task/translations` | 程序、schema、本机运行的 SQLite；既有的 save、verify、resume、intake 入口 |
| `bookRelease/active/<阶段>/<书目目录>/<表>.jsonl` | 在办正文、收据、版本、审校和来源证据；每个阶段的 manifest 记录文件哈希和行数 |
| `bookRelease/archives/<标签>.json` | 按版本、来源和收录范围索引已归档书籍；dependencies.json 指向现用的复用或接续资料 |
| 私仓 Release | 每个版本独立 ZIP，包含冻结原件、中文读本、数据库历史和逐文件 SHA-256；不同连载任务的输入、工作断点和复用资料可以分别下载 |
| `bookRelease/assets`、`.work`、`.verified`、`retired` | 本机的附件缓存、事务暂存、远端回下载凭据和已迁出的旧文件 |

## 日常接手和交班

新电脑首次接手时，在同一父目录执行以下命令。公开仓使用部分克隆，校验旧底本时可以按需取得对应的 Git 对象。私仓只需最近一次提交中的活动数据和归档索引。

```powershell
git clone --filter=blob:none --single-branch https://github.com/iamzjy007/book.git
gh repo clone iamzjy007/bookRelease -- --depth 1
cd book
```

普通翻译只读取活动 JSONL。缺少工作库时，原命令会按现有 schema 重建并核验。已有工作库时，拉取私仓后运行 refresh。

```powershell
git -C ../bookRelease pull --ff-only
python -B -X utf8 task/book_archive.py refresh
python -B -X utf8 task/workflow.py verify --stage translations
python -B -X utf8 task/workflow.py resume --stage translations
```

照常逐段 save。交班前运行以下命令，下一台即可接到已推送的断点。两台电脑顺序写同一代任务；检测到本地尚有未导出的工作且私仓已经前进时，refresh 会保留本机数据库并报告分叉。

```powershell
python -B -X utf8 task/book_archive.py handoff
git -C ../bookRelease add -- active
git -C ../bookRelease commit -m "同步获取和翻译断点"
git -C ../bookRelease push
```

《以利亚名录》的全站队列单独保存在它的专库。初次查看会按需恢复专库，初次运行还会获取英文输入和金·克莱门特复用资料。分段工作文件恢复到当前用户的 ElijahListTranslations/work。主库更新和连载专库是两个交接单位。交接正在推进的连载时，先正常结束本轮工作，再发布更新的连载快照。需要编辑其余金·克莱门特工作底本时运行 `python -B -X utf8 task/book_archive.py materialize kim-working-files`。

## 已定稿版本的归档

《以利亚名录》以交班日期和累计定稿数标记快照，建议每增加约 500 篇或换机前交接。先执行 `run.py drain` 等待进程退出，然后在仓库根目录运行下列命令。每次包含完整专库及默认工作目录中待译刊号的初译、复核断点。旧版完整包仍可读取。中文读本可从专库按需生成。详见[连载任务](translations/elijahlist/README.md)。

把示例标签换成本次唯一的标签；英文底本也有更新时，在准备命令末尾追加 `--only-resource elijah-inputs`。

```powershell
python -B -X utf8 task/translations/elijahlist/run.py sync
python -B -X utf8 task/translations/elijahlist/run.py verify
$tag = 'elijah-work-20261226-4392'
python -B -X utf8 task/book_archive.py prepare $tag --only-resource elijah-work
python -B -X utf8 task/book_archive.py check $tag
python -B -X utf8 task/book_archive.py deliver $tag
```

`candidates` 列出所有单元完成自校、最新版独立审校通过的书目。准备分书包时还会校验冻结范围和本地原件。来源项目与译文选集共用一个父来源时，只封存选集所用的原件和译文。其余获取工作继续使用父项目。用具体书目 ID 可逐本归档。

```powershell
python -B -X utf8 task/book_archive.py candidates
python -B -X utf8 task/book_archive.py prepare <新标签> --book <书目ID> --resources
python -B -X utf8 task/book_archive.py check <新标签>
python -B -X utf8 task/book_archive.py deliver <新标签>
```

prepare 从在线 SQLite 的一致副本导出，保留各版整数 ID、收据键及摘要，并逐表验证还原结果。check 校验包内文件、两份 JSONL 清单及空库重建结果。deliver 把私仓标签指向准确的清单提交，在 Release 草稿里上传缺少的附件，逐包回下载校验，再正式发布并更新私仓 main。下载中断后重新执行同一命令，会接续已核对的附件。最后核对本机原库与准备时的摘要，再切换数据库、回收空页并迁出独占文件。共享原件和仍在复用的输入留在工作目录。迁出的文件可在私仓本机的 `retired/<标签>` 查阅。

第一次从另外的目录准备资料时可用 `deliver <标签> --from-store <准备目录>`。目标私仓通过 `--private` 指定，此选项放在命令名之前。发布中断可重试同一标签；已发布版本保持原有内容，新修订使用新标签。分开操作的入口为 publish、verify-release、activate、retire-files。首次迁出两份旧的已跟踪工作库时，在确认私仓远端版本和新电脑恢复结果后用 `git rm --cached -- task/sources/state.sqlite3 task/translations/state.sqlite3` 将两份运行文件退出公开仓库的索引。catalog 与知识库的跟踪方式照旧。

## 查书、修订和复用

```powershell
python -B -X utf8 task/workflow.py resume --stage translations --id <书目ID>
python -B -X utf8 task/workflow.py export --stage translations --id <书目ID>
python -B -X utf8 task/book_archive.py files <标签> <书目ID> --destination <空目录>
python -B -X utf8 task/book_archive.py reopen translations <书目ID>
```

resume 显示归档位置，export 可以直接从分书包读取最终中文。files 按原相对路径还原底本和配套文件；遇到同名而内容不同的本地文件会停下。reopen 在一个 SQLite 事务中恢复该书的历次稿件与审校，其他书仍按需读取。归档后的收据依然校验重试键和原请求摘要。重新打开来源的命令为 `reopen sources <书目ID>`，用于后续获取或重新办理版本移交。
