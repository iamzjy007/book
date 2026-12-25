"""Offline v2 probes. Run with -B -X utf8. No models, network or production writes."""
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, indent=2, ensure_ascii=False, sort_keys=True)
        f.write("\n")
    return path


def examples(db_path):
    from kb import packet, qa_gate
    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT id, profile_id, source_en, target_zh, bad_draft_zh "
                          "FROM style_exemplars ORDER BY id").fetchall()
    details = {}
    for eid, profile, en, good, bad in rows:
        pack = packet.build_packet(en, profile=profile, book="other")
        row = {"profile": profile, "own_pair": any(
            ex["source_en"] == en and ex["target_zh"] == good for ex in pack["exemplars"])}
        for label, zh in [("good", good), ("bad", bad)]:
            if not zh:
                continue
            gate = qa_gate.run_gate(en, zh, profile=profile, book="other")
            row[label] = {"aligned": gate["aligned"], "codes": [f["code"] for f in gate["findings"]],
                          "escalates": bool(gate["summary"]["escalate_paragraphs"])}
        details[eid] = row
    stats = {"n": len(rows), "own_pair": sum(r["own_pair"] for r in details.values()),
             "profiles": dict(Counter(r["profile"] for r in details.values()))}
    for label in ("good", "bad"):
        present = [r[label] for r in details.values() if label in r]
        stats[label] = dict(n=len(present), flagged=sum(bool(r["codes"]) for r in present),
                            escalates=sum(r["escalates"] for r in present),
                            unaligned=sum(not r["aligned"] for r in present))
    return {"totals": stats, "details": details}


def synthetic(folder, unaligned=False):
    """Exercise actual blind/score using fabricated ranks, counts and usage."""
    from eval import benchmark as b
    baseline, hybrid, third = "direct_flagship", "hybrid", "third"
    n = 1 if unaligned else 5
    samples, outputs = [], []
    write_json(folder / "usage.json", {"stage": "polish_patch", "prompt_tokens": 200,
                                      "completion_tokens": 1, "cost_microyuan": 600})
    for i in range(n):
        sid = str(i)
        samples.append(dict(sample_id=sid, profile="theology" if not i else "sermon",
                            book="other", source_en="Wait.", reference_zh="请等一等。"))
        outputs.append(dict(sample_id=sid, system=baseline, zh="请等候。"))
        outputs.append(dict(sample_id=sid, system=hybrid, log="usage.json",
                            zh="等候。[?待审：存疑]\n\n看哪。" if unaligned else "等候。"))
        if not unaligned:
            outputs.append(dict(sample_id=sid, system=third, zh="等一下。"))
    key = b.blind(write_json(folder / "samples.json", samples), write_json(folder / "outputs.json", outputs),
                  seed=17, out=folder)
    forms = []
    for qid, item in key["questions"].items():
        i = int(item["sample_id"])
        order = [baseline, hybrid, third] if i < 3 else [hybrid, third, baseline]
        ratings = {}
        for letter, candidate in item["candidates"].items():
            name = candidate["system"]
            ratings[letter] = dict.fromkeys(b.COUNTS, 0)
            ratings[letter].update(rank=order.index(name)+1, serious_errors=int(
                not unaligned and ((i == 0 and name == hybrid) or (i == 4 and name == baseline))))
        forms.append({"question_id": qid, "ratings": ratings})
    report = b.score(folder / "blind_key.json", write_json(folder / "ratings.json", forms), out=folder)
    if unaligned:
        return report["systems"][hybrid]
    sheet = (folder / "blind_review_sheet.md").read_text(encoding="utf-8")
    return dict(systems=report["systems"], hybrid_theology=report["profiles"]["theology"][hybrid],
                unique_sources=len({q["source_sha256"] for q in key["questions"].values()}),
                hybrid_vs_baseline_wins=sum(
                    next(v["rank"] for k,v in f["ratings"].items() if candidates[k]["system"] == hybrid)
                    < next(v["rank"] for k,v in f["ratings"].items() if candidates[k]["system"] == baseline)
                    for f in forms for candidates in [key["questions"][f["question_id"]]["candidates"]]),
                reference_visible="请等一等。" in sheet, synthetic=True)


