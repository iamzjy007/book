"""Offline engkjv import into an independent v2 canon.

Pass KJV.json, an eBible ZIP pair's directory or either ZIP, and pin each
input with --sha256 filename=digest. Use trusted, independently checked
digests (see research/evaluate_parallel.py for the scrollmapper snapshot).
Only the programmatic API permits partial corpora for fixture tests.
"""
import argparse
from collections.abc import Mapping
from contextlib import closing
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import sqlite3
from zipfile import ZipFile

from kb import DB, ROOT
from kb.morphology import normalize_text


ZIPS = ("engkjv_vpl.zip", "engkjv_usfm.zip")
EDITION = "engkjv"


def _inputs(source: Path, expected: Mapping[str, str]) -> dict[str, bytes]:
    if source.is_dir():
        json_file = source / "KJV.json"
        if json_file.is_file() and any((source / name).exists() for name in ZIPS):
            raise ValueError("Multiple KJV formats present; select an input file")
        paths = [json_file] if json_file.exists() else [source / name for name in ZIPS]
    elif source.suffix.lower() == ".json":
        paths = [source]
    elif source.name in ZIPS:
        paths = [source.with_name(name) for name in ZIPS]
    else:
        raise ValueError("Expected KJV.json or engkjv VPL/USFM archives")
    if set(expected) != {path.name for path in paths}:
        raise ValueError("Supply one expected SHA-256 per input file")
    inputs = {}
    for path in paths:
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected[path.name].lower():
            raise ValueError(f"SHA-256 mismatch: {path.name}")
        inputs[path.name] = data  # parse exactly the bytes verified above
    return inputs


def _number(value) -> int:
    if not re.fullmatch("[1-9][0-9]*", str(value)):
        raise ValueError(f"Invalid chapter/verse number: {value!r}")
    return int(value)


def _scrollmapper(data, books):
    names = {name: code for code, (_, name) in books.items()}
    seen = set()
    for book in json.loads(data.decode("utf-8-sig"))["books"]:
        name = book["name"].strip().replace("Revelation of John", "Revelation")
        name = re.sub(r"^(I{1,3}) ", lambda m: f"{len(m[1])} ", name)
        if name not in names or name in seen or not book["chapters"]:
            raise ValueError(f"Unknown, repeated or empty book: {name}")
        seen.add(name)
        chapters = set()
        for chapter in book["chapters"]:
            ch = _number(chapter["chapter"])
            if ch in chapters or not chapter["verses"]:
                raise ValueError(f"Repeated or empty chapter: {name} {ch}")
            chapters.add(ch)
            for verse in chapter["verses"]:
                v = _number(verse["verse"])
                yield names[name], ch, v, v, verse["text"]


def _ebible(inputs, books):
    # eBible VPL codes and USFM identifiers differ (e.g. JOH and JHN).
    # Never match them by position or archive order.
    identifiers = {usfm: code for code, (usfm, _) in books.items()}
    texts = {}
    with ZipFile(BytesIO(inputs[ZIPS[0]])) as archive:
        if archive.namelist().count("engkjv_vpl.txt") != 1:
            raise ValueError("Expected a single engkjv_vpl.txt")
        for line in archive.read("engkjv_vpl.txt").decode("utf-8-sig").splitlines():
            code, ref, text = line.split(maxsplit=2)
            ch, v = map(_number, ref.split(":"))
            key = identifiers.get(code, code), ch, v
            if key in texts:
                raise ValueError(f"Duplicate VPL verse: {key}")
            texts[key] = text
    seen = set()
    with ZipFile(BytesIO(inputs[ZIPS[1]])) as archive:
        for info in archive.infolist():
            if not info.filename.lower().endswith(".usfm"):
                continue
            raw = archive.read(info).decode("utf-8-sig")
            match = re.match(r"\\id[ \t]+(\w+)", raw)
            if not match:
                raise ValueError(f"Missing USFM id: {info.filename}")
            if match[1] in {"FRT", "BAK", "INT", "GLO"}:
                continue
            code = identifiers.get(match[1])
            if not code or code in seen:
                raise ValueError(f"Unknown or repeated USFM book: {match[1]}")
            seen.add(code)
            ch = 0
            for tag, number in re.findall(r"(?m)^\\([cv])[ \t]+(\S+)", raw):
                if tag == "c":
                    ch = _number(number)
                    continue
                if not re.fullmatch(r"\d+(?:-\d+)?", number):
                    raise ValueError(f"Invalid USFM verse: {number}")
                start, _, end = number.partition("-")
                key = code, ch, _number(start)
                if key not in texts:
                    raise ValueError(f"No matching VPL verse: {key}")
                yield (*key, _number(end or start), texts.pop(key))
    if texts:
        raise ValueError(f"Unmatched VPL verse: {next(iter(texts))}")


def _chapter_limits(reference):
    """Require corroboration; flag alternate versification rather than renumbering."""
    witness = {}
    path = ROOT / "config" / "engkjv_chapters.tsv"
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line or line.startswith("#"):
            continue
        code, chapter, kjv, web, cuv = line.split("\t")
        key = code, _number(chapter)
        if key in witness:
            raise ValueError(f"Duplicate chapter boundary: {key}")
        witness[key] = _number(kjv), _number(web), _number(cuv)
    limits = {}
    for code, ch, web, cuv in reference.execute("""
            SELECT code,ch,max(CASE WHEN edition='engwebp' THEN last END),
                           max(CASE WHEN edition='cmn-cu89s' THEN last END)
            FROM verses WHERE edition IN ('engwebp','cmn-cu89s') GROUP BY code,ch"""):
        key = code, ch
        if web == cuv:
            limits[key] = web
            continue
        kjv, expected_web, expected_cuv = witness.pop(key, (None, None, None))
        if (web, cuv) != (expected_web, expected_cuv) or kjv not in (web, cuv):
            raise ValueError(f"Unverified chapter boundary: {key}, WEB={web}, CUV={cuv}")
        limits[key] = kjv
    if witness:
        raise ValueError(f"Unused chapter boundaries: {sorted(witness)}")
    return limits


