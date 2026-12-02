"""Stable, lossless private JSONL checkout for the two task databases."""
import hashlib
import itertools
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing, contextmanager, nullcontext
from pathlib import Path

from shared import TASK, require

STAGES = ("sources", "translations")
COMMON = ("baseline", "book")
TABLES = {
    "sources": COMMON + ("attempt", "locator", "receipt"),
    "translations": COMMON + ("priority_queue", "unit", "translation_version", "unit_review", "receipt"),
}
EXTRA = ("archived_book", "archived_receipt")
EXTRA_SQL = """
CREATE TABLE IF NOT EXISTS archived_book(
 book_id TEXT PRIMARY KEY REFERENCES book(id), tag TEXT NOT NULL, asset TEXT NOT NULL,
 sha256 TEXT NOT NULL, max_version INTEGER NOT NULL, max_review INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS archived_receipt(
 request_key TEXT PRIMARY KEY, payload_sha256 TEXT NOT NULL, subject TEXT NOT NULL,
 revision INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS archive_checkout(base TEXT NOT NULL);
"""
# Each query groups by owner first, then by a stable primary key within that book.
ROWS = {
    "baseline": ("'global'", "baseline t", "t.path"),
    "book": ("t.id", "book t", "t.id"),
    "priority_queue": ("'global'", "priority_queue t", "t.rank"),
    "attempt": ("t.book_id", "attempt t", "t.seq"),
    "locator": ("t.book_id", "locator t", "t.seq"),
    "unit": ("t.book_id", "unit t", "t.seq"),
    "translation_version": ("t.book_id", "translation_version t", "t.id"),
    "unit_review": ("v.book_id", "unit_review t JOIN translation_version v ON t.version_id=v.id", "t.id"),
    "receipt": ("t.subject", "receipt t", "t.request_key"),
    "archived_book": ("t.book_id", "archived_book t", "t.book_id"),
    "archived_receipt": ("t.subject", "archived_receipt t", "t.request_key"),
}


def line(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def checksum(path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def within(root, relative):
    require(isinstance(relative, str) and relative and "\\" not in relative
            and not Path(relative).is_absolute() and ":" not in relative
            and all(p not in ("", ".", "..") for p in relative.split("/")), "invalid relative path")
    base = root.resolve()
    path = (base / relative).resolve()
    require(base in path.parents, "path outside store")
    return path


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(line(value))
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read_json(path):
    return json.loads(path.read_bytes())


def store_dir(arg=None):
    return Path(arg or os.environ.get("BOOK_RELEASE_DIR") or TASK.parent.parent / "bookRelease").resolve()


def slug(key):
    prefix = re.sub(r"[^A-Za-z0-9_-]+", "-", key).strip("-")[:58] or "book"
    return prefix + "-" + hashlib.sha256(key.encode()).hexdigest()[:16]


def connect(path, mode="ro"):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=" + mode, uri=True, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def exists(db, table):
    return db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (table,)).fetchone() is not None


def archived(db, book_id):
    if exists(db, "archived_book"):
        return db.execute("SELECT * FROM archived_book WHERE book_id=?", (book_id,)).fetchone()


def rows(db, table, book=None):
    owner, source, order = ROWS[table]
    where = "" if book is None else " WHERE " + owner + "=?"
    sql = f"SELECT {owner} AS _owner,t.* FROM {source}{where} ORDER BY _owner,{order}"
    return db.execute(sql, () if book is None else (book,))


def record(row):
    return {k: row[k] for k in row.keys() if k != "_owner"}


def snapshot(db, stage, directory=None):
    files = {}
    for table in TABLES[stage] + EXTRA:
        if not exists(db, table):
            continue
        for owner, group in itertools.groupby(rows(db, table), key=lambda r: r["_owner"]):
            folder = "_global" if table in ("priority_queue", "baseline") else slug(owner)
            rel = f"{folder}/{table}.jsonl"
            h = hashlib.sha256()
            stream = nullcontext(None)
            if directory is not None:
                path = within(directory, rel)
                path.parent.mkdir(parents=True, exist_ok=True)
                stream = path.open("xb")
            count = 0
            with stream as out:
                for row in group:
                    data = line(record(row))
                    h.update(data)
                    count += 1
                    if out:
                        out.write(data)
            files[rel] = [h.hexdigest(), count]
    manifest = {"format": 1, "stage": stage, "schema": db.execute("PRAGMA user_version").fetchone()[0], "files": files}
    if directory is not None:
        write_json(directory / "manifest.json", manifest)
    return hashlib.sha256(line(manifest)).hexdigest()


def insert_rows(db, table, items):
    columns = [r[1] for r in db.execute(f'PRAGMA table_info("{table}")')]
    sql = f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})"
    def values():
        for item in items:
            require(item.keys() == set(columns), f"unexpected columns in {table}")
            yield tuple(item[k] for k in columns)
    db.executemany(sql, values())


