from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from kb import DB
from kb.morphology import normalize_text
from maintenance.import_kjv import import_kjv


def pins(*files):
    return {file.name: hashlib.sha256(file.read_bytes()).hexdigest() for file in files}


class TestKJVImport(unittest.TestCase):
    def setUp(self):
        root = Path(r"D:\AntigravityTemp\translation-kb-v2")
        root.mkdir(parents=True, exist_ok=True)
        temp = TemporaryDirectory(dir=root, prefix="test_kjv_")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.target = self.folder / "三底本.sqlite3"
        self.source = self.folder / "KJV.json"
        self.corpus = {"books": [
            {"name": name, "chapters": [{"chapter": 1, "verses": [{"verse": 1, "text": text}]}]}
            for name, text in (("I John", "Thou knowest thy armour."),
                               ("II John", "Thou walkest."),
                               ("III John", "He walketh."),
                               ("Revelation of John", "Thy lovingkindness."))]}
        self.write_fixture()

    def write_fixture(self):
        self.source.write_text(json.dumps(self.corpus), encoding="utf-8-sig")
        self.expected = pins(self.source)

    def load(self):
        return import_kjv(self.source, self.target, expected_sha256=self.expected, allow_partial=True)

    def seed(self):
        with closing(sqlite3.connect(self.target)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE verses(edition,code,ch,first,last,text,
                          PRIMARY KEY(edition,code,ch,first))""")
            db.executemany("INSERT INTO verses VALUES (?,?,1,1,1,?)", [
                ("engwebp", "1JO", "You know your armor."), ("cmn-cu89s", "1JO", "你知道你的军装。"),
                ("engwebp", "2JO", "You walk."), ("cmn-cu89s", "2JO", "你行走。")])

    def test_two_indexes_three_editions(self):
        self.seed()
        self.assertEqual(self.load(), 4)
        with closing(sqlite3.connect(self.target)) as db:
            self.assertEqual(db.execute("""SELECT code,usfm FROM books ORDER BY code""").fetchall(),
                             [("1JO", "1JN"), ("2JO", "2JN"), ("3JO", "3JN"), ("REV", "REV")])
            self.assertEqual(db.execute("""SELECT edition,archive,sha256,license FROM sources
                                           WHERE imported_at IS NOT NULL""").fetchall(),
                             [("engkjv", "KJV.json", self.expected["KJV.json"], "Public Domain")])
            query = '"' + normalize_text("Thou knowest thy armour") + '"'
            for table in ("quotes_fts", "word_concordance_fts"):
                rows = db.execute(f"""SELECT e.edition,z.text FROM {table} f
                    JOIN verses e ON e.rowid=f.rowid AND e.edition=f.edition
                    JOIN verses z ON z.code=e.code AND z.ch=e.ch AND e.first BETWEEN z.first AND z.last
                    WHERE z.edition='cmn-cu89s' AND f.text_norm MATCH ? ORDER BY e.edition""", (query,))
                self.assertEqual(rows.fetchall(), [("engkjv", "你知道你的军装。"), ("engwebp", "你知道你的军装。")])
            self.assertEqual(db.execute("SELECT text FROM quotes_fts WHERE text MATCH 'walketh'").fetchall(),
                             [("He walketh.",)])
        with self.assertRaisesRegex(ValueError, "already contains"):
            self.load()

    def archives(self, ref="1-2"):
        vpl = self.folder / "engkjv_vpl.zip"
        usfm = self.folder / "engkjv_usfm.zip"
        with ZipFile(vpl, "w") as archive:
            archive.writestr("engkjv_vpl.txt", "GEN 1:1 He saith.\nJOH 1:1 He cometh.\n".encode("utf-8-sig"))
        with ZipFile(usfm, "w") as archive:
            archive.writestr("44-JHN.usfm", f"\\id JHN\n\\h John\n\\c 1\n\\v {ref} He cometh.")
            archive.writestr("02-GEN.usfm", "\\id GEN\n\\h Genesis\n\\c 1\n\\v 1 He saith.")
        return pins(vpl, usfm)

    def test_ebible_identifiers_ranges_and_pins(self):
        folder = self.folder / "archives"
        folder.mkdir()
        self.folder = folder
        expected = self.archives()
        self.assertEqual(import_kjv(folder, self.target, expected_sha256=expected, allow_partial=True), 2)
        with closing(sqlite3.connect(self.target)) as db:
            self.assertEqual(dict(db.execute("SELECT archive,sha256 FROM sources")), expected)
            self.assertEqual(db.execute("""SELECT code,first,last,text_norm FROM verses v
                JOIN quotes_fts f ON f.rowid=v.rowid ORDER BY code""").fetchall(),
                [("GEN", 1, 1, "he say"), ("JOH", 1, 2, "he come")])

    def test_unmatched_zip_verse(self):
        with self.assertRaisesRegex(ValueError, "matching VPL"):
            import_kjv(self.folder / "engkjv_vpl.zip", self.target,
                       expected_sha256=self.archives("3"), allow_partial=True)
        self.assertFalse(self.target.exists())

    def test_full_canon_requires_correct_last_verse_of_every_chapter(self):
        # One synthetic USFM bridge per chapter, using WEB coordinates except
        # the two chapter ends that differ in the local KJV witness.
        with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
            refs = db.execute("""SELECT code,usfm,ch,max(last) FROM verses JOIN books USING(edition,code)
                                 WHERE edition='engwebp' GROUP BY code,ch ORDER BY code,ch""").fetchall()
        self.assertEqual(len(refs), 1189)
        vpl, usfm = self.folder / "engkjv_vpl.zip", self.folder / "engkjv_usfm.zip"
        with ZipFile(vpl, "w") as archive:
            archive.writestr("engkjv_vpl.txt", "".join(f"{code} {ch}:1 Text\n" for code, _, ch, _ in refs))
        for final in (22, 24, 23):
            limits = {("ROM", 14): final, ("ROM", 16): 27}
            books = {}
            for code, identifier, ch, end in refs:
                limit = limits.get((code, ch), end)
                books.setdefault(identifier, []).append(f"\\c {ch}\n\\v 1-{limit} Text\n")
            with ZipFile(usfm, "w") as archive:
                for identifier, rows in books.items():
                    archive.writestr(f"{identifier}.usfm", f"\\id {identifier}\n" + "".join(rows))
            if final == 23:
                self.assertEqual(import_kjv(vpl, self.target, expected_sha256=pins(vpl, usfm)), 1189)
            else:
                with self.assertRaisesRegex(ValueError, "KJV boundary.*ROM"):
                    import_kjv(vpl, self.target, expected_sha256=pins(vpl, usfm))
                self.assertFalse(self.target.exists())

    def test_reject_corrupt_unpinned_or_incomplete_sources(self):
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            import_kjv(self.source, self.target, expected_sha256=self.expected)
        self.source.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.load()
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            import_kjv(self.source, self.target, expected_sha256={})
        self.assertFalse(self.target.exists())

    def test_bad_coordinates_and_duplicates(self):
        chapter = self.corpus["books"][0]["chapters"][0]
        for invalid in (0, -1, 999, 1.5, True):
            chapter["chapter"] = invalid
            self.write_fixture()
            with self.assertRaises(ValueError):
                self.load()
        chapter["chapter"] = 1
        chapter["verses"] *= 2
        self.write_fixture()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.load()
        self.assertFalse(self.target.exists())

    def test_rollback_after_rows_inserted(self):
        self.seed()
        with closing(sqlite3.connect(self.target)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE word_concordance_fts(wrong_schema TEXT)")
        with self.assertRaisesRegex(sqlite3.OperationalError, "no column named edition"):
            self.load()
        with closing(sqlite3.connect(self.target)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM verses").fetchone(), (4,))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM verses WHERE edition='engkjv'").fetchone(), (0,))
            self.assertEqual(db.execute("""SELECT name FROM sqlite_master WHERE name IN
                                         ('sources','books','quotes_fts')""").fetchall(), [])

    def test_production_path_is_forbidden(self):
        with self.assertRaisesRegex(ValueError, "read-only"):
            import_kjv(self.source, DB, expected_sha256=self.expected, allow_partial=True)

    def test_unrelated_database_is_forbidden(self):
        with closing(sqlite3.connect(self.target)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE unrelated(id INTEGER)")
        before = pins(self.target)
        with self.assertRaisesRegex(ValueError, "independent"):
            self.load()
        self.assertEqual(before, pins(self.target))
