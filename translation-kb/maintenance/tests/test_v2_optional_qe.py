"""Optional dependencies and local QE integration, always runnable with stdlib."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import cli
from kb import ROOT, optional_qe as qe, pipeline, qa_gate


class QETests(unittest.TestCase):
    def setUp(self):
        parent = Path(r"D:\AntigravityTemp\translation-kb-v2")
        parent.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(dir=parent, prefix="test_qe_")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_no_dependencies_and_no_implicit_model(self):
        result = subprocess.run([sys.executable, "-B", "-S", "-c",
                                 "from kb.optional_qe import available; print(available())"],
                                cwd=ROOT, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), b"False")
        with patch("kb.optional_qe.import_module", side_effect=ImportError):
            self.assertFalse(qe.available())
            self.assertEqual(cli.qe_options(SimpleNamespace(qe_model_dir=None, qe_threshold=None)), {})
            with self.assertRaisesRegex(ValueError, "模型目录"):
                qe.OnnxBilingualQE(self.folder)
            for name in ("model.onnx", "tokenizer.json"):
                (self.folder / name).write_bytes(b"fixture")
            with self.assertRaisesRegex(RuntimeError, "onnxruntime"):
                qe.OnnxBilingualQE(self.folder)

    def test_symmetric_query_windows_pooling_and_clip(self):
        for name in ("model_qint8_avx512_vnni.onnx", "tokenizer.json"):
            (self.folder / name).write_bytes(b"fixture")
        tokenizer, np, ort = MagicMock(), MagicMock(), MagicMock()
        tok = tokenizer.Tokenizer.from_file.return_value
        tok.token_to_id.side_effect = {"<s>": 0, "</s>": 2, "<pad>": 1}.get
        tok.encode_batch.return_value = [SimpleNamespace(ids=ids) for ids in
                                         ([3]*240 + [4], [5], [6], [7])]
        model = ort.InferenceSession.return_value
        model.get_inputs.return_value = [SimpleNamespace(name=s) for s in ("input_ids", "attention_mask")]
        with patch("kb.optional_qe._libraries", return_value=(tokenizer, np, ort)):
            scorer = qe.OnnxBilingualQE(self.folder, threads=2)
        self.assertEqual(ort.SessionOptions.return_value.intra_op_num_threads, 2)
        self.assertEqual(ort.InferenceSession.call_args.kwargs["providers"], ["CPUExecutionProvider"])
        self.assertEqual(scorer([]), [])
        vectors = {3: [3., 0.], 4: [0., 4.], 5: [0., 2.], 6: [-1., 0.], 7: [2., 0.]}
        def infer(batch):
            self.assertEqual(sorted(map(len, batch)), [3, 3, 3, 3, 242])
            self.assertTrue(all(row[0] == 0 and row[-1] == 2 for row in batch))
            return [vectors[row[1]] for row in batch]
        with patch.object(scorer, "_infer", side_effect=infer):
            scores = scorer([("english", "中文"), ("another", "另一个")])
        tok.encode_batch.assert_called_once_with(
            ["query: english", "query: 中文", "query: another", "query: 另一个"], add_special_tokens=False)
        self.assertEqual(scores, [0.8, 0.0])
        with patch.object(scorer, "_infer", return_value=[[float("nan")]] * 5):
            with self.assertRaisesRegex(RuntimeError, "评分失败"):
                scorer([("english", "中文"), ("another", "另一个")])

    def test_score_control_and_gate_mapping(self):
        for bad in (float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                qe.make_mock_qe([bad])
        self.assertEqual(qe.make_mock_qe({0: 2, 1: -2})([("a","甲"), ("b","乙")]), [1, 0])
        scorer = qe.make_mock_qe({1: 0.72})
        en, zh = "One.\n\nWhy go?", "一。\n\n他走了。"
        report = qa_gate.run_gate(en, zh, qe_scorer=scorer, extra_qa_patterns={"qe_threshold": .75})
        self.assertEqual({f["code"] for f in report["findings"]}, {"QUESTION_DROPPED", "SEMANTIC_DRIFT_SUSPECT"})
        self.assertEqual(report["summary"]["escalate_paragraphs"], [2])
        report = pipeline.gate_document(en, zh, qe_scorer=scorer, qe_threshold=.72)
        self.assertEqual(report["summary"]["escalate_paragraphs"], [])
        path = self.folder / "job.db"
        pipeline.init_job(path, "# Title\n\nDate: 2026\n\n"+en, profile="sermon")
        pipeline.import_stage(path, "draft", {"request_id": pipeline.export_stage(path, "draft")["request_id"],
                                              "segments": [
            {"seg_no": 1, "zh": "# 标题"}, {"seg_no": 3, "zh": "一。"}, {"seg_no": 4, "zh": "他走了。"}]})
        with self.assertRaises(ValueError):
            pipeline.run_gate(path, qe_scorer=lambda pairs: [0.1])
        self.assertEqual(pipeline.status(path)["status"], "drafted")
        report = pipeline.run_gate(path, qe_scorer=scorer, qe_threshold=.75)
        self.assertEqual(report["summary"]["escalate_seg_nos"], [4])
        self.assertEqual(pipeline.status(path)["pending"]["high_rewrite"], [4])
        self.assertEqual([f["seg_no"] for f in report["findings"] if f["code"]=="SEMANTIC_DRIFT_SUSPECT"], [4])

    def test_cli_missing_model_and_explicit_threshold(self):
        en, zh = self.folder / "en.md", self.folder / "zh.md"
        en.write_text("One.", encoding="utf-8")
        zh.write_text("一。", encoding="utf-8")
        job = self.folder / "job.db"
        pipeline.init_job(job, "One.", profile="sermon")
        pipeline.import_stage(job, "draft", {"request_id": pipeline.export_stage(job, "draft")["request_id"],
                                             "segments":[{"seg_no":1, "zh":"一。"}]})
        for args in (["gate", en, zh], ["pipeline", "gate", job]):
            result = subprocess.run([sys.executable, "-B", str(ROOT / "cli.py"), *args,
                                     "--qe-model-dir", self.folder/"missing", "--qe-threshold", ".8"],
                                    capture_output=True, encoding="utf-8", timeout=20)
            self.assertEqual(result.returncode, 1)
            self.assertIn("模型目录不存在", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            with patch("kb.optional_qe.OnnxBilingualQE", return_value=qe.make_mock_qe([.73])), \
                    patch.object(cli, "emit") as output, \
                    patch("sys.argv", ["cli.py", *map(str, args), "--qe-model-dir", str(self.folder),
                                       "--qe-threshold", ".8"] + (["--json"] if args[0]=="gate" else [])):
                self.assertEqual(cli.main(), 0)
                finding, = output.call_args.args[0]["findings"]
                self.assertEqual(finding["code"], "SEMANTIC_DRIFT_SUSPECT")
                self.assertFalse(finding["auto_escalate"])
