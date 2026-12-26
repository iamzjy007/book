"""Read completed records from the growing Elijah List archive without changing it."""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sqlite3
import struct
import zipfile
import zlib
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit


SOURCE = Path(__file__).resolve().parents[2] / "sources" / "elijahlist"
LOCAL_HEADER = struct.Struct("<4s5H3I2H")
WORD = re.compile(r"<!--\s*start word\s*-->(.*?)<!--\s*end word\s*-->", re.I | re.S)
COMMENTS = re.compile(r"<!--.*?-->", re.S)
SUBSCRIPTION = re.compile(r"<!--\s*Start Subscribe\s*-->.*?<!--\s*End Subscribe\s*-->", re.I | re.S)
SCRIPTS = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.I | re.S)
BLOCK_END = re.compile(r"<br\b[^>]*>|</(?:p|div|h[1-6]|li|tr)\s*>", re.I)
TAGS = re.compile(r"<[^>]+>")
SPACING = re.compile(r"[ \t\f\v]+")
EMPTY_MARKUP = re.compile(r"^(?:\s|-->|<!--)+$")
FILE_NAME = re.compile(rb"(\d+)\.html\.txt")
DATE_FIELD = re.compile(r"""\bid=["']dispdate["'][^>]*>(.*?)</div\s*>""", re.I | re.S)
MONTHS = {month[:3]: index for index, month in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
HIDDEN_OR_FORM = re.compile(r"<(?:form|button|select|textarea|template)\b|<[^>]+(?:\shidden\b|"
                            r"aria-hidden\s*=|display\s*:\s*none|visibility\s*:\s*hidden)", re.I)
ANCHOR = re.compile(r"<a\b([^>]*)>(.*?)</a\s*>", re.I | re.S)
HREF = re.compile(r"""(?:^|\s)href\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", re.I)


class _VisibleHTML(HTMLParser):
    """Drop form widgets and hidden elements without dropping the visible enclosing table."""
    void = set("area base br col embed hr img input link meta param source track wbr".split())
    widgets = {"form", "input", "button", "select", "textarea", "template"}

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.hidden_tags = []
        self.kept = []

    def handle_starttag(self, tag, attrs):
        attrs = {key: value or "" for key, value in attrs}
        style = attrs.get("style", "")
        hidden = (tag in self.widgets or "hidden" in attrs or attrs.get("aria-hidden", "").lower() == "true"
                  or re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)\b", style, re.I))
        if self.hidden_tags or hidden:
            if tag not in self.void:
                self.hidden_tags.append(tag)
        else:
            self.kept.append(self.get_starttag_text())

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.void:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.hidden_tags:
            if tag in self.hidden_tags:
                while self.hidden_tags.pop() != tag:
                    pass
        elif tag not in self.void:
            self.kept.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.hidden_tags:
            self.kept.append(data)

    def handle_entityref(self, name):
        self.handle_data(f"&{name};")

    def handle_charref(self, name):
        self.handle_data(f"&#{name};")


PAGE_ARCHIVES = ("published-pages.zip", "published-pages.recovered.zip", "published-pages.deduped.zip")


def _read_records(path: Path) -> dict[int, dict]:
    records = {}
    if not path.exists():
        return records
    with path.open("rb") as stream:
        remaining = os.fstat(stream.fileno()).st_size
        line_number = 0
        while remaining > 0:
            line = stream.readline(remaining)
            if not line or not line.endswith(b"\n"):
                break   # A partial tail belongs to the next snapshot.
            remaining -= len(line)
            line_number += 1
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                aid = rec["id"]
                if type(aid) is not int or not re.fullmatch(r"[0-9a-f]{64}", rec["source_sha256"]):
                    raise ValueError("invalid id or source_sha256")
                if rec["source_copy"] not in {f"{name}!{aid}.html.txt" for name in PAGE_ARCHIVES}:
                    raise ValueError("source_copy does not identify this article")
            except (TypeError, ValueError, KeyError) as exc:
                raise ValueError(f"{path} line {line_number}: {exc}") from exc
            records[aid] = rec   # A later completed revision supersedes an earlier one.
    return records


def _zip_members(path: Path, wanted: set[int]):
    """The collector may keep the central directory unwritten until it exits."""
    with path.open("rb") as stream:
        limit = os.fstat(stream.fileno()).st_size
        while stream.tell() + LOCAL_HEADER.size <= limit:
            head = stream.read(LOCAL_HEADER.size)
            if len(head) != LOCAL_HEADER.size:
                return
            sig, _, flags, method, _, _, crc, packed, expanded, nlen, xlen = LOCAL_HEADER.unpack(head)
            if sig != b"PK\x03\x04":  # central directory or trailing incomplete data
                return
            if flags & 8 or max(packed, expanded) == 0xFFFFFFFF:
                # Other ZIP writers may store lengths in descriptors / ZIP64.
                # A finalized central directory can resolve these formats.
                with zipfile.ZipFile(path) as archive:
                    for info in archive.infolist():
                        match = FILE_NAME.fullmatch(info.filename.encode("utf-8"))
                        if match and int(match[1]) in wanted:
                            yield int(match[1]), archive.read(info)
                return
            if stream.tell() + nlen + xlen + packed > limit:
                return
            name = stream.read(nlen)
            stream.seek(xlen, os.SEEK_CUR)
            match = FILE_NAME.fullmatch(name)
            if not match or int(match[1]) not in wanted:
                stream.seek(packed, os.SEEK_CUR)
                continue
            data = stream.read(packed)
            if len(data) != packed:
                return
            try:
                if method == zipfile.ZIP_DEFLATED:
                    raw = zlib.decompress(data, -15)
                elif method == zipfile.ZIP_STORED:
                    raw = data
                else:
                    raise ValueError(f"unsupported ZIP compression {method}: {name!r}")
            except zlib.error:
                continue
            if len(raw) == expanded and zlib.crc32(raw) == crc:
                yield int(match[1]), raw


def _decode(raw: bytes) -> str:
    # Pages declare Windows-1252 yet often contain UTF-8 prose and a CP1252 footer.
    text = raw.decode("utf-8", errors="surrogateescape")
    def decode_legacy(match):
        encoded = match[0].encode("utf-8", "surrogateescape")
        return encoded.decode("cp1252", errors="replace")

    return re.sub(r"[\udc80-\udcff]+", decode_legacy, text)


def _reader_html(fragment: str) -> str:
    fragment = SUBSCRIPTION.sub(" ", fragment)
    fragment = SCRIPTS.sub(" ", COMMENTS.sub(" ", fragment))
    if HIDDEN_OR_FORM.search(fragment):
        parser = _VisibleHTML()
        parser.feed(fragment)
        parser.close()
        fragment = "".join(parser.kept)
    return fragment


def _visible(fragment: str) -> str:
    fragment = _fix_metadata(html.unescape(TAGS.sub(" ", BLOCK_END.sub("\n", fragment)))).replace("\xa0", " ")
    lines = (SPACING.sub(" ", ln).strip() for ln in fragment.splitlines())
    return "\n\n".join(ln for ln in lines if ln and not EMPTY_MARKUP.fullmatch(ln))


def _page_links(fragment: str, url: str) -> list[dict]:
    result = []
    seen = set()
    for anchor in ANCHOR.finditer(fragment):
        href = HREF.search(anchor[1])
        if not href:
            continue
        target = html.unescape(next(part for part in href.groups() if part is not None)).strip()
        label = _visible(anchor[2]).replace("\n\n", " ")
        if not label or not target:
            continue
        try:
            address = urljoin(url, target)
            scheme = urlsplit(address).scheme
        except ValueError:
            continue
        if scheme not in ("https", "http", "mailto", "tel") or (label, address) in seen:
            continue
        seen.add((label, address))
        result.append({"name": label, "url": address})
    return result


def _set_date(record: dict, page: str) -> None:
    match = DATE_FIELD.search(page)
    if not match:
        return
    display = _visible(match[1])
    record["date_display"] = display
    parts = re.fullmatch(r"([A-Za-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})", display.strip())
    if parts and (month := MONTHS.get(parts[1][:3].lower())):
        try:
            iso = date(int(parts[3]), month, int(parts[2])).isoformat()
        except ValueError:
            return
        if record.get("date") and record["date"] != iso:
            record["original_archive_date"] = record["date"]
        record["date"] = iso


def _fix_metadata(value: str) -> str:
    # Undo valid UTF-8 sequences misread by the collector as single CP1252 bytes.
    def clean_run(match):
        raw = bytes(ord(ch) if ord(ch) <= 255 else ch.encode("cp1252")[0] for ch in match[0])
        return _decode(raw)

    return re.sub(r"(?:[\u0080-\u00ff\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192"
                  r"\u02c6\u02dc\u2013-\u2014\u2018-\u201a\u201c-\u201e\u2020-\u2022\u2026"
                  r"\u2030\u2039\u203a\u20ac\u2122]){2,}", clean_run, value)


def source_paragraphs(record: dict) -> list[str]:
    """Return the article text and any distinct visible media notice, in page order."""
    if record.get("source_issue"):
        return []
    def split(text):
        return [p for part in re.split(r"\n\s*\n", text or "")
                if (p := part.strip()) and not EMPTY_MARKUP.fullmatch(p)]

    paragraphs = split(record.get("text"))
    for paragraph in split(record.get("notice_text")):
        if paragraph not in paragraphs:
            paragraphs.append(paragraph)
    return paragraphs


def source_version(record: dict) -> str:
    """Bind translations to the text/metadata they present, ignoring archive order."""
    data = [record.get(k) for k in ("id", "title", "displayed_author", "date", "url",
                                    "media_links", "source_sha256")]
    data.extend([source_paragraphs(record), record.get("source_issue")])
    encoded = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf8")
    return hashlib.sha256(encoded).hexdigest()


def read_snapshot(source_dir: Path = SOURCE) -> dict[int, dict]:
    """Read a fixed JSONL prefix; confirm each record against its archived English page.

    The newest JSONL row is authoritative for duplicate IDs. Fields match the source
    record, with verified/recovered reader text in `text`. `source_issue` prevents
    a missing or unverified original from appearing as available for translation.
    """
    source_dir = Path(source_dir)
    records = _read_records(source_dir / "articles.jsonl")
    wanted = set(records)
    for name in PAGE_ARCHIVES:
        path = source_dir / name
        # Recovery and deduplication preserve each original member and its SHA-256
        # but may rename the container back to published-pages.zip.
        if not wanted or not path.exists():
            continue
        for aid, raw in _zip_members(path, wanted):
            rec = records[aid]
            if hashlib.sha256(raw).hexdigest() != rec["source_sha256"]:
                continue
            wanted.discard(aid)
            page = _decode(raw)
            _set_date(rec, page)
            match = WORD.search(page)
            if not match:
                rec["source_issue"] = "原页中找不到刊文起止标记，请核对版式"
                rec["text"] = rec["notice_text"] = ""
                continue
            body = _reader_html(match[1])
            text = _visible(body)
            rec["body_links"] = _page_links(body, rec.get("url") or "")
            if text != (rec.get("text") or ""):
                rec["source_recovery"] = "按已核验的原页刊文区域重新提取可见文字"
            rec["text"] = text
            for key in ("title", "list_title", "displayed_author", "list_byline", "notice_text"):
                if value := rec.get(key):
                    rec[key] = _fix_metadata(value)
    for aid in wanted:
        records[aid]["source_issue"] = "原页尚未完整落盘或与采集记录的 SHA-256 不一致"
        records[aid]["text"] = records[aid]["notice_text"] = ""
    return records


def sync_queue(db: sqlite3.Connection, records: dict[int, dict]) -> None:
    """Upsert source availability. The caller owns the transaction and translations."""
    db.execute("""CREATE TABLE IF NOT EXISTS source_article (
        id INTEGER PRIMARY KEY, version TEXT NOT NULL, title TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('ready', 'no_text')),
        source_sha256 TEXT NOT NULL, paragraph_count INTEGER NOT NULL, issue TEXT NOT NULL
    )""")
    db.execute("CREATE TABLE IF NOT EXISTS publication_date(id INTEGER PRIMARY KEY, published TEXT)")
    db.executemany("INSERT OR REPLACE INTO publication_date VALUES(?,?)",
                   ((aid, rec.get("date") or None) for aid, rec in records.items()))
    rows = []
    for aid, rec in records.items():
        count = len(source_paragraphs(rec))
        rows.append((aid, source_version(rec), rec.get("title") or "", "ready" if count else "no_text",
                     rec["source_sha256"], count, rec.get("source_issue", "")))
    db.executemany("""INSERT INTO source_article VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET version=excluded.version, title=excluded.title,
        status=excluded.status, source_sha256=excluded.source_sha256,
        paragraph_count=excluded.paragraph_count, issue=excluded.issue
        WHERE source_article.version != excluded.version
           OR source_article.source_sha256 != excluded.source_sha256
           OR source_article.status != excluded.status
           OR source_article.issue != excluded.issue
           OR source_article.paragraph_count != excluded.paragraph_count""", rows)
