# The Elijah List · 全站预言文字目录

核验入口：`https://www.elijahlist.com/words/index.html?page=1`（至 2026-11-25，末页约第 252 页、合计约 **12 571** 篇目录条目）。

本条目与 `kim-clement/elijah-list/`（作者检索子集 383 篇）分开归档；此处按**全站时间序目录**采集。

## 本地文件

| 文件 | 说明 |
| --- | --- |
| [articles.jsonl](articles.jsonl) | 结构化记录（字段与 Kim 子集 Elijah List 档一致，并附加 `index_page` / `list_*`） |
| [published-pages.zip](published-pages.zip) | 原页 HTML（`{id}.html.txt`） |
| [index-manifest.jsonl](index-manifest.jsonl) | 目录分页清单（可单独重跑） |
| [harvest-state.json](harvest-state.json) | 采集进度（已抓取的 `id` 列表） |
| [harvest.py](harvest.py) | 采集脚本 |

## 用法

```bash
cd task/sources/elijahlist
python harvest.py index          # 仅爬目录（写入 index-manifest.jsonl）
python harvest.py fetch          # 断点续采正文（默认跳过 harvest-state 中已有 id）
python harvest.py --proxy http://127.0.0.1:10808 fetch   # 经本地代理
python harvest.py fetch --limit 20
python harvest.py status
python verify_integrity.py   # 采集结束后：条数、ZIP testzip、source_sha256 对读
```

礼貌爬取：脚本默认每请求间隔 0.35s，自定义 User-Agent。请勿并发过猛。

## 与获取框架的关系

`task/sources/README.md` 中的 SQLite workflow 面向 `christian-text-sources` 书目；本归档为现代 Web 刊载底本，在 `task/sources/` 下以 **elijahlist** 书目登记，供后续翻译或选篇引用。