def build(directory, stage, dest):
    require(not dest.exists(), f"destination already exists: {dest}")
    manifest = read_json(directory / "manifest.json")
    require(manifest["format"] == 1 and manifest["stage"] == stage, "incompatible active manifest")
    allowed = (2, 3) if stage == "translations" else (2,)
    require(manifest["schema"] in allowed, "unsupported task schema version")
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        with closing(sqlite3.connect(dest)) as db:
            db.row_factory = sqlite3.Row
            scripts = [TASK/"common.sql", TASK/stage/"schema.sql"]
            if stage == "translations" and manifest["schema"] == 3:
                scripts.append(TASK/stage/"review-schema.sql")
            for script in scripts:
                db.executescript(script.read_text("utf-8-sig"))
            db.executescript(EXTRA_SQL)
            db.execute(f'PRAGMA user_version={manifest["schema"]}')
            consumed = set()
            for table in TABLES[stage] + EXTRA:
                for rel, (digest, count) in sorted(manifest["files"].items()):
                    if Path(rel).name != table + ".jsonl":
                        continue
                    p = within(directory, rel)
                    require(checksum(p) == digest, f"shard checksum mismatch: {rel}")
                    before = db.total_changes
                    with p.open("rb") as f:
                        insert_rows(db, table, map(json.loads, f))
                    require(db.total_changes - before == count, f"row count mismatch: {rel}")
                    consumed.add(rel)
            require(consumed == set(manifest["files"]), "unrecognized table in manifest")
            base = hashlib.sha256(line(manifest)).hexdigest()
            require(snapshot(db, stage) == base, "restored data differs from JSONL")
            db.execute("INSERT INTO archive_checkout(base) VALUES(?)", (base,))
            require(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and
                    db.execute("PRAGMA foreign_key_check").fetchone() is None, "restored database integrity failure")
            db.commit()
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return base


@contextmanager
def file_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def active_db(stage, private=None):
    path = TASK / stage / "state.sqlite3"
    if stage not in STAGES:
        return path
    store = store_dir(private)
    directory = store / "active" / stage
    manifest = directory / "manifest.json"
    if not path.exists():
        require(manifest.is_file(), f"missing {stage} checkout; clone the private bookRelease repository beside book or set BOOK_RELEASE_DIR")
        with file_lock(path.with_suffix(".hydrate.lock")):
            if not path.exists():
                with tempfile.TemporaryDirectory(prefix="hydrate-", dir=path.parent) as td:
                    fresh = Path(td) / "state.sqlite3"
                    build(directory, stage, fresh)
                    os.replace(fresh, path)
    elif manifest.is_file():
        with closing(connect(path)) as db:
            if exists(db, "archive_checkout"):
                base = db.execute("SELECT base FROM archive_checkout").fetchone()[0]
                require(base == checksum(manifest), f"private {stage} checkout changed; run book_archive.py refresh before continuing")
    return path


def next_id(db, table):
    if not exists(db, "archived_book"):
        return None
    column = {"translation_version": "max_version", "unit_review": "max_review"}[table]
    return db.execute(f"SELECT MAX(COALESCE((SELECT MAX(id) FROM {table}),0),"
                      f"COALESCE((SELECT MAX({column}) FROM archived_book),0))+1").fetchone()[0]
