"""Append new Lori / DYDI chapters from WordPress REST to existing EN anthologies."""

from __future__ import annotations

import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from html import unescape
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
SEP = "=" * 72
PROXY = urllib.request.ProxyHandler({"http": "http://127.0.0.1:10808", "https": "http://127.0.0.1:10808"})
NO_PROXY = urllib.request.ProxyHandler({})
UA = {"User-Agent": "book-updater/1.0"}


def wp_get(url: str, timeout: int = 90):
    """Prefer local proxy 127.0.0.1:10808; retry before direct."""
    import time

    openers = (urllib.request.build_opener(PROXY), urllib.request.build_opener(NO_PROXY))
    last_err: Exception | None = None
    for opener in openers:
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, headers=UA)
                with opener.open(req, timeout=timeout) as resp:
                    return json.loads(resp.read()), resp.headers
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as e:
                last_err = e
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"{url} ({last_err})")


def wp_paginate(base_url: str):
    page = 1
    items: list[dict] = []
    while True:
        sep = "&" if "?" in base_url else "?"
        data, headers = wp_get(f"{base_url}{sep}per_page=100&page={page}&orderby=date&order=asc")
        if not data:
            break
        items.extend(data)
        total_pages = int(headers.get("X-WP-TotalPages", 1))
        if page >= total_pages:
            break
        page += 1
    return items


DYDI_API = "https://dyd-intl.com/wp-json/wp/v2/posts?categories=43"
DYDI_CACHE_DIR = ROOT / "translation-kb" / "cache" / "dydi_wp"


