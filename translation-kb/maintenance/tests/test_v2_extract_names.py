"""Offline evidence, normalization and reproducibility tests for the extraction step."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from maintenance.extract_canon_names import LEXICON, REVIEW, alignment, candidates, checked, extract


def read(path):
    with path.open(encoding="utf-8", newline="") as fp:
        return list(csv.DictReader(fp, delimiter="\t"))


class ExtractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        REVIEW.parent.mkdir(parents=True, exist_ok=True)
        temp = TemporaryDirectory(dir=REVIEW.parent, prefix="test_names_")
        cls.addClassCleanup(temp.cleanup)
        cls.directory = Path(temp.name)
        cls.review = cls.directory / "pending.tsv"
        cls.stats = extract(cls.directory, cls.review)
        cls.names = {r["en_canonical"]: r for r in read(cls.directory / "canon-proper-names.tsv")}
        cls.terms = {trigger: r for r in read(cls.directory / "ancient-lit-terms.tsv")
                     for trigger in json.loads(r["triggers"])}

    def test_pinned_input_and_repeatable_export(self):
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            checked(self.review, "0" * 64)
        for filename in ("canon-proper-names.tsv", "ancient-lit-terms.tsv"):
            self.assertEqual((self.directory / filename).read_bytes(), (LEXICON / filename).read_bytes())
        self.assertEqual(self.stats["canon"], len(self.names))
        self.assertGreaterEqual(len(self.names), 1000)
        self.assertEqual(self.stats["provenance"]["scripture-terms"], 169)
        self.assertEqual(len(self.stats["conflicts"]), 31)
        self.assertIn(("Antiochus", ["安提阿古"], ["安提阿古", "安条克"]), self.stats["conflicts"])

    def test_cooccurrence_not_enough_to_admit(self):
        rows = [(f"TST.1.{i}", "Testname walked.", f"阿甲{ch}。") for i, ch in enumerate("甲乙丙")]
        rows.append(("TST.2.1", "Othername went.", "另一人。"))
        evidence, pending = alignment(rows, candidates(rows), {})
        self.assertFalse(evidence)
        self.assertEqual(pending[1][:4], ("Testname", "阿甲", 3, 3))
        self.assertEqual(pending[0][-1], "low-frequency")
        pending = read(self.review)
        self.assertFalse(self.names.keys() & {r["en"] for r in pending})
        self.assertEqual({r["reason"] for r in pending}, {"low-frequency", "unverified"})

    def test_bilingual_exceptions_are_explicit(self):
        self.assertEqual(json.loads(self.names["Nephilim"]["refs_json"]), ["GEN.6.4", "NUM.13.33"])
        self.assertEqual(self.names["Hebron"]["kind"], "人名/地名")
        self.assertEqual(self.names["Hebron"]["zh_cuv"], "希伯伦")
        self.assertIn("希伯仑", json.loads(self.names["Hebron"]["zh_alt_json"]))
        self.assertTrue(self.names["Hebron"]["first_ref"].startswith("EXO."))
        self.assertEqual(self.names["Sea of Galilee"]["bilingual_count"], "5")
        self.assertEqual(self.names["Cyrus"]["zh_cuv"], "塞鲁士")
        self.assertIn("古列", json.loads(self.names["Cyrus"]["zh_alt_json"]))
        self.assertIn("流便", json.loads(self.names["Reuben"]["zh_alt_json"]))
        for row in self.names.values():
            if row["provenance"] == "reviewed+parallel":
                self.assertGreaterEqual(int(row["bilingual_count"]), max(3, int(row["freq"]) / 2))

    def test_ancient_boundaries(self):
        self.assertFalse({"God", "Lord", "Christ", "Jesus"} & self.terms.keys())
        for key in ("dominus", "martyr", "presbyter", "disciplina", "religio", "διαθήκη"):
            self.assertEqual(self.terms[key]["constraint_level"], "CONTEXT_CHOICE")
        for key, value in (("Mattathias", "马他提亚"), ("Antiochus", "安提阿古"),
                           ("Artaxerxes", "亚达薛西"), ("proconsul", "行省总督"), ("episcopus", "主教")):
            self.assertEqual(self.terms[key]["constraint_level"], "HARD_LOCK")
            self.assertEqual(self.terms[key]["preferred_zh"], value)
        self.assertEqual(self.terms["diaconus"]["preferred_zh"], "执事")
        self.assertEqual(self.terms["subdiaconus"]["preferred_zh"], "副执事")
        self.assertEqual(self.terms["Coele Syria"]["id"], self.terms["Coele-Syria"]["id"])
        self.assertEqual(json.loads(self.terms["religio"]["variants_zh"]), ["敬虔", "敬拜"])
        for row in self.terms.values():
            self.assertEqual(row["profile_scope"], "ancient_lit")
            self.assertTrue(json.loads(row["sources"]))
            self.assertNotRegex(row["preferred_zh"], r"[（(／/；，、]")
