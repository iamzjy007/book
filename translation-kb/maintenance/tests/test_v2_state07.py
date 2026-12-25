"""Release, recovery and competing writers. Only synthetic data and loopback."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from kb import cat_exchange, config, flywheel, pipeline as p, transport
from maintenance.tests import test_v2_transport_live_loopback as local


def reply(*values):
    return dict(segments=[dict(seg_no=i, zh=v) for i, v in enumerate(values, 1)])


class StateTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir=r"D:\AntigravityTemp\translation-kb-v2",
                                                               prefix="test_state07_")))
        self.job = self.root / "稿.db"
        self.bill = self.root / "账.db"

    def web(self, stage, **data):
        data.update(request_id=p.export_stage(self.job, stage)["request_id"])
        p.import_stage(self.job, stage, data)
        return data

    def test_review_blocks_all_outputs_and_requires_reverification(self):
        p.init_job(self.job, "The lantern glowed.", profile="prophetic")
        uncertain = reply("灯亮了。[?待审：需查原文]")
        self.web("draft", **uncertain)
        p.run_gate(self.job)
        old = self.web("high_rewrite", **uncertain)
        self.assertEqual(p.run_verify(self.job)["summary"]["critical"], 0)
        self.assertEqual(p.status(self.job)["status"], "needs_review")
        for action in (lambda: p.export_final(self.job),
                       lambda: cat_exchange.export_tmx(self.root/"a.tmx", job_dbs=[self.job]),
                       lambda: cat_exchange.export_tmx(self.root/"b.tmx", job_dbs=[self.job], allow_warnings=True),
                       lambda: flywheel.harvest_patches([self.job], out_dir=self.root/"harvest")):
            with self.assertRaises(ValueError):
                action()
        self.assertTrue(p.export_final(self.job, allow_warnings=True)["text"].startswith(p.REVIEW_BANNER))
        for version in (1, 2):
            state = p.reopen_segments(self.job, [1], reason="核查")
            self.assertEqual(state["revision_id"], version)
            with self.assertRaises(ValueError):
                p.import_stage(self.job, "high_rewrite", old)
            p.resolve_segment(self.job, 1, "灯亮了。" if version == 1 else "灯发光了。", reason="复核", reviewer="甲")
            with self.assertRaises(ValueError):
                p.export_final(self.job, allow_warnings=True)
            p.run_verify(self.job)
            self.assertEqual(p.status(self.job)["status"], "ready_to_export")
        with closing(sqlite3.connect(self.job)) as db:
            history = db.execute("SELECT action,before_zh,after_zh FROM segment_revisions ORDER BY rev_id").fetchall()
            self.assertEqual([r[0] for r in history], ["reopen","resolve"]*2)
            self.assertEqual(history[1][2], history[2][1])
            self.assertEqual(history[-1][2], "灯发光了。")

    def test_neighbor_replay_literals_and_concurrent_resolution(self):
        p.init_job(self.job, "Visit https://example.org/a.\n\nThe door opened.", profile="prophetic")
        self.web("draft", **reply("访问 __KB_LIT_0__。", "门开了。[?待审：复核]"))
        p.run_gate(self.job)
        self.web("polish_patch", patches=[])
        high = self.web("high_rewrite", segments=[dict(seg_no=2, zh="门开了。")])
        p.run_verify(self.job)
        p.reopen_segments(self.job, [1,2], reason="检查")
        with self.assertRaises(ValueError):
            p.import_stage(self.job, "high_rewrite", high)
        for value in ("", "漏掉网址", "段一\n\n段二", "__KB_LIT_1__"):
            with self.assertRaises(ValueError):
                p.resolve_segment(self.job, 1, value, reason="复核", reviewer="甲")
        def submit(name):
            try:
                return p.resolve_segment(self.job, 1, "请访问 __KB_LIT_0__。", reason="复核", reviewer=name)["status"]
            except ValueError:
                return "conflict"
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(submit, ["甲","乙"]), ["revising","conflict"])
        with self.assertRaises(ValueError):
            p.run_verify(self.job)
        p.resolve_segment(self.job, 2, "门打开了。", reviewer="乙", reason="复核")
        p.run_verify(self.job)
        self.assertIn("https://example.org/a", p.export_final(self.job)["text"])

    def test_old_job_backup_and_migration(self):
        with closing(sqlite3.connect(self.job)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for stmt in p.SCHEMA:
                db.execute(stmt)
            db.execute("INSERT INTO job(job_id,status) VALUES('legacy','drafted')")
            db.execute("INSERT INTO segments(seg_no,raw_en,status) VALUES(1,'legacy text','pending_high')")
            db.execute("""INSERT INTO stage_runs(stage,seg_range,request_id,prompt_tokens,cached_tokens,
                completion_tokens,cost_microyuan,estimated_input,estimated_output)
                VALUES('draft','[1]','legacy-request',1,0,2,1235,0,0)""")
        for _ in range(2):
            self.assertEqual(p.status(self.job)["stats"]["cost_microyuan"], 1235)
        backup, = self.root.glob("*.bak")
        with closing(sqlite3.connect(backup)) as old, closing(sqlite3.connect(self.job)) as current:
            self.assertEqual(old.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertEqual(current.execute("PRAGMA user_version").fetchone()[0], p.JOB_VERSION)
            for table in ("stage_runs", "job", "segments", "patches"):
                for a,b in zip(old.execute("SELECT * FROM "+table),current.execute("SELECT * FROM "+table),strict=True):
                    self.assertEqual(a, b[:len(a)])

    def test_mock_billing_and_privacy(self):
        p.init_job(self.job, "The lantern glowed.\n\nThe door opened.", profile="prophetic")
        models = config.load_models(config.CONFIG/"models.example.toml")
        routes = config.load_routing(config.CONFIG/"routing.example.toml")
        args = dict(models_cfg=models, routing_cfg=routes, ledger_db=self.bill)
        route = routes["routes"]["prophetic"]
        route["optional_logic_audit"] = ["gpt_6_3_astra"]
        with self.assertRaisesRegex(ValueError, "logic_audit"):
            p.run_draft(self.job, dry_run=True, **args)
        route["optional_logic_audit"] = []
        usage = dict(prompt_tokens=100, cached_tokens=0, completion_tokens=10)
        with self.assertRaises(ValueError):
            p.run_draft(self.job, mock_fn=lambda req: dict(reply("灯亮了。"), usage=usage), **args)
        p.run_draft(self.job, mock_fn=lambda req: dict(reply("灯亮了。","门开了。"), usage=usage), **args)
        self.assertEqual(p.status(self.job)["billing_scope"], "accepted_stages_only")
        state = p.status(self.job, self.bill)
        self.assertEqual([state[k+"_microyuan"] for k in ("accepted_cost","failed_settled_cost",
                                                         "pending_reserved","total_ledger_settled")],
                         [1235,1235,0,2470])
        self.assertEqual([a["status"] for a in state["attempts"]], ["failed","accepted"])
        models["providers"]["deepseek"]["mask_phone_numbers"] = True
        phone = self.root/"phone.db"
        p.init_job(phone, "Call +1 202-555-0106 in 2026.", profile="prophetic")
        prompt = p.run_draft(phone, dry_run=True, **args)[0]["prompt"]
        self.assertNotIn("202-555", prompt)
        self.assertIn("2026", prompt)
        p.run_draft(phone, mock_fn=lambda req: reply("请在2026年致电 __KB_LIT_0__。"), **args)
        with closing(sqlite3.connect(phone)) as db:
            self.assertIn("+1 202-555-0106", db.execute("SELECT draft_zh FROM segments").fetchone()[0])


class DispatchTests(unittest.TestCase):
    def setUp(self):
        # One disposable loopback fixture, no production configuration.
        fixture = local.LiveTests()
        fixture.setUpClass()
        self.addCleanup(fixture.doClassCleanups)
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.server = fixture.server
        self.job = fixture.folder/"job.db"
        self.args = dict(models_cfg=fixture.settings, routing_cfg=fixture.routing,
                         ledger_db=fixture.db, allow_live=True, timeout=20)
        p.init_job(self.job, "Mark came.", profile="prophetic")

    def test_approved_snapshot_and_unlocked_http_race(self):
        preview = p.run_draft(self.job, dry_run=True, **dict(self.args, allow_live=False))[0]
        self.args.update(approved_request_id=preview["request_id"])
        rates = self.args["models_cfg"]["models"]["openai"]
        rates["max_output_tokens"] += 1
        with self.assertRaisesRegex(ValueError, "approved"):
            p.run_draft(self.job, **self.args)
        self.assertFalse(self.server.received)
        rates["max_output_tokens"] -= 1
        arrived, release = threading.Event(), threading.Event()
        original = local.Handler.do_POST

        def pause(handler):
            arrived.set()
            release.wait(18)
            original(handler)

        with patch.object(local.Handler, "do_POST", pause), ThreadPoolExecutor(1) as worker:
            running = worker.submit(p.run_draft, self.job, **self.args)
            try:
                self.assertTrue(arrived.wait(10))
                with closing(sqlite3.connect(self.job, timeout=0)) as db:
                    db.execute("BEGIN IMMEDIATE")
                    self.assertEqual(db.execute("SELECT status FROM stage_attempts").fetchone(), ("reserved",))
                    db.rollback()
                rival = """import json,sys
