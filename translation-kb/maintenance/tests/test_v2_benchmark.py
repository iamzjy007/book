"""End-to-end blind review, with synthetic reviewers and local job evidence."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from eval import benchmark
from kb import ROOT, pipeline


def judgement(rank, serious=0, good=0, bad=0):
    return dict(rank=rank, serious_errors=serious, term_errors=0, calques=0,
                beneficial=good, harmful=bad)


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        parent = Path(r"D:\AntigravityTemp\translation-kb-v2")
        parent.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(dir=parent, prefix="test_blind_")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.out = self.folder / "评测"
        self.samples = self.folder / "samples.jsonl"
        self.outputs = self.folder / "outputs.json"
        self.ratings = self.folder / "ratings.json"
        self.key = self.out / "blind_key.json"
        self.sheet = self.out / "blind_review_sheet.md"
        self.cases = []
        self.candidates = []
        for i, profile in enumerate(("prophetic", "ancient_lit", "sermon", "theology")):
            sid = f"hidden-id-{i}"
            self.cases.append(dict(sample_id=sid, book="secret-book", profile=profile,
                                   source_en=f"John did not answer. Test {i}.",
                                   reference_zh="匿名禁止透露", known_traps=["hidden-trap"]))
            for name, zh, length in (("direct_flagship", "约翰没有回答。", 100),
                                     ("hybrid_v2_a", "约翰回答了。", 30)):
                log = self.folder / f"{sid}-{name}.jsonl"
                stages = [dict(sample_id=sid, model="secret-model", stage="polish_patch",
                               prompt_tokens=20, cached_tokens=5, completion_tokens=length, cost_microyuan=17)]
                if name == "hybrid_v2_a":
                    stages.append(dict(stage="draft", usage=dict(prompt_tokens=30, cached_tokens=0,
                                                                  completion_tokens=75), cost_microyuan=8))
                self.write(log, stages)
                self.candidates.append(dict(sample_id=sid, system=name, zh=zh+f"测试 {i}。", log=log.name))
        self.write(self.samples, self.cases)
        self.write(self.outputs, self.candidates)

    @staticmethod
    def write(path, data):
        content = "\n".join(map(json.dumps, data)) if path.suffix == ".jsonl" else json.dumps(data)
        path.write_text(content, encoding="utf-8-sig")

    def pack(self, **kwargs):
        return benchmark.blind(self.samples, self.outputs, seed=17, out=self.out, **kwargs)

    def cli(self, *args):
        p = subprocess.run([sys.executable, "-B", "-m", "eval.benchmark", *map(str, args)], cwd=ROOT,
                           capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def test_cli_blind_score_roundtrip_and_safety_guard(self):
        result = self.cli("blind", self.samples, self.outputs, "--seed", 17, "--out", self.out)
        sheet = self.sheet.read_text(encoding="utf-8")
        for secret in ("hidden-id", "secret-book", "direct_flagship", "hybrid_v2_a",
                       "secret-model", "cost_microyuan", "hidden-trap", "匿名禁止透露"):
            self.assertNotIn(secret, sheet + result)
        self.assertLess(sheet.rindex("约翰回答了。"), sheet.index("John did not answer."))
        forms = json.loads(sheet.split("```json\n")[1].split("\n```")[0])
        key = json.loads(self.key.read_text(encoding="utf-8"))
        self.assertEqual(len(forms), 4)
        for index, form in enumerate(forms):
            question = key["questions"][form["question_id"]]
            self.assertEqual(len(question["source_sha256"]), 64)
            for label, record in question["candidates"].items():
                if record["system"] == "direct_flagship":
                    form["ratings"][label] = judgement(1 if index == 0 else 2)
                else:
                    form["ratings"][label] = judgement(1, serious=1, good=3, bad=1)
        self.write(self.ratings, forms)
        self.cli("score", self.key, self.ratings, "--out", self.out)
        report = json.loads((self.out / "score_report.json").read_text(encoding="utf-8"))
        self.assertEqual(len(report["profiles"]), 4)
        system = report["systems"]["hybrid_v2_a"]
        self.assertEqual((system["wins"], system["ties"], system["losses"]), (3, 1, 0))
        self.assertEqual((system["win_rate"], system["tie_rate"], system["loss_rate"]), (.75, .25, 0))
        self.assertEqual(system["mqm"]["critical"], 4)
        self.assertEqual(system["escalation_rate"], 1)
        self.assertEqual(system["serious_errors"], 4)
        self.assertEqual(system["net_improvement"], 8)
        self.assertFalse(system["semantic_guard"])
        self.assertIsNone(system["pareto"])
        self.assertTrue(report["systems"]["direct_flagship"]["pareto"])
        self.assertEqual(system["flagship_savings_rate"], .7)
        self.assertEqual(system["prompt_tokens"], 200)
        self.assertEqual(system["completion_tokens"], 420)
        self.assertEqual(system["cached_tokens"], 20)
        self.assertEqual(system["cost_microyuan"], 100)
        self.assertIn("70.00%", (self.out / "score_report.md").read_text(encoding="utf-8"))

    def test_balanced_positions_both_globally_and_by_profile(self):
        for n in (2, 3):
            for seed in range(10):
                ids = {str(i): {"profile": str(i % 4)} for i in range(29)}
                groups = defaultdict(Counter)
                names = list("xyz")[:n]
                order = benchmark._assign(ids, names, seed)
                self.assertEqual(len(order), len(ids))
                for sid, mapping in order:
                    self.assertEqual(set(mapping.values()), set(names))
                    for label, name in mapping.items():
                        groups[ids[sid]["profile"], name][label] += 1
                        groups["all", name][label] += 1
                for counts in groups.values():
                    self.assertEqual(len(counts), n)
                    self.assertLessEqual(max(counts.values())-min(counts.values()), 1)

    def test_three_systems_replay_and_qe(self):
        for r in self.cases:
            self.candidates.append(dict(sample_id=r["sample_id"], system="third", zh="没有回答。"))
        self.write(self.outputs, self.candidates)
        def qe(pairs):
            return [0.55] * len(pairs)
        first = self.pack(qe_scorer=qe)
        second = self.folder / "replay"
        self.write(self.outputs, list(reversed(self.candidates)))
        benchmark.blind(self.samples, self.outputs, seed=17, out=second, qe_scorer=qe)
        self.assertEqual((second / self.key.name).read_bytes(), self.key.read_bytes())
        self.assertEqual((second / self.sheet.name).read_bytes(), self.sheet.read_bytes())
        forms = []
        for qid, question in first["questions"].items():
            forms.append(dict(question_id=qid, ratings={k: judgement(1) for k in "ABC"}))
            for item in question["candidates"].values():
                self.assertEqual(item["qe_mean"], 0.55)
                self.assertGreaterEqual(item["mqm"]["major"], 1)
        self.write(self.ratings, forms)
        report = benchmark.score(self.key, self.ratings, out=self.out)
        third = report["systems"]["third"]
        self.assertEqual(third["comparisons"], 8)
        self.assertEqual(third["tie_rate"], 1)
        self.assertIsNone(third["cost_microyuan"])
        self.assertIsNone(third["flagship_savings_rate"])

    def test_reject_incomplete_repeated_or_modified_data(self):
        for rows in (self.candidates[:-1], self.candidates * 2):
            self.write(self.outputs, rows)
            with self.assertRaises(ValueError):
                self.pack()
        self.write(self.outputs, self.candidates)
        with self.assertRaises(ValueError):
            self.pack(qe_scorer=lambda _: [float("nan")])
        key = self.pack()
        before = self.key.read_bytes()
        with self.assertRaises(FileExistsError):
            self.pack()
        self.assertEqual(self.key.read_bytes(), before)
        forms = [dict(question_id=qid, ratings={"A": judgement(1), "B": judgement(2)})
                 for qid in key["questions"]]
        for invalid in (forms[:-1], forms+forms, [dict(forms[0], ratings={"A": judgement(0)})] + forms[1:]):
            self.write(self.ratings, invalid)
            with self.assertRaises(ValueError):
                benchmark.score(self.key, self.ratings, out=self.out)
        self.write(self.ratings, forms)
        self.write(self.key, dict(key, seed=19))
        with self.assertRaisesRegex(ValueError, "校验"):
            benchmark.score(self.key, self.ratings, out=self.out)
        with self.assertRaisesRegex(ValueError, "仓库外"):
            benchmark._publish(ROOT / "eval", {})

    def test_reject_label_leaks_and_unknown_mixed_stage(self):
        for label in ("模型：secret-model\n", "direct_flagship: "):
            first = dict(self.candidates[0], zh=label + "匿名译稿。")
            self.write(self.outputs, [first, *self.candidates[1:]])
            with self.assertRaisesRegex(ValueError, "模型标签"):
                self.pack()
            self.assertFalse(self.sheet.exists())
        self.write(self.outputs, self.candidates)
        self.write(self.folder / self.candidates[1]["log"], [dict(prompt_tokens=5, completion_tokens=2)])
        with self.assertRaisesRegex(ValueError, "flagship"):
            self.pack()

    def test_real_job_read_only_and_fingerprint(self):
        job = self.folder / "作业.sqlite3"
        case = self.cases[0]
        pipeline.init_job(job, case["source_en"], profile=case["profile"], book=case["book"])
        pipeline.import_stage(job, "draft", {"request_id": pipeline.export_stage(job, "draft")["request_id"],
                                             "segments": [{"seg_no": 1, "zh": "约翰没有回答。测试 0。"}]})
        pipeline.run_gate(job)
        pipeline.import_stage(job, "polish_patch", {"request_id": pipeline.export_stage(job, "polish_patch")["request_id"],
                                                    "patches": []})
        pipeline.run_verify(job)
        before = job.read_bytes()
        first = dict(sample_id=case["sample_id"], system="hybrid_v2_a", job_db=job.name)
        self.write(self.outputs, [self.candidates[0], first])
        self.write(self.samples, [dict(case, source_en="Wrong manuscript.")])
        with self.assertRaisesRegex(ValueError, "作业原文"):
            self.pack()
        self.write(self.samples, [case])
        question, = self.pack()["questions"].values()
        candidate, = [c for c in question["candidates"].values() if c["system"] == "hybrid_v2_a"]
        self.assertTrue(candidate["usage"]["estimated"])
        self.assertGreater(candidate["usage"]["flagship_output_tokens"], 0)
        self.assertEqual(job.read_bytes(), before)
