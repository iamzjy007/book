"""One source block number across v2, plus a dense index for QA body pairs."""
from contextlib import closing
import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re

from check_terms import CHAPTER, DATE, STAMP
from lookup import source_digest
from scripture import aliases
from research.beads import BOOKS
from .book_usage import ENDNOTE
from .canon import CANON_DB, connect
from .grammar import paragraphs
from .triage import WORD


@dataclass(frozen=True)
class Segment:
    seg_no: int
    body_index: int | None
    kind: str
    text: str
    citation_ref: str | None = None
    parent_seg_no: int | None = None
    sub_index: int | None = None


def source_text(text: str) -> str:
    """Verify a v1 packet before discarding its guide. Normalize real line breaks."""
    text = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip()
    if text.startswith("# 单篇翻译包"):
        guide, separator, body = text.partition("\n## 待译原文\n")
        stamp = STAMP.search(guide)
        if not separator or not stamp or source_digest(body) != stamp[2]:
            raise ValueError("翻译包的待译原文或摘要无效")
        return body.strip()
    return text


@dataclass(frozen=True)
class Reference:
    code: str
    ch: int
    lo: int
    hi: int
    version: str | None
    start: int
    end: int


_N = r"(?:[1-9]\d{0,2}|0[1-9]|[一二三四五六七八九十百零〇两]{1,6})"
_SEP = r"[ \t]*(?:[:：]|[章篇])[ \t]*第?"
_CHAPTER = rf"({_N}){_SEP}"
_SPAN = rf"{_N}(?:[ \t]*[-–—至][ \t]*第?(?:{_N}{_SEP})?{_N})?节?"
_NUMBERS = re.compile(rf"(?:{_CHAPTER})?({_N})(?:[ \t]*[-–—至][ \t]*第?(?:{_CHAPTER})?({_N}))?")
_CLOCK = re.compile(r"\s*(?:到场|开车|出发|离开|抵达|到达|开会|开始|结束|集合|下车|上车|分|点|[ap]\.?m\.?)", re.I)
_ALIAS_PATH = Path(__file__).resolve().parents[1] / "config/book_aliases_zh.tsv"


@lru_cache(maxsize=8)
def _patterns(path, version):
    with closing(connect(path)) as db:
        names = aliases(db)
        limits = {(c, ch): hi for c, ch, hi in db.execute(
            "SELECT code,ch,max(last) FROM verses GROUP BY code,ch")}
        canon = {c: (u, n) for c, u, n in db.execute(
            "SELECT code,usfm,name FROM books WHERE edition='cmn-cu89s'")}
    with _ALIAS_PATH.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t", strict=True))
    if (len(rows) != 66 or {r["code"] for r in rows} != set(BOOKS)
            or len({r["abbr"] for r in rows}) != 66):
        raise ValueError("简称表须含 66 卷及唯一简称")
    for row in rows:
        code, name, abbr = row["code"], row["name"], row["abbr"]
        if code not in canon and path != Path(CANON_DB).resolve():
            continue  # A caller may supply a partial or nonstandard canon.
        if canon.get(code) != (row["usfm"], name) or not re.fullmatch(r"[一-鿿]{1,2}", abbr):
            raise ValueError(f"简称表与正典不符：{code}")
        names[abbr] = names[name] = code
    for code, spelling in BOOKS.items():
        names[spelling.casefold()] = code
    names.update({"jn": "JOH", "mt": "MAT", "mk": "MAR", "lk": "LUK",
                  "1 jn": "1JO", "2 jn": "2JO", "3 jn": "3JO"})
    for name, code in tuple(names.items()):
        if re.match(r"^[123] ", name):
            digit, title = name.split(" ", 1)
            names["i" * int(digit) + " " + title] = code
            names[digit + title] = code
    choices = "|".join(re.escape(n).replace(r"\ ", r"[ \t]+") for n in sorted(names, key=lambda n: (-len(n), n)))
    continuation = rf"(?:[,，、][ \t]*(?!{_EDITION_ZH})(?:{_CHAPTER})?|[;；][ \t]*{_CHAPTER}){_SPAN}"
    pattern = re.compile(
        rf"(?<![a-z0-9_])(?P<title>《)?(?P<book>{choices})(?(title)》)\.?[ \t]*第?"
        rf"(?:(?P<numbers>{_CHAPTER}{_SPAN}(?:[ \t]*{continuation})*)|"
        rf"(?P<whole>{_N})[ \t]*[篇章]|(?P<english>[1-9]\d{{0,2}})(?![ \t]*[:：]))(?!\d)"
        r"(?:[ \t]*[(（]?(?P<version>AMPC|AMP|NKJV|KJV|NIV|ESV|WEB|NASB|NLT|NRSV|RSV|LXX)\b[)）]?)?",
        re.I)
    return names, pattern, limits


