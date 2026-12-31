"""Maintain the translation queue for locally archived Elijah List editions."""
import argparse
import hashlib
import json
import logging
import os
import random
import sqlite3
import tempfile
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from intake import PAGE_ARCHIVES, SOURCE, read_snapshot, source_paragraphs, source_version, sync_queue
from kim_overlap import KimOverlap
import handoff
from reader import LATEST, article_md, escape, next_ready, stats

HERE = Path(__file__).resolve().parent
DATABASE = HERE / '任务.sqlite3'
CACHE = Path(os.getenv('LOCALAPPDATA') or Path.home() / '.cache') / 'ElijahListTranslations'
MAX_WORKERS = 80
SCHEMA = """
CREATE TABLE IF NOT EXISTS comparison(
 id INTEGER, version TEXT, kind TEXT NOT NULL, matched INTEGER NOT NULL, citations TEXT NOT NULL,
 PRIMARY KEY(id,version));
CREATE TABLE IF NOT EXISTS result(
 id INTEGER, version TEXT, title TEXT NOT NULL, paragraphs INTEGER NOT NULL, matched INTEGER NOT NULL,
 saved TEXT NOT NULL, file TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(id,version));
CREATE TABLE IF NOT EXISTS retry(
 id INTEGER, version TEXT, attempts INTEGER NOT NULL, after_time REAL NOT NULL, error TEXT NOT NULL,
 PRIMARY KEY(id,version));
CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def packed(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'))


def now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf8', newline='\n', dir=path.parent,
                                     delete=False, suffix='.tmp') as f:
        tmp = Path(f.name)
        try:
            f.write(text)
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def writer():
    CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(str(HERE).encode()).hexdigest()[:16]
    with (CACHE / (key + '.lock')).open('a+b') as lock:
        lock.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit('已有进程在维护此任务。可使用 status 查询最新进展。')
        yield


def connect():
    db = sqlite3.connect(DATABASE, timeout=30)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    db.execute(handoff.TABLE)
    return db


def worker_limit(db):
    row = db.execute("SELECT value FROM settings WHERE name='workers'").fetchone()
    return int(row[0]) if row else 3


def set_workers(db, count):
    with db:
        db.execute("INSERT OR REPLACE INTO settings(name,value) VALUES('workers',?)", (str(count),))


def update(db, index):
    records = read_snapshot()
    known = {tuple(r) for r in db.execute('SELECT id,version FROM comparison')}
    additions = []
    for aid, rec in records.items():
        version = source_version(rec)
        if (aid, version) in known:
            continue
        paragraphs = source_paragraphs(rec)
        if paragraphs:
            match = index.match(rec, paragraphs)
            additions.append((aid, version, match['status'], len(match['matches']), packed(match['candidates'])))
    with db:
        sync_queue(db, records)
        for row in db.execute('SELECT id FROM source_article').fetchall():
            if row[0] not in records:
                db.execute("UPDATE source_article SET status='no_text',issue='本轮底本中未见该刊号' WHERE id=?", row)
        db.executemany('INSERT INTO comparison VALUES(?,?,?,?,?)', additions)
        db.execute("INSERT OR REPLACE INTO settings VALUES('scan',?)", (now(),))
    return records


def make_result(rec, index):
    from translate_worker import translate_article
    paragraphs = source_paragraphs(rec)
    match = index.match(rec, paragraphs)
    if match['status'] == 'exact':
        data = dict(id=rec['id'], source_sha256=rec['source_sha256'], title_zh=match['title_zh'],
                    author_zh=match['credit_zh'], paragraphs=[match['matches'][i]['zh'] for i in range(len(paragraphs))],
                    review_note='同刊号、题名、署名和全部英文段落与金·克莱门特档案逐段吻合，沿用已审定译文。')
    else:
        previous = {i: m['zh'] for i, m in match['matches'].items()}
        checkpoint = rec.get('_handoff')
        if checkpoint and checkpoint['state'] == 'draft':
            data = handoff.review(checkpoint, rec, paragraphs, previous, CACHE / 'work')
        else:
            data = translate_article({**rec, 'paragraphs': paragraphs}, CACHE / 'work', previous=previous)
    data['version'] = source_version(rec)
    return data


def save(db, rec, data, index):
    version = source_version(rec)
    aid = rec['id']
    source = source_paragraphs(rec)
    available = db.execute('SELECT version,status FROM source_article WHERE id=?', (aid,)).fetchone()
    if (version != data['version'] or rec['source_sha256'] != data['source_sha256'] or not available
            or tuple(available) != (version, 'ready') or data['id'] != aid):
        raise ValueError('待保存译文与当前可译底本不符')
    target = data['paragraphs']
    if (not source or not isinstance(target, list) or len(target) != len(source)
            or any(not isinstance(p, str) or not p.strip() for p in target)
            or not data['title_zh'].strip() or not data['review_note'].strip()
            or (bool(rec.get('displayed_author')) != bool(data['author_zh'].strip()))):
        raise ValueError('分段、题名、署名或核校说明不完整')
    match = index.match(rec, source)
    refs = {}
    for i, ref in match['matches'].items():
        if target[i] != ref['zh']:
            raise ValueError(f'第 {i+1} 段与选定的已审定译文不符')
        refs[str(i+1)] = {k: v for k, v in ref.items() if k != 'zh'}
    payload = dict(data, title_zh=match['title_zh'] or data['title_zh'],
                   author_zh=match['credit_zh'] or data['author_zh'], title_en=rec['title'],
                   byline_en=rec.get('displayed_author') or '', date=rec.get('date'), url=rec['url'],
                   media_links=rec.get('media_links', []), body_links=rec.get('body_links', []),
                   english=source, reused=refs)
    file = f'译文/{aid}-{version[:12]}.md'
    # The ledger only exposes a new version after its reader file is in place.
    # A replay uses the previously accepted payload, including after a missing-file repair.
    existing = db.execute('SELECT payload FROM result WHERE id=? AND version=?', (aid, version)).fetchone()
    write_text(HERE / file, article_md(json.loads(existing[0]) if existing else payload))
    with db:
        db.execute('INSERT INTO result VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id,version) DO NOTHING',
                   (aid, version, payload['title_zh'], len(source), len(refs), now(), file, packed(payload)))
        db.execute('DELETE FROM retry WHERE id=? AND version=?', (aid, version))


def publish(db, repair=False, issue=None):
    st = stats(db)
    lines = ['# 《以利亚名录》中文译文目录', '',
             f"最近核对归档时间　{st['scan']}。本次见到 {st['archived']:,} 个刊号，有英文正文 {st['ready']:,} 篇，"
             f"已完成 {st['finished']:,} 篇，待译 {st['ready']-st['finished']:,} 篇，待核底本 {st['archived']-st['ready']:,} 篇。",
             '', f"已识别 {st['matches']:,} 篇与金·克莱门特档案有关。见[逐刊重合记录](重合记录.md)。",
             '', '| 刊号 | 中文定稿 | 全篇段数 | 复用段数 |', '| ---: | --- | ---: | ---: |']
    available = {p.name for p in (HERE/'译文').glob('*.md')}
    if issue is not None and not db.execute('SELECT 1 ' + LATEST + ' AND r.id=?', (issue,)).fetchone():
        raise ValueError(f'刊号 {issue} 没有当前定稿')
    for r in db.execute('SELECT r.id,r.title,r.file,r.paragraphs,r.matched ' + LATEST + ' ORDER BY r.id DESC'):
        path = HERE/r['file']
        if path.parent != HERE/'译文':
            raise ValueError('非法译文路径')
        present = path.name in available
        if repair and not present and issue in (None, r['id']):
            row = db.execute('SELECT payload FROM result WHERE file=?', (r['file'],)).fetchone()
            write_text(path, article_md(json.loads(row[0])))
            present = True
        title = escape(r['title'])
        label = f"[{title}]({r['file']})" if present else f"{title}（库内）"
        lines.append(f"| {r['id']} | {label} | {r['paragraphs']} | {r['matched']} |")
    write_text(HERE / '目录.md', '\n'.join(lines) + '\n')
    lines = ['# 与金·克莱门特既有定稿的重合记录', '',
             '按刊号和英文正文识别。段号、旧刊版本和复用的中文逐段保存在本任务数据库。', '',
             '| 刊号 | 本刊英文题名 | 对照旧刊 | 吻合段 / 全篇段 |', '| ---: | --- | --- | ---: |']
    for r in db.execute("""SELECT s.id,s.title,s.paragraph_count,c.matched,c.citations
                           FROM source_article s JOIN comparison c USING(id,version)
                           WHERE s.status='ready' AND c.kind!='none' ORDER BY s.id DESC"""):
        links = '、'.join(f"[{x['id']}](../kim-clement/{x['project']}/译文.md#{x['id']})"
                        for x in json.loads(r['citations']))
        lines.append(f"| {r['id']} | {escape(r['title'])} | {links} | {r['matched']} / {r['paragraph_count']} |")
    write_text(HERE / '重合记录.md', '\n'.join(lines) + '\n')


def record_error(db, key, error):
    attempts = db.execute('SELECT attempts FROM retry WHERE id=? AND version=?', key).fetchone()
    count = attempts[0]+1 if attempts else 1
    delay = min(3600, 30 * 2**min(count-1, 7) + random.randint(0, 20))
    with db:
        db.execute('INSERT OR REPLACE INTO retry VALUES(?,?,?,?,?)', (*key, count, time.time()+delay, str(error)[:500]))
    logging.warning('刊号 %s，%s 秒后可重试：%s', key[0], delay, str(error)[:230])


def run(db, index, interval, chronological=True, max_articles=None):
    jobs = {}
    saved = 0
    records = {}
    stamp = None
    completed = 0
    next_scan = 0
    idle = False
    if chronological:
        order = 'd.published IS NULL, d.published, s.id'
        dates_join = 'JOIN publication_date d USING(id)'
    else:
        order = "CASE c.kind WHEN 'exact' THEN 0 WHEN 'partial' THEN 1 ELSE 2 END, s.id DESC"
        dates_join = ''
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        while True:
            if (stamp is None or idle or completed >= 64) and time.monotonic() >= next_scan:
                try:
                    # Only archived source changes can add work. No website or status polling.
                    observed = []
                    for name in ('articles.jsonl', *PAGE_ARCHIVES):
                        path = SOURCE/name
                        info = path.stat() if path.exists() else None
                        observed.append((info.st_size, info.st_mtime_ns) if info else None)
                    if stamp != observed:
                        records = update(db, index)
                        publish(db)
                        stamp = observed
                    elif idle:
                        logging.info('当前归档批次已处理完毕，退出并保留断点')
                        return
                except (OSError, ValueError, sqlite3.Error):
                    logging.exception('核验本地归档时遇到问题')
                    next_scan = time.monotonic() + min(30, interval)
                    time.sleep(min(15, interval))
                    continue
                else:
                    completed = 0
                    idle = False
                    next_scan = time.monotonic() + interval
            for future in [f for f in jobs if f.done()]:
                rec, version = jobs.pop(future)
                try:
                    result = future.result()
                    if rec['id'] in records and source_version(records[rec['id']]) == version:
                        save(db, records[rec['id']], result, index)
                        publish(db)
                        completed += 1
                        saved += 1
                        logging.info('已入库 %s', rec['id'])
                except Exception as exc:
                    record_error(db, (rec['id'], version), exc)
            active = {r['id'] for r, _ in jobs.values()}
            if max_articles is not None and saved >= max_articles:
                set_workers(db, 0)
            workers = worker_limit(db)
            if max_articles is not None:
                workers = min(workers, max_articles - saved)
            if workers == 0 and not jobs:
                logging.info('已保存本轮在途稿件，退出并保留后续队列')
                return
            if len(jobs) < workers:
                rows = db.execute(f"""SELECT s.id,s.version FROM source_article s JOIN comparison c USING(id,version)
                    {dates_join}
                    LEFT JOIN result r USING(id,version) LEFT JOIN retry t USING(id,version)
                    WHERE s.status='ready' AND r.id IS NULL AND coalesce(t.after_time,0)<=?
                    ORDER BY {order} LIMIT ?""", (time.time(), 2*workers)).fetchall()
                claimed = []
                for row in rows:
                    aid = row['id']
                    if aid in active or aid not in records:
                        continue
                    packet = handoff.get(db, aid, row['version'])
                    article = dict(records[aid], _handoff=packet)
                    jobs[pool.submit(make_result, article, index)] = (records[aid], row['version'])
                    active.add(aid)
                    claimed.append(aid)
                    if len(jobs) == workers:
                        break
                if claimed:
                    logging.info('新领刊号 %s；在途 %s/%s', ','.join(map(str, claimed)), len(jobs), workers)
            if jobs:
                wait(jobs, timeout=15, return_when=FIRST_COMPLETED)
            else:
                retry = db.execute("""SELECT min(t.after_time) FROM retry t JOIN source_article s USING(id,version)
                    LEFT JOIN result r USING(id,version) WHERE s.status='ready' AND r.id IS NULL""").fetchone()[0]
                if retry is None:
                    idle = True
                    next_scan = 0
                else:
                    time.sleep(min(15, max(1, retry-time.time())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['run','sync','status','verify','import','scale','drain','export','index'])
    parser.add_argument('files', nargs='*', type=Path)
    parser.add_argument('--workers', type=int, choices=range(1,MAX_WORKERS+1))
    parser.add_argument('--id', type=int, help='仅导出指定刊号')
    parser.add_argument('--chronological', action=argparse.BooleanOptionalAction, default=True, help='按原刊日期由早到晚，同日按刊号调度，缺日期排末尾')
    parser.add_argument('--max-articles', type=int, help='本次最多新增定稿数，供逐级验收')
    parser.add_argument('--interval', type=int, default=120, help='两批本地归档核验的最短间隔，单位秒')
    args = parser.parse_args()
    if args.id is not None and args.command != 'export':
        parser.error('--id 仅用于 export')
    if args.max_articles is not None and args.command != 'run':
        parser.error('--max-articles 仅适用于 run')
    if args.max_articles is not None and args.max_articles < 1:
        parser.error('最多新增定稿数须为正数')
    # Bootstrap the dedicated ledger before connect() could create an empty one.
    import sys
    sys.path.append(str(HERE.parents[1]))
    from book_archive import serial_inputs
    serial_inputs('scale' if args.command in ('drain', 'index') else args.command)
    if args.command in ('export', 'index'):
        with writer(), connect() as db:
            publish(db, repair=args.command == 'export', issue=args.id)
        return
    if args.command in ('scale', 'drain'):
        if args.command == 'scale' and args.workers is None:
            parser.error('scale 需要指定 --workers')
        with connect() as db:
            set_workers(db, 0 if args.command == 'drain' else args.workers)
            print(packed({'worker_limit': worker_limit(db)}))
        return
    if args.command in ('status', 'verify'):
        db = sqlite3.connect(DATABASE.as_uri()+'?mode=ro', uri=True)
        db.row_factory = sqlite3.Row
        if args.command == 'verify':
            if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('任务库完整性检查失败')
            sources = read_snapshot()
            index = KimOverlap()
            db.execute('BEGIN')
            for row in db.execute('SELECT r.* ' + LATEST):
                p = json.loads(row['payload'])
                rec = sources.get(row['id'])
                if not rec or source_version(rec) != row['version']:
                    raise ValueError(f"刊号 {row['id']} 的现行底本已改变，待下次归档扫描")
                source = source_paragraphs(rec)
                reused = index.match(rec, source)['matches']
                citations = {str(i+1): {k:v for k,v in ref.items() if k!='zh'} for i,ref in reused.items()}
                # read_text normalizes line endings, including those inside archived metadata.
                expected = article_md(p).replace('\r\n', '\n').replace('\r', '\n')
                if not (len(p['english']) == len(p['paragraphs']) == row['paragraphs']
                        and p['english'] == source and p['source_sha256'] == rec['source_sha256']
                        and p['reused'] == citations and len(citations) == row['matched']
                        and all(p['paragraphs'][i] == ref['zh'] for i,ref in reused.items())
                        and p['version'] == row['version']
                        and p['id'] == row['id'] and p['title_zh'] == row['title']
                        and p['review_note'].strip() and all(t.strip() for t in p['paragraphs'])
                        and (not (HERE/row['file']).exists()
                             or expected == (HERE/row['file']).read_text('utf8'))):
                    raise ValueError(f"刊号 {row['id']} 的定稿记录与读本不一致")
            if handoff.exists(db):
                for aid, version in db.execute('SELECT h.id,h.version FROM handoff h JOIN source_article s USING(id,version)'):
                    item = handoff.get(db, aid, version)
                    rec = sources[aid]
                    if source_version(rec) != version:
                        raise ValueError(f'断点底本已改变 {aid}')
                    handoff.validate(item, rec, source_paragraphs(rec))
        upcoming = next_ready(db)
        print(packed(dict(stats(db), worker_limit=worker_limit(db), drafts=handoff.counts(db),
                          next_id=upcoming['id'] if upcoming else None,
                          next_date=upcoming['published'] if upcoming else None)))
        return
    with writer(), connect() as db:
        index = KimOverlap()
        if args.command == 'run':
            logging.basicConfig(filename=CACHE/'运行.log', encoding='utf8', level=logging.INFO,
                                format='%(asctime)s %(levelname)s %(message)s')
            # Readers verifying or exporting an old snapshot can run while this coordinator commits.
            mode = db.execute('PRAGMA journal_mode=WAL').fetchone()[0]
            if mode != 'wal':
                raise RuntimeError(f'无法启用任务库的读写并行模式，SQLite 返回 {mode}')
            if args.workers is None and worker_limit(db) == 0:
                parser.error('队列已暂停，请用 --workers 指定续译并发数')
            if args.workers is not None:
                set_workers(db, args.workers)
                from translate_worker import MODEL_REQUESTS
                MODEL_REQUESTS.limit = args.workers
            logging.info('启动任务，%s 个翻译工人', worker_limit(db))
            run(db, index, max(15,args.interval), chronological=args.chronological,
                max_articles=args.max_articles)
        else:
            records = update(db, index)
            for path in args.files if args.command == 'import' else ():
                data = json.loads(path.read_text('utf-8-sig'))
                if data.get('status') == 'draft' or 'translator_model' in data:
                    raise ValueError('第三方初稿必须通过 coop.py 独立复核')
                save(db, records[data['id']], data, index)
            publish(db)
            print(packed(stats(db)))


if __name__ == '__main__':
    main()