def exchange(folder, db_path):
    from kb import cat_exchange as cat, flywheel
    decisions = [dict(candidate_id=f"t-{i}", profile_id="theology", target_type="decision",
                      source_span="lantern", before_zh="灯", after_zh=zh, reason="澄清语义",
                      pattern_en="lantern", scope_type="profile") for i, zh in enumerate(["提灯", "灯笼"])]
    impact = flywheel.check_impact(decisions)
    dest = folder / "memory.sqlite3"
    shutil.copyfile(db_path, dest)
    tmx = folder / "two.tmx"
    body = "".join(f'<tu><prop type="book_id">{book}</prop><tuv xml:lang="en"><seg>{en}</seg></tuv>'
                   f'<tuv xml:lang="zh-CN"><seg>{zh}</seg></tuv></tu>'
                   for book, en, zh in [("book1", "He is LORD.", "他是耶和华。"),
                                        ("book2", "He is lord.", "他是主。")])
    tmx.write_text('<tmx version="1.4"><header creationtool="probe" creationtoolversion="1" '
                   'segtype="sentence" o-tmf="probe" adminlang="en" srclang="en" datatype="plaintext"/>'
                   '<body>' + body + '</body></tmx>', encoding="utf-8")
    first = cat.import_tmx(tmx, dest, default_profile="theology")
    second = cat.import_tmx(tmx, dest, default_profile="theology")
    with closing(sqlite3.connect(dest.as_uri() + "?mode=ro", uri=True)) as db:
        kept = db.execute("SELECT book_id,source_en,target_zh FROM translation_memory "
                          "WHERE book_id IN ('book1','book2') ORDER BY book_id").fetchall()
    return dict(impact=impact, tmx=dict(first=first, second=second, kept=kept))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--kb", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path, help="New JSON path or existing external directory")
    args = p.parse_args()
    root = args.kb.resolve(strict=True)
    out = args.out.resolve()
    if out.is_dir():
        out /= "evaluation_results.json"
    if out.is_relative_to(root.parent) or out.exists():
        p.error("Use a new output path outside the repository.")
    sys.path.insert(0, str(root))
    rules = root / "data/knowledge-rules.sqlite3"
    base = Path(os.environ.get("KB_REPLAY_TEMP", r"D:\CodexTemp\translation-kb-audit-01a297c5-20261221\isolated-temp"))
    base.mkdir(exist_ok=True, parents=True)
    if not base.resolve().is_relative_to(Path("D:/CodexTemp").resolve()):
        p.error("Unexpected temp path")
    with TemporaryDirectory(prefix="evaluation-", dir=base) as tmp:
        work = Path(tmp)
        os.environ.update(TEMP=tmp, TMP=tmp, TMPDIR=tmp)
        digests = {}
        for name in ("data/knowledge-rules.sqlite3", "data/scripture-canon.sqlite3", "bible-style.sqlite3",
                     "eval/benchmark.py", "kb/packet.py", "kb/qa_gate.py", "kb/cat_exchange.py",
                     "kb/flywheel.py", "config/qa_patterns.toml"):
            with (root / name).open("rb") as f:
                digests[name] = hashlib.file_digest(f, "sha256").hexdigest()
        mis = work / "misaligned"
        mis.mkdir()
        results = dict(python=sys.version.split()[0], sqlite=sqlite3.sqlite_version, sha256=digests,
                       examples=examples(rules), synthetic=synthetic(work), misaligned=synthetic(mis, True),
                       exchange=exchange(work, rules))
    write_json(out, results)
    print(json.dumps(results["examples"]["totals"], ensure_ascii=False))
    print("Escalation ratio", results["misaligned"]["escalation_rate"])


if __name__ == "__main__":
    main()
