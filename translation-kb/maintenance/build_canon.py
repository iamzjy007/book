"""Compile the independent v2 canon from authenticated offline sources.

Run from translation-kb: python -B -m maintenance.build_canon
Optional: --kjv PATH --kjv-sha256 KJV.json=DIGEST (repeat for the two ZIPs).

TSK KJV by CrossReferences.org, CC BY 4.0. Mapped source book codes,
normalized anchors, retained original anchors and target references.
https://github.com/CrossReferences-org/bible-cross-references/blob/main/tsv/crossreferences_kjv.tsv
https://creativecommons.org/licenses/by/4.0/
"""
import argparse
from collections.abc import Mapping
from contextlib import closing
import csv
from functools import lru_cache
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory

from kb import DB, ROOT, scratch_dir
from kb.canon import CANON_DB, normalize_anchor
from kb.morphology import normalize_text
from kb.term_store import split_ref
from kb.wordstudy import NEW, PAUL, WISDOM
from maintenance.import_kjv import _chapter_limits, import_kjv
from research.beads import BOOKS as TSK_BOOKS

SCRATCH = scratch_dir()
TSK = ROOT / "research" / "tsk-kjv.tsv.gz"
NAMES = ROOT / "sources" / "lexicon" / "canon-proper-names.tsv"
LEGACY_SHA = "69a143aa7bc952286ddce635cbfe2f5dc9629370c2948a79ee319f95b890a44b"
TSK_SHA = "8440fb93aa34146214a6ac502163ba7252d8274b5fe38440c548db4d30127da3"
TSK_TEXT_SHA = "d043b74921e2c2f61da7b00406bb559f9dbc6fc987e845a1c44bc187545e604b"
NAMES_SHA = "a228118d83cb80d9d4d4cf312145fcc5d30b8a4e4cd0c56edbf839e39b1902a2"
APP_ID = 0x43414E32
NAME_COLUMNS = ("entity_id", "en_canonical", "en_variants_json", "zh_cuv", "zh_alt_json",
                "kind", "first_ref", "freq", "disambig_note", "source_license", "refs_json",
                "provenance", "bilingual_count", "alt_refs_json")

# Every book must have exactly one class. Acts belongs to NT history.
GROUPS = {
    "pentateuch": set("GEN EXO LEV NUM DEU".split()),
    "history": set("JOS JDG RUT 1SA 2SA 1KI 2KI 1CH 2CH EZR NEH EST ACT".split()),
    "psalms": {"PSA"},
    "wisdom": WISDOM,
    "prophets": set("ISA JER LAM EZE DAN HOS JOE AMO OBA JON MIC NAH HAB ZEP HAG ZEC MAL".split()),
    "gospels": {"MAT", "MAR", "LUK", "JOH"},
    "paul": PAUL,
    "general": set("HEB JAM 1PE 2PE 1JO 2JO 3JO JUD".split()),
    "apocalypse": {"REV"},
}


def _verified(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"SHA-256 mismatch: {path.name}")
    return data


