"""Full-data crosschecks against the untouched v1 database and approved seeds."""
from collections import Counter, defaultdict
from contextlib import closing
import csv
import json
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from kb import DB, ROOT
from kb.term_store import all_terms
from maintenance.build_knowledge import ANCIENT, SEEDS, build, check, normalized
from maintenance.migrate_v1_to_v2 import (V2, LEGACY_SHA, IDIOMS, DECISIONS, SAMPLES, SYNTAX,
                                         digest, legacy, migrate)


def rows(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


class KnowledgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        parent = Path(r"D:\AntigravityTemp\translation-kb-v2")
        parent.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(dir=parent, prefix="test_knowledge_")
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        cls.path = cls.folder / "v2.sqlite3"
        cls.stats = build(cls.path)
        cls.db = sqlite3.connect(cls.path.as_uri() + "?mode=ro", uri=True)
        cls.addClassCleanup(cls.db.close)

    def test_migration_is_reproducible(self):
        target = self.folder / "export"
        stats = migrate(target)
        self.assertEqual((stats["idiom"], stats["word_senses"], stats["terms"],
                          stats["allusion"], stats["echo_guard"]), (354, 108, 17, 3, 1))
        self.assertGreaterEqual(stats["word_senses_merged"], 39)
        self.assertEqual(stats["entries"], self.stats["lexicon_entry"] - len(rows(V2 / ANCIENT)))
        for filename in (IDIOMS, DECISIONS, SAMPLES, SYNTAX):
            self.assertEqual((target / filename).read_bytes(), (V2 / filename).read_bytes())
        self.assertEqual(stats, migrate(target, check=True))
        (target / SYNTAX).write_text("changed", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "differs"):
            migrate(target, check=True)
        self.assertEqual(digest(DB), LEGACY_SHA)

    def test_all_legacy_evidence_and_boundaries(self):
        db = self.db
        terms = {}
        sources = {}
        for key, zh, variants, note, boundary, refs in db.execute(
                "SELECT id,preferred_zh,variants_json,note,boundary,sources_json FROM lexicon_entry"):
            terms[key] = ({zh, *json.loads(variants)}, note, boundary)
            for source in json.loads(refs):
                if source.startswith("ancient-glossary/"):
                    continue
                self.assertNotIn(source, sources)
                sources[source] = key
        patterns, contexts, verses = defaultdict(set), defaultdict(set), defaultdict(set)
        for key, phrase in db.execute("SELECT entry_id,norm_phrase FROM lexicon_trigger"):
            patterns[key].add(phrase)
        for key, kind, phrase, mode in db.execute("SELECT * FROM lexicon_context"):
            contexts[key, kind].add(("~" if mode == "adjacent" else "") + phrase)
        for key, ref in db.execute("SELECT entry_id,ref_key FROM lexicon_ref WHERE ref_type='scripture'"):
            verses[key].add(ref)
        with legacy() as old:
            for t in all_terms(old):
                with self.subTest(term=t.id):
                    self.assertEqual(sources["idiom:" + t.id], t.id)
                    forms, note, _ = terms[t.id]
                    self.assertLessEqual({t.preferred, *t.variants}, forms)
                    self.assertIn(t.note, note)
                    self.assertLessEqual(set(t.refs), verses[t.id])
                    self.assertLessEqual(set(map(normalized, t.triggers)), patterns[t.id])
                    self.assertLessEqual(set(t.cues), contexts[t.id, "cue"])
                    self.assertLessEqual(set(t.exclude), contexts[t.id, "exclude"])
            for n, code, ch, v, en, zh, variants, cues, exclude, usage in old.execute(
                    "SELECT rowid,* FROM word_senses"):
                key = sources[f"word_senses:sense-{n:03}"]
                self.assertIn(f"{code}.{ch}.{v}", verses[key])
                self.assertIn(zh, terms[key][0])
                self.assertIn(usage, terms[key][2])
                for phrase in (en, *variants.split(";")):
                    if phrase:
                        self.assertIn(normalized(phrase), patterns[key])
                for field, kind in ((cues, "cue"), (exclude, "exclude")):
                    self.assertLessEqual(set(field.split(";")) - {""}, contexts[key, kind])
            for n, en, zh, code, ch, v in old.execute(
                    "SELECT rowid,en,zh,code,ch,v FROM terms WHERE kind='搭配'"):
                key = sources[f"terms:phrase-{n:03}"]
                self.assertIn(zh, terms[key][0])
                self.assertIn(f"{code}.{ch}.{v}", verses[key])
                self.assertIn(normalized(en), patterns[key])
        self.assertEqual(Counter(k.partition(":")[0] for k in sources),
                         dict(idiom=354, word_senses=108, terms=17, allusion=3, echo_guard=1))
        self.assertIn("glory poured out on all flesh", patterns[sources["allusion:allusion-001"]])
        self.assertIn("各国各方之民", terms[sources["echo_guard:echo-001"]][0])

    def test_trigger_conflicts_and_scope(self):
        db = self.db
        seen = set()
        constraints = defaultdict(list)
        for key, kind, phrase, mode in db.execute("SELECT * FROM lexicon_context ORDER BY 1,2,3,4"):
            constraints[key].append((kind, phrase, mode))
        for key, profile, norm, sensitive in db.execute("""SELECT e.id,e.profile_scope,t.norm_phrase,t.case_sensitive
                    FROM lexicon_entry e JOIN lexicon_trigger t ON e.id=t.entry_id"""):
            identity = (profile, norm, sensitive, tuple(constraints[key]))
            self.assertNotIn(identity, seen)
            seen.add(identity)
        self.assertEqual(len(seen), self.stats["lexicon_trigger"])
        self.assertEqual(db.execute("""SELECT count(DISTINCT entry_id) FROM lexicon_trigger
                                       WHERE norm_phrase='armor'""").fetchone()[0], 2)
        self.assertEqual(db.execute("""SELECT preferred_zh FROM lexicon_entry JOIN lexicon_trigger
              ON id=entry_id WHERE norm_phrase='no condemnation'""").fetchone()[0], "不定罪")
        self.assertEqual(db.execute("""SELECT count(*) FROM lexicon_entry WHERE profile_scope='ancient_lit'"""
                                    ).fetchone()[0], len(rows(V2 / ANCIENT)))

    def test_decisions_syntax_exemplars_and_usage(self):
        db = self.db
        self.assertEqual(self.stats["editorial_decisions"], 32)
        self.assertEqual(len(rows(V2 / SEEDS)), 24)
        self.assertEqual(self.stats["style_exemplars"], 29)
        self.assertEqual(dict(db.execute("SELECT profile_id,count(*) FROM style_exemplars GROUP BY profile_id")),
                         {"prophetic": 17, "ancient_lit": 4, "sermon": 4, "theology": 4})
        self.assertEqual(self.stats["syntax_transfer_rules"], 12)
        self.assertEqual(self.stats["profiles"], 4)
        self.assertEqual(self.stats["qa_patterns"], 3)
        for guide, in db.execute("SELECT guide_path FROM profiles"):
            self.assertTrue((ROOT / guide).is_file())
        for seed in rows(V2 / SEEDS):
            self.assertEqual(db.execute("SELECT * FROM style_exemplars WHERE id=?", (seed["id"],)).fetchone(),
                             tuple(seed.values()))
        with legacy() as old:
            for n, book, label, pattern, advice, scope, origin in old.execute("SELECT * FROM rules"):
                if re.fullmatch(r"第030篇第[1-5]段", label):
                    self.assertIsNone(db.execute("SELECT id FROM editorial_decisions WHERE label=?", (label,)).fetchone())
                    en, zh = db.execute("""SELECT source_en,target_zh FROM style_exemplars
                        WHERE approved_by=?""", (origin,)).fetchone()
                    self.assertRegex(en.casefold(), pattern)
                    self.assertEqual(zh, advice)
                else:
                    self.assertEqual(db.execute("""SELECT label,pattern_en,locked_zh,rationale,origin
                        FROM editorial_decisions WHERE id=?""", (f"rule-{n:03}",)).fetchone(),
                                     (label, pattern, advice, scope, origin))
            self.assertEqual(db.execute("""SELECT id,name,layer,regex_en,transfer_principle,boundary
                            FROM syntax_transfer_rules ORDER BY id""").fetchall(),
                             old.execute("SELECT * FROM syntax_patterns ORDER BY position").fetchall())
            self.assertEqual(db.execute("""SELECT book_id,entry_id,form_zh,count_paragraphs
                            FROM usage_stats ORDER BY 1,2,3""").fetchall(),
                             old.execute("""SELECT book,term_id,form,count(*) FROM usage_example
                                         GROUP BY book,term_id,form ORDER BY 1,2,3""").fetchall())
        self.assertEqual(db.execute("""SELECT scope_type,book_id,chapter_ref FROM editorial_decisions
                          WHERE label='fertilizers'""").fetchone(), ("chapter", "dydi", "401"))
        self.assertEqual(db.execute("""SELECT scope_type,book_id,profile_scope FROM editorial_decisions
                          WHERE label='MY Girl'""").fetchone(), ("book", "dydi", "prophetic"))

    def test_rebuild_and_check_all_rows(self):
        new = self.folder / "replica.db"
        self.assertEqual(build(new), self.stats)
        self.assertEqual(digest(new), digest(self.path))
        self.assertEqual(check(new), self.stats)
        with closing(sqlite3.connect(new)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())
            meta = dict(db.execute("SELECT * FROM kb_meta"))
            self.assertEqual(meta["schema_version"], "v2.0")
            self.assertEqual(meta["sha256:sources/" + IDIOMS], digest(V2 / IDIOMS))
            self.assertEqual(meta["sha256:bible-style.sqlite3"], LEGACY_SHA)
            db.execute("UPDATE lexicon_entry SET note='corrupted' WHERE id='armor'")
        with self.assertRaisesRegex(ValueError, "lexicon_entry"):
            check(new)

    def test_bad_sources_and_foreign_databases(self):
        src = self.folder / "invalid-sources"
        for part in ("guides", "exemplars", "decisions"):
            shutil.copytree(V2 / part, src / part)
        (src / "lexicon").mkdir()
        for filename in (IDIOMS, ANCIENT, SYNTAX):
            shutil.copyfile(V2 / filename, src / filename)
        new = self.folder / "preserved.db"
        shutil.copyfile(self.path, new)
        before = digest(new)
        source = src / IDIOMS
        source.write_text(source.read_text(encoding="utf-8").replace("EPH.6.11", "EPH.999.11", 1), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "attestation"):
            build(new, sources=src)
        self.assertEqual(digest(new), before)
        with self.assertRaisesRegex(ValueError, "read-only"):
            build(DB)
        unrelated = self.folder / "foreign.db"
        with closing(sqlite3.connect(unrelated)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE user_data(a)")
        with self.assertRaisesRegex(ValueError, "unrelated"):
            build(unrelated)
