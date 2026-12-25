"""Block identity, reference parsing, cross-edition retrieval and evidence."""
from contextlib import closing
from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree
from zipfile import ZipFile

from kb import ROOT, pipeline
from kb.intertext import analyze_document, analyze_segment
from kb.lexicon import scan_text
from kb.morphology import normalize_text
from kb.packet import build_packet, render_high_rewrite_prompt, render_markdown_packet, read_markdown_source
from kb.qa_gate import run_gate
from kb.segmenter import parse_references, segment_document, source_text, split_sentences
from kb.triage import WORD
from lookup import chapter


DANIEL = ("the appearance of their countenance as the appearance of the lightning, "
          "and their eyes as lamps of fire, and their arms and their feet like in color "
          "to polished brass, and the roaring voice of their words like the voice of a multitude")
ISAIAH = ("Those who wait for the LORD will renew their strength. "
          "They will mount up with wings like eagles. They will run and be weary.")


class SegmentTests(unittest.TestCase):
    def test_chinese_edition_labels_and_real_lori_128(self):
        from kb.book_usage import BOOKS
        from revision import chinese_chapter

        ref = "约翰福音15:1-12，"
        for version in ("新英王钦定本（NKJV）", "英王钦定本(KJV)", "钦定本", "扩充版圣经（AMPC）",
                        "扩充版", "扩大版圣经", "扩大版", "和合本修订版 RCUV", "和合本(CUV)",
                        "新国际版", "新译本", "标准修订版", "新美国标准版", "当代译本",
                        "现代中文译本", "吕振中译本", "思高本", "七十士译本（LXX）"):
            self.assertEqual(segment_document(ref + version)[0].kind, "citation", version)
        for commentary in ("这是主在受难前的重要教导。", "新译本如此解释。", "和合本（这是解释）",
                           "（原文引 NKJV，中文采用普通评注）"):
            self.assertEqual(segment_document(ref + commentary)[0].kind, "body")
        en, zh = [(ROOT.parent / (BOOKS["lori"] + suffix)).read_text(encoding="utf-8-sig")
                  for suffix in (".txt", "_zh.txt")]
        source, draft = chapter(en, 128), chinese_chapter(zh, 128)
        self.assertIn(ref + "新英王钦定本（NKJV）", [s.text for s in segment_document(draft) if s.kind == "citation"])
        self.assertTrue(pipeline.gate_document(source, draft, book="lori")["aligned"])

    def test_sentence_boundaries_and_protected_periods(self):
        short = ("Ps. Gen. Exod. Matt. Cor. Thess. Tim. Pet. Rev. St. Dr. Mr. Mrs. Ms. Prof. "
                 "R. v. vv. vs. ch. cf. e.g. i.e. etc. A.D. B.C. No. Vol.")
        for token in short.split():
            with self.subTest(token=token):
                first = f"See {token} 15:3 and 4."
                self.assertEqual(split_sentences(first + " Then read."), [first, "Then read."])
        self.assertEqual(split_sentences("C. S. Lewis read 1 Cor. 13:1. “Why?” They listened!"),
                         ["C. S. Lewis read 1 Cor. 13:1.", "“Why?”", "They listened!"])
        self.assertEqual(split_sentences("He saw John. It cost 3.14 coins. No more"),
                         ["He saw John.", "It cost 3.14 coins.", "No more"])
        self.assertEqual(split_sentences("   "), [])

    def test_whole_sentences_and_parent_ids(self):
        text = ("# Message\n\nJohn came. Paul came. Mark came.\n\nDate: 2026-12-21\n\n"
                "One very long sentence must stay intact.\n\nAgain. Again. Again.\n\n"
                "“Follow me. Do not fear.”\n\nMatt. 4:19")
        self.assertEqual(segment_document(text), segment_document(text, max_body_words=None))
        self.assertTrue(all(seg.parent_seg_no is None and seg.sub_index is None
                            for seg in segment_document(text)))
        for value in (0, -1, True, 0.5):
            with self.assertRaises(ValueError):
                segment_document(text, max_body_words=value)
        rows = segment_document(text, max_body_words=2)
        self.assertEqual([r.seg_no for r in rows], list(range(1, 11)))
        self.assertEqual([r.body_index for r in rows], [None, 1, 2, 3, None, 4, 5, 6, 7, None])
        self.assertEqual([r.parent_seg_no for r in rows], [None, 2, 2, 2, None, None, 5, 5, None, None])
        self.assertEqual([r.sub_index for r in rows], [None, 1, 2, 3, None, None, 1, 2, None, None])
        self.assertEqual(rows[5].text, "One very long sentence must stay intact.")
        self.assertEqual(rows[6].text, "Again. Again.")
        self.assertEqual((rows[-2].kind, rows[-2].citation_ref), ("quote_block", "Matt. 4:19"))
        doc = build_packet(text, max_body_words=2)
        self.assertEqual([[h["fragment"] for h in s["hard_locks"]] for s in doc["segments"][1:4]],
                         [["John"], ["Paul"], ["Mark"]])
        self.assertEqual(read_markdown_source(render_markdown_packet(doc))["max_body_words"], 2)
        old = build_packet("Your faith holds. Wear armor.")
        sliced = build_packet("Your faith holds. Wear armor.", max_body_words=3)
        self.assertTrue(any(h["entry_id"] == "armor" for h in old["segments"][0]["context_choices"]))
        self.assertTrue(any(h["entry_id"] == "armor" for h in sliced["segments"][1]["context_choices"]))

    def test_maccabees_sentence_slices_keep_locks_and_reassemble(self):
        with ZipFile(ROOT.parent / "bible" / "The Ultimate Ethiopian Bible in English.epub") as z:
            root = ElementTree.fromstring(z.read("OEBPS/c95S.xhtml"))
        text = "".join(root.find(".//{*}p").itertext())
        self.assertEqual(len(WORD.findall(text)), 1429)
        packet = build_packet(text, profile="ancient_lit", max_body_words=450)
        segments = packet["segments"]
        self.assertEqual(len(segments), 4)
        self.assertEqual(" ".join(s["text"] for s in segments), text)
        self.assertEqual([s["sub_index"] for s in segments], [1, 2, 3, 4])
        self.assertTrue(all(s["parent_seg_no"] == 1 for s in segments))
        self.assertTrue(all(len(WORD.findall(s["text"])) <= 450 for s in segments))
        self.assertEqual([sent for s in segments for sent in split_sentences(s["text"])],
                         split_sentences(text))
        before = scan_text(text, profile="ancient_lit")["hard_locks"]
        self.assertEqual(len(before), 53)
        self.assertCountEqual([h["entry_id"] for s in segments for h in s["hard_locks"]],
                              [h["entry_id"] for h in before])
        self.assertLess(max(len(s["hard_locks"]) for s in segments), 27)
        for seg in segments:
            for group in ("hard_locks", "context_choices", "soft_hints"):
                for h in seg[group]:
                    self.assertEqual((h["seg_no"], h["body_index"]), (seg["seg_no"], seg["body_index"]))
                    self.assertEqual(seg["text"][h["start"]:h["end"]], h["fragment"])
        prompt = render_high_rewrite_prompt(packet, [2])
        row, = json.loads(prompt[len(packet["system_prefix"]):])["segments"]
        self.assertEqual((row["parent_seg_no"], row["sub_index"]), (1, 2))
        scratch = Path(r"D:\AntigravityTemp\translation-kb-v2")
        scratch.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=scratch, prefix="test_fragments_") as tmp:
            db = Path(tmp) / "job.sqlite3"
            pipeline.init_job(db, text, profile="ancient_lit", max_body_words=450)
            pipeline.run_gate(db)
            request = pipeline.export_stage(db, "high_rewrite")
            self.assertEqual(request["seg_nos"], [1, 2, 3, 4])
            # Deliberately incomplete mock translations test topology only.
            reply = [{"seg_no": i, "zh": f"第{i}片。", "notes": ""} for i in reversed(request["seg_nos"])]
            pipeline.import_stage(db, "high_rewrite", {"segments": reply, "request_id": request["request_id"]})
            self.assertGreater(pipeline.run_verify(db)["summary"]["critical"], 0)
            with self.assertRaises(ValueError):
                pipeline.export_final(db)
            self.assertEqual(pipeline.export_final(db, allow_warnings=True)["text"], "【待审副本，请勿发布】\n\n第1片。第2片。第3片。第4片。")

    def test_two_parents_with_plain_paragraph_and_normal_export(self):
        source = "Mark came. John came.\n\nHe spoke.\n\nPaul came. Peter came."
        translations = ["马可来了。", "约翰来了。", "他说话了。", "保罗来了。", "彼得来了。"]
        scratch = Path(r"D:\AntigravityTemp\translation-kb-v2")
        scratch.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=scratch, prefix="test_fragments_") as tmp:
            path = Path(tmp) / "simple.sqlite3"
            pipeline.init_job(path, source, profile="prophetic", max_body_words=2)
            reply = [{"seg_no": n, "zh": zh} for n, zh in enumerate(translations, 1)]
            request = pipeline.export_stage(path, "draft")
            pipeline.import_stage(path, "draft", {"request_id": request["request_id"], "segments": reply})
            self.assertFalse(pipeline.run_gate(path)["summary"]["escalate_seg_nos"])
            request = pipeline.export_stage(path, "polish_patch")
            pipeline.import_stage(path, "polish_patch", {"request_id": request["request_id"], "patches": []})
            self.assertFalse(pipeline.run_verify(path)["summary"]["critical"])
            self.assertEqual(pipeline.export_final(path)["text"],
                             "马可来了。约翰来了。\n\n他说话了。\n\n保罗来了。彼得来了。")

    def test_chinese_attribution_and_editorial_tail(self):
        text = ("“他叫了门徒。”\n\n马可福音6:7（原文引 AMPC，中文采用和合本）\n\n"
                "原文修正说明：\n校正拼写。\n\n译者待核实问题：原句有歧义。\n\n译者注：标题。")
        segments = segment_document(text)
        self.assertEqual([s.kind for s in segments],
                         ["quote_block", "citation", "metadata", "metadata", "metadata"])
        self.assertEqual([s.body_index for s in segments], [1, None, None, None, None])
        self.assertEqual(segment_document("马可福音6:7（这是作者的看法）")[0].kind, "body")

    def test_dual_indices_and_real_qa(self):
        text = ("# Chapter 012 · A chapter\r\n\r\nDate: 2026-12-21\r\n\r\n---\r\n\r\n"
                "“Jesus wept.”\r\n\r\nJohn 11:35 WEB\r\n\r\nJohn did not answer.")
        parts = segment_document(text)
        self.assertEqual([s.seg_no for s in parts], [1, 2, 3, 4, 5, 6])
        self.assertEqual([s.kind for s in parts], ["heading", "metadata", "divider", "quote_block",
                                                   "citation", "body"])
        self.assertEqual([s.body_index for s in parts], [None, None, None, 1, None, 2])
        self.assertEqual(parts[3].citation_ref, parts[4].text)
        self.assertEqual(parts[4].citation_ref, parts[4].text)
        with self.assertRaises(FrozenInstanceError):
            parts[0].text = "changed"
        body = [s for s in parts if s.body_index is not None]
        report = run_gate("\n\n".join(s.text for s in body), "耶稣哭了。\n\n约翰回答了。")
        self.assertEqual(report["summary"]["escalate_paragraphs"], [2])
        self.assertEqual(body[1].seg_no, 6)
        self.assertEqual([(h["paragraph"], h["fragment"]) for h in scan_text(text)["hard_locks"]
                          if h["fragment"] == "John"], [(6, "John")])
        self.assertEqual(segment_document("\n  "), [])

    def test_v1_packet_identity_and_source_integrity(self):
        packet = (ROOT / "examples/lori-133.md").read_text(encoding="utf-8")
        raw = (ROOT.parent / "Daily_Words_The_Lords_Glory_with_Lori.txt").read_text(encoding="utf-8-sig")
        source = chapter(raw, 133)
        parts = segment_document(packet.replace("\n", "\r\n"))
        self.assertEqual(parts, segment_document(source))
        self.assertEqual(len(parts), 15)
        self.assertEqual([p.kind for p in parts[:3]], ["heading", "metadata", "heading"])
        self.assertEqual(parts[13].body_index, 11)
        self.assertEqual(parts[13].citation_ref, "Mark 6:7 AMPC")
        self.assertIsNone(parts[14].body_index)
        self.assertEqual(source_text(packet), source.strip())
        with self.assertRaises(ValueError):
            segment_document(packet + "changed")

    def test_reference_spellings_and_ranges(self):
        self.assertEqual(parse_references("诗篇 23:1-3"), [("PSA", 23, 1, 3)])
        self.assertEqual(parse_references("I Cor. 13:1–3,5,7 NKJV; II Timothy 1:5; III John 1:2"),
                         [("1CO", 13, 1, 3), ("1CO", 13, 5, 5), ("1CO", 13, 7, 7),
                          ("2TI", 1, 5, 5), ("3JO", 1, 2, 2)])
        self.assertEqual(parse_references("Ps. 23:1; John 3：16、18; 4:1,2"),
                         [("PSA", 23, 1, 1), ("JOH", 3, 16, 16), ("JOH", 3, 18, 18),
                          ("JOH", 4, 1, 1), ("JOH", 4, 2, 2)])
        self.assertEqual(parse_references("They arrived at 6:7. Remark 6:7. John 3:7-2."), [])
        self.assertEqual(segment_document("I read John 3:16.")[0].kind, "body")


