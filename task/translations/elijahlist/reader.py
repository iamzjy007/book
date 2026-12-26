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


def escape(text):
    return ' '.join(text.split()).replace('\\','\\\\').replace('[','\\[').replace(']','\\]').replace('|','\\|')


def article_md(record):
    lines = ['# ' + record['title_zh'], '', record['author_zh'], '',
             record['title_en'], '', record['byline_en'], '', record['date'] or '',
             '', f"[英文刊本 · {record['id']}]({record['url']})", '']
    lines += [p + '\n' for p in record['paragraphs']]
    links = record.get('media_links') or []
    if links:
        lines.extend(['## 原刊影音链接', ''] + ['- ' + u for u in links])
    references = record.get('body_links') or []
    if references:
        lines.extend(['', '## 原刊文内链接', ''])
        for link in references:
            url = link['url']
            if url.startswith(('https://', 'http://', 'mailto:')):
                label = escape(link.get('name') or url)
                lines.append(f'- [{label}](<{url}>)')
    return '\n'.join(lines).rstrip() + '\n'


def next_ready(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='publication_date'").fetchone():
        return None
    return db.execute("""SELECT s.id,s.title,s.source_sha256,s.paragraph_count,d.published
        FROM source_article s JOIN publication_date d USING(id)
        JOIN comparison c USING(id,version) LEFT JOIN result r USING(id,version)
        WHERE s.status='ready' AND r.id IS NULL
        ORDER BY d.published IS NULL,d.published,s.id LIMIT 1""").fetchone()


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
        next_row = next_ready(db)
        return dict(serial_progress=stats(db), next_unit=dict(next_row) if next_row else None)


def export(parent):
    with registry(parent) as db:
        for row in db.execute('SELECT r.payload ' + LATEST + ' ORDER BY r.id DESC'):
            p = json.loads(row[0])
            yield '\n\n'.join(x for x in ['## ' + p['title_zh'], p['author_zh'], p['date'],
                                f"[英文刊本 · {p['id']}]({p['url']})", *p['paragraphs']] if x)
