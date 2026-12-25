"""Regression boundaries for citations, model thinking and resumable revision."""
from contextlib import closing
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from kb import DB, ROOT
import lookup
import model_worker
import revision
import scripture


class CitationTests(unittest.TestCase):
    def test_standalone_references_and_prose(self):
        with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
            for name, citation, prose in (("Mark", "Mark 6:7 AMPC", "Mark visited us"),
                                         ("John", "John 3:16 NKJV", "John said")):
                with self.subTest(name=name):
                    for source in (citation, citation.rsplit(" ", 1)[0],
                                   "He spoke.\n" + citation, "# " + name + "\n\nHe spoke."):
                        notes = "\n".join(scripture.suggestions(db, source))
                        self.assertNotIn(f"- {name} → ", notes)
                    self.assertIn(f"- {name} → ", "\n".join(scripture.suggestions(db, prose)))
            combined = "\n".join(scripture.suggestions(db, "John said\nMark 6:7 AMPC"))
            self.assertIn("- John → 约翰", combined)
            self.assertNotIn("- Mark →", combined)
            self.assertIn("马可福音 6:7", combined)
            for source, expected in (("# Walk by faith\n\nHe spoke.", False), ("Walk by faith.", True)):
                self.assertEqual(any("用“行事为人是凭着信心”" in n
                                     for n in scripture.suggestions(db, source)), expected)

    def test_packet_bytes(self):
        for book, number, filename in (("lori", 133, "Daily_Words_The_Lords_Glory_with_Lori.txt"),
                                       ("dydi", 3, "DYDI_Messages_Declaring_Your_Destiny.txt")):
            with self.subTest(book=book):
                source = (ROOT.parent / filename).read_text(encoding="utf-8-sig")
                packet = lookup.packet(lookup.chapter(source, number), book)
                example = ROOT / "examples" / f"{book}-{number:03d}.md"
                self.assertEqual(packet.encode("utf-8"), example.read_bytes())


class WorkerTests(unittest.TestCase):
    def setUp(self):
        root = Path(r"D:\AntigravityTemp\translation-kb-v2")
        root.mkdir(parents=True, exist_ok=True)
        temp = TemporaryDirectory(dir=root, prefix="test_compat_")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_thinking_and_log(self):
        log = self.folder / "usage.jsonl"
        for level in (None, "off", "low", "medium", "high", "xhigh", "bad"):
            env = dict(TRANSLATION_MODEL="mock", TRANSLATION_CHAT_URL="https://example.invalid/",
                       TRANSLATION_USAGE_LOG=str(log))
            if level:
                env["TRANSLATION_THINKING"] = level
            with self.subTest(level=level), patch.dict(os.environ, env, clear=True), \
                    patch("urllib.request.urlopen") as send, patch("sys.stdin") as stdin, \
                    patch("sys.stdout") as stdout:
                stdin.buffer = io.BytesIO(b'{"task":"translate"}')
                send.return_value.__enter__.return_value = io.BytesIO(
                    b'{"choices":[{"message":{"content":"ok"}}]}')
                if level == "bad":
                    with self.assertRaises(ValueError):
                        model_worker.main()
                    send.assert_not_called()
                    continue
                model_worker.main()
                body = json.loads(send.call_args.args[0].data)
                self.assertIs(body["enable_thinking"], level not in (None, "off"))
                stdout.buffer.write.assert_called_once_with(b"ok")
                record = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
                self.assertEqual(record["thinking"], level or "off")

    def test_opt_in_switch_preserves_original_lock_and_old_schema(self):
        path = self.folder / "job.db"
        revision.initialize(path, "I will answer.", "我要回答。", "other")
        worker = [sys.executable, "-B", "-c",
                  "import sys,json; p=json.load(sys.stdin.buffer); "
                  "print(json.dumps(dict(request_id=p['request_id'],edits=[])))"]
        def first_turn(command, *, input, **kwargs):
            payload = json.loads(input)
            if payload["history"]:
                return subprocess.CompletedProcess(command, 1)
            return subprocess.CompletedProcess(command, 0, json.dumps(
                dict(request_id=payload["request_id"], edits=[])).encode("utf-8"))
        with closing(sqlite3.connect(path)) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("ALTER TABLE job DROP COLUMN notes")
            with patch.dict(os.environ, TRANSLATION_MODEL="first"), \
                    patch("subprocess.run", side_effect=first_turn), self.assertRaisesRegex(ValueError, "未写入"):
                revision.run(db, worker, 10, attempts=1)
            self.assertEqual(revision.state(db)["round"], 1)
            with patch.dict(os.environ, TRANSLATION_MODEL="second"):
                with self.assertRaisesRegex(ValueError, "首次运行不同"):
                    revision.run(db, worker, 10)
                result = subprocess.run([sys.executable, "-B", str(ROOT / "revision.py"), "run",
                                         str(path), "--allow-model-switch", "--worker", *worker],
                                        capture_output=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)
                with self.assertRaisesRegex(ValueError, "首次运行不同"):
                    revision.run(db, worker, 10)
            records = [json.loads(row[0]) for row in db.execute("SELECT response FROM history ORDER BY turn")]
            self.assertEqual([r["model"] for r in records], ["first", "second", "second"])
            self.assertEqual(revision.state(db)["status"], "已收敛")
