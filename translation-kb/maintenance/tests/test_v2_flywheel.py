"""All jobs and promotion targets are isolated copies outside translation-kb."""
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from kb import ROOT, flywheel as fw, pipeline
from maintenance import build_knowledge as build


def change(n, source, before, after, category, severity="major"):
    return dict(seg_no=n, source_span=source, before_zh=before, after_zh=after, mqm_category=category,
                severity=severity, reading="核对动作", reason="还原原句的动作", preserves="主语与时态")


class FlywheelTests(unittest.TestCase):
    def setUp(self):
        fw.SCRATCH.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(dir=fw.SCRATCH, prefix="test_flywheel_")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.dest = self.folder / "候选"
        self.file = self.dest / "flywheel-candidates.json"
        self.sources = self.folder / "sources"

    def make(self, number=1):
        path = self.folder / f"job-{number}.sqlite3"
        en = f"The lantern glowed.\n\nA branch moved.\n\nWe gathered at {number}."
        pipeline.init_job(path, en, profile="prophetic", book="other", chapter=str(number))
        draft = ["灯亮了。", "一个枝条动了。", f"我们在{number}点聚在一起。"]
        pipeline.import_stage(path, "draft", {"request_id": pipeline.export_stage(path, "draft")["request_id"],
                                              "segments":[dict(seg_no=n, zh=t) for n,t in enumerate(draft, 1)]})
        self.assertEqual(pipeline.run_gate(path)["summary"]["escalate_seg_nos"], [])
        pipeline.import_stage(path, "polish_patch", {"request_id": pipeline.export_stage(path, "polish_patch")["request_id"],
                                                     "patches":[
            change(1, "glowed", "亮", "发亮", "Accuracy/Mistranslation"),
            change(2, "branch", "枝条", "树枝", "Terminology/Inconsistent"),
            change(3, "gathered", "聚在一起", "聚集", "Style/Register", "minor")]})
        self.assertEqual(pipeline.run_verify(path)["summary"]["critical"], 0)
        return path

    def prepare(self):
        result = fw.harvest_patches([self.make()], out_dir=self.dest)
        shutil.copytree(build.V2, self.sources)
        return result

    def approved(self):
        rows = self.prepare()
        rows["candidates"] = [r for r in rows["candidates"] if r["target_type"] in fw.DESTINATIONS]
        for c in rows["candidates"]:
            c["approved"] = True
        self.file.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        return rows

    def test_frequency_terminal_filter_and_idempotent_export(self):
        first, second = self.make(), self.make(2)
        original = first.read_bytes()
        one = fw.harvest_patches([first], out_dir=self.folder / "one")
        self.assertEqual(one["summary"]["types"], {"decision": 2, "exemplar": 2, "qa_pattern": 1})
        self.assertEqual(first.read_bytes(), original)
        data = fw.harvest_patches([second, first], out_dir=self.dest, min_freq=2)
        self.assertTrue((self.dest / "flywheel-review.md").is_file())
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), data)
        self.assertEqual(data["summary"]["types"], {"lexicon":1, "decision":1, "qa_pattern":1, "exemplar":2})
        self.assertTrue(all(r["approved"] is False and r["article_count"] == r["freq"] == 2
                            for r in data["candidates"]))
        with self.assertRaises(FileExistsError):
            fw.harvest_patches([first, second], out_dir=self.dest, mark_exported=True)
        self.assertEqual(original, first.read_bytes())
        marked = fw.harvest_patches([first, second], out_dir=self.folder / "marked", mark_exported=True)
        self.assertEqual(marked["summary"]["marked"], 6)
        self.assertEqual(marked["candidates"], data["candidates"])
        empty = fw.harvest_patches([first, second], out_dir=self.folder / "empty")
        self.assertEqual(empty["candidates"], [])
        self.assertFalse(fw.check_impact(empty)["results"])

    def test_filter_unaccepted_unverified_and_excluded_by_frequency(self):
        path = self.make()
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE patches SET accepted=0 WHERE seg_no=1")
            db.execute("UPDATE job SET verify_json=NULL")
        few = fw.harvest_patches([path], out_dir=self.folder / "two", min_freq=2, mark_exported=True)
        self.assertEqual(few["summary"]["marked"], 0)
        one = fw.harvest_patches([path], out_dir=self.dest, mark_exported=True)
        self.assertEqual(one["summary"]["types"], {"decision":1,"qa_pattern":1})
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT flywheel_exported FROM patches ORDER BY seg_no").fetchall(),
                             [(0,), (1,), (1,)])

    def test_failed_pair_publication_never_marks_jobs(self):
        path = self.make()
        original = os.replace
        def fail(src, dest):
            if dest.name == "flywheel-review.md":
                raise OSError("second write")
            return original(src, dest)
        with patch.object(fw.os, "replace", side_effect=fail), self.assertRaises(OSError):
            fw.harvest_patches([path], out_dir=self.dest, mark_exported=True)
        self.assertFalse(list(self.dest.iterdir()))
        result = fw.harvest_patches([path], out_dir=self.dest)
        self.assertEqual(result["summary"]["patches"], 3)

    def test_check_all_goldens_conflicts_regex_scope_and_echo(self):
        rows = [dict(candidate_id="bad", profile_id="prophetic", target_type="qa_pattern", regex_zh=".+"),
                dict(candidate_id="empty", profile_id="sermon", target_type="qa_pattern", regex_zh="a*"),
                dict(candidate_id="invalid", profile_id="sermon", target_type="qa_pattern", regex_zh="["),
                dict(candidate_id="bad-profile", profile_id="unknown", target_type="qa_pattern", regex_zh="X")]
        for i, (en, zh, after, profile) in enumerate((
                ("armor", "武器", "军装", "theology"), ("Goshen", "歌山", "歌珊", "other"),
                ("Goshen", "歌山", "歌珊", "sermon"), ("Sinai", "西奈", "西乃", "sermon"),
                ("episcopus", "监督", "主教", "prophetic"), ("episcopus", "监督", "主教", "ancient_lit"))):
            rows.append(dict(candidate_id=f"pair-{i}", profile_id=profile, target_type="lexicon",
                             source_span=en, before_zh=zh, after_zh=after, reason="核对语境"))
        report = fw.check_impact(rows)
        items = report["results"]
        self.assertEqual(len(items[0]["hits"]), 29)
        self.assertIn("REGRESSION_HITS_EXEMPLAR", items[0]["codes"])
        self.assertTrue(all(r["blocked"] for r in items[:4]))
        for i in (4,6,9):
            self.assertEqual(items[i]["status"], "CONFLICT_REVIEW")
            self.assertIn("CONFLICT_EXISTING_TRIGGER", items[i]["codes"])
        self.assertTrue(items[5]["blocked"])
        self.assertIn("ECHO_GUARD_REJECTED", items[7]["codes"])
        self.assertEqual(items[8]["codes"], ["SAFE_NEW"])

    def test_preview_approval_and_full_build(self):
        data = self.approved()
        base = self.sources / build.DECISIONS
        before = base.read_bytes()
        planned = fw.promote_candidates(self.file, sources_dir=self.sources)
        self.assertEqual(len(planned["rows"]["decision"]), 2)
        self.assertEqual(len(planned["rows"]["exemplar"]), 2)
        self.assertEqual(base.read_bytes(), before)
        for approved in (False, 1, "true"):
            data["candidates"][0]["approved"] = approved
            self.file.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(ValueError):
                fw.promote_candidates(self.file, sources_dir=self.sources, dry_run=False)
        data["candidates"][0]["approved"] = True
        self.file.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            fw.promote_candidates(self.file, dry_run=False)
        self.assertEqual(base.read_bytes(), before)
        result = fw.promote_candidates(self.file, sources_dir=self.sources, dry_run=False)
        self.assertEqual(result["compiled"]["editorial_decisions"], 34)
        self.assertEqual(result["compiled"]["style_exemplars"], 31)
        kb = self.folder / "compiled.db"
        build.build(kb, sources=self.sources)
        self.assertEqual(result["compiled"], build.check(kb, sources=self.sources))
        self.assertEqual((self.sources / build.SEEDS).read_bytes(), (build.V2 / build.SEEDS).read_bytes())

    def test_protected_paths_and_blocked_promotion(self):
        data = self.approved()
        for output in (build.V2 / build.SEEDS, build.V2 / "guides/core-constitution.md",
                       self.sources / build.SEEDS, self.sources / "guides/renamed.tsv"):
            with self.assertRaises(ValueError):
                fw.promote_candidates(self.file, decisions_tsv=output)
        for targets in (([ROOT / "bible-style.sqlite3"], self.dest), ([], ROOT)):
            with self.assertRaises(ValueError):
                fw.harvest_patches(targets[0], out_dir=targets[1])
        hard = self.folder / "alternate.tsv"
        os.link(self.sources / build.SEEDS, hard)
        with self.assertRaises(ValueError):
            fw.promote_candidates(self.file, decisions_tsv=hard, dry_run=False)
        alias = self.folder / "link.tsv"
        alias.symlink_to(build.V2 / build.SEEDS)
        with self.assertRaises(ValueError):
            fw.promote_candidates(self.file, exemplars_tsv=alias, dry_run=False)
        with self.assertRaises(ValueError):
            fw.promote_candidates(self.file, exemplars_tsv=Path("sources/exemplars/seed-exemplars.tsv"))
        decision = next(c for c in data["candidates"] if c["target_type"] == "decision")
        decision["pattern_en"] = ".*"
        self.file.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            fw.promote_candidates(self.file, sources_dir=self.sources, dry_run=False)

    def test_duplicate_approval_and_tampered_evidence_blocked(self):
        data = self.approved()
        decision = next(c for c in data["candidates"] if c["target_type"] == "decision")
        decision["before_zh"] = "伪造初稿"
        self.assertTrue(fw.check_impact([decision])["results"][0]["blocked"])
        self.file.write_text('[{"approved":false,"approved":true}]', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "重复 JSON"):
            fw.promote_candidates(self.file, sources_dir=self.sources, dry_run=False)

    def test_compile_failure_and_failed_swap_keep_both_originals(self):
        self.approved()
        paths = [self.sources / name for name in fw.DESTINATIONS.values()]
        before = [p.read_bytes() for p in paths]
        seed = self.sources / build.SEEDS
        seed_data = seed.read_bytes()
        seed.write_bytes(seed_data + seed_data.splitlines()[1] + b"\n")
        with self.assertRaises(sqlite3.IntegrityError):
            fw.promote_candidates(self.file, sources_dir=self.sources, dry_run=False)
        self.assertEqual([p.read_bytes() for p in paths], before)
        seed.write_bytes(seed_data)
        original = os.replace
        def fail(src, dest):
            if dest == paths[1]:
                raise OSError("swap failed")
            return original(src, dest)
        with patch.object(fw.os, "replace", side_effect=fail), self.assertRaises(OSError):
            fw.promote_candidates(self.file, sources_dir=self.sources, dry_run=False)
        self.assertEqual([p.read_bytes() for p in paths], before)

    def test_cli_harvest_check_and_single_target_preview(self):
        def cli(*args, expected=0):
            result = subprocess.run([sys.executable, "-B", str(ROOT / "cli.py"), "flywheel", *args],
                                    capture_output=True, encoding="utf-8", timeout=30, cwd=self.folder)
            self.assertEqual(result.returncode, expected, result.stderr)
            return json.loads(result.stdout) if not expected else None

        data = cli("harvest", str(self.make()), "--out-dir", str(self.dest))
        report = cli("check", str(self.file), "--json")
        self.assertEqual(len(report["results"]), len(data["candidates"]))
        chosen = next(c for c in data["candidates"] if c["target_type"] == "decision")
        chosen["approved"] = True
        self.file.write_text(json.dumps(data), encoding="utf-8")
        out = self.folder / "decisions.tsv"
        flags = ["promote", str(self.file), "--ids", chosen["candidate_id"], "--decisions-tsv", str(out)]
        self.assertTrue(cli(*flags)["dry_run"])
        self.assertFalse(out.exists())
        cli(*flags, "--app", expected=2)
        self.assertFalse(cli(*flags, "--apply")["dry_run"])
        self.assertIn(chosen["candidate_id"], out.read_text(encoding="utf-8"))
