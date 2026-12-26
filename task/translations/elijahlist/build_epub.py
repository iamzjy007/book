"""Build the Elijah List reader from the current, finalized translation records."""
import argparse
from collections import defaultdict
from html import escape
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit
from zipfile import ZipFile
from xml.etree import ElementTree

from ebooklib import epub
from reader import LATEST, article_md


HERE = Path(__file__).resolve().parent
STYLE = """
body { line-height: 1.65; }
h1, h2 { line-height: 1.25; }
.meta { color: #505050; font-size: .9em; }
li { margin: .45em 0; }
p { margin: .65em 0; }
"""
LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")


def link(target, label):
    return f'<a href="{escape(target)}">{escape(label)}</a>'


def listing(entries):
    return "<ul>" + "".join(f"<li>{entry}</li>" for entry in entries) + "</ul>"


def article_link(row, title, include_id=False):
    label = f"EL-{row['id']} · {title}" if include_id else title
    return f"{escape(row['date'])} · {link('el-' + row['id'] + '.xhtml', label)}"


def render_text(text):
    parts = []
    for block in re.split(r"\n\s*\n", text.strip()):
        if not block:
            continue
        heading = re.fullmatch(r"(#{2,6})\s+([^\n]+)", block)
        if heading:
            level = len(heading[1])
            parts.append(f"<h{level}>{escape(heading[2])}</h{level}>")
            continue
        cursor = 0
        inline = []
        for match in LINK.finditer(block):
            inline.append(escape(block[cursor:match.start()]))
            inline.append(link(match[2], match[1]))
            cursor = match.end()
        inline.append(escape(block[cursor:]))
        parts.append("<p>" + "".join(inline).replace("\n", "<br/>") + "</p>")
    return "".join(parts)


