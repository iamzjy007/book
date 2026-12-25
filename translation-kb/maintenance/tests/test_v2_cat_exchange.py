"""Offline exchange and isolation checks against real v2 stores and temporary jobs."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from kb import DB, ROOT, pipeline
from kb.canon import CANON_DB, connect
from kb.cat_exchange import KNOWLEDGE, LANG, export_tbx, export_tmx, import_tmx
from maintenance.build_knowledge import build


def unit(en, zh, props=""):
    return (f'<tu>{props}<tuv xml:lang="en-US"><seg>{en}</seg></tuv>'
            f'<tuv xml:lang="zh-CN"><seg>{zh}</seg></tuv></tu>')


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        parent = Path(r"D:\AntigravityTemp\translation-kb-v2")
        parent.mkdir(parents=True, exist_ok=True)
        temp = TemporaryDirectory(dir=parent, prefix="test_cat_")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.tbx = self.folder / "术语.tbx"
        self.tmx = self.folder / "记忆.tmx"
        self.memory = self.folder / "独立记忆.sqlite3"
        shutil.copyfile(KNOWLEDGE, self.memory)

    def cli(self, *args, expected=0):
        proc = subprocess.run([sys.executable, "-B", str(ROOT / "cli.py"), "cat", *map(str, args)],
                              cwd=self.folder, capture_output=True, encoding="utf-8", timeout=30)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertEqual(proc.returncode, expected, proc.stderr)
        return json.loads(proc.stdout) if expected == 0 else proc.stderr

    def test_tbx_real_counts_statuses_variants_and_canon(self):
        stats = self.cli("export-tbx", "--out", self.tbx, "--include-canon-names")
        self.assertEqual(stats, dict(entries=2548, lexicon_entries=1496, canon_names=1052))
        self.assertTrue(self.tbx.read_bytes().startswith(b'<?xml version="1.0" encoding="UTF-8"?>'))
        root = ET.parse(self.tbx).getroot()
        self.assertEqual((root.tag, root.get("type"), root.get(LANG)), ("martif", "TBX-Basic", "en"))
        self.assertIsNotNone(root.find("martifHeader/fileDesc/sourceDesc/p"))
        entries = root.findall("text/body/termEntry")
        self.assertEqual(len(entries), 2548)
        self.assertEqual(len({e.get("id") for e in entries}), len(entries))
        self.assertEqual(sum(e.get("id").startswith("canon-") for e in entries), 1052)
        by_name = {}
        for e in entries:
            source, target = e.findall("langSet")
            self.assertEqual((source.get(LANG), target.get(LANG)), ("en", "zh-Hans"))
            self.assertEqual({d.get("type") for d in e.findall("descrip")},
                             {"profileScope", "constraintLevel", "note", "boundary", "sourceRef"})
            self.assertTrue(e.findtext("descrip[@type='sourceRef']"))
            zh = target.findall("tig")
            self.assertTrue(zh)
            for i, tig in enumerate(zh):
                self.assertEqual(tig.findtext("termNote[@type='administrativeStatus']"),
                                 "admittedTerm-admn-sts" if i else "preferredTerm-admn-sts")
            for en in source.findall("tig/term"):
                by_name[en.text] = e
        self.assertEqual(by_name["armour"].get("id"), by_name["armor"].get("id"))
        self.assertIn("GEN.6.4", by_name["nephilim"].findtext("descrip[@type='sourceRef']"))
        self.assertEqual(by_name["nephilim"].findtext("descrip[@type='constraintLevel']"), "CONTEXT_CHOICE")
        self.assertEqual([t.text for t in by_name["nephilim"].findall("langSet")[1].findall("tig/term")],
                         ["伟人", "拿非利人"])
        other = self.folder / "prophetic.tbx"
        self.assertEqual(export_tbx(other, profile="prophetic")["entries"], 435)
        self.assertNotIn("proconsul", other.read_text(encoding="utf-8"))
        self.assertEqual(export_tbx(self.folder / "ancient.tbx", profile="ancient_lit")["entries"], 1496)
        with self.assertRaises(ValueError):
            export_tbx(self.folder / "unknown.tbx", profile="not-a-profile")

    def test_job_split_natural_paragraphs_and_xml_escaping(self):
        job = self.folder / "test.db"
        source = "Date: 2026\n\nMark came.  John came.\n\n====\n\nFish & bread."
        pipeline.init_job(job, source, profile="sermon", book="reading", max_body_words=2)
        with self.assertRaises(ValueError):
            export_tmx(self.tmx, job_dbs=[job], allow_warnings=True)
        self.assertFalse(self.tmx.exists())
        request = pipeline.export_stage(job, "draft")
        self.assertEqual(request["seg_nos"], [2, 3, 5])
        targets = {2:"马可来了。", 3:"约翰来了。", 5:"鱼 & 饼。"}
        pipeline.import_stage(job, "draft", {"request_id": pipeline.export_stage(job, "draft")["request_id"],
                                             "segments": [dict(seg_no=k, zh=v) for k, v in targets.items()]})
        self.assertFalse(pipeline.run_gate(job)["summary"]["escalate_seg_nos"])
        pipeline.import_stage(job, "polish_patch", {"request_id": pipeline.export_stage(job, "polish_patch")["request_id"],
                                                    "patches": []})
        pipeline.run_verify(job)
        before = job.read_bytes()
        stats = self.cli("export-tmx", "--out", self.tmx, "--job", job, job)
        self.assertEqual(stats, dict(units=2, duplicates=2, conflicts=0))
        self.assertEqual(job.read_bytes(), before)
        root = ET.parse(self.tmx).getroot()
        self.assertEqual(root.attrib["version"], "1.4")
        header = root.find("header")
        self.assertEqual(header.get("creationtool"), "translation-kb-v2")
        self.assertEqual(header.get("segtype"), "paragraph")
        self.assertEqual(header.get("srclang"), "en")
        first, second = root.findall("body/tu")
        self.assertEqual([seg.text for seg in first.findall("tuv/seg")], ["Mark came.  John came.", "马可来了。约翰来了。"])
        self.assertEqual([seg.text for seg in second.findall("tuv/seg")], ["Fish & bread.", "鱼 & 饼。"])
        self.assertEqual(first.findtext("prop[@type='book_id']"), "reading")
        self.assertEqual(first.findtext("prop[@type='profile_id']"), "sermon")

    def test_needs_review_requires_explicit_export(self):
        job = self.folder / "review.db"
        pipeline.init_job(job, "He never went.", profile="prophetic")
        reply = {"segments":[dict(seg_no=1, zh="他去了。")]}
        pipeline.import_stage(job, "draft", dict(reply, request_id=pipeline.export_stage(job, "draft")["request_id"]))
        pipeline.run_gate(job)
        pipeline.import_stage(job, "high_rewrite", dict(reply, request_id=pipeline.export_stage(job, "high_rewrite")["request_id"]))
        self.assertGreater(pipeline.run_verify(job)["summary"]["critical"], 0)
        with self.assertRaises(ValueError):
            export_tmx(self.tmx, job_dbs=[job])
        self.assertEqual(export_tmx(self.tmx, job_dbs=[job], allow_warnings=True)["units"], 1)

    def test_exemplar_import_idempotence_and_memory_retention(self):
        self.assertEqual(self.cli("export-tmx", "--out", self.tmx, "--include-exemplars")["units"], 29)
        self.assertEqual(self.cli("import-tmx", self.tmx, self.memory), dict(inserted=29, skipped=0, invalid=0))
        self.assertEqual(import_tmx(self.tmx, self.memory), dict(inserted=0, skipped=29, invalid=0))
        other = self.folder / "again.tmx"
        self.assertEqual(export_tmx(other, kb_db=self.memory, include_exemplars=True),
                         dict(units=29, duplicates=29, conflicts=0))
        before = self.memory.read_bytes()
        with self.assertRaisesRegex(ValueError, "Refusing to replace a database containing translation memory"):
            build(self.memory)
        self.assertEqual(before, self.memory.read_bytes())
        with closing(connect(KNOWLEDGE)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM translation_memory").fetchone()[0], 0)

    def test_normalized_hash_invalid_units_and_first_translation_wins(self):
        self.tmx.write_text('<tmx version="1.4"><body>' +
                            unit("God’s   word", "神的话", "<prop type='source_hash'>fake</prop>") +
                            unit("god's word", "冲突") +
                            unit("God’s word", "神的道", "<prop type='profile_id'>theology</prop>") +
                            unit("Hello", " ") + unit("Hello", "错", "<prop type='profile'>bogus</prop>") +
                            unit("Hello <ph/>", "无效") +
                            '</body></tmx>', encoding="utf-8-sig")
        self.assertEqual(import_tmx(self.tmx, self.memory, default_book="manual", verified_by="reviewer"),
                         dict(inserted=2, skipped=1, invalid=3))
        digest = hashlib.sha256("prophetic\0god's word".encode("utf-8")).hexdigest()
        with closing(connect(self.memory)) as db:
            row = db.execute("""SELECT tm_id,source_hash,target_zh,book_id,verified_by FROM translation_memory
                                WHERE profile_id='prophetic'""").fetchone()
            self.assertEqual(tuple(row), ("tm-"+digest[:16], digest, "神的话", "manual", "reviewer"))

    def test_hostile_or_damaged_xml_and_protected_paths(self):
        before = self.memory.read_bytes()
        for content, encoding in (('<!DOCTYPE tmx><tmx><body/></tmx>', "utf-8"),
                                  ('<!ENTITY x SYSTEM "file:///invalid"><tmx/>', "utf-8"),
                                  ('<!DOCTYPE tmx [<!ENTITY x "boom">]><tmx><body/></tmx>', "utf-16"),
                                  ('<other><body/></other>', "utf-8"), ('<tmx><body>', "utf-8")):
            with self.subTest(content=content):
                self.tmx.write_bytes(content.encode(encoding))
                with self.assertRaises(ValueError):
                    import_tmx(self.tmx, self.memory)
        self.assertEqual(before, self.memory.read_bytes())
        self.cli("import-tmx", self.tmx, self.memory, expected=1)
        self.tmx.write_text("<tmx><body>"+unit("Hello.", "你好。")+"</body></tmx>", encoding="utf-8")
        for target in (KNOWLEDGE, DB, CANON_DB, self.folder / "missing.db"):
            with self.assertRaises(ValueError):
                import_tmx(self.tmx, target)
        self.assertFalse((self.folder / "missing.db").exists())
        empty = self.folder / "empty.db"
        empty.touch()
        with self.assertRaisesRegex(ValueError, "translation_memory"):
            import_tmx(self.tmx, empty)
        for fn in (export_tmx, export_tbx):
            with self.assertRaises(ValueError):
                fn(ROOT / "forbidden.xml")
            with self.assertRaises(FileExistsError):
                fn(self.tmx)
        self.cli("export-tmx", "--out", self.tmx, expected=1)
        self.assertIn("你好。", self.tmx.read_text(encoding="utf-8"))

    def test_alias_of_protected_store_is_blocked_before_writing(self):
        # Exercise real file identities only on an isolated pair of paths.
        alias = self.folder / "alternate.sqlite3"
        alias.hardlink_to(self.memory)
        self.tmx.write_text("<tmx><body>"+unit("Hello.", "你好。")+"</body></tmx>", encoding="utf-8")
        before = self.memory.read_bytes()
        with patch("kb.cat_exchange.KNOWLEDGE", self.memory), self.assertRaisesRegex(ValueError, "交付库"):
            import_tmx(self.tmx, alias)
        self.assertEqual(before, alias.read_bytes())

    def test_sqlite_failure_rolls_back_all_units(self):
        with closing(sqlite3.connect(self.memory)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TRIGGER reject_late BEFORE INSERT ON translation_memory
                       WHEN NEW.source_en='Late' BEGIN SELECT RAISE(ABORT,'late failure'); END""")
        self.tmx.write_text("<tmx><body>"+unit("First", "首条")+unit("Late", "末条")+"</body></tmx>",
                            encoding="utf-8")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "late failure"):
            import_tmx(self.tmx, self.memory)
        with closing(connect(self.memory)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM translation_memory").fetchone()[0], 0)
