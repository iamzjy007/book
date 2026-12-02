"""Read the current editions of the live serial from its dedicated translation ledger."""
from contextlib import closing
import json
import sqlite3
from pathlib import Path

LATEST = """FROM source_article s JOIN result r ON (r.id=s.id AND r.version=s.version)
            WHERE s.status='ready'"""


def stats(db):
    return dict(archived=db.execute('SELECT count(*) FROM source_article').fetchone()[0],
                ready=db.execute("SELECT count(*) FROM source_article WHERE status='ready'").fetchone()[0],
                finished=db.execute('SELECT count(*) ' + LATEST).fetchone()[0],
                matches=db.execute("""SELECT count(*) FROM comparison c JOIN source_article s
                    USING(id,version) WHERE c.kind!='none' AND s.status='ready'""").fetchone()[0],
                scan=db.execute("SELECT value FROM settings WHERE name='scan'").fetchone()[0])


def registry(parent):
    parent_file = Path(parent.execute('PRAGMA database_list').fetchone()[2])
    path = parent_file.parent / 'elijahlist' / '任务.sqlite3'
    if not path.is_file() and path == Path(__file__).resolve().with_name('任务.sqlite3'):
        from book_archive import serial_inputs
        serial_inputs('resume')
    db = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    db.execute('BEGIN')
    return closing(db)


def progress(parent):
    with registry(parent) as db:
        next_row = db.execute("""SELECT s.id,s.title,s.source_sha256,s.paragraph_count
            FROM source_article s JOIN comparison c USING(id,version) LEFT JOIN result r USING(id,version)
            WHERE s.status='ready' AND r.id IS NULL
            ORDER BY CASE c.kind WHEN 'exact' THEN 0 WHEN 'partial' THEN 1 ELSE 2 END,s.id DESC LIMIT 1""").fetchone()
        return dict(serial_progress=stats(db), next_unit=dict(next_row) if next_row else None)


def export(parent):
    with registry(parent) as db:
        for row in db.execute('SELECT r.payload ' + LATEST + ' ORDER BY r.id DESC'):
            p = json.loads(row[0])
            yield '\n\n'.join(x for x in ['## ' + p['title_zh'], p['author_zh'], p['date'],
                                f"[英文刊本 · {p['id']}]({p['url']})", *p['paragraphs']] if x)
