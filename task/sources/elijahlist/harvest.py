"""Harvest The Elijah List prophetic words index into articles.jsonl + published-pages.zip."""
from __future__ import annotations

import argparse
import hashlib
import html as htmlmod
import json
import os
import re
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
BASE = "https://www.elijahlist.com/words/"
INDEX_URL = BASE + "index.html?page={page}"
ARTICLE_URL = "https://www.elijahlist.com/words/display_word/{id}"
ARTICLE_ALT = "https://www.elijahlist.com/words/display_word.html?ID={id}"
UA = "book-task-harvest/1.0 (+local research; contact via Elijah List site)"
DELAY_SEC = 0.35
ZIP_NAME = "published-pages.zip"
JSONL = ROOT / "articles.jsonl"
MANIFEST = ROOT / "index-manifest.jsonl"
STATE = ROOT / "harvest-state.json"

INSTITUTION_MARKERS = (
    "elijah list",
    "elijahstreams",
    "kim clement center",
    "house of destiny",
    "steve shultz on",
    "intercessors for america",
)
ANNOUNCEMENT_TITLE = (
    "gone home",
    "has gone home",
    "graduated to heaven",
    "beloved",
    "in memory",
    "we are saddened",
)
POSTHUMOUS_PHRASES = (
    "went home to be with the lord",
    "graduated to heaven",
    "gone home to heaven",
)


@dataclass
class Listing:
    article_id: int
    list_title: str
    list_byline: str
    list_date: str
    index_page: int
    index_position: int


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def resolve_archive(zip_path: Path) -> tuple[Path, set[str]]:
    """Pick a readable zip for membership; prefer valid main, then recovered."""
    recovered = zip_path.with_name("published-pages.recovered.zip")

    def read_members(path: Path) -> set[str]:
        with zipfile.ZipFile(path, "r") as zf:
            bad = zf.testzip()
            if bad:
                raise zipfile.BadZipFile(f"bad member: {bad}")
            return set(zf.namelist())

    for path in (zip_path, recovered):
        if not path.exists():
            continue
        try:
            return path, read_members(path)
        except zipfile.BadZipFile:
            continue
  # empty or corrupt main: write into recovered (do not append to broken main)
    write_target = recovered if recovered.exists() else (recovered if not zip_path.exists() else zip_path)
    if zip_path.exists() and write_target == recovered:
        print("WARN: main zip unreadable; appending to published-pages.recovered.zip")
    return write_target, set()


def configure_proxy(proxy: str | None) -> None:
    if not proxy:
        urllib.request.install_opener(urllib.request.build_opener())
        return
    handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
    urllib.request.install_opener(urllib.request.build_opener(handler))


