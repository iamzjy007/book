"""Regression checks for v2 routing, real source briefs, and role boundaries."""
import hashlib
import json
import unittest
from xml.etree import ElementTree
from zipfile import ZipFile

from kb import ROOT
from kb.packet import (build_packet, render_draft_prompt, render_patch_polish_prompt,
                       render_high_rewrite_prompt, render_markdown_packet, read_markdown_source)
from kb.segmenter import segment_document
from kb.triage import triage_document


def route(source, profile="prophetic", lex=None, intertext=None):
    return triage_document(segment_document(source), lex or {}, intertext or {}, profile=profile)[0]


def request(packet, prompt):
    prefix = packet["system_prefix"] + "\n\n"
    if not prompt.startswith(prefix) or prompt.count(prefix) != 1:
        raise AssertionError("The system prefix must appear exactly once")
    return json.loads(prompt[len(prefix):])


class TriageTests(unittest.TestCase):
    def test_lengths_thresholds_and_language_boundaries(self):
        short = "word " * 44
        self.assertEqual(route(short)["risk_level"], "LOW")
        self.assertEqual(route(short + "word")["risk_score"], 2)
        self.assertEqual(route(short + "word")["risk_level"], "MED")
        self.assertEqual(route(short + "word", "theology")["risk_level"], "HIGH")
        self.assertEqual(route(short + ". " + "word "*6)["risk_score"], 1)
        self.assertEqual(route(short + ". " + "word "*40)["risk_score"], 1)
        self.assertEqual(route(short + ". " + "word "*41)["risk_score"], 2)
        self.assertEqual(route("One; two—three.")["risk_score"], 1)
        for text in ("[gap]", "〔校补〕", "διαθήκη", "cīvis"):
            with self.subTest(text=text):
                self.assertEqual(route(text, "ancient_lit")["risk_level"], "HIGH")
                self.assertEqual(route(text, "sermon")["risk_level"], "LOW")
        self.assertEqual(route("They don’t know.", "ancient_lit")["risk_level"], "LOW")

    def test_syntax_ambiguity_divergence_and_mixed_quotes(self):
        mixed = 'If you ask, I never said “Go”.'
        result = route(mixed)
        self.assertEqual(result["route_mode"], "high_direct_rewrite")
        self.assertEqual(result["risk_score"], 3)
        self.assertEqual(result, route(mixed))
        self.assertEqual(route("I did not tell anyone not to go.")["risk_score"], 2)
        self.assertEqual(route("Press play.")["risk_score"], 1)
        self.assertEqual(route("One.", lex={"soft_hints": [{"paragraph": 1}]*4})["risk_score"], 1)
        choice = {"paragraph": 1, "alternative_senses": {"reading": "另一义"}}
        self.assertEqual(route("One.", lex={"context_choices": [choice]})["risk_score"], 1)
        for echo in ({"scope_diff": {"changed": True}},
                     {"anchors": ["went", "home"], "source_only": ["also"], "verse_only": ["often"]}):
            self.assertEqual(route("One.", intertext={1: {"parallel_echoes": [echo]}})["risk_score"], 2)
        inline = build_packet("He added, “Jesus wept.” John 11:35 NKJV.")["segments"][0]
        self.assertTrue(any("异版" in reason for reason in inline["triage"]["risk_reasons"]))

    def test_metadata_and_anchor(self):
        source = "# Chapter 001 · Test\n\nDate: 2026-12-21\n\n=====\n\n“Jesus wept.”\n\nJohn 11:35 WEB"
        doc = build_packet(source)
        self.assertEqual([s["triage"]["route_mode"] for s in doc["segments"]], [
            "draft_then_patch", "deterministic_pass", "deterministic_pass", "quote_anchored", "deterministic_pass"])
        self.assertEqual([s["body_index"] for s in doc["segments"]], [None, None, None, 1, None])
        self.assertEqual(doc["risk_summary"]["ratios"]["LOW"], 1.0)
        self.assertEqual(doc["segments"][3]["intertext"]["explicit_quotes"][0]["cuv_text"], "耶稣哭了。")
        other = build_packet(source.replace("WEB", "AMPC"))
        self.assertNotEqual(other["segments"][3]["triage"]["route_mode"], "quote_anchored")


