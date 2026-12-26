# 《以利亚名录》全站刊文英译中

双模型协作请先读[第三方初译操作指南](COLLABORATION.md)。协作时只用 `coop.py` 领取、交稿与独立复核，保持原自动翻译队列暂停。

## 接手与恢复

以私仓 `bookRelease/archives/dependencies.json` 指向的 `elijah-work` 为最新交接快照。任务专库保存每个刊号、底本版本、逐段英文、中文定稿、复核说明与复用出处。队列默认按原刊日期从早到晚，同日按刊号升序，缺日期的最后处理。并发交稿可能乱序，按专库的待译记录接续。

将 `book` 和私有 `bookRelease` 检出到同一父目录，先拉取两仓主分支。其他目录布局请设置 `BOOK_RELEASE_DIR`。首次下载需已登录 GitHub 的 `gh`，可通过 `BOOK_GH` 指定。请在 `book` 根目录执行：

```powershell
python -B -X utf8 task/translations/elijahlist/run.py status
python -B -X utf8 task/translations/elijahlist/run.py verify
python -B -X utf8 task/translations/elijahlist/run.py index
```

首次 status 自动恢复缺少的专库及未完成分段。verify 按需恢复英文输入和金·克莱门特复用资料，核对专库、原文、复用锚点和已有读本。index 只更新目录和重合记录。尚未导出读本的条目标为“库内”。已有旧专库时，先核对本地进度与私仓清单。若有未交接工作，请先保存本机副本并处理分歧。需要单独取出快照核对时，可用 `python -B -X utf8 task/book_archive.py materialize elijah-work --destination <空目录> --worker-directory <空断点目录>`。已有文件存在差异时恢复程序会报错。

2026-12-26 发布基线为 4,392 篇定稿、8,144 篇待译，另有 642 号缺英文正文。暂停点之后依次是 35、36、38 号。后续以 status 的 finished、ready、next_id、next_date 为准。每新增约 500 篇或换机前，按[私仓交接说明](../../ARCHIVES.md)生成独立累计快照。

## 按需阅读

```powershell
python -B -X utf8 task/translations/elijahlist/run.py export --id 39
python -B -X utf8 task/translations/elijahlist/run.py export
```

第一条只取指定刊号，第二条补齐所有当前定稿。已有文件保留。打开本机的 `目录.md` 阅读已导出文章。安装 EbookLib 后，运行 `python -B -X utf8 task/translations/elijahlist/build_epub.py <输出文件.epub>` 可直接从专库生成按刊期、作者和刊号查阅的合订本。英文采集和核验方法见[英文归档说明](../../sources/elijahlist/README.md)。

本任务跟随本地英文归档更新。每个刊号独立成篇，保留刊期、题名、署名、编者按、作者介绍和原刊可见附记。只有目录而尚无正文的条目，待英文页归档后再录入。核验英文页时，程序会读取原网页字节，校正提取遗漏和混合编码。影音预告只翻译页面实际刊出的文字。

## 翻译与复用

每篇按[翻译知识库](../../../translation-kb/README.md)选取本篇用词、句式和相关和合本经文。新译段落先起草，再逐段对照英文复核，保留原作者引文所用的译本和语气。

金·克莱门特旧档按英文正文逐段比较。同刊号且题名、署名及全部段落相符时沿用全篇定稿。遇到重刊、节录或合著文章时，台账记录吻合段落在旧刊中的位置，差异段及新增内容另译。每篇保留本次刊载的题名和署名。

## 查看与接续

在仓库根目录运行以下命令可按需查看状态。翻译程序启动时读取已归档英文，此后每完成 64 篇及清空队列时检查本地文件有无变化，有变化才重新核验归档。当前批次全部译完且没有新底本时自动退出。以后收到新刊，再次运行即可接续。

```powershell
python -B -X utf8 task/translations/elijahlist/run.py status
python -B -X utf8 task/translations/elijahlist/run.py verify
```

停止后可用以下命令接续。已有进程工作时，重复启动会提示正在运行。

```powershell
python -B -X utf8 task/translations/elijahlist/run.py run --workers 10
```

正在运行时，可用下面的命令调整并行翻译的篇数（1 至 80）。旧版调度进程须重启后才能使用超过 20 路的配置。一份任务库只允许一个调度进程分派刊号。同一篇文章的翻译与英中复核由一个智能体完成，各自保存分段断点。定稿由调度进程逐篇入库；查询、核验或导出译稿时，后台可以继续交稿。调低并发时，已领的文章会先做完；重新启动后沿用上次设置。要停止派发并让已领文章收尾，执行 `python -B -X utf8 task/translations/elijahlist/run.py drain`。退出后并发值为 0，接续时显式指定 --workers。

```powershell
python -B -X utf8 task/translations/elijahlist/run.py scale --workers 20
```

以后需要取得新文章时，等当前采集批次结束，可在仓库根目录手动运行下面两条命令刷新全站目录、补取尚未归档的刊号，再接续翻译。这两条命令仅在调用时联网。

```powershell
python -B -X utf8 task/sources/elijahlist/harvest.py index
python -B -X utf8 task/sources/elijahlist/harvest.py fetch
```

新定稿自动生成本地读本，历史读本按需导出。底本更新后，旧版译文保留，新版单独核验。断线后当前篇按已完成的步骤重试，其他篇可继续推进。后台模型使用本机已登录的 Codex；分段断点和运行日志在用户数据目录 `ElijahListTranslations` 下。
