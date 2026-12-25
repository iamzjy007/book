"""Round 07 manual handoff and publishing contracts. No network."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from kb import ROOT, pipeline


class WebContract(unittest.TestCase):
    def setUp(self):
        base = Path(r"D:\AntigravityTemp\translation-kb-v2")
        base.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(dir=base, prefix="test_web07_")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.job = self.folder / "门.db"
        pipeline.init_job(self.job, "The door opened.", profile="prophetic")
        self.rid = pipeline.export_stage(self.job, "draft")["request_id"]

    def cli(self, action, *args, code=0):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "cli.py"), "pipeline", action,
                                 str(self.job), *map(str, args)], cwd=self.folder, capture_output=True,
                                encoding="utf-8", timeout=60)
        self.assertEqual(result.returncode, code, result.stderr or result.stdout[:400])
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def test_cross_job_wrong_stage_changed_reply_and_exact_replay(self):
        lamp = self.folder / "灯.db"
        pipeline.init_job(lamp, "The lantern glowed.", profile="prophetic")
        other = pipeline.export_stage(lamp, "draft")["request_id"]
        self.assertNotEqual(other, self.rid)
        wrong = dict(segments=[dict(seg_no=1, zh="灯亮了。")])
        for extra in ({}, dict(request_id=None), dict(request_id="wrong"), dict(request_id=other)):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                pipeline.import_stage(self.job, "draft", {**wrong, **extra})
        self.assertEqual(pipeline.status(self.job)["pending"]["draft"], [1])
        valid = dict(request_id=self.rid, segments=[dict(seg_no=1, zh="门开了。")])
        pipeline.import_stage(self.job, "draft", valid)
        pipeline.run_gate(self.job)
        with self.assertRaises(ValueError):
            pipeline.import_stage(self.job, "polish_patch", dict(request_id=self.rid, patches=[]))
        with self.assertRaises(ValueError):
            pipeline.import_stage(self.job, "draft", dict(wrong, request_id=self.rid))
        first = pipeline.status(self.job)
        self.assertEqual(pipeline.import_stage(self.job, "draft", valid), first)
        self.assertEqual(len(first["stats"]["stages"]), 1)

    def test_plain_json_and_duplicate_keys_at_both_levels(self):
        plain = self.cli("export-stage", "draft")
        envelope = json.loads(self.cli("export-stage", "draft", "--json"))
        self.assertRegex(self.rid, r"^[a-f0-9]{64}$")
        self.assertEqual(envelope["request_id"], self.rid)
        self.assertEqual(envelope["prompt"].strip(), plain.strip())
        self.assertIn(self.rid, plain)
        self.assertIn("request_id", plain)
        body = json.loads(plain.rsplit("\n\n", 1)[1])
        self.assertEqual(body["request_id"], self.rid)
        self.assertEqual(body["response_format"]["request_id"], self.rid)
        self.assertRegex(envelope["source_sha256"], r"^[a-f0-9]{64}$")
        self.assertEqual(body["source_digest"], envelope["source_sha256"][:12])
        self.assertTrue({"job_id", "stage", "batch_id", "revision_id", "seg_nos",
                         "prompt_version"}.issubset(envelope))
        reply = self.folder / "回复.json"
        raw = '{"request_id":"%s","segments":[{"seg_no":1,"zh":"门开了。"}]}' % self.rid
        for bad in ('{"request_id":"stale",' + raw[1:],
                    raw.replace('"seg_no":', '"seg_no":99,"seg_no":')):
            reply.write_text(bad, encoding="utf-8-sig")
            self.cli("import-stage", "draft", reply, code=1)
            self.assertEqual(pipeline.status(self.job)["pending"]["draft"], [1])
        reply.write_text(raw, encoding="utf-8-sig")
        self.cli("import-stage", "draft", reply)

    def test_status_ledger_and_dry_run_refuses_live_approval(self):
        from kb.ledger import Ledger
        ledger = self.folder / "预算.db"
        Ledger(ledger, 1000)
        state = json.loads(self.cli("status", "--ledger", ledger))
        self.assertEqual(state["billing_scope"], "job_ledger")
        for field in ("accepted_cost_microyuan", "failed_settled_cost_microyuan",
                      "pending_reserved_microyuan", "total_ledger_settled_microyuan"):
            self.assertEqual(state[field], 0)
        self.cli("run", "--dry-run", "--approved-request-id", self.rid, code=1)

    def test_strict_review_and_revision(self):
        flagged = [dict(seg_no=1, zh="门开了。[?待审：门的方向]")]
        for stage in ("draft", "high_rewrite"):
            rid = pipeline.export_stage(self.job, stage)["request_id"]
            pipeline.import_stage(self.job, stage, dict(segments=flagged, request_id=rid))
            if stage == "draft":
                pipeline.run_gate(self.job)
        self.cli("verify")
        self.cli("verify", "--strict", code=2)
        self.cli("export", code=1)
        self.assertTrue(self.cli("export", "--allow-warnings").startswith("【待审副本，请勿发布】"))
        self.cli("reopen", "--segs", 1, "--reason", "查原文")
        fixed = self.folder / "修订.md"
        fixed.write_text("门开了。\n", encoding="utf-8-sig")
        self.cli("resolve", "--seg", 1, "--reviewer", "editor", "--reason", "未说明方向", "--file", fixed)
        self.cli("export", code=1)
        self.cli("verify", "--strict")
        self.assertEqual(self.cli("export").strip(), "门开了。")
        self.assertEqual(json.loads(self.cli("status"))["billing_scope"], "accepted_stages_only")
