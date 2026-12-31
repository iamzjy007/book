"""Version-bound drafts stored inside the serial release ledger."""
import json

TABLE = """CREATE TABLE IF NOT EXISTS handoff (
    id INTEGER NOT NULL, version TEXT NOT NULL, phase TEXT NOT NULL
    CHECK(phase IN ('draft','pending')), payload TEXT NOT NULL,
    PRIMARY KEY(id,version))"""


def exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='handoff'").fetchone()


def counts(db):
    if not exists(db):
        return 0
    return db.execute("""SELECT count(*) FROM handoff h JOIN source_article s USING(id,version)
        LEFT JOIN result r USING(id,version)
        WHERE h.phase='draft' AND s.status='ready' AND r.id IS NULL""").fetchone()[0]


def get(db, aid, version):
    if not exists(db):
        return None
    row = db.execute('SELECT phase,payload FROM handoff WHERE id=? AND version=?',
                     (aid, version)).fetchone()
    if not row:
        return None
    item = json.loads(row[1])
    if (item['id'] != aid or item['version'] != version or item['state'] != row[0]
            or ('draft' in item) != (row[0] == 'draft')):
        raise ValueError(f'刊号 {aid} 的断点与底本不匹配')
    return item


def validate(item, article, paragraphs):
    if not item or 'draft' not in item:
        return
    d = item['draft']
    if (d['id'] != article['id'] or d['source_sha256'] != article['source_sha256']
            or d['version'] != item['version'] or not d['title_zh'].strip()
            or len(d['groups']) != len(d['paragraphs'])):
        raise ValueError('初稿底本或分组不符')
    start = 1
    for n, ((lo, hi), row) in enumerate(zip(d['groups'], d['paragraphs']), 1):
        if lo != start or hi < lo or row['n'] != n or not row['zh'].strip():
            raise ValueError('初稿分组断裂或缺译')
        start = hi + 1
    if start != len(paragraphs) + 1:
        raise ValueError('初稿未覆盖全篇')


def review_context(item, indices):
    d = item['draft']
    groups = [dict(first=a, last=b, zh=row['zh'])
              for (a, b), row in zip(d['groups'], d['paragraphs'])
              if any(a <= i+1 <= b for i in indices)]
    return dict(title=d['title_zh'], author=d['author_zh'], groups=groups,
                note=d['review_note'], flags=item.get('hold'), advice=item.get('advice'),
                previous_review=item.get('review', {}).get('review_note'))

def review(item, article, paragraphs, previous, cache):
    """Review stored group translations against original line numbers, never re-draft."""
    import translate_worker as kb

    validate(item, article, paragraphs)
    author = article.get('displayed_author') or ''
    translated = dict(previous)
    missing = [i for i in range(len(paragraphs)) if i not in previous]
    d = item['draft']
    folder = cache / (str(article['id']) + '-' + kb.digest([item['version'], d, kb.kb_signature()]))
    title, credit = d['title_zh'], d['author_zh']
    notes = []
    for indices in kb.parts(paragraphs, missing):
        context = review_context(item, indices)
        english = [dict(n=i+1, en=paragraphs[i]) for i in indices]
        text = '\n'.join(paragraphs[i] for i in indices)
        audit = kb.audit(text, '\n'.join(g['zh'] for g in context['groups']))
        prompt = '\n'.join([kb.COMMON, kb.STYLE.read_text('utf-8-sig'),
            kb.guidance(article['title'] + '\n' + text),
            '独立复校。存档初稿、旧审校意见和原文仅供对读。按英文 rows 的 n 逐行返回完整定稿，'
            '不按初稿组号。跨行先连读再对齐，只译 rows 指定的行。严查经文、条件、人称、数字、'
            '重复及缺译，保留原刊实际重复与截断。review_note 写明实质修订与疑点。',
            kb.dump(dict(title=article['title'], author=author, rows=english, draft=context, audit=audit))])
        result = kb.stage(folder, 'review', prompt, paragraphs, indices, author)
        if not notes:
            title, credit = result['title_zh'], result['author_zh']
        notes.append(result['review_note'])
        translated.update({r['n']-1: r['zh'] for r in result['paragraphs']})
    return dict(id=article['id'], source_sha256=article['source_sha256'], title_zh=title,
                author_zh=credit, paragraphs=[translated[i] for i in range(len(paragraphs))],
                review_note=' '.join(dict.fromkeys(notes)) or '已逐段复用审定稿',
                review_method='归档初稿与英文、translation-kb 逐行复校',
                kb_sha256=kb.kb_signature(), draft_sha256=kb.digest(d), translator_model=d['model'])

def merge_snapshot(local, snapshot):
    """Add missing rows to a compatible earlier ledger. Never replace a translation."""
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(local.resolve().as_uri()+'?mode=rw', uri=True)) as db, db:
        db.execute('ATTACH DATABASE ? AS incoming', (snapshot.resolve().as_uri()+'?mode=ro',))
        db.execute('BEGIN IMMEDIATE')
        db.execute(TABLE)
        if db.execute('''SELECT 1 FROM incoming.source_article s LEFT JOIN main.source_article m
                          USING(id,version) WHERE s.status='ready' AND
                          (m.id IS NULL OR m.source_sha256<>s.source_sha256) LIMIT 1''').fetchone():
            raise ValueError('本地底本版本与归档不一致，请保留原库并在空目录还原核对')
        for table in ('result', 'handoff'):
            if db.execute(f'''SELECT 1 FROM incoming.{table} a JOIN main.{table} b USING(id,version)
                              WHERE a.payload<>b.payload LIMIT 1''').fetchone():
                raise ValueError('已有稿件与归档冲突，未覆盖本地进度')
            db.execute(f'''INSERT INTO main.{table} SELECT s.* FROM incoming.{table} s
                           LEFT JOIN main.{table} d USING(id,version) WHERE d.id IS NULL''')
