"""Real HTTP via one temporary 127.0.0.1 listener. Only synthetic credentials."""
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import patch

from kb import ROOT, pipeline
from kb.ledger import Ledger, BudgetExceededError, ModelBlockedError
from kb.transport import TransportError, send_stage

KEY = "loopback-test-credential"
CAP = 500_000
ANSWER = {"segments": [{"seg_no": 1, "zh": "马可来了。"}]}
FENCED = "```json\n" + json.dumps(ANSWER, ensure_ascii=False) + "\n```"
RATES = dict(input_microyuan_per_1m=1_000_000, cached_input_microyuan_per_1m=500_000,
             output_microyuan_per_1m=2_000_000)


def chat(*, content=FENCED, stop="stop", **usage):
    return {"choices": [{"message": {"content": content}, "finish_reason": stop}],
            "usage": dict(prompt_tokens=100, completion_tokens=15, **usage)}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.received.append(("GET", self.path))
        self.send_error(404)

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.received.append((self.path, self.headers, json.loads(body)))
        code, data, headers, delay = self.server.replies.get(self.path, self.server.reply)
        if delay:
            time.sleep(delay)
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(code)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # Expected when the simulated timeout expires.


class LiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"
        worker = Thread(target=cls.server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(worker.join)
        cls.addClassCleanup(cls.server.shutdown)

    def setUp(self):
        parent = Path(r"D:\AntigravityTemp\translation-kb-v2")
        parent.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(dir=parent, prefix="test_live_")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.db = self.folder / "ledger.sqlite3"
        self.settings = dict(providers={}, models={})
        for name, protocol in [("openai", "openai_compatible"), ("deepseek", "openai_compatible"),
                               ("bailian", "openai_compatible"), ("llama", "openai_compatible"),
                               ("anthropic", "anthropic"), ("gemini", "gemini")]:
            self.settings["providers"][name] = dict(protocol=protocol, api_key_env="TEST_ONLY_KEY",
                                                    base_url_env="TEST_ONLY_URL", supports_prompt_cache=True)
            self.settings["models"][name] = dict(provider=name, model_id="fixture", thinking="off",
                                                 max_output_tokens=256, role_tags=["draft"], **RATES)
        self.routing = {"budget": {"default_run_cap_microyuan": CAP, "dry_run_default": False},
                        "routes": {"prophetic": {"draft_low_med": ["openai"], "polish_patch": ["anthropic"],
                                                 "high_direct_rewrite": ["gemini"], "optional_logic_audit": []}}}
        self.request = dict(stage="draft", cache_key="cache-hash",
                            prompt='system\n\n{"text":"__KB_LIT_3__"}')
        self.server.received = []
        self.server.replies = {}
        self.server.reply = 200, chat(), {}, 0
        env = patch.dict(os.environ, TEST_ONLY_URL=self.url, TEST_ONLY_KEY=KEY,
                         HTTP_PROXY="http://127.0.0.1:1", NO_PROXY="")
        env.start()
        self.addCleanup(env.stop)

    def send(self, name="openai", **options):
        cfg = dict(allow_live=True, ledger_db=self.db, job_id="loopback", timeout=3,
                   models_cfg=self.settings, model_key=name, routing_cfg=self.routing)
        return send_stage(self.request, **{**cfg, **options})

    def last(self):
        with closing(sqlite3.connect(self.db.as_uri()+"?mode=ro", uri=True)) as db:
            return db.execute("""SELECT status,reserved_microyuan,actual_microyuan FROM usage
                                 JOIN costs ON usage.id=costs.usage_id ORDER BY usage.id DESC LIMIT 1""").fetchone()

    def test_openai_family_cache_ledger_and_redacted_audit(self):
        audit = self.folder / "audit"
        for name in ("openai", "deepseek", "bailian", "llama"):
            with self.subTest(provider=name):
                cache = (dict(prompt_cache_hit_tokens=20) if name == "deepseek" else
                         dict(prompt_tokens_details={"cached_tokens": 20}))
                self.server.reply = 200, chat(**cache), {}, 0
                result = self.send(name, audit_dir=audit)
                self.assertEqual(result["payload"], ANSWER)
                self.assertEqual(result["usage"], dict(prompt_tokens=100, cached_tokens=20, completion_tokens=15))
                self.assertEqual(result["cost_microyuan"], 120)
                path, headers, data = self.server.received[-1]
                self.assertEqual(path, "/v1/chat/completions")
                self.assertEqual(headers.get("Authorization"), "Bearer " + KEY)
                self.assertEqual(data["messages"][0]["content"], "system")
                self.assertIn("__KB_LIT_3__", data["messages"][1]["content"])
        self.assertEqual(Ledger(self.db, CAP).remaining_budget_microyuan(), CAP-480)
        reports = list(audit.iterdir())
        self.assertEqual(len(reports), 4)
        for f in reports:
            text = f.read_text(encoding="utf-8")
            self.assertNotIn(KEY, text)
            self.assertNotIn("Authorization", text)
            self.assertNotIn("马可", text)
            self.assertEqual(json.loads(text)["outcome"], "completed")

    def test_anthropic_thinking_cache_and_creation(self):
        blocks = [{"type": "thinking", "thinking": "not for the draft"},
                  {"type": "text", "text": FENCED[:10]}, {"type": "text", "text": FENCED[10:]}]
        usage = dict(input_tokens=70, cache_read_input_tokens=20, cache_creation_input_tokens=10,
                     output_tokens=15)
        self.server.reply = 200, dict(stop_reason="end_turn", content=blocks, usage=usage), {}, 0
        result = self.send("anthropic")
        self.assertEqual(result["payload"], ANSWER)
        self.assertEqual(result["usage"]["cache_creation_input_tokens"], 10)
        self.assertEqual(result["usage"]["prompt_tokens"], 100)
        self.assertEqual(result["cost_microyuan"], 120)
        path, headers, data = self.server.received[0]
        self.assertEqual(path, "/v1/messages")
        self.assertEqual(headers.get("x-api-key"), KEY)
        self.assertTrue(headers.get("anthropic-version"))
        self.assertEqual(data["system"][0]["cache_control"], {"type": "ephemeral"})

    def test_anthropic_cache_write_premium(self):
        self.settings["models"]["anthropic"]["cache_write_input_microyuan_per_1m"] = 1_250_000
        usage = dict(input_tokens=70, cache_read_input_tokens=20, cache_creation_input_tokens=10, output_tokens=15)
        self.server.reply = 200, dict(stop_reason="end_turn", content=[{"type":"text","text":FENCED}],
                                      usage=usage), {}, 0
        result = self.send("anthropic")
        self.assertEqual(result["usage"]["prompt_tokens"], 100)
        self.assertEqual(result["cost_microyuan"], 123)  # ceil(70 + 20*0.5 + 10*1.25 + 15*2)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT actual_cache_write_tokens FROM usage").fetchone(), (10,))
        self.assertEqual(Ledger(self.db, CAP).remaining_budget_microyuan(), CAP-123)

    def test_gemini_excludes_thought_text_but_accounts_for_it(self):
        parts = [{"thought": True, "text": "hidden"}, {"text": FENCED}]
        result = dict(candidates=[dict(finishReason="STOP", content=dict(parts=parts))],
                      usageMetadata=dict(promptTokenCount=100, cachedContentTokenCount=20,
                                         candidatesTokenCount=12, thoughtsTokenCount=3))
        self.server.reply = 200, result, {}, 0
        reply = self.send("gemini")
        self.assertEqual(reply["payload"], ANSWER)
        self.assertEqual(reply["cost_microyuan"], 120)
        path, headers, data = self.server.received[0]
        self.assertEqual(path, "/v1beta/models/fixture:generateContent")
        self.assertEqual(headers.get("x-goog-api-key"), KEY)
        self.assertEqual(data["systemInstruction"]["parts"][0]["text"], "system")
        self.assertNotIn(KEY, path)

    def test_preflight_and_budget_no_dispatch(self):
        with self.assertRaises(ValueError):
            send_stage(self.request, ledger_db=self.db, job_id="job", model_key="openai",
                       models_cfg=self.settings, routing_cfg=self.routing)
        for invalid in ("http://127.0.0.2", self.url + "/?key=test", "file:///unsafe", "http://user@localhost"):
            with patch.dict(os.environ, TEST_ONLY_URL=invalid), self.assertRaises(ValueError):
                self.send()
        with patch.dict(os.environ, TEST_ONLY_KEY=" "), self.assertRaises(ValueError):
            self.send()
        for options in ({"allow_live": 1}, {"ledger_db": None}, {"ledger_db": ROOT / "never.db"},
                        {"audit_dir": ROOT}, {"timeout": float("nan")}, {"routing_cfg": {"budget": {}}}):
            with self.assertRaises(ValueError):
                self.send(**options)
        self.assertFalse(self.db.exists())
        self.routing["budget"]["default_run_cap_microyuan"] = 1
        with self.assertRaises(BudgetExceededError):
            self.send()
        del self.settings["models"]["openai"]["input_microyuan_per_1m"]
        with self.assertRaises(ValueError):
            self.send()
        self.assertEqual(self.server.received, [])

    def test_redirect_and_unauthorized(self):
        self.server.reply = 302, {"secret": KEY}, {"Location": self.url + "/forbidden"}, 0
        with self.assertRaises(TransportError) as caught:
            self.send(batch_key="redirect")
        self.assertEqual(caught.exception.status_code, 302)
        self.assertNotIn(KEY, str(caught.exception))
        self.assertEqual(len(self.server.received), 1)
        self.assertEqual(self.last()[0], "reserved")
        for name, code in (("anthropic", 401), ("gemini", 403)):
            self.server.reply = code, {"error": KEY}, {}, 0
            with self.assertRaises(TransportError) as refused:
                self.send(name, batch_key=name)
            self.assertEqual(refused.exception.status_code, code)
            self.assertTrue(Ledger(self.db, CAP).is_blocked(name, "fixture"))
            with self.assertRaises(ModelBlockedError):
                self.send(name)
        self.assertEqual(len(self.server.received), 3)

    def test_rate_limit_waits_for_cooldown_then_explicit_retry(self):
        self.server.reply = 429, {}, {"Retry-After": "30"}, 0
        with patch("kb.ledger.time.time", return_value=100), self.assertRaises(TransportError):
            self.send()
        self.assertEqual(self.last()[2], 0)
        with patch("kb.ledger.time.time", return_value=129), self.assertRaises(ModelBlockedError):
            self.send()
        self.assertEqual(len(self.server.received), 1)
        self.server.reply = 200, chat(), {}, 0
        with patch("kb.ledger.time.time", return_value=130):
            self.assertEqual(self.send()["payload"], ANSWER)
        self.server.reply = 429, {}, {}, 0
        with patch("kb.ledger.time.time", return_value=140), self.assertRaises(TransportError):
            self.send()
        with patch("kb.ledger.time.time", return_value=199), self.assertRaises(ModelBlockedError):
            self.send()
        self.assertEqual(len(self.server.received), 3)

    def test_timeout_and_invalid_usage_keep_holds(self):
        self.server.reply = 200, chat(), {}, 0.25
        with self.assertRaises(TransportError):
            self.send(timeout=0.05, batch_key="timeout")
        self.assertEqual(self.last()[0], "reserved")
        held = self.last()[1]
        for i, invalid in enumerate(({}, {"usage": {"prompt_tokens": True, "completion_tokens": 1}},
                                    chat(prompt_cache_hit_tokens=101))):
            self.server.reply = 200, invalid, {}, 0
            with self.assertRaises(TransportError):
                self.send(batch_key=f"malformed-{i}")
            self.assertEqual(self.last(), ("reserved", held, None))
        self.assertEqual(Ledger(self.db, CAP).remaining_budget_microyuan(), CAP - held*4)

    def test_invalid_or_truncated_text_still_charged(self):
        for invalid in (chat(stop="length"), chat(content="not json"), chat(content=json.dumps({"leak": KEY})),
                        chat(content='{"segments":[],"segments":[]}'), chat(content='{"usage":NaN}')):
            self.server.reply = 200, invalid, {}, 0
            with self.assertRaises(TransportError) as caught:
                self.send(audit_dir=self.folder / "audit")
            self.assertNotIn(KEY, str(caught.exception))
            self.assertEqual(self.last()[0::2], ("invalid_response", 130))
        self.assertEqual(Ledger(self.db, CAP).remaining_budget_microyuan(), CAP - 650)
        for record in (self.folder / "audit").glob("*.json"):
            text = record.read_text(encoding="utf-8")
            self.assertNotIn(KEY, text)
            self.assertEqual(json.loads(text)["outcome"], "invalid_response")

    def test_pipeline_rejects_wrong_segment_after_billing(self):
        job = self.folder / "job.db"
        pipeline.init_job(job, "Mark came.", profile="prophetic")
        params = dict(ledger_db=self.db, allow_live=True, models_cfg=self.settings, routing_cfg=self.routing)
        with self.assertRaises(ValueError):
            pipeline.run_draft(job, **{**params, "ledger_db": job})
        self.assertFalse(self.server.received)
        bad = json.dumps({"segments": [{"seg_no": 2, "zh": "错误编号"}]})
        self.server.reply = 200, chat(content=bad), {}, 0
        with self.assertRaises(ValueError):
            pipeline.run_draft(job, **params)
        self.assertEqual(pipeline.status(job)["pending"]["draft"], [1])
        self.assertEqual(Ledger(self.db, CAP).remaining_budget_microyuan(), CAP - 130)

    def test_cli_confirmed_live_draft_gate_patch_rewrite_and_verify(self):
        job = self.folder / "job.db"
        pipeline.init_job(job, "Mark came.\n\nHe never left.", profile="prophetic")
        models = self.folder / "models.toml"
        routes = self.folder / "routing.toml"
        audit = self.folder / "审计"
        sections = []
        for section, records in self.settings.items():
            for key, record in records.items():
                sections.append(f"[{section}.{key}]")
                sections.extend(f"{k} = {json.dumps(v)}" for k, v in record.items())
        model_text = "\n".join(sections)
        route_text = f"""[budget]
default_run_cap_microyuan = {CAP}
dry_run_default = false
[routes.prophetic]
draft_low_med = ["openai"]
polish_patch = ["anthropic"]
high_direct_rewrite = ["gemini"]
optional_logic_audit = []
"""
        routes.write_text(route_text, encoding="utf-8")
        models.write_text(model_text, encoding="utf-8")

        def cli(*flags, code=1):
            result = subprocess.run([sys.executable, "-B", str(ROOT / "cli.py"), "pipeline", "run", str(job),
                                     "--models", str(models), "--routing", str(routes),
                                     "--audit-dir", str(audit), "--timeout", "5", *map(str, flags)],
                                    capture_output=True, encoding="utf-8", timeout=30, cwd=self.folder)
            self.assertNotIn(KEY, result.stdout + result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(result.returncode, code, result.stderr)
            return json.loads(result.stdout) if not code else None

        confirmed = ["--live", "--confirm-live-budget", "--ledger", self.db]
        cli("--ledger", self.db)
        cli("--live", "--ledger", self.db)
        cli("--confirm-live-budget", "--ledger", self.db)
        cli("--live", "--confirm-live-budget")
        cli("--li", "--confirm", "--ledger", self.db, code=2)
        cli("--live", "--confirm-live-budget", "--dry-run", "--ledger", self.db, code=2)
        self.assertTrue(cli("--dry-run", code=0)["dry_run"])
        routes.write_text(route_text.replace(f"= {CAP}", "= 0"), encoding="utf-8")
        cli(*confirmed)
        routes.write_text(route_text, encoding="utf-8")
        models.write_text(model_text.replace("output_microyuan_per_1m = 2000000", ""), encoding="utf-8")
        cli(*confirmed)
        models.write_text(model_text, encoding="utf-8")
        self.assertFalse(self.server.received)
        draft = {"segments": [*ANSWER["segments"], {"seg_no": 2, "zh": "他走了。误稿探针"}]}
        self.server.reply = 200, chat(content=json.dumps(draft)), {}, 0
        first = cli(*confirmed, code=0)
        self.assertEqual(first["status"], "drafted")
        self.assertNotIn("prompt", first["requests"][0])
        self.assertEqual(pipeline.run_gate(job)["summary"]["escalate_seg_nos"], [2])
        self.server.replies["/v1/messages"] = 200, {
            "stop_reason": "end_turn", "content": [{"type": "text", "text": "[]"}],
            "usage": {"input_tokens": 100, "output_tokens": 15}}, {}, 0
        final = {"segments": [{"seg_no": 2, "zh": "他从未走。", "notes": ""}]}
        self.server.replies["/v1beta/models/fixture:generateContent"] = 200, {
            "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(final)}]}}],
            "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 15}}, {}, 0
        self.assertEqual(cli(*confirmed, code=0)["status"], "gated")
        cli(*confirmed)
        self.assertEqual(len(self.server.received), 2)
        preview = cli("--dry-run", code=0)["requests"][0]
        self.assertEqual(preview["stage"], "high_rewrite")
        self.assertEqual(cli(*confirmed, "--approved-request-id", preview["request_id"], code=0)["status"], "polished")
        self.assertEqual(cli(*confirmed, code=0)["requests"], [])
        self.assertEqual(len(self.server.received), 3)
        self.assertNotIn("误稿探针", json.dumps(self.server.received[-1][2], ensure_ascii=False))
        self.assertEqual(pipeline.run_verify(job)["summary"]["critical"], 0)
        output = pipeline.export_final(job)
        self.assertEqual(output["text"], "马可来了。\n\n他从未走。")
        self.assertEqual(output["stats"]["cost_microyuan"], 390)
        self.assertEqual(len(list(audit.glob("*.json"))), 3)

    def test_guard_and_endpoint_change_refused_before_reservation(self):
        self.settings["providers"]["openai"]["free_tier_guard"] = True
        with self.assertRaisesRegex(ValueError, "free_tier_guard"):
            self.send()
        self.settings["providers"]["openai"]["free_tier_guard"] = False
        with self.assertRaisesRegex(ValueError, "端点"):
            self.send(expected_endpoint_id="stale")
        self.request["stage"] = "logic_audit"
        with self.assertRaisesRegex(ValueError, "阶段"):
            self.send()
        self.assertFalse(self.db.exists())
        self.assertFalse(self.server.received)

    def test_reservation_visible_before_post_and_restart_cannot_resend(self):
        self.request["request_id"] = "frozen"

        def interrupted(ticket):
            self.assertEqual(self.server.received, [])
            with closing(sqlite3.connect(self.db)) as db:
                row = db.execute("""SELECT request_id,attempt_id,batch_key,status
                    FROM usage WHERE id=?""", (ticket,)).fetchone()
                self.assertEqual(row, ("frozen", "1", "b", "reserved"))
            raise RuntimeError("interrupted")

        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            self.send(batch_key="b", attempt_id="1", on_reserved=interrupted)
        held = self.last()
        with self.assertRaisesRegex(ValueError, "人工对账"):
            self.send(batch_key="b", attempt_id="2")
        self.assertEqual(self.last(), held)
        self.assertEqual(self.server.received, [])