class IntertextTests(unittest.TestCase):
    def test_direct_quote_requires_full_matching_edition(self):
        for version, expected in (("WEB", True), ("", True), ("NKJV", False),
                                  ("AMPC", False), ("ESV", False), ("NIV", False), ("KJV", False)):
            with self.subTest(version=version):
                parts = segment_document(f"“Jesus wept.”\n\nJohn 11:35 {version}")
                quote, = analyze_segment(parts[0])["explicit_quotes"]
                self.assertEqual(quote["ref_zh"], "约翰福音 11:35")
                self.assertEqual(quote["cuv_text"], "耶稣哭了。")
                self.assertEqual(quote["en_text"], "Jesus wept.")
                self.assertTrue(quote["is_direct_quote"])
                self.assertEqual(quote["version_tag"], version or None)
                self.assertEqual(quote["exact_match"], expected)
        altered = segment_document("“Jesus did not weep.”\n\nJohn 11:35 WEB")
        self.assertFalse(analyze_segment(altered[0])["explicit_quotes"][0]["exact_match"])
        inline, = segment_document("Remember “Jesus wept.” (John 11:35 NKJV) even now.")
        quote, = analyze_segment(inline)["explicit_quotes"]
        self.assertTrue(quote["has_commentary"])
        self.assertTrue(quote["is_direct_quote"])
        self.assertFalse(quote["exact_match"])
        self.assertFalse(analyze_segment(segment_document("John 300:1")[0])["explicit_quotes"])
        comment = segment_document("Read these verses carefully.\n\nJohn 3:16")[0]
        self.assertFalse(analyze_segment(comment)["explicit_quotes"][0]["is_direct_quote"])

    def test_long_citation_is_explicitly_bounded(self):
        hit, = analyze_segment(segment_document("Psalm 119:1-176")[0])["explicit_quotes"]
        self.assertEqual(hit["ref"], "PSA.119.1-176")
        self.assertTrue(hit["truncated"])
        self.assertFalse(hit["complete_verses"])
        self.assertFalse(hit["exact_match"])
        self.assertIn("完整范围", hit["excerpt_note"])
        self.assertLess(len(hit["en_text"]), 2000)

    def test_independent_segments_and_tsk_control(self):
        parts = segment_document("# Heading\n\nSee Gen 1:1; Ps 23:1-3; Mark 6:7; Matt 5:3.\n\nRead John 3:16.")
        data = analyze_document(parts)
        self.assertEqual(set(data), {1, 2, 3})
        self.assertEqual([q["ref"] for q in data[2]["explicit_quotes"]], ["GEN.1.1", "PSA.23.1-3", "MAR.6.7"])
        self.assertIn("青草地", data[2]["explicit_quotes"][1]["cuv_text"])
        self.assertEqual(data[3]["explicit_quotes"][0]["ref"], "JOH.3.16")
        self.assertFalse(data[2]["tsk_leads"])
        for profile in ("sermon", "ancient_lit", "theology"):
            result = analyze_document(parts, profile=profile)
            leads = result[2]["tsk_leads"]
            self.assertLessEqual(len(leads), 3)
            self.assertEqual(leads[0]["src_ref"], "GEN.1.1")
            self.assertIn("John 1:1-3", leads[0]["target_refs"])
            self.assertIn("仅作互文查证", leads[0]["note"])
            self.assertFalse(analyze_segment(parts[1], profile=profile, include_tsk=False)["tsk_leads"])
        self.assertTrue(analyze_segment(parts[1], include_tsk=True)["tsk_leads"])

    def test_authorial_differences_and_ot_weight(self):
        parts = segment_document(DANIEL + "\n\n" + ISAIAH)
        result = analyze_document(parts, profile="ancient_lit")
        portrait = result[1]["parallel_echoes"][0]
        self.assertEqual(portrait["ref"], "DAN.10.6")
        self.assertEqual(portrait["ref_zh"], "但以理书 10:6")
        self.assertIn("roaring", portrait["source_only"])
        self.assertIn("beryl", portrait["verse_only"])
        self.assertIn("lightning", portrait["anchors"])
        self.assertEqual(portrait["score"], portrait["raw_score"])
        self.assertLessEqual(portrait["bm_rank"], 24)
        self.assertTrue(result[1]["tsk_leads"])
        prophetic = analyze_segment(parts[0])["parallel_echoes"][0]
        self.assertLess(prophetic["score"], portrait["score"])
        echo = result[2]["parallel_echoes"][0]
        self.assertEqual(echo["ref"], "ISA.40.31")
        self.assertTrue(echo["scope_diff"]["changed"])
        self.assertIn("not", echo["scope_diff"]["verse"])
        self.assertNotIn("not", echo["scope_diff"]["source"])
        ordinary, = segment_document("The craftsman polished the brass lamp until its surface reflected the light.")
        self.assertEqual(analyze_segment(ordinary)["parallel_echoes"], [])
        with self.assertRaises(ValueError):
            analyze_document(parts, profile="absent")
        with self.assertRaises(ValueError):
            analyze_document(parts + parts)

    def test_dual_english_retrieval_with_synthetic_kjv(self):
        parent = Path(r"D:\AntigravityTemp\translation-kb-v2")
        parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="test_intertext_", dir=parent) as temp:
            path = Path(temp) / "三版.db"
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE books(edition,code,usfm,name,testament)")
                db.execute("CREATE TABLE verses(edition,code,ch,first,last,text)")
                db.execute("CREATE VIRTUAL TABLE word_concordance_fts USING fts5(edition UNINDEXED,text_norm)")
                for edition, name, text in [
                        ("cmn-cu89s", "测试卷", "示例中文。"),
                        ("engwebp", "Test", "The orchards were fruitful."),
                        ("engkjv", "Test", "Thou walkest in armour, seeking honour, lovingkindness and favour.")]:
                    db.execute("INSERT INTO books VALUES(?,?,?,?,?)", (edition, "TST", "TST", name, "NT"))
                    rid = db.execute("INSERT INTO verses VALUES(?,?,1,1,1,?)", (edition, "TST", text)).lastrowid
                    if edition != "cmn-cu89s":
                        db.execute("INSERT INTO word_concordance_fts(rowid,edition,text_norm) VALUES(?,?,?)",
                                   (rid, edition, normalize_text(text)))
            sha = path.read_bytes()
            body, = segment_document("You walk in armor seeking honor, lovingkindness and favor.", canon_db=path)
            echo, = analyze_segment(body, canon_db=path)["parallel_echoes"]
            self.assertEqual((echo["ref"], echo["edition"]), ("TST.1.1", "engkjv"))
            self.assertIn("armor", echo["anchors"])
            ref, = segment_document("Test 1:1 KJV", canon_db=path)
            quote, = analyze_segment(ref, canon_db=path)["explicit_quotes"]
            self.assertEqual(quote["edition"], "engkjv")
            self.assertIn("Thou walkest", quote["en_text"])
            self.assertEqual(path.read_bytes(), sha)