class PacketTests(unittest.TestCase):
    def test_lori_brief_and_markdown(self):
        packet = build_packet((ROOT / "examples/lori-133.md").read_text(encoding="utf-8"), book="lori")
        self.assertEqual(packet["schema_version"], "packet-v2")
        self.assertEqual(packet["chapter"], "133")
        self.assertEqual(packet["source_sha256"], hashlib.sha256(packet["source"].encode("utf-8")).hexdigest())
        self.assertEqual(len(packet["segments"]), 15)
        self.assertEqual(packet["segments"][3]["triage"]["risk_level"], "HIGH")
        self.assertEqual(packet["segments"][-1]["kind"], "citation")
        self.assertEqual(packet["segments"][-2]["intertext"]["explicit_quotes"][0]["ref"], "MAR.6.7")
        for seg in packet["segments"]:
            self.assertLessEqual(len(seg["soft_hints"]), 3)
            for group in ("hard_locks", "context_choices", "soft_hints"):
                for hit in seg[group]:
                    self.assertEqual(hit["paragraph"], seg["seg_no"])
                    self.assertIn(hit["fragment"], seg["text"])
                    self.assertNotEqual(hit["fragment"], "Mark")
        brief = render_markdown_packet(packet)
        for required in ("HIGH", "风险分级总览", "红海", "万军之耶和华", "马可福音", "AMPC"):
            self.assertIn(required, brief)
        self.assertEqual(read_markdown_source(brief)["source"], packet["source"])
        with self.assertRaises(ValueError):
            read_markdown_source(brief.replace(packet["source_sha256"], "0000"))

    def test_ancient_real_epub_paragraph_and_uncapped_locks(self):
        with ZipFile(ROOT.parent / "bible" / "The Ultimate Ethiopian Bible in English.epub") as archive:
            xml = ElementTree.fromstring(archive.read("OEBPS/c95S.xhtml"))
        passage = "".join(xml.find(".//{*}p").itertext())
        packet = build_packet(passage, profile="ancient_lit")
        seg, = packet["segments"]
        self.assertEqual(seg["triage"]["route_mode"], "high_direct_rewrite")
        self.assertGreater(len(seg["hard_locks"]), 12)
        self.assertIn("马他提亚", [h["preferred_zh"] for h in seg["hard_locks"]])
        self.assertLessEqual(len(seg["soft_hints"]), 3)
        self.assertTrue(all(e["profile_id"] == "ancient_lit" for e in packet["exemplars"]))
        self.assertEqual(len(packet["exemplars"]), 3)
        self.assertEqual(request(packet, render_draft_prompt(packet))["segments"], [])
        only, = request(packet, render_high_rewrite_prompt(packet, [1]))["segments"]
        self.assertEqual(only["hard_locks"], seg["hard_locks"])

    def test_prefix_exemplars_and_scope(self):
        first = build_packet("Trust in My timing.")
        second = build_packet("If you ask, I never said “Go”.")
        theology = build_packet(first["source"], profile="theology")
        sermon = build_packet(first["source"], profile="sermon")
        self.assertEqual(first["system_sha256"], hashlib.sha256(first["system_prefix"].encode("utf-8")).hexdigest())
        self.assertEqual(first["system_prefix"], second["system_prefix"])
        self.assertNotEqual(first["system_sha256"], theology["system_sha256"])
        self.assertEqual(len(first["exemplars"]), 3)
        self.assertEqual(len(theology["exemplars"]), 3)
        self.assertEqual(len(sermon["exemplars"]), 3)
        self.assertTrue(all(row["profile_id"] == "sermon" for row in sermon["exemplars"]))
        for doc in (sermon, theology):
            chosen = doc["exemplars"]
            self.assertEqual(len({r["id"] for r in chosen}), 3)
            self.assertTrue(all(r["profile_id"] == doc["profile"] for r in chosen))
            projected = request(doc, render_high_rewrite_prompt(doc, [1]))
            self.assertEqual([row["target_zh"] for row in projected["exemplars"]],
                             [row["target_zh"] for row in chosen])
        self.assertNotEqual(first["exemplars"], second["exemplars"])
        self.assertEqual(first, build_packet(first["source"]))
        self.assertEqual(build_packet("A.", max_exemplars=0)["exemplars"], [])
        with self.assertRaises(ValueError):
            build_packet("# Chapter 001 · A\n\nX", chapter="002")
        with self.assertRaises(ValueError):
            build_packet("# Chapter 001 · A\n\nX\n\n# Chapter 002 · B\n\nY")
        self.assertTrue(build_packet("Fertilizers.", book="dydi", chapter="401")["segments"][0]["context_choices"])
        self.assertFalse(build_packet("Fertilizers.", book="lori", chapter="401")["segments"][0]["context_choices"])

    def test_prompt_projections_no_cross_stage_draft_leakage(self):
        source = "Date: 2026-12-21\n\nOne.\n\nTwo.\n\nIf you ask, I never said “Go”.\n\nFive."
        packet = build_packet(source)
        draft = request(packet, render_draft_prompt(packet))
        self.assertEqual([s["seg_no"] for s in draft["segments"]], [2, 3, 5])
        self.assertIn("[?待审：原因]", draft["instructions"])
        self.assertEqual(draft["segments"][0]["read_only_context"]["next"], "Two.")
        self.assertEqual(draft["response_format"]["segments"][0], {"seg_no": "int", "zh": "str"})
        self.assertEqual(len(draft["exemplars"]), 3)
        qa = {"summary": {"escalate_paragraphs": [2]},
              "findings": [{"seg_no": 3, "target_span": "废稿"}, {"seg_no": 2, "target_span": "此段"}]}
        drafts = {2: "甲", 3: "废稿", 5: "丁"}
        patch = request(packet, render_patch_polish_prompt(packet, drafts, qa, [2, 3]))
        self.assertEqual([s["seg_no"] for s in patch["segments"]], [2])
        self.assertEqual(patch["segments"][0]["findings"], [qa["findings"][1]])
        self.assertNotIn("废稿", str(patch))
        self.assertEqual(set(patch["response_format"]["patches"][0]), {
            "seg_no", "source_span", "before_zh", "after_zh", "mqm_category", "severity", "reading", "reason", "preserves"})
        packet["segments"][2].update(draft_zh="废稿", qa_report=qa)
        raw = render_high_rewrite_prompt(packet, [3, 4], {1: "不相邻", 2: "前句", 3: "废稿", 4: "废稿", 5: "后句"})
        for token in ("废稿", "不相邻", "draft_zh", "qa_report", "target_span"):
            self.assertNotIn(token, raw)
        rewrite = request(packet, raw)
        self.assertEqual(rewrite["exemplars"], draft["exemplars"])
        self.assertEqual([s["neighbor_zh"] for s in rewrite["segments"]], [{"2": "前句"}, {"5": "后句"}])
        with self.assertRaises(ValueError):
            render_high_rewrite_prompt(packet, [1])
        with self.assertRaises(ValueError):
            render_high_rewrite_prompt(packet, [3, 3])