def fetch(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def decode_page(data: bytes) -> str:
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def strip_tags(fragment: str) -> str:
    fragment = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", fragment)
    fragment = re.sub(r"(?is)<!--.*?-->", " ", fragment)
    fragment = re.sub(r"(?i)<br\s*/?>", "\n", fragment)
    fragment = re.sub(r"(?i)</p\s*>", "\n\n", fragment)
    fragment = re.sub(r"(?i)</div\s*>", "\n", fragment)
    fragment = re.sub(r"(?i)</h\d\s*>", "\n\n", fragment)
    fragment = re.sub(r"<[^>]+>", " ", fragment)
    fragment = htmlmod.unescape(fragment)
    fragment = fragment.replace("\xa0", " ")
    fragment = re.sub(r"[ \t]+", " ", fragment)
    lines = [ln.strip() for ln in fragment.splitlines()]
    lines = [ln for ln in lines if ln]
    return "\n\n".join(lines)


def field_div(page: str, eid: str) -> str:
    m = re.search(rf'id="{eid}"[^>]*>(.*?)</div>', page, re.S | re.I)
    return strip_tags(m.group(1)) if m else ""


def parse_list_date(raw: str) -> str | None:
    raw = raw.strip()
    for fmt in ("%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def parse_index_page(html: str, page_no: int) -> list[Listing]:
    pattern = re.compile(
        r'href=display_word\.html\?ID=(\d+)>([^<]+)</a></p>\s*'
        r'<p[^>]*>(.*?)<hr',
        re.S | re.I,
    )
    out: list[Listing] = []
    for i, m in enumerate(pattern.finditer(html), start=1):
        byline_line = strip_tags(m.group(3))
        byline, _, date_part = byline_line.partition("|")
        out.append(
            Listing(
                int(m.group(1)),
                htmlmod.unescape(m.group(2).strip()),
                byline.replace("|", " ").strip(),
                date_part.strip(),
                page_no,
                i,
            )
        )
    return out


def discover_last_page() -> int:
    if count_at_page(1) == 0:
        raise RuntimeError("index page 1 returned no results")
    hi = 2
    while count_at_page(hi) > 0:
        hi *= 2
        time.sleep(DELAY_SEC)
        if hi > 10000:
            raise RuntimeError("could not find empty index page")
    lo = hi // 2
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if count_at_page(mid) > 0:
            lo = mid
        else:
            hi = mid
        time.sleep(DELAY_SEC)
    return lo


def count_at_page(page: int) -> int:
    html = decode_page(fetch(INDEX_URL.format(page=page)))
    m = re.search(r"Returned (\d+) results", html)
    return int(m.group(1)) if m else 0


def crawl_index(*, max_page: int | None = None) -> list[Listing]:
    last = max_page or discover_last_page()
    items: list[Listing] = []
    seen: set[int] = set()
    for page in range(1, last + 1):
        html = decode_page(fetch(INDEX_URL.format(page=page)))
        batch = parse_index_page(html, page)
        if not batch:
            break
        for row in batch:
            if row.article_id in seen:
                continue
            seen.add(row.article_id)
            items.append(row)
        time.sleep(DELAY_SEC)
    MANIFEST.write_text(
        "\n".join(json.dumps(row.__dict__, ensure_ascii=False) for row in items) + "\n",
        encoding="utf-8",
    )
    return items


def extract_word_html(page: str) -> str:
    m = re.search(r"<!-- start word -->(.*)<!-- end word -->", page, re.S | re.I)
    if not m:
        return ""
    body = m.group(1)
    body = re.sub(r"(?is)<!--\s*Start Subscribe\s*-->.*", "", body)
    body = re.sub(r"(?is)<table[^>]*>.*?Vol_Download_EBooks.*?</table>", "", body)
    return body


def collect_emails(text: str) -> list[str]:
    seen: list[str] = []
    for mail in re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text):
        low = mail.lower()
        if low not in seen:
            seen.append(low)
    return seen


def collect_links(page: str) -> list[dict[str, str]]:
    word = extract_word_html(page)
    links: list[dict[str, str]] = []
    seen: set[str] = set()
    for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', word, re.S | re.I):
        url = htmlmod.unescape(m.group(1).strip())
        name = strip_tags(m.group(2))
        if not url or url.startswith("#") or url.startswith("javascript:"):
            continue
        if url in seen:
            continue
        seen.add(url)
        links.append({"name": name or url, "url": url})
    return links


def media_links(page: str) -> list[str]:
    urls = re.findall(
        r'(?:src|href)="(https?://(?:www\.)?youtube\.com/embed/[^"]+)"',
        page,
        re.I,
    )
    out: list[str] = []
    for u in urls:
        if u not in out:
            out.append(u)
    return out


def classify(author: str, title: str, text: str, media: list[str]) -> tuple[str, bool, bool, str]:
    author_l = author.lower().strip().removeprefix("by ")
    title_l = title.lower()
    institutional = any(m in author_l for m in INSTITUTION_MARKERS)
    announcement = any(p in title_l for p in ANNOUNCEMENT_TITLE)
    if institutional:
        role = "institutional_byline"
    elif re.search(r"\band\b|,", author_l) or " & " in author:
        role = "mixed_or_other_byline"
    else:
        role = "individual_byline"
    posthumous = any(p in text.lower() for p in POSTHUMOUS_PHRASES)
    if not text.strip() and media:
        content = "video_or_link_only"
    elif institutional and len(text) < 2500 and not re.search(r"prophecy|prophetic|word of the lord", text, re.I):
        content = "institution_or_notice"
    else:
        content = "published_text"
    return role, institutional, announcement, content


def parse_article(
    article_id: int,
    page: str,
    listing: Listing | None,
    raw_bytes: bytes,
) -> dict[str, Any]:
    title = field_div(page, "dispwordtitle") or (listing.list_title if listing else "")
    author = field_div(page, "dispwordauthor") or (listing.list_byline if listing else "")
    date_raw = field_div(page, "dispdate")
    date = parse_list_date(date_raw) or (
        parse_list_date(listing.list_date) if listing else None
    )
    word_html = extract_word_html(page)
    text = strip_tags(word_html)
    media = media_links(page)
    role, institutional, announcement, content_type = classify(author, title, text, media)
    posthumous = any(p in text.lower() for p in POSTHUMOUS_PHRASES)
    file_name = f"{article_id}.html.txt"
    digest = sha256_bytes(raw_bytes)
    notice = ""
    if not text.strip() and content_type == "video_or_link_only":
        m = re.search(r"Note by Steve Shultz:(.*?)(?:</p>|$)", word_html, re.S | re.I)
        notice = strip_tags(m.group(1)) if m else strip_tags(word_html)[:500]

    record: dict[str, Any] = {
        "id": article_id,
        "title": title,
        "date": date,
        "displayed_author": author,
        "role": role,
        "url": ARTICLE_URL.format(id=article_id),
        "posthumous_publication": posthumous,
        "institutional_byline": institutional,
        "announcement_title_signal": announcement,
        "publication": "The Elijah List",
        "publisher_site": "https://www.elijahlist.com/",
        "public_article_section": "published-section",
        "content_type": content_type,
        "email_contacts_from_page": collect_emails(page),
        "author_and_ministry_links": collect_links(page),
        "explicit_reprint_notice": "",
        "media_links": media,
        "source_copy": f"{ZIP_NAME}!{file_name}",
        "source_sha256": digest,
        "text": text,
        "notice_text": notice,
    }
    if listing:
        record["index_page"] = listing.index_page
        record["index_position"] = listing.index_position
        record["list_title"] = listing.list_title
        record["list_byline"] = listing.list_byline
    return record


def load_state() -> dict[str, Any]:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"fetched_ids": [], "last_index_page": 0, "started_at": None}


