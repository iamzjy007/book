# 《以利亚名录》全站刊文英译中

新电脑将 `book` 与私仓 `bookRelease` 检出到同一父目录后，在 `book` 根目录运行以下命令，取回当前归档的译稿、专库和分段断点。

```powershell
python -B -X utf8 task/book_archive.py materialize elijah-work
```

恢复后，在本机打开本目录的 `目录.md` 阅读已完成的译文，打开 `重合记录.md` 查看与金·克莱门特定稿重合的刊本。英文底本的采集和核验方法见[英文归档说明](../../sources/elijahlist/README.md)。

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
python -B -X utf8 task/translations/elijahlist/run.py run
```

正在运行时，可用下面的命令调整并行翻译的篇数（1 至 20）。一份任务库只允许一个调度进程分派刊号。同一篇文章的翻译与英中复核由一个智能体完成，各自保存分段断点。定稿由调度进程逐篇入库；查询、核验或导出译稿时，后台可以继续交稿。调低并发时，已领的文章会先做完；重新启动后沿用上次设置。

```powershell
python -B -X utf8 task/translations/elijahlist/run.py scale --workers 20
```

以后需要取得新文章时，等当前采集批次结束，可在仓库根目录手动运行下面两条命令刷新全站目录、补取尚未归档的刊号，再接续翻译。这两条命令仅在调用时联网。

```powershell
python -B -X utf8 task/sources/elijahlist/harvest.py index
python -B -X utf8 task/sources/elijahlist/harvest.py fetch
```

同一目录下的 `任务.sqlite3` 保存刊号、底本版本、逐段英文、中文定稿、复用出处和复核记录；`译文/` 存放可直接阅读的中文文件。底本更新后，旧版译文保留，新版单独核验。断线后当前篇按已完成的步骤重试，其他篇可继续推进。后台模型使用本机已登录的 Codex；分段断点和运行日志在用户数据目录 `ElijahListTranslations` 下。