def _copy_editions(db, editions):
    groups = {code: group for group, codes in GROUPS.items() for code in codes}
    if set(groups) != set(TSK_BOOKS) or sum(map(len, GROUPS.values())) != 66:
        raise ValueError("Invalid canon group partition")
    # imported_at stays NULL: the archives supply no ingestion timestamp and
    # inserting today's clock time would make identical builds differ.
    db.execute("""CREATE TABLE sources(edition TEXT NOT NULL, archive TEXT PRIMARY KEY,
               sha256 TEXT NOT NULL CHECK(length(sha256)=64), license TEXT NOT NULL, imported_at TEXT)""")
    db.execute("""CREATE TABLE books(edition TEXT, code TEXT, usfm TEXT, name TEXT,
               testament TEXT NOT NULL, canon_group TEXT NOT NULL, PRIMARY KEY(edition,code))""")
    db.execute("""CREATE TABLE verses(edition TEXT, code TEXT, ch INTEGER, first INTEGER,
               last INTEGER, text TEXT, PRIMARY KEY(edition,code,ch,first),
               FOREIGN KEY(edition,code) REFERENCES books(edition,code))""")
    for alias in editions:
        db.execute(f"""INSERT INTO sources SELECT edition,archive,sha256,'Public Domain',NULL
                       FROM {alias}.sources ORDER BY archive""")
        db.executemany("INSERT INTO books VALUES(?,?,?,?,?,?)", (
            (ed, code, usfm, name, "NT" if code in NEW else "OT", groups[code])
            for ed, code, usfm, name in db.execute(
                f"SELECT edition,code,usfm,name FROM {alias}.books ORDER BY edition,code")))
        # Keep v1 rowids for word_examples and append the optional third edition.
        if alias == "legacy":
            db.execute("""INSERT INTO verses(rowid,edition,code,ch,first,last,text)
                          SELECT rowid,* FROM legacy.verses ORDER BY rowid""")
        else:
            db.execute("INSERT INTO verses SELECT * FROM kjv.verses ORDER BY code,ch,first")
    db.execute("CREATE INDEX verse_coordinate ON verses(code,ch,first)")
    db.create_function("normalize_text", 1, normalize_text, deterministic=True)
    db.execute("CREATE VIRTUAL TABLE quotes_fts USING fts5(edition UNINDEXED,text,text_norm)")
    db.execute("CREATE VIRTUAL TABLE word_concordance_fts USING fts5(edition UNINDEXED,text_norm)")
    db.execute("""INSERT INTO quotes_fts(rowid,edition,text,text_norm)
                  SELECT rowid,edition,text,normalize_text(text) FROM verses
                  WHERE edition IN ('engwebp','engkjv') AND text<>'' ORDER BY rowid""")
    db.execute("""INSERT INTO word_concordance_fts(rowid,edition,text_norm)
                  SELECT rowid,edition,text_norm FROM quotes_fts ORDER BY rowid""")
    db.execute("""CREATE TABLE word_keys(edition TEXT,term TEXT,term_norm TEXT,docs INTEGER,lift REAL,
                  PRIMARY KEY(edition,term)) WITHOUT ROWID""")
    db.execute("""INSERT INTO word_keys SELECT 'engwebp',term,normalize_text(term),docs,lift
                  FROM legacy.word_keys ORDER BY term""")
    db.execute("CREATE INDEX normalized_key ON word_keys(term_norm,edition)")
    db.execute("""CREATE TABLE word_examples(edition TEXT, term TEXT, verse_id INTEGER,
                  PRIMARY KEY(edition,term,verse_id),
                  FOREIGN KEY(edition,term) REFERENCES word_keys(edition,term)) WITHOUT ROWID""")
    db.execute("""INSERT INTO word_examples SELECT 'engwebp',term,verse_id
                  FROM legacy.word_examples ORDER BY term,verse_id""")
    if db.execute("""SELECT 1 FROM word_examples w LEFT JOIN verses v
                     ON v.rowid=w.verse_id AND v.edition=w.edition WHERE v.rowid IS NULL LIMIT 1""").fetchone():
        raise ValueError("Dangling word example")


def _tsk_rows(data, limits):
    codes = {name: code for code, name in TSK_BOOKS.items()}

    @lru_cache(maxsize=100000)
    def validate(ref):
        match = re.fullmatch(r"(.+) (\d+):(\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*)", ref)
        if not match or match[1] not in codes:
            raise ValueError(f"Invalid TSK target: {ref}")
        limit = limits.get((codes[match[1]], int(match[2])), 0)
        for span in match[3].split(","):
            bounds = list(map(int, span.split("-")))
            if not 1 <= bounds[0] <= bounds[-1] <= limit:
                raise ValueError(f"Invalid TSK range: {ref}")

    raw = gzip.decompress(data)
    if hashlib.sha256(raw).hexdigest() != TSK_TEXT_SHA:
        raise ValueError("TSK content differs from the published source fingerprint")
    with io.StringIO(raw.decode("utf-8"), newline="") as inp:
        reader = csv.DictReader(inp, delimiter="\t")
        for r in reader:
            key = codes[r["book"]], int(r["chapter"])
            number = int(r["verse"])
            anchor = normalize_anchor(r["anchor"])
            if not anchor or not 1 <= number <= limits.get(key, 0):
                raise ValueError(f"Invalid TSK source at line {reader.line_num}")
            for ref in r["references"].split("|"):
                validate(ref)
            yield *key, number, r["anchor"], anchor, r["references"]