def load_articles():
    import sys
    sys.path.append(str(HERE.parents[1]))
    from book_archive import serial_inputs
    serial_inputs("export")
    with sqlite3.connect((HERE / "任务.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        sql = ("SELECT r.payload " + LATEST +
               " ORDER BY json_extract(r.payload, '$.date') DESC, r.id DESC")
        for (payload,) in db.execute(sql):
            record = json.loads(payload)
            row = dict(id=str(record["id"]), title=record["title_en"],
                       displayed_author=record["byline_en"], date=record.get("date") or "未注明日期",
                       url=record["url"])
            body = article_md(record).split(f"[英文刊本 · {row['id']}]({row['url']})", 1)[1]
            yield row, record['title_zh'], body.strip()


def author_names(row, title):
    byline = row.get("displayed_author") or ""
    prefix, sep, _ = row["title"].partition(": ")
    # Prefer the title's credit when the original byline begins with it.
    original = prefix if sep and byline.casefold().startswith(prefix.casefold()) else byline
    original = re.split(r",\s+", original, maxsplit=1)[0].strip() or "未署名"
    original = re.sub(r"^(?:Dr\.|Pastor|Rev\.)\s+", "", original, flags=re.I)
    zh_prefix, sep, _ = title.partition("：")
    english = re.split(r"\s+(?:and|&)\s+", original, flags=re.I)
    chinese = re.split(r"\s*(?:与|和|、|及)\s*", zh_prefix) if sep else []
    if len(english) != len(chinese):
        chinese = [""] * len(english)
    return list(zip(english, chinese))


def build(output):
    rows = list(load_articles())
    book = epub.EpubBook()
    book.set_identifier("elijah-list-zh-" + rows[0][0]["date"] + f"-{len(rows)}")
    book.set_title("以利亚名录 · 中文定稿合订本")
    book.set_language("zh-CN")
    style = epub.EpubItem(uid="style", file_name="reader.css", media_type="text/css",
                          content=STYLE.encode())
    book.add_item(style)

    def page(name, title, body):
        item = epub.EpubHtml(title=title, file_name=name + ".xhtml", lang="zh-CN")
        item.content = f"<h1>{escape(title)}</h1>{body}"
        item.add_item(style)
        book.add_item(item)
        return item

    months, authors, numbers = defaultdict(list), defaultdict(list), defaultdict(list)
    names, credits = defaultdict(dict), {}
    for row, title, body in rows:
        months[row["date"][:7] if row["date"] != "未注明日期" else "待核日期"].append((row, title, body))
        numbers[int(row["id"]) // 1000].append((row, title))
        keys = []
        for en, zh in author_names(row, title):
            key = re.sub(r"[^\w]", "", en.casefold())
            if key in keys:
                continue
            authors[key].append((row, title))
            names[key][en] = names[key].get(en, "") or zh
            keys.append(key)
        credits[row["id"]] = keys
    labels = {}
    for key, variants in names.items():
        en = next(iter(variants))
        zh = next((s for s in variants.values() if s), "")
        labels[key] = f"{en} / {zh}" if zh else en
    buckets = defaultdict(list)
    for key in sorted(labels):
        initial = key[0].upper() if key and key[0].isascii() and key[0].isalpha() else "其他"
        buckets[initial].append(key)
    author_targets = {key: f"authors-{i}.xhtml#a-{j}" for i, group in enumerate(buckets.values())
                      for j, key in enumerate(group)}

    date_index = page("dates", "按刊期查找", listing(
        link(f"year-{year}.xhtml", year + " 年") for year in dict.fromkeys(m[:4] for m in months)))
    author_index = page("authors", "按作者查找", "<p>按英文署名首字母排列。合著依可辨识的署名交叉收录。</p>" +
                        listing(link(f"authors-{i}.xhtml", f"{letter}（{len(group)}）")
                                for i, (letter, group) in enumerate(buckets.items())))
    id_index = page("numbers", "按刊号查找", listing(
        link(f"numbers-{i}.xhtml", f"EL-{i*1000} 至 EL-{i*1000+999}") for i in sorted(numbers)))
    home = page("start", "以利亚名录", f"<p>中文定稿合订本 · {len(rows):,} 篇</p>"
                f"<p>刊期 {rows[-1][0]['date']} 至 {rows[0][0]['date']}</p>"
                + listing(link(p.file_name, p.title) for p in (date_index, author_index, id_index)))
    spine = [home, date_index, author_index, id_index]
    for i, (letter, group) in enumerate(buckets.items()):
        spine.append(page(f"authors-{i}", f"作者索引 · {letter}", "".join(
            f'<h2 id="a-{j}">{escape(labels[key])}</h2>' +
            listing(article_link(row, title) for row, title in authors[key])
            for j, key in enumerate(group))))
    for i, group in sorted(numbers.items()):
        spine.append(page(f"numbers-{i}", f"刊号索引 · {i*1000}—{i*1000+999}", listing(
            article_link(row, title, True) for row, title in sorted(group, key=lambda a: int(a[0]["id"])))))

    years = defaultdict(list)
    for month in months:
        years[month[:4]].append(month)
    toc_years, early = [], []
    for year, year_months in years.items():
        year_page = page(f"year-{year}", year + " 年", listing(
            link(f"month-{m}.xhtml", f"{m}（{len(months[m])} 篇）") for m in year_months))
        spine.append(year_page)
        toc_months = []
        for m in year_months:
            month_page = page(f"month-{m}", m, listing(
                article_link(row, title) for row, title, _ in months[m]))
            spine.append(month_page)
            toc_months.append(month_page)
            for row, title, body in months[m]:
                uid = row["id"]
                metadata = f"{row['date']} · EL-{uid} · {row.get('displayed_author') or '未署名'}"
                author_links = " · ".join(link(author_targets[k], labels[k]) for k in credits[uid])
                spine.append(page(f"el-{uid}", title, f'<p class="meta">{escape(metadata)}<br/>'
                                  f'{escape(row["title"])}<br/>{link(row["url"], "英文原刊")}</p>'
                                  + f'<p>{link(month_page.file_name, "返回本月")} · {author_links}</p>'
                                  + render_text(body)))
        (early if year.isdigit() and int(year) < 2020 else toc_years).append((year_page, toc_months))
    book.toc = [home, author_index, id_index, (date_index, toc_years +
                [(epub.Section("1997–2019", date_index.file_name), early)])]
    book.spine = spine
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    output.parent.mkdir(parents=True, exist_ok=True)
    staged = output.with_suffix(".tmp.epub")
    epub.write_epub(str(staged), book)
    verify(staged, len(rows))
    staged.replace(output)
    print(f"{len(rows)} articles, {len(months)} months, {len(authors)} author entries")


def verify(path, article_count):
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        docs = {name: ElementTree.fromstring(archive.read(name))
                for name in archive.namelist() if name.endswith(".xhtml")}
        ids = {name: {node.get("id") for node in root.iter() if node.get("id")}
               for name, root in docs.items()}
        assert sum(name.startswith("EPUB/el-") for name in docs) == article_count
        for name, root in docs.items():
            for anchor in root.findall(".//{http://www.w3.org/1999/xhtml}a"):
                target = urlsplit(anchor.attrib["href"])
                if target.scheme or target.netloc:
                    continue
                other = name.rsplit("/", 1)[0] + "/" + target.path if target.path else name
                assert other in docs, (name, other)
                assert not target.fragment or target.fragment in ids[other], (name, other, target.fragment)
        for name in ("toc.ncx", "content.opf"):
            ElementTree.fromstring(archive.read("EPUB/" + name))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