def load_dydi_cache_posts() -> list[dict]:
    posts: list[dict] = []
    if not DYDI_CACHE_DIR.is_dir():
        return posts
    for path in sorted(DYDI_CACHE_DIR.glob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            posts.extend(raw)
        elif isinstance(raw, dict) and "id" in raw:
            posts.append(raw)
    by_id = {p["id"]: p for p in posts}
    return list(by_id.values())


def dydi_rest_available() -> bool:
    """DYDI often breaks TLS via 127.0.0.1:10808; one quick probe avoids multi-minute retries."""
    url = f"{DYDI_API}&per_page=1&page=1"
    opener = urllib.request.build_opener(PROXY)
    try:
        req = urllib.request.Request(url, headers=UA)
        with opener.open(req, timeout=20) as resp:
            json.loads(resp.read())
        return True
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return False


def fetch_dydi_new_posts(known_urls: set[str]) -> list[dict]:
    """Full asc pagination when possible; else desc pages + optional translation-kb/cache/dydi_wp/*.json."""
    rest_ok = dydi_rest_available()
    if rest_ok:
        try:
            all_items = wp_paginate(DYDI_API)
            return [p for p in all_items if p["link"].rstrip("/") + "/" not in known_urls]
        except RuntimeError as err:
            print(f"DYDI 全量 REST 失败 ({err})，改试从新到旧分页…")
    else:
        print("DYDI REST 不可用（代理/SSL），跳过全量拉取…")

    new_by_id: dict[int, dict] = {}
    page = 1
    while rest_ok:
        url = f"{DYDI_API}&per_page=20&page={page}&orderby=date&order=desc"
        try:
            data, headers = wp_get(url, timeout=25)
        except RuntimeError:
            break
        if not data:
            break
        stop = False
        for p in data:
            u = p["link"].rstrip("/") + "/"
            if u in known_urls:
                stop = True
                break
            new_by_id[p["id"]] = p
        if stop:
            break
        total_pages = int(headers.get("X-WP-TotalPages", 1))
        if page >= total_pages:
            break
        page += 1

    for p in load_dydi_cache_posts():
        u = p["link"].rstrip("/") + "/"
        if u not in known_urls:
            new_by_id[p["id"]] = p

    if not new_by_id:
        raise RuntimeError(
            "DYDI 无法获取新篇目（REST 经 10808 代理 SSL 失败）。"
            f"请将 WP JSON 放入 {DYDI_CACHE_DIR} 后重试。"
        )
    if DYDI_CACHE_DIR.is_dir() and any(DYDI_CACHE_DIR.glob("*.json")):
        print(f"DYDI 已合并本地缓存 {DYDI_CACHE_DIR}")
    return sorted(new_by_id.values(), key=lambda p: p["date"])


def html_to_text(html: str) -> str:
    if not html or not html.strip():
        return ""
    html = re.sub(r"(?is)<br\s*/?>", "\n", html)
    html = re.sub(r"(?is)</p>", "\n\n", html)
    html = re.sub(r"(?is)<li[^>]*>", "\n- ", html)
    html = re.sub(r"(?is)<[^>]+>", "", html)
    text = unescape(html)
    text = text.replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def existing_urls(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8-sig")
    return set(re.findall(r"^URL:\s*(\S+)", text, re.M))


def last_chapter_num(path: Path) -> int:
    text = path.read_text(encoding="utf-8-sig")
    nums = [int(n) for n in re.findall(r"^# Chapter (\d+)", text, re.M)]
    return max(nums) if nums else 0


def format_lori_chapter(num: int, post: dict) -> str:
    title = unescape(post["title"]["rendered"]).strip()
    date_line = post["date"][:19].replace("T", " ")
    url = post["link"].rstrip("/") + "/"
    meta = post.get("meta") or {}
    yt = (meta.get("_lg_youtube") or "").strip()
    body = html_to_text(post["content"]["rendered"])
    if not body:
        body = "[No transcript body]"
    lines = [
        f"# Chapter {num:03d} · {post['date'][:10]} · {title}",
        "",
        f"Date: {date_line}",
    ]
    if yt:
        lines.append(f"Video: https://www.youtube.com/watch?v={yt}")
    lines.extend([f"URL: {url}", "", body, "", SEP, "", ""])
    return "\n".join(lines)


def format_dydi_chapter(num: int, post: dict) -> str:
    title = unescape(post["title"]["rendered"]).strip()
    date_line = post["date"][:19].replace("T", " ")
    url = post["link"].rstrip("/") + "/"
    body = html_to_text(post["content"]["rendered"])
    if not body:
        body = "[No transcript body]"
    return "\n".join(
        [
            f"# Chapter {num:03d} · {post['date'][:10]} · {title}",
            "",
            f"Date: {date_line}",
            f"URL: {url}",
            "",
            body,
            "",
            SEP,
            "",
            "",
        ]
    )


def update_header(text: str, entries: int, collected: str) -> str:
    text = re.sub(r"Collected:\s*[^\r\n]+", f"Collected: {collected}", text, count=1)
    text = re.sub(r"Entries:\s*\d+", f"Entries: {entries}", text, count=1)
    return text


def append_chapters(path: Path, blocks: list[str], new_total: int, collected: str) -> None:
    raw = path.read_text(encoding="utf-8-sig")
    crlf = "\r\n" in raw
    text = raw.replace("\r\n", "\n").rstrip() + "\n\n" + "".join(blocks)
    text = update_header(text, new_total, collected)
    if crlf:
        text = text.replace("\n", "\r\n")
    path.write_text(text, encoding="utf-8", newline="")


def main() -> None:
    collected = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lori_path = ROOT / "Daily_Words_The_Lords_Glory_with_Lori.txt"
    dydi_path = ROOT / "DYDI_Messages_Declaring_Your_Destiny.txt"

    known_lori = existing_urls(lori_path)
    n_lori = last_chapter_num(lori_path)
    lori_all = wp_paginate("https://thelordsglorywithlori.com/wp-json/wp/v2/messages")
    lori_new = [p for p in lori_all if p["link"].rstrip("/") + "/" not in known_lori]
    lori_blocks = []
    for p in lori_new:
        n_lori += 1
        lori_blocks.append(format_lori_chapter(n_lori, p))
    if lori_blocks:
        append_chapters(lori_path, lori_blocks, n_lori, collected)
    print(f"Lori: +{len(lori_blocks)} 篇，现共 {n_lori} 篇")
    for p in lori_new:
        title = unescape(p["title"]["rendered"])
        body = html_to_text(p["content"]["rendered"])
        flag = "（正文为空，已标 [No transcript body]）" if not body else ""
        print(f"  · {p['date'][:10]} {title}{flag}")

    known_dydi = existing_urls(dydi_path)
    n_dydi = last_chapter_num(dydi_path)
    dydi_new = fetch_dydi_new_posts(known_dydi)
    dydi_blocks = []
    for p in dydi_new:
        n_dydi += 1
        dydi_blocks.append(format_dydi_chapter(n_dydi, p))
    if dydi_blocks:
        append_chapters(dydi_path, dydi_blocks, n_dydi, collected)
    print(f"DYDI: +{len(dydi_blocks)} 篇，现共 {n_dydi} 篇")
    for p in dydi_new:
        print(f"  · {p['date'][:10]} {unescape(p['title']['rendered'])}")


if __name__ == "__main__":
    main()