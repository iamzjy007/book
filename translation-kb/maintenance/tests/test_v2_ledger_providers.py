"""Round 01. All model inputs, responses and charges are synthetic."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stdout
from dataclasses import replace
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from kb.config import CONFIG, load_models
from kb.ledger import BudgetExceededError, Ledger, ModelBlockedError
from kb.providers import (NoRedirect, ProviderRequest, build_payload, call_model, main,
                          mask_literals, restore_literals)

RATES = dict(input_microyuan_per_1m=2_000_000, cached_input_microyuan_per_1m=500_000,
             output_microyuan_per_1m=5_000_000)


class LedgerTest(unittest.TestCase):
    def test_cache_write_pricing_validation_and_bound(self):
        model_file = self.path.parent / "model-test.toml"
        original = (CONFIG / "models.example.toml").read_text(encoding="utf-8")
        for price in ("-1", "false", "1.25", "2500000"):
            model_file.write_text(original.replace("input_microyuan_per_1m = 9500000",
                f"input_microyuan_per_1m = 2000000\ncache_write_input_microyuan_per_1m = {price}"),
                encoding="utf-8")
            if price == "2500000":
                model = load_models(model_file)["models"]["deepseek_v4_pro"]
                self.assertEqual(model["cache_write_input_microyuan_per_1m"], 2500000)
            else:
                with self.assertRaises(ValueError):
                    load_models(model_file)
        rates = dict(RATES, cache_write_input_microyuan_per_1m=4_000_000)
        with self.assertRaises(BudgetExceededError):
            self.reserve(26, 0, rates)
        ticket = self.reserve(10, 1, rates)
        self.assertEqual(self.ledger.remaining_budget_microyuan(), 55)
        for bad in (9, -1, False, 1.5):
            with self.assertRaises(ValueError):
                self.ledger.settle(ticket, "ok", 10, 2, 1, cache_write_tokens=bad)
        self.assertEqual(self.ledger.remaining_budget_microyuan(), 55)
        self.ledger.settle(ticket, "ok", 10, 2, 1, cache_write_tokens=3)
        self.assertEqual(self.ledger.remaining_budget_microyuan(), 72)  # 5*2 + 2*0.5 + 3*4 + 5

    def test_open_old_ledger_with_outstanding_ticket(self):
        ticket = self.reserve()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("ALTER TABLE costs DROP COLUMN cache_write_rate")
        ledger = Ledger(self.path, 100)
        self.assertEqual(ledger.remaining_budget_microyuan(), 75)
        ledger.settle(ticket, "ok", 10, 3, 1, cache_write_tokens=4)
        self.assertEqual(ledger.remaining_budget_microyuan(), 79)  # ceil(7*2 + 3*0.5 + 5)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT cache_write_rate,actual_microyuan FROM costs").fetchone(), (None, 21))
        self.assertEqual(Ledger(self.path, 100).remaining_budget_microyuan(), 79)

    def setUp(self):
        root = Path(r"D:\AntigravityTemp\translation-kb-v2")
        root.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(prefix="test_ledger_", dir=root)
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "费用" / "ledger.sqlite3"
        self.ledger = Ledger(self.path, 100)

    def reserve(self, inputs=10, outputs=1, rates=RATES, *, batch="primary"):
        return self.ledger.reserve("provider", "model", "job", "draft", inputs, outputs, rates,
                                   batch_key=batch)

    def test_restart_cache_rounding_and_duplicate_settlement(self):
        ticket = self.reserve()
        self.assertEqual(self.ledger.remaining_budget_microyuan(), 75)
        with self.assertRaises(ValueError):
            Ledger(self.path, 101)
        other = Ledger(self.path, 100)
        other.settle(ticket, "ok", 8, 3, 1)
        # 5 * 2 + 3 * 0.5 + 1 * 5 = 16.5, rounded up once.
        self.assertEqual(self.ledger.remaining_budget_microyuan(), 83)
        with self.assertRaises(ValueError):
            self.ledger.settle(ticket, "ok", 0, 0, 0)
        self.assertEqual(self.ledger.remaining_budget_microyuan(), 83)

    def test_concurrent_reservations(self):
        def claimant(n):
            try:
                return self.reserve(batch=f"batch-{n}")
            except BudgetExceededError:
                return None

        with ThreadPoolExecutor(max_workers=6) as workers:
            tickets = list(workers.map(claimant, range(15)))
        self.assertEqual(tickets.count(None), 11)
        self.assertEqual(len(set(tickets) - {None}), 4)
        self.assertEqual(Ledger(self.path, 100).remaining_budget_microyuan(), 0)
        with self.assertRaises(BudgetExceededError):
            self.reserve(0, 1)

    def test_late_insert_failure_rolls_back_reservation(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TRIGGER fail BEFORE INSERT ON costs
                          BEGIN SELECT RAISE(ABORT, 'simulated write failure'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "simulated write failure"):
            self.reserve()
        self.assertEqual(self.ledger.remaining_budget_microyuan(), 100)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM usage").fetchone(), (0,))

    def test_rates_from_config_and_missing_prices(self):
        models = load_models(CONFIG / "models.example.toml")["models"]
        ticket = self.reserve(5, 1, models["deepseek_v4_pro"])
        self.assertEqual(self.ledger.remaining_budget_microyuan(), 24)
        self.ledger.settle(ticket, "ok", 5, 5, 1)
        self.assertEqual(self.ledger.remaining_budget_microyuan(), 70)
        with self.assertRaises(ValueError):
            self.reserve(rates=models["qwen_max"])

    def test_block_persists_and_takes_precedence_over_late_429(self):
        ticket, late = self.reserve(), self.reserve(batch="late")
        self.ledger.settle(ticket, "exhausted", 0, 0, 0, block=True)
        self.ledger.settle(late, "429", 0, 0, 0, cooldown_sec=2)
        with patch("kb.ledger.time.time", return_value=1e11):
            self.assertTrue(Ledger(self.path, 100).is_blocked("provider", "model"))
        self.assertFalse(self.ledger.is_blocked("other", "model"))
        with self.assertRaises(ModelBlockedError):
            self.reserve()

    def test_cooldown_expires(self):
        with patch("kb.ledger.time.time", return_value=100):
            self.ledger.settle(self.reserve(), "http_429", 0, 0, 0, cooldown_sec=8)
        with patch("kb.ledger.time.time", return_value=107):
            with self.assertRaises(ModelBlockedError):
                self.reserve()
        with patch("kb.ledger.time.time", return_value=108):
            self.reserve()

    def test_invalid_usage_never_releases_hold(self):
        for invalid in (-1, True, 1.5):
            with self.assertRaises(ValueError):
                self.reserve(invalid)
            with self.assertRaises(ValueError):
                self.reserve(rates=dict(RATES, output_microyuan_per_1m=invalid))
        with self.assertRaises(ValueError):
            self.reserve(rates={})
        ticket = self.reserve()
        for status, prompt, cached, completion in (("ok", 1, 2, 0), ("reserved", 0, 0, 0), ("ok", 2, 0, -1)):
            with self.assertRaises(ValueError):
                self.ledger.settle(ticket, status, prompt, cached, completion)
        self.assertEqual(self.ledger.remaining_budget_microyuan(), 75)

    def test_actual_over_cap_is_recorded_and_stops_work(self):
        ticket = self.reserve()
        with self.assertRaises(BudgetExceededError):
            self.ledger.settle(ticket, "ok", 0, 0, 21)
        self.assertEqual(self.ledger.remaining_budget_microyuan(), 0)
        self.assertTrue(self.ledger.is_blocked("provider", "model"))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT actual_microyuan FROM costs").fetchone(), (105,))
        with self.assertRaises(BudgetExceededError):
            self.ledger.reserve("other", "model", "job", "draft", 1, 1, RATES)

    def test_reject_foreign_database(self):
        other = self.path.with_name("other.db")
        with closing(sqlite3.connect(other)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE unrelated(id INTEGER)")
        before = other.read_bytes()
        with self.assertRaises(ValueError):
            Ledger(other, 100)
        self.assertEqual(other.read_bytes(), before)


class ProviderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_models(CONFIG / "models.example.toml")

    def request(self, name, **changes):
        req = ProviderRequest.from_config(self.config, name, "See https://example.org/x.", "译成中文")
        return replace(req, **changes)

    def test_literals_repeat_and_punctuation(self):
        self.assertEqual(mask_literals("https://example.org/资料。"),
                         ("__KB_LIT_0__。", {"__KB_LIT_0__": "https://example.org/资料"}))
        source = "Read (https://example.org/a_(b)?x=1&z=2). Mail a+b@example.org；a+b@example.org，John 3:16–18."
        masked, table = mask_literals(source)
        self.assertEqual(len(table), 4)
        self.assertNotIn("example.org", masked)
        self.assertIn("(__KB_LIT_0__).", masked)
        self.assertEqual(restore_literals(masked, table), source)
        for bad in ("", masked * 2, masked + "__KB_LIT_9__", masked + "__KB_LIT_x__"):
            with self.assertRaises(ValueError):
                restore_literals(bad, table)
        with self.assertRaises(ValueError):
            mask_literals(masked)

    def test_mock_round_trip_and_leakage(self):
        request = ProviderRequest("See www.example.org", system="mail@example.org")
        result = call_model(request, mock=lambda p: p["prompt"].replace("See ", "请看"))
        self.assertEqual(result.text, "请看www.example.org")
        self.assertNotIn("example.org", json.dumps(result.payload))
        with self.assertRaises(ValueError):
            call_model(request, mock=lambda p: "遗失占位符")
        self.assertEqual(call_model(request).text, request.prompt)
        self.assertEqual(call_model(request, dry_run=True).text, "")

    def test_openai_variants(self):
        qwen = build_payload(self.request("qwen_max"))
        self.assertFalse(qwen["enable_thinking"])
        self.assertEqual(qwen["response_format"], {"type": "json_object"})
        self.assertTrue(build_payload(self.request("qwen_max", thinking="low"))["enable_thinking"])
        deepseek = build_payload(self.request("deepseek_v4_pro"))
        self.assertEqual(deepseek["thinking"]["type"], "disabled")
        openai = build_payload(self.request("gpt_6_3_astra", cache_key="test-prefix"))
        self.assertEqual(openai["reasoning_effort"], "high")
        self.assertEqual(openai["prompt_cache_key"], "test-prefix")
        local = build_payload(ProviderRequest("hello", model="local", provider="llama.cpp",
                                              protocol="openai_compatible"))
        self.assertEqual(local["messages"], [{"role": "user", "content": "hello"}])
        self.assertNotIn("enable_thinking", local)

    def test_cache_and_thinking(self):
        anthropic = build_payload(self.request("opus_5_5"))
        self.assertEqual(anthropic["system"][0]["cache_control"], {"type": "ephemeral"})
        self.assertEqual(anthropic["thinking"]["type"], "adaptive")
        self.assertEqual(anthropic["output_config"]["effort"], "high")
        gemini = build_payload(self.request("gemini_neon", cache_key="cachedContents/1", system=""))
        self.assertEqual(gemini["generationConfig"]["thinkingConfig"]["thinkingLevel"], "HIGH")
        self.assertEqual(gemini["cachedContent"], "cachedContents/1")
        self.assertNotIn("systemInstruction", gemini)
        with self.assertRaises(ValueError):
            build_payload(self.request("gemini_neon", thinking="invalid"))

    @patch("socket.socket", side_effect=AssertionError("unexpected network use"))
    def test_dry_run_refuses_live_requests(self, socket):
        for key in self.config["models"]:
            req = self.request(key)
            self.assertNotIn("example.org", json.dumps(call_model(req, dry_run=True).payload))
            with self.assertRaises(ValueError):
                call_model(req, api_key=" ")
            with self.assertRaises(NotImplementedError):
                call_model(req, api_key="dummy")
        self.assertIsNone(NoRedirect().redirect_request(None, None, 307, "", {}, "https://example.org"))
        with patch("sys.argv", ["providers", "a@example.org", "--model", "qwen_max", "--dry-run"]):
            with redirect_stdout(StringIO()) as stdout:
                main()
        self.assertEqual(json.loads(stdout.getvalue())["messages"][-1]["content"], "__KB_LIT_0__")
        socket.assert_not_called()