def _validate(inputs, allow_partial):
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as reference:
        books = {code: (usfm, name) for code, usfm, name in reference.execute(
            "SELECT code,usfm,name FROM books WHERE edition='engwebp'")}
        limits = _chapter_limits(reference)
    rows = (_ebible(inputs, books) if len(inputs) == 2
            else _scrollmapper(next(iter(inputs.values())), books))
    verses = []
    previous = {}
    for code, ch, start, end, text in rows:
        key = code, ch
        prev = previous.get(key, 0)
        if key not in limits or not (prev < start <= end):
            raise ValueError(f"Unknown, duplicate or overlapping verse: {key} {start}-{end}")
        if end > limits[key]:
            raise ValueError(f"Verse exceeds local KJV boundary: {key}, end={end}, limit={limits[key]}")
        if not allow_partial and start != prev + 1:
            raise ValueError(f"Gap in verse numbering: {key} {start}")
        if not isinstance(text, str) or not text.strip() or "\x00" in text:
            raise ValueError(f"Invalid verse text: {key} {start}")
        verses.append((EDITION, code, ch, start, end, text.strip()))
        previous[key] = end
    if not verses:
        raise ValueError("Incomplete KJV canon")
    if not allow_partial:
        if len(books) != 66 or previous.keys() != limits.keys():
            missing = sorted(limits.keys() - previous.keys())
            raise ValueError(f"Incomplete KJV canon: missing chapters {missing[:5]}")
        for key, last in limits.items():
            if previous[key] != last:
                raise ValueError(f"Incomplete chapter or different KJV boundary: {key}, "
                                 f"end={previous[key]}, expected={last}")
    used = sorted({code for code, ch in previous})
    return [(EDITION, code, *books[code]) for code in used], verses


def _install(db, inputs, books, verses):
    # Never use executescript here: its implicit commit could split the import.
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if tables and ("verses" not in tables or "idiom" in tables):
        raise ValueError("Target must be empty or an independent v2 canon")
    db.execute("""CREATE TABLE IF NOT EXISTS sources(
        edition TEXT, archive TEXT PRIMARY KEY, sha256 TEXT, license TEXT, imported_at TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS books(
        edition TEXT, code TEXT, usfm TEXT, name TEXT, PRIMARY KEY(edition,code))""")
    db.execute("""CREATE TABLE IF NOT EXISTS verses(
        edition TEXT, code TEXT, ch INTEGER, first INTEGER, last INTEGER, text TEXT,
        PRIMARY KEY(edition,code,ch,first))""")
    if db.execute("SELECT 1 FROM verses WHERE edition=?", (EDITION,)).fetchone():
        raise ValueError("Target already contains KJV; use a fresh independent canon")
    db.executemany("""INSERT INTO sources(edition,archive,sha256,license,imported_at)
                      VALUES (?,?,?,'Public Domain',CURRENT_TIMESTAMP)""",
                   ((EDITION, name, hashlib.sha256(data).hexdigest()) for name, data in inputs.items()))
    db.executemany("INSERT INTO books(edition,code,usfm,name) VALUES (?,?,?,?)", books)
    db.executemany("INSERT INTO verses(edition,code,ch,first,last,text) VALUES (?,?,?,?,?,?)", verses)
    db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS quotes_fts USING fts5(edition UNINDEXED,text,text_norm)")
    db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS word_concordance_fts
                  USING fts5(edition UNINDEXED,text_norm)""")
    db.create_function("normalize_text", 1, normalize_text, deterministic=True)
    db.execute("""INSERT OR REPLACE INTO quotes_fts(rowid,edition,text,text_norm)
                  SELECT rowid,edition,text,normalize_text(text) FROM verses
                  WHERE edition IN ('engwebp','engkjv') AND text<>''""")
    db.execute("""INSERT OR REPLACE INTO word_concordance_fts(rowid,edition,text_norm)
                  SELECT rowid,edition,text_norm FROM quotes_fts
                  WHERE edition IN ('engwebp','engkjv')""")


def import_kjv(source: Path, target: Path, *, expected_sha256: Mapping[str, str],
               allow_partial: bool = False) -> int:
    """Return the committed KJV row count; never write to the production database."""
    source, target = Path(source), Path(target).resolve()
    if target == DB.resolve() or (target.exists() and target.samefile(DB)):
        raise ValueError("bible-style.sqlite3 is read-only")
    inputs = _inputs(source, expected_sha256)
    books, verses = _validate(inputs, allow_partial)
    with closing(sqlite3.connect(target)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        _install(db, inputs, books, verses)
    return len(verses)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--sha256", action="append", required=True, metavar="FILENAME=DIGEST")
    args = parser.parse_args()
    expected = {}
    for spec in args.sha256:
        name, _, digest = spec.partition("=")
        if not name or name in expected or not re.fullmatch("[0-9a-fA-F]{64}", digest):
            parser.error("Specify one FILENAME=DIGEST per input file")
        expected[name] = digest
    print("Imported KJV rows:", import_kjv(args.source, args.target, expected_sha256=expected))


if __name__ == "__main__":
    main()
