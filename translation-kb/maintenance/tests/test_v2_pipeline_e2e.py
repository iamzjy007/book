"""End-to-end acceptance. Mock callbacks receive only the masked stage request."""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from kb import ROOT, pipeline as flow
from kb.config import CONFIG, load_models, load_routing
from kb.ledger import Ledger, BudgetExceededError

HIGH = " ".join(["Wait"] * 86) + "; listen; pray."
SOURCE = ("# Letter\n\nDate: 2026\n\nMark visited us.\n\nI will never leave.\n\n" + HIGH +
          "\n\nSee https://example.org/a and a@example.org.\n\n========")


def change(n, source, before, after):
    return dict(seg_no=n, source_span=source, before_zh=before, after_zh=after, mqm_category="Fluency",
                severity="minor", reading="来访", reason="口语自然", preserves="保留人称和动作")


def response(*pairs):
    return {"segments": [dict(seg_no=n, zh=text) for n, text in pairs]}


def bill(reply, tokens):
    return {**reply, "usage": {"prompt_tokens": tokens, "cached_tokens": 10, "completion_tokens": 20}}


class PipelineTests(unittest.TestCase):
    def setUp(self):
        root = Path(r"D:\AntigravityTemp\translation-kb-v2")
        root.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(dir=root, prefix="test_pipeline_")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.job = self.folder / "单篇.db"
        self.ledger = self.folder / "账本.db"
        models = load_models(CONFIG / "models.example.toml")
        for model in models["models"].values():
            model.update(input_microyuan_per_1m=1_000_000, cached_input_microyuan_per_1m=500_000,
                         output_microyuan_per_1m=2_000_000)
        self.routing = load_routing(CONFIG / "routing.example.toml")
        self.cfg = dict(models_cfg=models, routing_cfg=self.routing, ledger_db=self.ledger)

    def rows(self, sql):
        with closing(sqlite3.connect(self.job.as_uri()+"?mode=ro", uri=True)) as db:
            return db.execute(sql).fetchall()

    def init(self, text=SOURCE):
        return flow.init_job(self.job, text, profile="prophetic")

    def draft(self, req):
        self.assertEqual(req["seg_nos"], [1, 3, 4, 6])
        self.assertNotIn("example.org", req["prompt"])
        instruction = json.loads(req["prompt"].rsplit("\n\n", 1)[1])
        last = instruction["segments"][-1]["text"]
        url, email = re.findall(r"__KB_LIT_\d+__", last)
        reply = response((1, "# 来信"), (3, "马可曾来看我们。"), (4, "我走了。劣稿暗记[?待审：专属疑点甲]"),
                         (6, f"参看 {url} 和 {email}。"))
        return bill(reply, 100)

    def polish(self, req):
        self.assertEqual(req["seg_nos"], [1, 3, 6])
        self.assertNotIn("劣稿暗记", req["prompt"])
        return bill({"patches": [change(3, "visited", "曾来看", "来看")]}, 120)

    def rewrite(self, req):
        self.assertEqual(req["seg_nos"], [4, 5])
        for forbidden in ("劣稿暗记", "专属疑点甲", "draft_zh", "我离开了。", "我走了。"):
            self.assertNotIn(forbidden, req["prompt"])
        self.assertIn("马可来看我们。", req["prompt"])
        return bill(response((4, "我永不离开。"), (5, "等候。" * 86 + "聆听。祷告。")), 150)

    def example(self):
        self.init()
        preview = flow.run_draft(self.job, **self.cfg, dry_run=True)
        self.assertEqual(len(preview), 1)
        self.assertFalse(self.ledger.exists())
        flow.run_draft(self.job, **self.cfg, mock_fn=self.draft)
        self.assertEqual(flow.run_draft(self.job, **self.cfg, mock_fn=self.fail), [])
        report = flow.run_gate(self.job)
        self.assertEqual(report["summary"]["escalate_paragraphs"], [2])
        self.assertEqual(report["summary"]["escalate_seg_nos"], [4])
        self.assertEqual({item["code"] for item in report["findings"]},
                         {"NEGATION_DROPPED", "MODEL_UNCERTAINTY_FLAG"})
        self.assertEqual(flow.run_gate(self.job), report)
        self.assertEqual(self.rows("SELECT seg_no FROM segments WHERE status='escalated_rewrite'"), [(4,)])
        flow.run_polish(self.job, **self.cfg, mock_patch_fn=self.polish, mock_rewrite_fn=self.rewrite)
        self.assertEqual(flow.run_polish(self.job, **self.cfg, mock_patch_fn=self.fail, mock_rewrite_fn=self.fail), [])
        self.assertEqual(flow.run_verify(self.job)["summary"]["critical"], 0)
        return flow.export_final(self.job)

    @patch("socket.socket", side_effect=AssertionError("unexpected network"))
    def test_four_stages_with_real_gate_and_ledger(self, socket):
        out = self.example()
        self.assertEqual(out["status"], "ready_to_export")
        self.assertIn("马可来看我们。", out["text"])
        self.assertIn("https://example.org/a 和 a@example.org。", out["text"])
        self.assertNotIn("劣稿暗记", out["text"])
        self.assertIn("Date: 2026", out["text"])
        self.assertTrue(out["text"].endswith("========"))
        stats = out["stats"]
        self.assertEqual(stats["patch_count"], 1)
        self.assertEqual(stats["escalated_segments"], [4])
        self.assertEqual(stats["risk_counts"]["HIGH"], 1)
        self.assertEqual(stats["prompt_tokens"], 370)
        self.assertEqual(stats["cached_tokens"], 30)
        self.assertEqual(stats["completion_tokens"], 60)
        self.assertEqual(stats["cost_microyuan"], 475)
        self.assertEqual(Ledger(self.ledger, 50_000_000).remaining_budget_microyuan(), 50_000_000-475)
        self.assertEqual(len(stats["stages"]), 3)
        self.assertIsInstance(stats["estimated_savings_ratio"], float)
        self.assertEqual(self.rows("PRAGMA integrity_check"), [("ok",)])
        self.assertEqual(self.rows("PRAGMA foreign_key_check"), [])
        socket.assert_not_called()

    def web(self, stage, reply):
        request = flow.export_stage(self.job, stage)
        flow.import_stage(self.job, stage, dict(reply, request_id=request["request_id"]))

    def test_web_import_rollback_replay_and_echo(self):
        self.init("Mark visited.\n\nOn Sinai.")
        request = flow.export_stage(self.job, "draft")
        draft = response((1, "马可来看望。"), (2, "在西奈山上。"))
        with self.assertRaises(ValueError):
            flow.import_stage(self.job, "draft", dict(draft, request_id="stale"))
        with self.assertRaises(ValueError):
            self.web("draft", response((1, "错。"), (1, "错。")))
        self.assertEqual(self.rows("SELECT draft_zh FROM segments"), [(None,), (None,)])
        draft["request_id"] = request["request_id"]
        flow.import_stage(self.job, "draft", draft)
        flow.import_stage(self.job, "draft", draft)
        self.assertEqual(self.rows("SELECT count(*) FROM stage_runs"), [(1,)])
        flow.run_gate(self.job)
        good = change(1, "visited", "看望", "探望")
        bad = change(2, "Sinai", "奈", "乃")
        for edit, regex in ((bad, "西奈"), (dict(good, source_span="fiction"), "原文"),
                            (dict(good, before_zh="来看"), "重叠"), (dict(good, seg_no=3), "段号")):
            with self.subTest(edit=edit), self.assertRaisesRegex(ValueError, regex):
                self.web("polish_patch", {"patches": [good, edit]})
            self.assertEqual(self.rows("SELECT count(*) FROM patches"), [(0,)])
            self.assertEqual(self.rows("SELECT final_zh FROM segments"), [(None,), (None,)])
        request = flow.export_stage(self.job, "polish_patch")
        flow.import_stage(self.job, "polish_patch", {"patches": [good], "request_id": request["request_id"]})
        flow.run_verify(self.job)
        self.assertEqual(flow.export_final(self.job)["text"], "马可来探望。\n\n在西奈山上。")

    def test_budget_stops_before_dispatch_and_no_live_transport(self):
        self.init("He spoke.")
        self.routing["budget"]["default_run_cap_microyuan"] = 1
        with self.assertRaises(BudgetExceededError):
            flow.run_draft(self.job, **self.cfg, mock_fn=self.fail)
        with self.assertRaisesRegex(ValueError, "禁止"):
            flow.run_draft(self.job, **self.cfg)
        self.assertEqual(flow.status(self.job)["pending"]["draft"], [1])
        self.assertEqual(self.rows("SELECT count(*) FROM stage_runs"), [(0,)])

    def test_final_gate_blocks_critical_and_partial_export(self):
        self.init("He did not leave.")
        with self.assertRaises(ValueError):
            flow.export_final(self.job, allow_warnings=True)
        with self.assertRaises(ValueError):
            flow.run_gate(self.job)
        self.web("draft", response((1, "他走了。")))
        flow.run_gate(self.job)
        self.assertNotIn("他走了。", flow.export_stage(self.job, "high_rewrite")["prompt"])
        self.web("high_rewrite", response((1, "他已经走了。")))
        report = flow.run_verify(self.job)
        self.assertEqual(report, flow.run_verify(self.job))
        self.assertEqual(report["summary"]["critical"], 1)
        self.assertEqual(flow.status(self.job)["status"], "needs_review")
        with self.assertRaises(ValueError):
            flow.export_final(self.job)
        self.assertEqual(flow.export_final(self.job, allow_warnings=True)["text"], "【待审副本，请勿发布】\n\n他已经走了。")

    def test_interrupt_after_patch_retries_only_rewrite(self):
        self.init()
        flow.run_draft(self.job, **self.cfg, mock_fn=self.draft)
        flow.run_gate(self.job)
        def interrupt(_):
            raise RuntimeError("interruption")
        with self.assertRaises(RuntimeError):
            flow.run_polish(self.job, **self.cfg, mock_patch_fn=self.polish, mock_rewrite_fn=interrupt)
        self.assertEqual(flow.status(self.job)["pending"]["polish_patch"], [])
        flow.run_polish(self.job, **self.cfg, mock_patch_fn=self.fail, mock_rewrite_fn=self.rewrite)
        self.assertEqual(self.rows("SELECT count(*) FROM patches"), [(1,)])
        self.assertEqual(flow.status(self.job)["stats"]["cost_microyuan"], 475)

    def test_private_path_and_mixed_literal_refusal(self):
        with self.assertRaises(ValueError):
            flow.init_job(ROOT / "forbidden.db", "Hello.", profile="prophetic")
        self.init("See https://example.org.\n\nEmail a@example.com.")
        with self.assertRaises(FileExistsError):
            self.init("Other.")
        with self.assertRaises(ValueError):
            self.web("draft", response((1, "参看。"), (2, "邮件。")))
        self.assertEqual(flow.status(self.job)["pending"]["draft"], [1, 2])

    def test_high_only_and_only_pass_through(self):
        self.init(HIGH)
        self.assertEqual(flow.run_draft(self.job, **self.cfg, mock_fn=self.fail), [])
        self.assertEqual(flow.run_gate(self.job)["summary"]["critical"], 0)
        self.assertEqual(flow.export_stage(self.job, "high_rewrite")["seg_nos"], [1])
        path = self.folder / "other.db"
        flow.init_job(path, "Date: 2026\n\nMark 6:7 AMPC", profile="prophetic")
        flow.run_gate(path)
        flow.run_verify(path)
        self.assertEqual(flow.export_final(path)["text"], "Date: 2026\n\nMark 6:7 AMPC")

    def test_heading_escalates_without_borrowing_a_body_index(self):
        self.init("# News\n\nHe went.")
        self.web("draft", response((1, "# [待翻译]"), (2, "他走了。")))
        report = flow.run_gate(self.job)
        self.assertEqual(report["summary"]["escalate_seg_nos"], [1])
        self.assertEqual(report["summary"]["escalate_paragraphs"], [])
        self.assertEqual(flow.export_stage(self.job, "polish_patch")["seg_nos"], [2])
        self.web("polish_patch", {"patches": []})
        self.web("high_rewrite", response((1, "# [待翻译]")))
        self.assertEqual(flow.run_verify(self.job)["summary"]["critical"], 1)
        with self.assertRaises(ValueError):
            flow.export_final(self.job)
