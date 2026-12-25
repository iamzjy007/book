"""Offline exercises for the MQM gate, including the real KB and packet CLI."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from kb import ROOT
from kb.qa_gate import run_gate


def codes(en, zh, **opts):
    return {f["code"] for f in run_gate(en, zh, **opts)["findings"]}


class GateTests(unittest.TestCase):
    def test_imperative_mark_and_cuv_contrast(self):
        for phrase in ("Mark well the apostle's word.", "Mark this truth carefully.",
                       "Mark it.", "Mark them.", "Mark how he speaks.", "Mark what I say."):
            self.assertNotIn("PROPER_NAME_MISSING", codes(phrase, "要留意。"))
        for phrase in ("Mark wrote the Gospel.", "According to Mark, he went.", "John Mark spoke."):
            findings = run_gate(phrase, "约翰说话。")["findings"]
            self.assertTrue(any(f["code"] == "PROPER_NAME_MISSING" and "马可" in f["message"]
                                and f["severity"] == "critical" for f in findings), phrase)
        self.assertNotIn("ARCHAIC_REGISTER", codes("From God.", "这原不是出于人，乃是出于神。"))
        for word in ("乃以", "乃当", "乃如", "夫惟", "盖因"):
            self.assertIn("ARCHAIC_REGISTER", codes("Thus.", word))
        with sqlite3.connect((ROOT / "data/knowledge-rules.sqlite3").as_uri()+"?mode=ro", uri=True) as db:
            self.addCleanup(db.close)
            pair = db.execute("SELECT source_en,target_zh FROM style_exemplars WHERE id='ex-sermon-003'").fetchone()
        self.assertFalse({"PROPER_NAME_MISSING", "ARCHAIC_REGISTER"} & codes(*pair, profile="sermon"))

    def test_ordinary_verbs_cannot_conceal_missing_negation(self):
        for source, bad, good in (
            ("I will never leave you.", "我离开了你。", "我绝不离开你。"),
            ("I will never leave.", "我离开了。", "我决不离开。"),
            ("I never lost it.", "我失去了它。", "我从未失去它。"),
            ("They never stop.", "他们停下了。", "他们从不停下。"),
        ):
            with self.subTest(source=source):
                report = run_gate(source, bad)
                warning, = [f for f in report["findings"] if f["code"] == "NEGATION_DROPPED"]
                self.assertEqual(warning["severity"], "critical")
                self.assertTrue(warning["auto_escalate"])
                self.assertEqual(report["summary"]["escalate_paragraphs"], [1])
                self.assertNotIn("NEGATION_DROPPED", codes(source, good))

    def test_modern_namesakes_do_not_weaken_explicit_locks(self):
        for en, zh in (("Noah Harari", "诺亚·赫拉利"), ("Stephen Miller", "斯蒂芬·米勒"),
                       ("Pastor John spoke.", "约恩牧师说话。"),
                       ("Dr. Paul spoke.", "保尔博士说话。")):
            with self.subTest(en=en):
                report = run_gate(en, zh)
                item, = report["findings"]
                self.assertEqual((item["code"], item["severity"]), ("PROPER_NAME_MISSING", "minor"))
                self.assertIn("现代同名者", item["message"])
                self.assertFalse(item["auto_escalate"])
        for en, locked in (("Noah Harari", [("Noah", "挪亚")]), ("Noah Harari and Noah.", []),
                           ("John Paul", []), ("Job suffered.", [])):
            self.assertEqual(run_gate(en, "他说。", locked_terms=locked)["summary"]["escalate_paragraphs"], [1])
        self.assertFalse(codes("Job loss", "失业"))
        self.assertFalse(codes("Job openings", "职位空缺"))

    def test_inline_translator_notes_do_not_count_as_translation(self):
        for note in ("（译者注：" + "字"*50 + "）", "(译者注：" + "字"*50 + ")"):
            self.assertNotIn("OVER_TRANSLATION", codes("word "*15, "字"*18 + note))
            self.assertIn("UNDER_TRANSLATION", codes("word "*20, "字"*5 + note))

    def test_numbered_book_titles_preserve_chapter_and_ordinary_numbers(self):
        for en, zh in (("1 Corinthians 13", "哥林多前书十三章"), ("2 Kings 5", "列王纪下五章"),
                       ("3 John", "约翰三书")):
            self.assertNotIn("NUMBER_OR_REF_MISMATCH", codes(en, zh))
        for en, zh in (("1 Corinthians 13", "哥林多前书十二章"), ("3 houses", "房屋"),
                       ("3 Kings 5", "列王纪五章"), ("2 visitors 3:16", "来客3:16")):
            self.assertIn("NUMBER_OR_REF_MISMATCH", codes(en, zh))

    def test_contextual_register_and_natural_negative(self):
        for phrase in ("进行到恰好", "进行下去", "进行中途", "进行完毕", "进行得好", "取决于"):
            self.assertNotIn("CALQUE_PHRASING", codes("Go on.", phrase))
        self.assertIn("CALQUE_PHRASING", codes("They prayed.", "他们进行了祷告。"))
        for phrase in ("尽归虚空", "化为乌有", "落空", "成为泡影"):
            self.assertNotIn("NEGATION_DROPPED", codes("come to nothing", phrase))

    def temp(self):
        parent = Path(r"D:\AntigravityTemp\translation-kb-v2")
        parent.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(prefix="test_gate_", dir=parent)
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def test_names_not_references_or_imperatives(self):
        source = "# Mark\n\nMark 6:7 AMPC\n\nJohn 3:16 NKJV\n\nMark my words.\n\nMark met John."
        draft = "马可福音六章七节\n\n约翰福音三章十六节\n\n要记住我的话。\n\n马可遇见了他。"
        result = run_gate(source, draft)
        self.assertTrue(result["aligned"])
        self.assertEqual(result["schema_version"], "qa-gate-v1")
        self.assertEqual(result["summary"], dict(critical=1, major=0, minor=0, escalate_paragraphs=[4]))
        finding, = result["findings"]
        self.assertEqual(finding["source_span"], "John")
        self.assertEqual(finding["code"], "PROPER_NAME_MISSING")
        self.assertTrue(finding["auto_escalate"])
        self.assertIn("约翰", finding["message"])
        self.assertFalse(codes("A job left a mark.", "工作留下痕迹。"))

    def test_locked_and_one_character(self):
        custom = [("Red Sea", "红海")]
        result = run_gate("Dan saw the Red Sea.", "他看见了海。", locked_terms=custom)
        self.assertEqual(result["summary"], dict(critical=1, major=0, minor=1, escalate_paragraphs=[1]))
        self.assertFalse(codes("Dan saw the Red Sea.", "但看见了红海。", locked_terms=custom))
        self.assertFalse(codes("Mary spoke.", "玛丽说话。", locked_terms=[("Mary", "玛丽")]))

    def test_named_database_is_read_only(self):
        path = self.temp() / "names.db"
        with self.assertRaises(sqlite3.OperationalError):
            run_gate("Tim arrived.", "他到了。", db_path=path)
        self.assertFalse(path.exists())
        db = sqlite3.connect(path)
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE terms(en,zh,kind)")
            db.execute("INSERT INTO terms VALUES ('Tim','提姆','人名')")
            db.commit()
        finally:
            db.close()
        data = path.read_bytes()
        self.assertIn("PROPER_NAME_MISSING", codes("Tim arrived.", "他到了。", db_path=path))
        self.assertEqual(path.read_bytes(), data)

    def test_idiom_with_and_without_evidence_and_echo(self):
        self.assertFalse(codes("Wear My armor.", "穿上我的军装。"))
        self.assertFalse(codes("They sent armor and artillery.", "他们运来了装甲车和火炮。"))
        self.assertIn("IDIOM_MISMATCH", codes("Wear My armor.", "穿上盔甲。"))
        self.assertFalse(codes("“Wear My armor.”\n\nMark 6:7 AMPC", "“穿上盔甲。”\n\n马可福音6:7"))
        self.assertIn("IDIOM_MISMATCH", codes("Every nation and tongue.", "各国各方言之民。"))
        self.assertFalse(codes("Every nation and tongue.", "各国各方之民。"))

    def test_paragraphs_empty_and_placeholders(self):
        result = run_gate("A.\n\nB.", "甲。")
        self.assertFalse(result["aligned"])
        self.assertEqual(result["summary"]["escalate_paragraphs"], [2])
        self.assertIn("PARAGRAPH_COUNT_MISMATCH", {f["code"] for f in result["findings"]})
        for placeholder in ("", "   ", "<think>", "<unk>", "__KB_LIT_4__", "[待翻译]"):
            with self.subTest(placeholder=placeholder):
                self.assertIn("EMPTY_OR_LEAKED_PLACEHOLDER", codes("Go.", placeholder))
        empty = run_gate("A.\n\nB.\n\nC.", "甲。\n\n\n\n丙。")
        self.assertEqual(empty["summary"]["escalate_paragraphs"], [2])

    def test_url_email_identity_counts_and_english(self):
        en = "Read https://example.net/a?q=2. Write a+test@example.org."
        zh = "见https://example.net/a?q=2。联系a+test@example.org。"
        self.assertFalse(codes(en, zh))
        self.assertIn("LITERAL_LOST", codes(en, zh.replace("?q=2", "?q=3")))
        self.assertIn("LITERAL_LOST", codes(en, zh.replace("a+test", "a+Test")))
        self.assertIn("LITERAL_LOST", codes("https://example.net/", "请看。"))
        self.assertFalse(codes("Visit (https://example.org).", "请见 (https://example.org)。"))
        self.assertFalse(codes("(https://example.net/a(b)).", "请看https://example.net/a(b)。"))
        self.assertIn("LITERAL_LOST", codes("https://example.net/a(b)", "请看https://example.net/a。"))
        self.assertFalse(codes("Read.", "甲" + "a" * 20000))
        self.assertIn("UNTRANSLATED_ENGLISH", codes("Read.", "请看 this is a long English sentence."))
        self.assertFalse(codes("Read.", "请看 AMPC NKJV KJV WEB NIV ESV LXX。"))
        opts = {"english_whitelist": ["A Long Name In English"]}
        self.assertFalse(codes("Read.", "请看 A Long Name In English。", extra_qa_patterns=opts))

    def test_numbers_ordinals_years_and_references(self):
        for en, zh in (("In 2026, the 21st of 100 arrived.", "二〇二六年，一百人中的第二十一人到了。"),
                       ("There are 3,000 people.", "有3,000人。"),
                       ("Two days or one?", "两天还是一天？"), ("They number 3,000.", "共有三千人。"),
                       ("1 John 3:16", "约翰一书三章十六节"), ("John 3:16–18", "约翰福音三章十六至十八节")):
            with self.subTest(en=en):
                self.assertNotIn("NUMBER_OR_REF_MISMATCH", codes(en, zh))
        for en, zh in (("Read John 3:16.", "请读约翰福音16:3。"), ("Go.", "去吧，马可福音六章七节。"),
                       ("For 40 days.", "用了四天。"), ("Read Mark 6:7.", "请读。")):
            with self.subTest(en=en):
                self.assertIn("NUMBER_OR_REF_MISMATCH", codes(en, zh))

    def test_ratios_and_punctuation(self):
        self.assertNotIn("UNDER_TRANSLATION", codes("word " * 19, "字"))
        self.assertNotIn("UNDER_TRANSLATION", codes("word " * 20, "字"*13))
        self.assertIn("UNDER_TRANSLATION", codes("word " * 20, "字"*12))
        self.assertNotIn("OVER_TRANSLATION", codes("word " * 15, "字"*42))
        self.assertIn("OVER_TRANSLATION", codes("word " * 15, "字"*43))
        self.assertIn("UNBALANCED_PUNCTUATION", codes("Read.", "“请（读”。）"))
        self.assertFalse(codes("Read.", "“请（读）。”"))

    def test_negation_and_question(self):
        for negative in ("not", "never", "neither", "nor", "no one", "nothing", "none", "cannot",
                         "don't", "won’t"):
            with self.subTest(negative=negative):
                self.assertIn("NEGATION_DROPPED", codes(negative, "肯定。"))
                self.assertNotIn("NEGATION_DROPPED", codes(negative, "没有。"))
        self.assertIn("QUESTION_DROPPED", codes("Why did he go?", "他走了。"))
        self.assertFalse(codes("Why did he go?", "他为何走了。"))
        self.assertFalse(codes("Who went.", "去的人。"))

    def test_escalation_and_flags(self):
        result = run_gate("A.\n\nWhy go?\n\nC.\n\nD.",
                          "汝去矣。\n\n赋能。\n\n走。[?待审: 词义]\n\n走。[?待审：地名]")
        self.assertEqual(result["summary"], dict(critical=0, major=5, minor=0, escalate_paragraphs=[2, 3, 4]))
        self.assertEqual([x["reason"] for x in result["findings"] if "reason" in x], ["词义", "地名"])
        for item in result["findings"]:
            self.assertEqual(item["auto_escalate"], item["paragraph"] > 1)
            self.assertTrue({"paragraph", "code", "mqm_category", "severity", "source_span", "target_span",
                             "message", "auto_escalate"} <= item.keys())

    def test_real_contrast_and_dydi_432_review(self):
        cases = json.loads((ROOT / "research/contrasts.json").read_text(encoding="utf-8"))
        case = next(c for c in cases if c["id"] == "negation")
        self.assertNotIn("NEGATION_DROPPED", codes(case["source"], case["faithful"]))
        dropped = case["faithful"].replace("没有", "")
        self.assertIn("NEGATION_DROPPED", codes(case["source"], dropped))
        # Actual DYDI 432 excerpts from bible/translation/kb-review/Lori135-137_DYDI432-433.md.
        self.assertIn("MODERN_SLANG_OR_CORP", codes("This is a Master Class", "这是一堂大师班"))
        self.assertFalse(codes("This is a Master Class", "这是一堂进深的课"))

    def test_custom_profile_extensions_and_exemptions(self):
        self.assertIn("CALQUE_PHRASING", codes("Read.", "在某种程度上进行了阅读。"))
        extra = {"ARCHAIC_REGISTER": r"寡[人君]"}
        self.assertIn("ARCHAIC_REGISTER", codes("I.", "寡人", extra_qa_patterns=extra))
        profile = (ROOT / "config/profiles/prophetic.toml").read_text(encoding="utf-8")
        path = self.temp() / "profile.toml"
        path.write_text(profile.replace("qa_exempt_terms = []", 'qa_exempt_terms = ["赋能"]')
                        .replace("qa_extra_forbidden_terms = []", 'qa_extra_forbidden_terms = ["跑通"]')
                        .replace("length_ratio_min = 0.65", "length_ratio_min = 0.4"), encoding="utf-8")
        self.assertFalse(codes("Run.", "赋能。", profile=path))
        self.assertIn("MODERN_SLANG_OR_CORP", codes("Run.", "跑通。", profile=path))
        self.assertNotIn("UNDER_TRANSLATION", codes("word " * 20, "字"*10, profile=path))

    def test_qe_scores(self):
        def scorer(pairs):
            self.assertEqual(pairs, [("A", "甲"), ("B", "乙")])
            return [0.6, 0.7]
        result = run_gate("A\n\nB", "甲\n\n乙", qe_scorer=scorer, extra_qa_patterns={"qe_threshold": 0.7})
        finding, = result["findings"]
        self.assertEqual((finding["paragraph"], finding["code"], finding["severity"]),
                         (1, "SEMANTIC_DRIFT_SUSPECT", "major"))
        for scores in ([], [float("nan")], [0.8, 0.3]):
            with self.assertRaises(ValueError):
                run_gate("A", "甲", qe_scorer=lambda pairs: scores)

    def test_cli_plain_and_packet(self):
        temp = self.temp()
        en = temp / "source.md"
        zh = temp / "draft.md"
        en.write_text("John spoke.", encoding="utf-8")
        zh.write_text("约翰说话。", encoding="utf-8-sig")

        def run(path):
            return subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "kb.qa_gate", str(path), str(zh),
                                   "--profile", "sermon", "--json", "--strict"],
                                  cwd=ROOT, capture_output=True, encoding="utf-8")

        clean = run(en)
        self.assertEqual(clean.returncode, 0, clean.stderr)
        self.assertEqual(json.loads(clean.stdout)["profile"], "sermon")
        packet = ROOT / "examples/dydi-003.md"
        report = run(packet)
        self.assertEqual(report.returncode, 2, report.stderr)
        self.assertFalse(json.loads(report.stdout)["aligned"])
        en.write_text(packet.read_text(encoding="utf-8") + "changed", encoding="utf-8")
        self.assertEqual(run(en).returncode, 1)