from kb import pipeline
try:
    pipeline.run_draft(sys.argv[1], **json.loads(sys.argv[2]))
except ValueError as exc:
    if '未决' in str(exc):
        sys.exit(73)
    raise
"""
                race = subprocess.run([sys.executable, "-B", "-c", rival, str(self.job),
                                       json.dumps(self.args, default=str)], cwd=p.ROOT, timeout=15)
                self.assertEqual(race.returncode, 73)
                request = p.export_stage(self.job, "draft")
                p.import_stage(self.job, "draft", dict(reply("马可到了。"), request_id=request["request_id"]))
            finally:
                release.set()
            with self.assertRaises(ValueError):
                running.result()
        self.assertEqual(len(self.server.received), 1)
        state = p.status(self.job, self.args["ledger_db"])
        self.assertEqual(state["failed_settled_cost_microyuan"], 130)
        self.assertEqual(len(state["stats"]["stages"]), 1)
        self.assertEqual(state["attempts"][0]["status"], "failed")

    def test_process_crash_after_reserve_never_retries(self):
        script = """import json,os,sys
from kb import pipeline,transport
send = transport.send_stage
def interrupt(*args, **opts):
    notify = opts['on_reserved']
    def crash(ticket):
        notify(ticket)
        os._exit(71)
    return send(*args, **dict(opts, on_reserved=crash))
transport.send_stage=interrupt
pipeline.run_draft(sys.argv[1], **json.loads(sys.argv[2]))
"""
        outcome = subprocess.run([sys.executable, "-B", "-c", script, str(self.job),
                                  json.dumps(self.args, default=str)], cwd=p.ROOT, timeout=10)
        self.assertEqual(outcome.returncode, 71)
        self.assertGreater(p.status(self.job, self.args["ledger_db"])["pending_reserved_microyuan"], 0)
        with self.assertRaisesRegex(ValueError, "未决"):
            p.run_draft(self.job, **self.args)
        self.assertFalse(self.server.received)
