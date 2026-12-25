"""Authenticate and rebuild the full canon, using only local sources."""
from contextlib import closing
import csv
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from kb import DB, ROOT
from kb import canon
from maintenance import build_canon as builder
from maintenance.import_kjv import _chapter_limits


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class CanonBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        builder.SCRATCH.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(dir=builder.SCRATCH, prefix="test_canon_build_")
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        cls.path = cls.folder / "新底本.sqlite3"
        cls.stats = builder.build_canon(cls.path)

    def test_reproducible_and_read_only(self):
        other = self.folder / "replica.sqlite3"
        self.assertEqual(builder.build_canon(other), self.stats)
        self.assertEqual(sha(other), sha(self.path))
        with closing(canon.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertIsNone(db.execute("PRAGMA foreign_key_check").fetchone())
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("UPDATE books SET name='x'")
        missing = self.folder / "missing.db"
        with self.assertRaises(sqlite3.OperationalError):
            canon.connect(missing)
        self.assertFalse(missing.exists())
        self.assertEqual(sha(DB), builder.LEGACY_SHA)

    def test_full_legacy_copy_and_index_alignment(self):
        self.assertEqual(self.stats["books"], 132)
        self.assertEqual(self.stats["verses"], 62124)
        self.assertEqual(self.stats["quotes_fts"], 31098)
        with closing(canon.connect(self.path)) as db:
            db.execute("ATTACH DATABASE ? AS old", (DB.as_uri() + "?mode=ro",))
            for table, columns in (("sources", "edition,archive,sha256"),
                                   ("books", "edition,code,usfm,name"),
                                   ("verses", "rowid,edition,code,ch,first,last,text"),
                                   ("word_examples", "term,verse_id"), ("word_keys", "term,docs,lift")):
                with self.subTest(table=table):
                    self.assertIsNone(db.execute(
                        f"SELECT {columns} FROM old.{table} EXCEPT SELECT {columns} FROM main.{table}").fetchone())
            self.assertEqual(dict(db.execute("""SELECT testament,count(*) FROM main.books
                WHERE edition='engwebp' GROUP BY testament""")), {"OT": 39, "NT": 27})
            self.assertEqual(db.execute("""SELECT count(*) FROM word_concordance_fts w
                JOIN verses v ON v.rowid=w.rowid AND w.edition=v.edition""").fetchone()[0], 31098)
            ref = db.execute("SELECT code,ch,last FROM main.verses WHERE first<last LIMIT 1").fetchone()
        span, = canon.verses(*ref, edition="cmn-cu89s", db_path=self.path)
        self.assertLess(span["first"], span["last"])
        rows = canon.verses("joh", 3, 16, db_path=self.path)
        self.assertEqual([r["edition"] for r in rows], ["cmn-cu89s", "engwebp"])

    def test_tsk_provenance_and_indexed_queries(self):
        self.assertEqual(self.stats["tsk_crossrefs"], 63663)
        with closing(canon.connect(self.path)) as db:
            source = db.execute("SELECT * FROM sources WHERE archive=?", (builder.TSK.name,)).fetchone()
            self.assertEqual(source["sha256"], sha(builder.TSK))
            self.assertEqual(source["license"], "CC BY 4.0")
            for predicate, idx in (("src_code='GEN' AND src_ch=1 AND src_v=1", "tsk_source"),
                                   ("anchor_norm='beginning'", "tsk_anchor")):
                plan = db.execute("EXPLAIN QUERY PLAN SELECT * FROM tsk_crossrefs WHERE " + predicate)
                self.assertIn(idx, plan.fetchone()["detail"])
        first = canon.crossrefs("GEN", 1, 1, db_path=self.path)[0]
        self.assertEqual(first["anchor_en"], "beginning")
        self.assertIn("John 1:1-3", first["target_refs"])
        self.assertIn(first, canon.by_anchor("BEGINNING", db_path=self.path))
        self.assertTrue(canon.by_anchor("978", db_path=self.path))

    def test_names_and_rejection_of_unattested_pairs(self):
        with builder.NAMES.open(encoding="utf-8-sig", newline="") as f:
            names = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual(self.stats["proper_names_canon"], len(names))
        self.assertGreaterEqual(len(names), 800)
        syria, = canon.proper_names("Syria", db_path=self.path)
        self.assertIn("MAT.4.24", json.loads(syria["alt_refs_json"])["叙利亚"])
        for en, zh in (("Philistines", "非利士人"), ("Goshen", "歌珊"), ("Red Sea", "红海")):
            found = canon.proper_names(en, db_path=self.path)
            self.assertIn(zh, [row["zh_cuv"] for row in found])
            self.assertIn(en, [row["en_canonical"] for row in canon.proper_names(zh, db_path=self.path)])
        # Re-run the same admission check on a changed name without touching
        # either real DB. The first and every additional reference are checked.
        with closing(sqlite3.connect(":memory:")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE verses(edition,code,ch,first,last,text)")
            db.executemany("INSERT INTO verses VALUES(?,?,?,?,?,?)", [
                ("engwebp", "GEN", 1, 1, 1, "Example"), ("cmn-cu89s", "GEN", 1, 1, 1, "例子"),
                ("engwebp", "GEN", 1, 2, 2, "Example"), ("cmn-cu89s", "GEN", 1, 2, 2, "不同的词")])
            data = io.StringIO()
            writer = csv.writer(data, delimiter="\t")
            writer.writerow(builder.NAME_COLUMNS)
            writer.writerow(("a", "Example", "[]", "例子", "[]", "人名", "GEN.1.1",
                             2, "", "fixture", '["GEN.1.1","GEN.1.2"]', "fixture", 2, "{}"))
            with self.assertRaisesRegex(ValueError, "GEN.1.2"):
                builder._insert_names(db, data.getvalue().encode("utf-8"))

    def test_failed_import_leaves_old_file_and_unrelated_db_untouched(self):
        before = sha(self.path)
        source = self.folder / "bad.json"
        source.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            builder.build_canon(self.path, kjv=source, kjv_sha256={source.name: "0"*64})
        self.assertEqual(sha(self.path), before)
        with self.assertRaises(ValueError):
            builder.build_canon(DB)
        unrelated = self.folder / "other.db"
        with closing(sqlite3.connect(unrelated)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE unrelated(id INTEGER)")
        before = sha(unrelated)
        with self.assertRaisesRegex(ValueError, "non-canon"):
            builder.build_canon(unrelated)
        self.assertEqual(sha(unrelated), before)

    def test_cli_kjv_full_synthetic_canon(self):
        # Synthetic text, real versification. No third-party packages or downloads.
        with closing(canon.connect(self.path)) as db:
            limits = _chapter_limits(db)
            books = dict(db.execute("SELECT code,name FROM books WHERE edition='engwebp'"))
        self.assertEqual(sum(limits.values()), 31102)
        data = {"books": [{"name": name, "chapters": [
            {"chapter": ch, "verses": [{"verse": v, "text": "Thou walkest."} for v in range(1, n+1)]}
            for (book, ch), n in limits.items() if book == code]}
            for code, name in books.items()]}
        source = self.folder / "KJV.json"
        source.write_text(json.dumps(data), encoding="utf-8")
        out = self.folder / "triple.sqlite3"
        result = subprocess.run([sys.executable, "-B", "-m", "maintenance.build_canon",
                                 "--kjv", str(source), "--kjv-sha256", f"{source.name}={sha(source)}",
                                 "--out", str(out)], cwd=ROOT, capture_output=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["books"], 198)
        with closing(canon.connect(out)) as db:
            self.assertEqual(db.execute("SELECT sha256 FROM sources WHERE edition='engkjv'").fetchone()[0],
                             sha(source))
            for table in ("quotes_fts", "word_concordance_fts"):
                self.assertEqual(db.execute(f"""SELECT count(*) FROM {table} WHERE edition='engkjv'
                    AND text_norm MATCH 'walk'""").fetchone()[0], 31102)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertIsNone(db.execute("PRAGMA foreign_key_check").fetchone())
