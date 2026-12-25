"""Test the release checks directly, never recursively discover this module."""
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from maintenance import validate_v2 as health


class ValidationTests(unittest.TestCase):
    def setUp(self):
        health.SCRATCH.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(prefix="test_health_", dir=health.SCRATCH)
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_release_checks(self):
        self.assertEqual(health.check_legacy()["sha256"], health.LEGACY_SHA)
        canon = health.check_canon()
        self.assertGreaterEqual(canon["proper_names"], 1000)
        self.assertGreater(canon["crossrefs"], 60000)
        self.assertEqual(canon["books"]["engwebp"], 66)
        self.assertEqual(canon["books"]["cmn-cu89s"], 66)
        self.assertGreaterEqual(canon["fts_rows"], 31098)
        rules = health.check_knowledge()
        self.assertEqual(rules["translation_memory"], 0)
        self.assertEqual(rules["style_exemplars"], 29)
        settings = health.check_config()
        self.assertEqual(settings["guides"], 5)
        self.assertEqual(settings["routes"], 4)

    def test_digest_mismatch_and_missing_database(self):
        path = self.folder / "other.db"
        with self.assertRaises(sqlite3.OperationalError):
            health.check_canon(path)
        self.assertFalse(path.exists())
        path.write_bytes(b"unexpected")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            health.check_legacy(path)
        self.assertEqual(path.read_bytes(), b"unexpected")

    def test_wrong_fts_contents_with_correct_row_count(self):
        with closing(sqlite3.connect(":memory:")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE verses(edition,text)")
            db.execute("CREATE VIRTUAL TABLE quotes_fts USING fts5(edition UNINDEXED,text,text_norm)")
            db.execute("CREATE VIRTUAL TABLE word_concordance_fts USING fts5(edition UNINDEXED,text_norm)")
            db.execute("INSERT INTO verses VALUES('engwebp','Thou')")
            db.execute("INSERT INTO quotes_fts VALUES('engwebp','Thou','you')")
            db.execute("INSERT INTO word_concordance_fts VALUES('engwebp','incorrect')")
            with self.assertRaisesRegex(ValueError, "FTS5"):
                health._check_fts(db)
            db.execute("UPDATE quotes_fts SET text_norm='incorrect'")
            with self.assertRaisesRegex(ValueError, "FTS5"):
                health._check_fts(db)

    def test_rule_database_must_match_sources(self):
        path = self.folder / "rules.sqlite3"
        shutil.copyfile(health.build_knowledge.TARGET, path)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE kb_meta SET value='stale' WHERE key='build_sha256'")
        with self.assertRaisesRegex(ValueError, "kb_meta"):
            health.check_knowledge(path)

    def test_reject_broken_configuration_and_guide_without_echoing_secrets(self):
        folder = self.folder / "config"
        folder.mkdir()
        for name in ("models.example.toml", "routing.example.toml"):
            shutil.copyfile(health.config.CONFIG / name, folder / name)
        shutil.copytree(health.config.CONFIG / "profiles", folder / "profiles")
        guides = self.folder / "guides"
        shutil.copytree(health.GUIDES, guides)
        self.assertEqual(health.check_config(folder, guides)["guides"], 5)
        guide = guides / "sermon-addon.md"
        original = guide.read_text(encoding="utf-8")
        for example in ("sk-synthetic", "Authorization: Bearer synthetic", "API_KEY=synthetic"):
            with self.subTest(example=example):
                guide.write_text(original + "\n" + example, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "凭据") as failure:
                    health.check_config(folder, guides)
                self.assertNotIn("synthetic", str(failure.exception))
        guide.write_text("", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "正文"):
            health.check_config(folder, guides)
        guide.write_text(original, encoding="utf-8")
        template = folder / "routing.example.toml"
        template.write_text(template.read_text(encoding="utf-8").replace(
            "deepseek_v4_pro", "unknown_model"), encoding="utf-8")
        with self.assertRaises(ValueError):
            health.check_config(folder, guides)

    def test_test_runner_does_not_accept_empty_discovery(self):
        self.assertFalse(health._suite_result(unittest.TestSuite())["ok"])
        cases = unittest.TestSuite([unittest.FunctionTestCase(lambda: self.assertEqual(2 + 2, 4))])
        result = health._suite_result(cases)
        self.assertEqual((result["ok"], result["ran"], result["skipped"]), (True, 1, 0))

    def test_cross_platform_scratch_lf_and_relative_uris(self):
        import os
        from kb import ROOT, SOURCES, canon, lexicon, scratch_dir

        self.assertTrue(scratch_dir().is_absolute())
        for name in ("rules.sql", "scripture-terms.txt"):
            self.assertNotIn(b"\r\n", (SOURCES / name).read_bytes(), name)
        old_cwd = Path.cwd()
        try:
            os.chdir(ROOT)
            with canon.connect(Path("data/scripture-canon.sqlite3")) as db:
                self.assertEqual(db.execute("SELECT 1").fetchone()[0], 1)
            hits = lexicon.scan_text("Goshen", canon_db=Path("data/scripture-canon.sqlite3"),
                                     kb_db=Path("data/knowledge-rules.sqlite3"))
            self.assertTrue(hits["hard_locks"])
        finally:
            os.chdir(old_cwd)
