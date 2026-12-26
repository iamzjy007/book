"""Exercise draft exchange against a disposable Git remote, without a model account."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import coop


class ExchangeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.addCleanup(setattr, coop, "ROOT", coop.ROOT)
        self.addCleanup(setattr, coop, "REMOTE", coop.REMOTE)
        coop.ROOT = base / "local"
        coop.REMOTE = str(base / "private.git")
        for path in (coop.REMOTE, coop.ROOT / "exchange.git"):
            subprocess.run(["git", "init", "--bare", "-q", str(path)], check=True)
        self.dest = base / "inbox"
        job = {"id": 1, "version": "a" * 64, "source_sha256": "b" * 64, "kb_sha256": "c" * 64}
        task = {**job, "english": ["Peace be with you."], "author": "Unknown"}
        files = {"tasks/" + coop.job_key(job) + ".json": task}
        self.assertTrue(
            coop.push(None, {"jobs": [{**job, "state": "open", "words": 4}]}, files, "pilot")
        )

    def test_race_and_delivery(self):
        head, old = coop.snapshot()
        coop.claim("first", 1, self.dest)
        self.assertFalse(coop.push(head, old, {}, "stale"))
        coop.claim("second", 1, self.dest / "another")
        self.assertFalse((self.dest / "another").exists())
        path = next(self.dest.rglob("draft.json"))
        draft = json.loads(path.read_bytes())
        with self.assertRaises(ValueError):
            coop.submit("first", [path])
        draft.update(title_zh="问安", author_zh="佚名", translator_model="test")
        draft["paragraphs"][0]["zh"] = "愿你平安。"
        ready = path.with_name("ready.json")
        coop.kb.atomic(ready, draft)
        with self.assertRaises(ValueError):
            coop.submit("second", [ready])
        coop.flush("first", self.dest, False)
        before, board = coop.snapshot()
        self.assertEqual(board["jobs"][0]["state"], "submitted")
        coop.submit("first", [ready])
        self.assertEqual(coop.snapshot()[0], before)
        draft["paragraphs"][0]["zh"] = "更改"
        coop.kb.atomic(ready, draft)
        with self.assertRaises(ValueError):
            coop.submit("first", [ready])


if __name__ == "__main__":
    unittest.main()