def _parser(canon_db):
    path = Path(canon_db or CANON_DB).resolve(strict=True)
    stat = path.stat()
    return _patterns(path, (stat.st_ino, stat.st_mtime_ns, stat.st_size))


def _ranges(match, code, limits):
    # Reuse the QA conversion for Chinese numerals. Import lazily: triage imports QA.
    from .qa_gate import _value
    if match["whole"] or match["english"]:
        chapter = _value(match["whole"] or match["english"])
        if (code, chapter) in limits:
            yield chapter, 1, limits[code, chapter]
        return
    # Validate the entire list before yielding any span. A bad continuation
    # must not be silently removed along with a valid first verse.
    ranges = []
    for part in _NUMBERS.finditer(match["numbers"]):
        if part[1]:
            chapter = _value(part[1])
        end = _value(part[3]) if part[3] else chapter
        lo, hi = _value(part[2]), _value(part[4] or part[2])
        if (not 0 < lo <= limits.get((code, chapter), 0)
                or not 0 < hi <= limits.get((code, end), 0)
                or (end, hi) < (chapter, lo)):
            return
        for ch in range(chapter, end + 1):
            if (code, ch) not in limits:
                return
            ranges.append((ch, lo if ch == chapter else 1, hi if ch == end else limits[code, ch]))
        chapter = end
    yield from ranges


def references(text, parser, *, ambiguities=None):
    names, pattern, limits = parser
    for m in pattern.finditer(text):
        book = " ".join(m["book"].casefold().split())
        code = names[book]
        if m["english"] and not book.isascii():
            continue
        if len(book) == 1 and not m["title"] and not m["version"]:
            if m["whole"]:
                continue
            clock = re.fullmatch(r"\d{1,2}\s*[:：]\s*([0-5]\d)", m["numbers"])
            if clock and (clock[1].startswith("0") or _CLOCK.match(text, m.end())):
                if ambiguities is not None:
                    ambiguities.append(dict(kind="possible_time", start=m.start(), end=m.end()))
                continue
        version = m["version"].upper() if m["version"] else None
        tag = _SOURCE_TAG.match(text, m.end())
        if tag:
            version = (tag[1] or tag[2] or tag[3] or "UNKNOWN").upper()
        for chapter, lo, hi in _ranges(m, code, limits):
            yield Reference(code, chapter, lo, hi, version, *m.span())


def parse_references(text: str, *, canon_db: Path | None = None, ambiguities=None) -> list[tuple[str, int, int, int]]:
    """Return inclusive (internal code, chapter, first, last) ranges.

    Whole chapters and chapter bridges expand against the supplied canon.
    Pass an empty list as ambiguities to collect rejected clock-like spans.
    """
    return [(r.code, r.ch, r.lo, r.hi) for r in references(text, _parser(canon_db), ambiguities=ambiguities)]


_EDITION_ZH = (r"(?:扩充本经典版|经典版扩充本|新英王钦定本|英王钦定本|钦定本|扩充版圣经|扩充版|扩大版圣经|扩大版|"
               r"和合本修订版|和合本|新国际版|新译本|标准修订版|新美国标准版|当代译本|"
               r"现代中文译本|吕振中译本|思高本|七十士译本)")
_EDITION_CODE = r"(?:NKJV|KJV|AMPC|AMP|NIV|ESV|WEB|NASB|NLT|NRSV|RSV|LXX|CUV|RCUV)"
_ATTRIBUTION = re.compile(
    rf"(?:{_EDITION_ZH}(?:\s*[(（]?{_EDITION_CODE}[)）]?)?|{_EDITION_CODE}(?:\s*[(（]{_EDITION_ZH}[)）])?|"
    rf"[（(]\s*原文(?:未标版本|(?:引|为|采用)?\s*{_EDITION_CODE})"
    rf"(?:[，,；;]\s*中文(?:采用|引|用){_EDITION_ZH})?\s*[）)])", re.I)


_SOURCE_TAG = re.compile(
    rf"[\t ，,]*(?:{_EDITION_ZH}\s*[(（]({_EDITION_CODE})[)）]|({_EDITION_CODE})\b|"
    rf"[（(]\s*原文(?:未标版本|(?:引|为|采用)?\s*({_EDITION_CODE})))", re.I)