def save_state(state: dict[str, Any]) -> None:
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def append_jsonl(record: dict[str, Any]) -> None:
    with JSONL.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_manifest() -> dict[int, Listing]:
    if not MANIFEST.exists():
        return {}
    out: dict[int, Listing] = {}
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        listing = Listing(
            row["article_id"],
            row["list_title"],
            row["list_byline"],
            row["list_date"],
            row["index_page"],
            row["index_position"],
        )
        out[listing.article_id] = listing
    return out


def fetch_article(article_id: int) -> tuple[str, bytes]:
    last_err: Exception | None = None
    for url in (ARTICLE_URL.format(id=article_id), ARTICLE_ALT.format(id=article_id)):
        try:
            data = fetch(url)
            return decode_page(data), data
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code == 404:
                continue
            raise
    raise RuntimeError(f"article {article_id} not found") from last_err


def harvest_articles(*, limit: int | None = None, resume: bool = True) -> None:
    listings = load_manifest()
    if not listings:
        crawl_index()
        listings = load_manifest()
    state = load_state()
    done = set(state.get("fetched_ids") or [])
    ids = sorted(listings.keys(), reverse=True)
    if limit:
        ids = [i for i in ids if i not in done][:limit]
    else:
        ids = [i for i in ids if i not in done]
    if not state.get("started_at"):
        state["started_at"] = datetime.now(UTC).replace(microsecond=0).isoformat()
    zip_path = ROOT / ZIP_NAME
    archive_path, zip_members = resolve_archive(zip_path)
    archive_name = archive_path.name
    for n, article_id in enumerate(ids, 1):
        listing = listings.get(article_id)
        try:
            page, raw = fetch_article(article_id)
        except Exception as exc:
            print(f"skip {article_id}: {exc}")
            time.sleep(DELAY_SEC)
            continue
        file_name = f"{article_id}.html.txt"
        if file_name not in zip_members:
            mode = "a" if archive_path.exists() else "w"
            with zipfile.ZipFile(
                archive_path, mode, compression=zipfile.ZIP_DEFLATED
            ) as zf:
                zf.writestr(file_name, raw)
            zip_members.add(file_name)
        record = parse_article(article_id, page, listing, raw)
        record["source_copy"] = f"{archive_name}!{file_name}"
        append_jsonl(record)
        done.add(article_id)
        state["fetched_ids"] = sorted(done)
        save_state(state)
        if n % 25 == 0:
            print(f"fetched {n}/{len(ids)} (latest {article_id})")
        time.sleep(DELAY_SEC)


def cmd_index(args: argparse.Namespace) -> None:
    items = crawl_index(max_page=args.max_page)
    print(f"index: {len(items)} articles, last page {max(i.index_page for i in items)}")


def cmd_fetch(args: argparse.Namespace) -> None:
    if getattr(args, "proxy", None):
        state = load_state()
        state["http_proxy"] = args.proxy
        save_state(state)
    harvest_articles(limit=args.limit, resume=not args.no_resume)


def cmd_status(_: argparse.Namespace) -> None:
    manifest = load_manifest()
    state = load_state()
    done = set(state.get("fetched_ids") or [])
    jsonl_count = sum(1 for _ in JSONL.open(encoding="utf-8")) if JSONL.exists() else 0
    print(
        json.dumps(
            {
                "manifest_count": len(manifest),
                "fetched_count": len(done),
                "jsonl_lines": jsonl_count,
                "state_file": str(STATE),
            },
            indent=2,
        )
    )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    default_proxy = os.environ.get("ELIJAHLIST_HTTP_PROXY", "")
    p.add_argument(
        "--proxy",
        default=default_proxy,
        metavar="URL",
        help="HTTP/HTTPS 代理，如 http://127.0.0.1:10808（也可用环境变量 ELIJAHLIST_HTTP_PROXY）",
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("index", help="crawl index pages into index-manifest.jsonl")
    pi.add_argument("--max-page", type=int, default=None)
    pi.set_defaults(func=cmd_index)
    pf = sub.add_parser("fetch", help="download article pages into zip + articles.jsonl")
    pf.add_argument("--limit", type=int, default=None)
    pf.add_argument("--no-resume", action="store_true")
    pf.set_defaults(func=cmd_fetch)
    ps = sub.add_parser("status")
    ps.set_defaults(func=cmd_status)
    args = p.parse_args()
    configure_proxy(args.proxy.strip() or None)
    if args.proxy.strip():
        print(f"using proxy {args.proxy.strip()}")
    args.func(args)


if __name__ == "__main__":
    main()