def _insert_tsk(db, data, limits):
    db.execute("INSERT INTO sources VALUES ('tsk-kjv',?,?,'CC BY 4.0',NULL)", (TSK.name, TSK_SHA))
    db.execute("""CREATE TABLE tsk_crossrefs(src_code TEXT, src_ch INTEGER, src_v INTEGER,
                  anchor_en TEXT, anchor_norm TEXT, target_refs TEXT)""")
    db.executemany("INSERT INTO tsk_crossrefs VALUES(?,?,?,?,?,?)", _tsk_rows(data, limits))
    db.execute("CREATE INDEX tsk_source ON tsk_crossrefs(src_code,src_ch,src_v)")
    db.execute("CREATE INDEX tsk_anchor ON tsk_crossrefs(anchor_norm)")


def _strings(row, column):
    values = json.loads(row[column])
    if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError(f"Invalid {column}: {row['entity_id']}")
    return values


def _insert_names(db, data):
    db.execute("""CREATE TABLE proper_names_canon(
        entity_id TEXT PRIMARY KEY, en_canonical TEXT, en_variants_json TEXT, zh_cuv TEXT,
        zh_alt_json TEXT, kind TEXT, first_ref TEXT, freq INTEGER CHECK(freq>0),
        disambig_note TEXT, source_license TEXT, refs_json TEXT, provenance TEXT,
        bilingual_count INTEGER CHECK(bilingual_count BETWEEN 1 AND freq), alt_refs_json TEXT)""")
    db.execute("""CREATE TABLE name_alias(spelling TEXT,entity_id TEXT REFERENCES proper_names_canon,
                  PRIMARY KEY(spelling,entity_id)) WITHOUT ROWID""")
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")), delimiter="\t")
    if not set(NAME_COLUMNS) <= set(reader.fieldnames or ()):
        raise ValueError("Missing canonical name columns")
    count = 0
    for row in reader:
        if not all(row[c].strip() for c in NAME_COLUMNS if c != "disambig_note"):
            raise ValueError(f"Empty name field at row {reader.line_num}")
        english = [row["en_canonical"], *_strings(row, "en_variants_json")]
        chinese = [row["zh_cuv"], *_strings(row, "zh_alt_json")]
        refs = _strings(row, "refs_json")
        if row["first_ref"] not in refs or len(set(refs)) != len(refs) or int(row["freq"]) < 1:
            raise ValueError(f"Invalid evidence metadata: {row['entity_id']}")
        pattern = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, english)) + r")(?!\w)", re.I)
        alternatives = json.loads(row["alt_refs_json"])
        if not isinstance(alternatives, dict) or not alternatives.keys() <= set(chinese[1:]):
            raise ValueError(f"Invalid alternate translations: {row['entity_id']}")
        evidence = dict.fromkeys(refs, row["zh_cuv"])
        for spelling, references in alternatives.items():
            if not isinstance(references, list) or not references:
                raise ValueError("Missing alternate references")
            for ref in references:
                if ref in evidence:
                    raise ValueError(f"Repeated bilingual reference: {ref}")
                evidence[ref] = spelling
        if len(evidence) > int(row["bilingual_count"]):
            raise ValueError("Evidence count exceeds bilingual support")
        for ref, spelling in evidence.items():
            code, ch, verse = split_ref(ref)
            texts = dict(db.execute("""SELECT edition,text FROM verses
                WHERE code=? AND ch=? AND ? BETWEEN first AND last""", (code, ch, verse)))
            zh = re.sub(r"[\s\[\]]", "", texts.get("cmn-cu89s", ""))
            if not pattern.search(texts.get("engwebp", "")) or spelling not in zh:
                raise ValueError(f"Missing bilingual evidence: {row['en_canonical']} / {spelling} {ref}")
        db.execute("INSERT INTO proper_names_canon VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   tuple(row[c] for c in NAME_COLUMNS))
        db.executemany("INSERT INTO name_alias VALUES(?,?)",
                       ((alias, row["entity_id"]) for alias in sorted({s.casefold() for s in english + chinese})))
        count += 1
    if not count:
        raise ValueError("Empty canonical names")


def _compile(path, names, tsk, kjv):
    with closing(sqlite3.connect(Path(path).resolve().as_uri(), uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("ATTACH DATABASE ? AS legacy", (DB.as_uri() + "?mode=ro",))
        aliases = ["legacy"]
        if kjv:
            db.execute("ATTACH DATABASE ? AS kjv", (Path(kjv).resolve().as_uri() + "?mode=ro",))
            aliases.append("kjv")
        db.execute("BEGIN IMMEDIATE")
        db.execute(f"PRAGMA application_id={APP_ID}")
        _copy_editions(db, aliases)
        _insert_tsk(db, tsk, _chapter_limits(db))
        _insert_names(db, names)
        db.execute("INSERT INTO sources VALUES('canon-names',?,?,'See individual source_license',NULL)",
                   (NAMES.name, hashlib.sha256(names).hexdigest()))
        db.execute("INSERT INTO sources VALUES('legacy',?,?,'See individual editions',NULL)",
                   (DB.name, LEGACY_SHA))
        for table in ("quotes_fts", "word_concordance_fts"):
            db.execute(f"INSERT INTO {table}({table}) VALUES('integrity-check')")
        if db.execute("PRAGMA foreign_key_check").fetchone() or db.execute(
                "PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Canon integrity check failed")
        return {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in
                ("books", "verses", "quotes_fts", "word_keys", "word_examples",
                 "tsk_crossrefs", "proper_names_canon")}


def build_canon(out: Path = CANON_DB, *, kjv: Path | None = None,
                kjv_sha256: Mapping[str, str] | None = None) -> dict:
    """Publish a complete file only after all validation and commits succeed."""
    out = Path(out).resolve()
    if out == DB.resolve() or (out.exists() and out.samefile(DB)):
        raise ValueError("v1 is read-only")
    if out.exists():
        with closing(sqlite3.connect(out.as_uri() + "?mode=ro", uri=True)) as previous:
            if previous.execute("PRAGMA application_id").fetchone()[0] != APP_ID:
                raise ValueError("Refusing to replace a non-canon file")
    if bool(kjv) != bool(kjv_sha256):
        raise ValueError("Supply both --kjv and --kjv-sha256")
    _verified(DB, LEGACY_SHA)
    names = _verified(NAMES, NAMES_SHA)
    tsk = _verified(TSK, TSK_SHA)
    SCRATCH.mkdir(parents=True, exist_ok=True)
    if out.drive.lower() != SCRATCH.drive.lower():
        raise ValueError("Atomic publication requires output and scratch on the same drive")
    with TemporaryDirectory(dir=SCRATCH, prefix="test_canon_") as work:
        staged = Path(work) / "canon.sqlite3"
        third = None
        if kjv is not None:
            third = Path(work) / "kjv.sqlite3"
            import_kjv(kjv, third, expected_sha256=kjv_sha256)
        counts = _compile(staged, names, tsk, third)
        out.parent.mkdir(parents=True, exist_ok=True)
        os.replace(staged, out)
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=CANON_DB)
    parser.add_argument("--kjv", type=Path)
    parser.add_argument("--kjv-sha256", action="append", default=[], metavar="NAME=DIGEST")
    args = parser.parse_args()
    pins = {}
    for spec in args.kjv_sha256:
        name, _, digest = spec.partition("=")
        if not name or name in pins or not re.fullmatch("[0-9a-fA-F]{64}", digest):
            parser.error("Expected one NAME=DIGEST per KJV input")
        pins[name] = digest
    print(json.dumps(build_canon(args.out, kjv=args.kjv, kjv_sha256=pins), sort_keys=True))


if __name__ == "__main__":
    main()