_INFERRED = re.compile(r"原文未标出处|译者推定|据经文措辞判定")


def attribution_kind(text, *, canon_db=None):
    """Classify a complete block, without promoting inferred attributions."""
    return _attribution(text.strip(), _parser(canon_db))


def _attribution(block, parser):
    spans = {(r.start, r.end) for r in references(block, parser)}
    if not spans:
        return None
    if _INFERRED.search(block):
        return "inferred"
    rest = block
    for start, end in sorted(spans, reverse=True):
        rest = rest[:start] + rest[end:]
    rest = rest.strip(" \n\t.,，。;；[]【】")
    if not rest.strip("()（）") or _ATTRIBUTION.fullmatch(rest) or _ATTRIBUTION.fullmatch(
            rest.strip("()（）").strip()):
        return "unknown_version" if "原文未标版本" in rest else "explicit"
    return "commentary"


def _kind(text, parser):
    block = text.strip()
    if not block or re.fullmatch(r"[-—=_*·• \t]+", block):
        return "divider"
    if ENDNOTE.match(block):
        return "metadata"
    if block.startswith("#") or CHAPTER.match(block) or re.fullmatch(r"[-—]+[^\n]+[-—]+", block):
        return "heading"
    if DATE.fullmatch(block) or block.startswith(("Date:", "日期：", "日期:", "URL:", "Video:", "原文：")):
        return "metadata"
    if _attribution(block, parser) in ("unknown_version", "explicit"):
        return "citation"
    return "body"


_ABBREVIATIONS = frozenset("""
    ps gen exod matt cor thess tim pet rev st dr mr mrs ms prof v vv vs ch cf
    e.g i.e etc a.d b.c no vol
""".split())
_BOOK_TITLES = {title.split()[-1].casefold() for title in BOOKS.values()}
_FOLLOWED_BY_NUMBER = re.compile(r"\s+\d")
_END = re.compile(r"""([.!?]+)[’”"')\]»]*(?=\s+|$)""")
_LAST_WORD = re.compile(r"[A-Za-z]+(?:\.[A-Za-z]+)*$")


def _sentence_spans(text):
    start = 0
    for m in _END.finditer(text):
        if m[1] == ".":
            word = _LAST_WORD.search(text, max(start, m.start() - 24), m.start())
            if word and ((len(word[0]) == 1 and word[0].isupper()) or
                         word[0].casefold() in _ABBREVIATIONS or
                         (word[0].casefold() in _BOOK_TITLES and _FOLLOWED_BY_NUMBER.match(text, m.end()))):
                continue
        yield start, m.end()
        start = m.end()
    if text[start:].strip():
        yield start, len(text)


def split_sentences(text: str) -> list[str]:
    """Retain closing punctuation and protect biblical abbreviations and initials."""
    return [text[a:b].strip() for a, b in _sentence_spans(text)]


def _body_parts(text, limit):
    """Slice at original offsets, preserving internal whitespace and oversized sentences."""
    if limit is None or len(WORD.findall(text)) <= limit:
        return [text]
    parts = []
    start = count = 0
    for lo, hi in _sentence_spans(text):
        size = len(WORD.findall(text, lo, hi))
        if count and count + size > limit:
            parts.append(text[start:lo].strip())
            start, count = lo, 0
        count += size
    return [*parts, text[start:].strip()] if parts else [text]


def segment_document(text: str, *, canon_db: Path | None = None,
                     max_body_words: int | None = None) -> list[Segment]:
    """Number work units densely, retaining original block IDs for split parents."""
    if max_body_words is not None and (type(max_body_words) is not int or max_body_words < 1):
        raise ValueError("max_body_words 必须是正整数")
    source = source_text(text)
    if not source:
        return []
    parser = _parser(canon_db)
    blocks = paragraphs(source)
    kinds = [_kind(block, parser) for block in blocks]
    body_index = 0
    result = []
    for i, (block, kind) in enumerate(zip(blocks, kinds)):
        citation = block.strip() if kind == "citation" else None
        if kind == "body" and i+1 < len(blocks) and kinds[i+1] == "citation":
            kind = "quote_block"
            citation = blocks[i+1].strip()
        body = kind in {"body", "quote_block"}
        parts = _body_parts(block, max_body_words) if kind == "body" else [block]
        for number, part in enumerate(parts, 1):
            body_index += int(body)
            parent = i + 1 if len(parts) > 1 else None
            result.append(Segment(len(result)+1, body_index if body else None, kind, part, citation,
                                  parent, number if parent is not None else None))
    return result
