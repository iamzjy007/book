"""Exercise the public Windows CLI, including a complete manual web handoff."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from kb import ROOT


class CLITests(unittest.TestCase):
    def setUp(self):
        parent = Path(r"D:\AntigravityTemp\translation-kb-v2")
        parent.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(dir=parent, prefix="test_cli_")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.source = self.folder / "单篇 en.md"
        self.source.write_text("Mark visited us.", encoding="utf-8-sig")

    def cli(self, *args, code=0):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "cli.py"), *map(str, args)],
                                cwd=self.folder, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(result.returncode, code, result.stderr or result.stdout[:400])
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def test_canon_and_lexicon(self):
        refs = json.loads(self.cli("canon", "--ref", "诗篇 23:1-3", "--json"))
        self.assertEqual({(r["edition"], r["first"]) for r in refs},
                         {(ed, v) for ed in ("engwebp", "cmn-cu89s") for v in (1, 2, 3)})
        self.assertIn("John 1:1-3", self.cli("canon", "--tsk", "GEN.1.1"))
        self.assertIn("歌珊", self.cli("canon", "--name", "Goshen"))
        self.cli("canon", "--ref", "诗篇 23:1-998", code=1)
        result = json.loads(self.cli("lexicon", ROOT / "examples/lori-133.md", "--book", "lori", "--json"))
        self.assertIn("红海", {item["preferred_zh"] for item in result["hard_locks"]})
        self.assertNotIn("马可", {item["preferred_zh"] for item in result["hard_locks"]})

    def test_single_chapter_selection_and_no_overwrite(self):
        self.source.write_text("# Chapter 001 · A\n\nDate: 2026\n\nFirst.\n\n============\n\n"
                               "# Chapter 002 · B\n\nDate: 2026\n\nSecond.", encoding="utf-8")
        self.cli("packet", self.source, code=1)
        packet = json.loads(self.cli("packet", self.source, "--chapter", 2, "--json"))
        self.assertEqual([row["text"] for row in packet["segments"]], ["# Chapter 002 · B", "Second."])
        before = self.source.read_bytes()
        self.cli("packet", self.source, "--chapter", 1, "--out", self.source, code=1)
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(list(self.folder.iterdir()), [self.source])

    def test_markdown_keeps_chapter_scope_without_heading(self):
        self.source.write_text("fertilizers", encoding="utf-8")
        target = self.folder / "单篇.md"
        self.cli("packet", self.source, "--book", "dydi", "--chapter", "401", "--out", target)
        rows = json.loads(self.cli("lexicon", target, "--json"))
        self.assertIn("fertilizers", [r["fragment"] for r in rows["context_choices"]
                                       if r["category"] == "decision"])
        edited = target.read_text(encoding="utf-8").replace("fertilizers", "other")
        target.write_text(edited, encoding="utf-8")
        self.cli("lexicon", target, code=1)

    def test_triage_packet_gate_preserve_seg_no_and_validate_digest(self):
        self.source.write_text("# News\n\nDate: 2026\n\nHe did not go.", encoding="utf-8")
        triage = json.loads(self.cli("triage", self.source, "--profile", "sermon", "--json"))
        self.assertEqual([(r["seg_no"], r["body_index"]) for r in triage["segments"]],
                         [(1, None), (2, None), (3, 1)])
        draft = self.folder / "译文.md"
        draft.write_text("# 消息\n\n日期：2026\n\n他去了。", encoding="utf-8")
        for ext in ("md", "json"):
            target = self.folder / ("翻译包." + ext)
            args = ["--json"] if ext == "json" else []
            self.cli("packet", self.source, "--profile", "sermon", "--out", target, *args)
            self.assertIn("He did not go.", target.read_text(encoding="utf-8"))
            report = json.loads(self.cli("gate", target, draft, "--strict", "--json", code=2))
            self.assertEqual(report["profile"], "sermon")
            self.assertIn((3, "NEGATION_DROPPED"),
                          {(f["seg_no"], f["code"]) for f in report["findings"]})
        data = json.loads(target.read_text(encoding="utf-8"))
        data["source"] += "Changed."
        target.write_text(json.dumps(data), encoding="utf-8")
        self.cli("gate", target, draft, code=1)
        draft.write_text("# 消息\n\n日期：2026\n\n他没有去。", encoding="utf-8")
        self.cli("gate", self.source, draft, "--strict")

    def test_manual_pipeline_and_dry_run(self):
        db = self.folder / "审校作业.sqlite3"

        def job(action, *args, **kwargs):
            return self.cli("pipeline", action, db, *args, **kwargs)

        job("init", self.source, "--profile", "prophetic")
        before = db.read_bytes()
        job("run", code=1)
        preview = json.loads(job("run", "--dry-run"))
        self.assertTrue(preview["dry_run"])
        self.assertTrue(preview["requests"])
        self.assertEqual(db.read_bytes(), before)
        request = json.loads(job("export-stage", "draft", "--json"))
        self.assertEqual(request["seg_nos"], [1])
        self.assertIn("Mark visited us.", request["prompt"])
        reply = self.folder / "回复.json"
        reply.write_text(json.dumps({"request_id": request["request_id"],
                                     "segments": [{"seg_no": 1, "zh": "马可来看我们。"}]}), encoding="utf-8")
        job("import-stage", "draft", reply)
        job("gate")
        prompt = self.folder / "终审.md"
        job("export-stage", "polish_patch", "--out", prompt)
        self.assertIn("马可来看我们。", prompt.read_text(encoding="utf-8"))
        patch = json.loads(job("export-stage", "polish_patch", "--json"))
        self.assertIn(patch["request_id"], prompt.read_text(encoding="utf-8"))
        reply.write_text(json.dumps(dict(request_id=patch["request_id"], patches=[])), encoding="utf-8")
        job("import-stage", "polish_patch", reply)
        job("import-stage", "polish_patch", reply)  # Exact replay
        # A bare list cannot identify a web request.
        reply.write_text("[]", encoding="utf-8")
        job("import-stage", "polish_patch", reply, code=1)
        job("verify", "--strict")
        self.assertEqual(json.loads(job("status"))["status"], "ready_to_export")
        result = json.loads(job("export", "--json"))
        self.assertEqual(result["text"].strip(), "马可来看我们。")
        self.assertIn("stats", result)
        target = self.folder / "终稿.md"
        job("export", "--out", target)
        self.assertEqual(target.read_text(encoding="utf-8").strip(), "马可来看我们。")
