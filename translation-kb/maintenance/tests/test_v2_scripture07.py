"""Round 07 regression checks on the public parser, gate and frozen historical corpus."""
import csv
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from kb import ROOT
from kb.book_usage import BOOKS
from kb.qa_gate import run_gate
from kb.segmenter import (attribution_kind, parse_references, segment_document,
                          references, _parser)
from lookup import chapter
from revision import chinese_chapter


class Scripture07(unittest.TestCase):
    def test_aliases_offsets_and_boundaries(self):
        with (ROOT / "config/book_aliases_zh.tsv").open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual(len(rows), 66)
        for row in rows:
            for name in (row["name"], row["abbr"], row["usfm"]):
                self.assertEqual(parse_references("请读" + name + "1:1"), [(row["code"], 1, 1, 1)], name)
        for lead, citation, code in (("请读", "约翰一书1:5", "1JO"), ("参见", "林前 13:4", "1CO"),
                                     ("见", "《马太福音》5:3", "MAT")):
            text = lead + citation + "。"
            item, = references(text, _parser(None))
            self.assertEqual((item.code, text[item.start:item.end]), (code, citation))
        for invalid in ("约 22:1", "约 1:99", "太 29:1", "西 1:40", "约 1:5,99"):
            self.assertEqual(parse_references(invalid), [])
        for clock in ("约 1:05 到场", "西 1:15 开车", "约 10:30 出发"):
            issues = []
            self.assertEqual(parse_references(clock, ambiguities=issues), [])
            self.assertEqual(issues[0]["kind"], "possible_time")

    def test_verse_lists_and_editions(self):
        self.assertEqual(parse_references("马可福音6章7、12–13节"), [("MAR", 6, 7, 7), ("MAR", 6, 12, 13)])
        self.assertEqual(parse_references("诗篇 91 篇"), [("PSA", 91, 1, 16)])
        self.assertEqual(parse_references("Jn. 3:35-4:2"), [("JOH", 3, 35, 36), ("JOH", 4, 1, 2)])
        for edition in ("扩充本经典版（AMPC）", "AMPC（经典版扩充本）", "NKJV（新英王钦定本）",
                        "（原文引 NKJV；中文采用和合本）"):
            self.assertEqual(attribution_kind("启示录10章2—3节，"+edition), "explicit")
        unknown = "使徒行传7章10节（原文未标版本，中文采用和合本）"
        self.assertEqual(attribution_kind(unknown), "unknown_version")
        self.assertEqual(next(references(unknown, _parser(None))).version, "UNKNOWN")
        cited = "出埃及记12:12—13（原文引 NKJV；中文采用和合本）"
        self.assertEqual(next(references(cited, _parser(None))).version, "NKJV")
        self.assertEqual(attribution_kind("使徒行传7章10节（这是作者按语）"), "commentary")
        self.assertEqual(attribution_kind("罗马书12:10—19（原文未标出处与版本，据经文措辞判定为 AMPC）"), "inferred")

    def test_book_identity(self):
        finding, = run_gate("Read John 1:5 aloud with me.", "请和我朗读约翰一书1:5。")["findings"]
        self.assertEqual((finding["code"], finding["severity"], finding["auto_escalate"]),
                         ("SCRIPTURE_BOOK_MISMATCH", "critical", True))
        for en, zh in (("1 John 1:5", "约一1:5"), ("I John 1:5", "《约翰一书》1:5"),
                       ("II John 1:5", "约二1:5"), ("III John 1:5", "约三1:5"),
                       ("John 3:35–4:2", "约翰福音3:35—4:2")):
            self.assertFalse(run_gate(en, zh)["findings"], en)

    def test_marker_types(self):
        def damaged(en, zh):
            return any(f["code"] == "EDITORIAL_MARKER_LOST" and f["auto_escalate"]
                       for f in run_gate(en, zh)["findings"])
        for marker in ("[scribe]", "<scribe>", "[lacuna]", "[…]", "[...]", "†scribe†"):
            self.assertTrue(damaged(f"The {marker} sealed the letter.", "抄写员封缄书信。"), marker)
        self.assertTrue(damaged("The [scribe] wrote.", "<抄写员>写字。"))
        self.assertTrue(damaged("[...] wrote.", "[抄写员]写字。"))
        self.assertTrue(damaged("He wrote. [Then] he left.", "[他]写了。他走了。"))
        self.assertFalse(damaged("The [scribe] wrote.", "〔抄写员〕写了。"))
        self.assertFalse(damaged("The [lacuna] wrote.", "[…]写了。"))
        for snippet in ("[1]", "[a]", "[text](url)", "<b>text</b>", "x < y > z", "[?待审：确认]"):
            self.assertFalse(damaged("He wrote " + snippet, "他写了。"), snippet)

    def test_copy_and_exemptions(self):
        def copied(en, zh, **kwargs):
            return any(f["code"] == "UNTRANSLATED_ENGLISH" for f in run_gate(en, zh, **kwargs)["findings"])
        self.assertTrue(copied("The lantern glowed.", "The lantern glowed."))
        self.assertTrue(copied("“It’s lit.” [1] John 1:5", "IT'S   LIT. [1] 约一1:5"))
        for phrase in ("Sola Gratia", "Ex nihilo"):
            self.assertFalse(copied(phrase, phrase, profile="theology"))
            self.assertTrue(copied(phrase, phrase, profile="theology", segment_role="quote_block"))
            self.assertTrue(copied(phrase, phrase, profile="prophetic"))

    def test_strict_structure(self):
        with TemporaryDirectory(dir=r"D:\AntigravityTemp\translation-kb-v2", prefix="test_structure07_") as tmp:
            source, target = Path(tmp)/"en.txt", Path(tmp)/"zh.txt"
            source.write_text("# Message\n\nJesus wept.\n\nJohn 11:35 WEB", encoding="utf-8")
            good = "# 信息\n\n耶稣哭了。\n\n约翰福音11:35（原文引 WEB；中文采用和合本）"
            for draft in (good, good[6:], "# 新增\n\n"+good, good.replace("11:35", "11:36"),
                          good.split("约翰")[0], good.replace("# 信息", "#")):
                target.write_text(draft, encoding="utf-8")
                cmd = [sys.executable, "-B", "cli.py", "gate", source, target, "--strict", "--json"]
                result = subprocess.run(cmd, cwd=ROOT, capture_output=True)
                self.assertEqual(result.returncode, 0 if draft == good else 2, result.stderr)
                if draft != good:
                    self.assertIn("STRUCTURE_MISMATCH", [f["code"] for f in json.loads(result.stdout)["findings"]])

    def test_lori_attribution_only(self):
        def read(suffix):
            data = (ROOT.parent / (BOOKS["lori"]+suffix+".txt")).read_text(encoding="utf-8-sig")
            return {int(s[:3]): "# Chapter "+s for s in re.split(r"(?m)^# Chapter ", data)[1:]}

        def count(text):
            return sum(s.body_index is not None for s in segment_document(text))

        en, zh = read(""), read("_zh")
        mismatches = []
        total = 0
        for n in sorted(en.keys() & zh.keys()):
            try:
                source, target = chapter(en[n], n), chinese_chapter(zh[n], n)
            except ValueError:
                continue
            total += 1
            if count(source) != count(target):
                mismatches.append(n)
        self.assertEqual(total, 125)
        self.assertEqual(mismatches, [63, 76, 90, 94, 126, 138])
