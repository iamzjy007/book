"""Acceptance checks for the delivered, independently built v2 databases."""
from contextlib import closing
from pathlib import Path
import sqlite3
from statistics import median
from time import perf_counter
import unittest

from kb import ROOT
from kb.lexicon import Automaton, scan_text
from lookup import chapter


def hits(text, **kwargs):
    return [hit for group in scan_text(text, **kwargs).values() for hit in group]


def translations(text, **kwargs):
    return {hit["preferred_zh"] for hit in hits(text, **kwargs)}


class LexiconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT.parent / "Daily_Words_The_Lords_Glory_with_Lori.txt"
        cls.lori = chapter(path.read_text(encoding="utf-8-sig"), 133)

    def test_failure_link_and_suffix_outputs(self):
        machine = Automaton()
        for i, words in enumerate(("a b c", "b c", "c", "b c d")):
            machine.add(words.split(), i)
        machine.compile()
        self.assertEqual(list(machine.find("a b c d".split())),
                         [(0, 3, 0), (1, 3, 1), (2, 3, 2), (1, 4, 3)])

    def test_whole_word_case_and_references(self):
        for short, long in (("Ham", "Haman"), ("Dan", "Daniel"), ("Sin", "Sinai"),
                            ("Eli", "Elijah"), ("Gad", "Gadarene")):
            with self.subTest(name=short):
                self.assertNotIn(short, [h["fragment"] for h in hits(long)])
        self.assertTrue({"含", "但", "以利", "迦得"} <= translations("Ham, Dan, Eli, Gad."))
        self.assertFalse({"马可", "约伯", "但"} & translations("mark the job for dan."))
        self.assertFalse({"约翰", "马可", "约伯"} & translations(
            "Mark 6:7 AMPC\nJohn 3:16 NKJV\n\nMark my words. Job loss."))
        self.assertIn("马可", translations("Mark visited us.\nMark 6:7 AMPC"))
        self.assertFalse(scan_text("Noah Harari")["hard_locks"])
        self.assertTrue(scan_text("Noah")["hard_locks"])

    def test_required_coverage_and_hebron_ambiguity(self):
        expected = {
            "Philistines": "非利士人", "Ephraim": "以法莲", "Manasseh": "玛拿西", "Gilead": "基列",
            "Ammon": "亚扪", "Baal": "巴力", "Pharisees": "法利赛人", "Sadducees": "撒都该人",
            "Chaldeans": "迦勒底人", "Syria": "亚兰", "Sheol": "阴间", "Goshen": "歌珊",
            "Nephilim": "伟人", "Red Sea": "红海", "LORD of Hosts": "万军之耶和华",
            "land of milk and honey": "流奶与蜜之地", "Lord of hosts": "万军之耶和华",
            "LORD of host": "万军之耶和华", "Yahweh of Armies": "万军之耶和华",
        }
        for en, zh in expected.items():
            with self.subTest(en=en):
                result, = hits(en)
                self.assertEqual((result["fragment"], result["preferred_zh"]), (en, zh))
                self.assertTrue(result["refs"])
        heb, = hits("Hebron")
        self.assertEqual(heb["preferred_zh"], "希伯伦")
        self.assertIn("希伯仑", heb["variants_zh"])
        self.assertIn("地名", heb["boundary"])
        self.assertEqual(heb["constraint_level"], "CONTEXT_CHOICE")
        self.assertGreaterEqual(len(scan_text(", ".join(list(expected)[:12]))["hard_locks"]), 12)

    def test_lori_133_offsets_aliases_and_packet(self):
        result = hits(self.lori, book="lori")
        blocks = self.lori.split("\n\n")
        for hit in result:
            block = blocks[hit["paragraph"]-1]
            self.assertEqual(block[hit["start"]:hit["end"]], hit["fragment"])
            self.assertTrue(hit["refs"] or hit["sources"])
        pairs = {(h["fragment"], h["preferred_zh"]) for h in result}
        self.assertTrue({("nephilim", "伟人"), ("Goshen", "歌珊"), ("Red Sea", "红海"),
                         ("LORD of HOST", "万军之耶和华"), ("land of milk and honey", "流奶与蜜之地")} <= pairs)
        self.assertNotIn("Mark", {en for en, zh in pairs})
        packet = (ROOT / "examples/lori-133.md").read_text(encoding="utf-8")
        self.assertEqual(result, hits(packet, book="lori"))

    def test_reviewed_names_and_chapter_override(self):
        name, = scan_text("nephilim")["context_choices"]
        self.assertEqual((name["preferred_zh"], name["variants_zh"]), ("伟人", ["拿非利人"]))
        self.assertIn("依体裁与全书惯例统一", name["boundary"])
        people, = scan_text("Ammonites")["hard_locks"]
        self.assertEqual((people["preferred_zh"], people["variants_zh"]), ("亚扪人", ["亚扪"]))
        arius, = scan_text("Arius", profile="ancient_lit")["context_choices"]
        self.assertEqual((arius["preferred_zh"], arius["variants_zh"]), ("亚流", ["阿利乌", "阿里乌斯"]))
        for term in ("4 世纪", "斯巴达王"):
            self.assertIn(term, arius["boundary"])
        self.assertTrue(hits("fertilizers", book="dydi", chapter="401"))
        self.assertFalse(hits("fertilizers", book="dydi", chapter="402"))

    def test_longest_context_and_same_book_evidence(self):
        self.assertEqual(translations("Put on the ARMOR OF LIGHT."), {"光明的兵器"})
        self.assertIn("全副军装", translations("The whole armor of God."))
        self.assertNotIn("军装", translations("The knight wore my armor."))
        self.assertNotIn("军装", translations("A column of armored vehicles arrived."))
        hit, = scan_text("Wear My armor.", book="lori")["context_choices"]
        self.assertEqual(hit["preferred_zh"], "军装")
        self.assertTrue(hit["book_usage"])
        self.assertNotIn("军装", {h["preferred_zh"] for h in scan_text("Wear my armor.")["context_choices"]})
        nearby = scan_text("Your faith holds. Wear armor.")["context_choices"]
        self.assertIn("军装", [h["preferred_zh"] for h in nearby])
        distant = scan_text("Your faith holds.\n\nWear armor.")["context_choices"]
        self.assertNotIn("军装", [h["preferred_zh"] for h in distant])

    def test_profile_and_chapter_isolation(self):
        passage = "Mattathias, Antiochus, Artaxerxes, proconsul, episcopus. MY Girl. In Crowd."
        ancient = hits(passage, profile="ancient_lit", book="dydi")
        locked = {h["preferred_zh"] for h in ancient if h["constraint_level"] == "HARD_LOCK"}
        self.assertTrue({"马他提亚", "安提阿古", "亚达薛西", "行省总督", "主教"} <= locked)
        self.assertFalse(any(h["category"] == "decision" for h in ancient))
        prophetic = hits(passage, book="dydi")
        self.assertEqual({h["fragment"] for h in prophetic if h["category"] == "decision"},
                         {"MY Girl", "In Crowd"})
        self.assertNotIn("行省总督", {h["preferred_zh"] for h in prophetic})
        self.assertFalse(any(h["category"] == "decision" for h in hits(passage, book="lori")))
        for ch, expected in (("401", True), ("402", False)):
            data = hits(f"# Chapter {ch} · Test\n\nfertilizers", book="dydi")
            self.assertEqual(any(h["category"] == "decision" for h in data), expected)
        for en in ("dominus", "martyr", "presbyter", "disciplina", "religio", "διαθήκη"):
            self.assertTrue(scan_text(en, profile="ancient_lit")["context_choices"], en)

    def test_every_canonical_spelling_and_ancient_trigger_is_reachable(self):
        # Include dotted initials, final sigma and Greek letters with combining accents.
        for filename, profile, query in (
            ("scripture-canon", "prophetic", "SELECT en_canonical,entity_id FROM proper_names_canon"),
            ("knowledge-rules", "ancient_lit", """SELECT t.phrase,t.entry_id FROM lexicon_trigger t
                JOIN lexicon_entry e ON e.id=t.entry_id WHERE e.profile_scope='ancient_lit'"""),
        ):
            path = ROOT / "data" / (filename + ".sqlite3")
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                rows = db.execute(query).fetchall()
            self.assertGreaterEqual(len(rows), 1000)
            for phrase, key in rows:
                with self.subTest(phrase=phrase):
                    self.assertIn(key, {item["entry_id"] for item in hits(phrase, profile=profile)})

    def test_weights_and_isolated_cache(self):
        def weights(profile):
            return {h["fragment"]: h["weight"] for h in hits("Noah, Paul.", profile=profile)}
        self.assertGreater(weights("prophetic")["Paul"], weights("prophetic")["Noah"])
        self.assertEqual(weights("ancient_lit"), {"Paul": 1.0, "Noah": 1.0})
        hit, = hits("Paul")
        hit["refs"].clear()
        self.assertTrue(hits("Paul")[0]["refs"])
        with self.assertRaises(ValueError):
            scan_text("Paul", profile="invalid")
        with self.assertRaises(FileNotFoundError):
            scan_text("Paul", canon_db=Path("no-such-canon.db"))

    def test_warm_scan_latency(self):
        scan_text(self.lori, book="lori")
        times = []
        for _ in range(15):
            start = perf_counter()
            scan_text(self.lori, book="lori")
            times.append(1000 * (perf_counter() - start))
        self.assertLess(median(times), 50)
