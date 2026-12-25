"""Offline accounting migration, reconciliation and privacy policy checks."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from kb.config import CONFIG, load_models
from kb.ledger import Ledger, billing_summary
from kb.providers import mask_literals, restore_literals, stage_payload


class BillingTests(unittest.TestCase):
    def setUp(self):
        root = Path(r"D:\AntigravityTemp\translation-kb-v2")
        root.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(dir=root, prefix="test_billing07_")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "费用.db"
        self.args = ("p", "m", "j", "draft", 20, 10, dict(input_microyuan_per_1m=1_000_000,
            output_microyuan_per_1m=2_000_000, cached_input_microyuan_per_1m=500_000,
            cache_write_input_microyuan_per_1m=1_250_000))

    def test_old_ledger_backup_and_exact_reconciliation(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE ledger_budget(id INTEGER PRIMARY KEY,cap,remaining);
                INSERT INTO ledger_budget VALUES(1,100,90);
                CREATE TABLE usage(id INTEGER PRIMARY KEY,provider,model,job_id,stage,est_tokens,
                    actual_prompt_tokens,actual_cached_tokens,actual_completion_tokens,status,stamp);
                INSERT INTO usage VALUES(1,'p','m','j','draft',10,10,0,0,'ok','old');
                CREATE TABLE costs(usage_id INTEGER PRIMARY KEY,reserved_microyuan,actual_microyuan,
                    input_rate,cached_rate,output_rate);
                INSERT INTO costs VALUES(1,10,10,1000000,500000,2000000);
                CREATE TABLE provider_blocks(provider,model,reason,cooldown_until,PRIMARY KEY(provider,model));
            """)
        self.assertEqual(billing_summary(self.path, "j", {1: "legacy"})["accepted_cost_microyuan"], 10)
        account = Ledger(self.path, 100)
        self.assertEqual(account.remaining_budget_microyuan(), 90)
        self.assertEqual(Ledger(self.path, 100).remaining_budget_microyuan(), 90)
        backup, = self.path.parent.glob("*.bak")
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (0,))
            self.assertEqual(db.execute("SELECT * FROM ledger_budget").fetchone(), (1, 100, 90))
            self.assertEqual(db.execute("SELECT actual_microyuan FROM costs").fetchone(), (10,))
        ticket = account.reserve(*self.args, request_id="r", attempt_id="a", batch_key="b")
        account.settle(ticket, "ok", 20, 4, 5, cache_write_tokens=6)
        account.reserve(*self.args, request_id="r2", attempt_id="a2", batch_key="b")
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (2,))
            self.assertEqual(db.execute("""SELECT request_id,attempt_id,actual_cache_write_tokens
                FROM usage ORDER BY id""").fetchall(), [(None,None,None), ("r","a",6), ("r2","a2",None)])
        self.assertEqual(billing_summary(self.path, "j", [ticket]), dict(accepted_cost_microyuan=30,
            failed_settled_cost_microyuan=10, pending_reserved_microyuan=45, total_ledger_settled_microyuan=40))
        self.assertEqual(billing_summary(self.path, "j", {ticket: "r"})["accepted_cost_microyuan"], 30)
        with self.assertRaisesRegex(ValueError, "request_id"):
            billing_summary(self.path, "j", {ticket: "wrong-ledger"})

    def test_same_batch_only_one_concurrent_claim(self):
        ledger = Ledger(self.path, 1000)

        def claim(i):
            try:
                return ledger.reserve(*self.args, request_id=str(i), attempt_id=str(i), batch_key="batch")
            except ValueError as exc:
                self.assertIn("人工对账", str(exc))
                return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(claim, range(8))).count(None), 7)
        self.assertEqual(ledger.remaining_budget_microyuan(), 955)
        ledger.reserve(*self.args, batch_key="next")
        self.assertEqual(ledger.remaining_budget_microyuan(), 910)

    def test_reject_inconsistent_old_ledger_before_migration(self):
        Ledger(self.path, 100).reserve(*self.args)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("PRAGMA user_version=0")
            db.execute("UPDATE costs SET actual_microyuan=11")
        with self.assertRaisesRegex(ValueError, "拒绝迁移"):
            Ledger(self.path, 100)
        self.assertFalse(list(self.path.parent.glob("*.bak")))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (0,))
            self.assertEqual(db.execute("SELECT actual_microyuan FROM costs").fetchone(), (11,))

    def test_restart_without_batch_cannot_double_reserve(self):
        ticket = Ledger(self.path, 100).reserve(*self.args)
        ledger = Ledger(self.path, 100)
        with self.assertRaisesRegex(ValueError, "人工对账"):
            ledger.reserve(*self.args)
        self.assertEqual(ledger.remaining_budget_microyuan(), 55)
        ledger.settle(ticket, "ok", 20, 4, 5, cache_write_tokens=6)
        self.assertEqual(ledger.remaining_budget_microyuan(), 70)

    def test_phone_is_opt_in_and_reversible(self):
        raw = "In 2026 read John 15:1-12. Call +1 202-555-0106 or (202) 555-0106 or 010-12345678."
        original, base = mask_literals(raw)
        self.assertIn("+1 202-555-0106", original)
        masked, table = mask_literals(raw, mask_phone_numbers=True)
        self.assertEqual(list(base.values()), ["15:1-12"])
        self.assertEqual(list(table.values()), ["15:1-12", "+1 202-555-0106", "(202) 555-0106", "010-12345678"])
        self.assertIn("2026", masked)
        self.assertEqual(restore_literals(masked, table), raw)
        path = self.path.with_suffix(".toml")
        source = (CONFIG / "models.example.toml").read_text(encoding="utf-8")
        for flag in ("1", "true"):
            path.write_text(source.replace("[providers.bailian]", f"[providers.bailian]\nmask_phone_numbers = {flag}"),
                            encoding="utf-8")
            if flag == "1":
                with self.assertRaises(ValueError):
                    load_models(path)
            else:
                with self.assertRaisesRegex(ValueError, "电话"):
                    stage_payload(load_models(path), "qwen_max", {"prompt": original})
