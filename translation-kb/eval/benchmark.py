r"""Offline translation comparison. Run from translation-kb.

python -B -m eval.benchmark blind samples.jsonl outputs.jsonl --seed 17 --out D:\review
python -B -m eval.benchmark score D:\review\blind_key.json ratings.json --out D:\review

Inputs are JSON arrays or JSONL. Use one sample per passage, one output per
(sample_id, system), and one ratings object per anonymous question. Examples:

{"sample_id":"s1","profile":"sermon","book":"other","source_en":"Wait."}
{"sample_id":"s1","system":"direct_flagship","zh":"等候。","log":"s1-direct.jsonl"}
{"sample_id":"s1","system":"hybrid","job_db":"s1.sqlite3"}

Supply reference_zh and known_traps (a string or list) only to the organizer. Paths
are relative to the output manifest. An optional log contains one pipeline
stage per row with stage, prompt_tokens, cached_tokens, completion_tokens,
cost_microyuan. Token fields can also be nested in usage. Set flagship=false
for non-flagship stages (draft is excluded by default). Missing token usage
may be replaced by estimated_input and estimated_output. Without logs, only
text lengths are estimated and costs remain unknown. --baseline selects the
direct system. No model calls. Never share blind_key.json before scoring.
Use the ratings template printed in blind_review_sheet.md. Smaller rank is
better; equal ranks are ties. Net improvement is beneficial minus harmful
changes relative to the reference draft, not a substitute for serious errors.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import hashlib
import json
import math
import os
from pathlib import Path
from random import Random
import re
import sqlite3
from tempfile import NamedTemporaryFile

from kb import ROOT, pipeline, qa_gate
from kb.config import list_profiles
from kb.segmenter import source_text


COUNTS = ("serious_errors", "term_errors", "calques", "beneficial", "harmful")
TOKENS = ("prompt_tokens", "cached_tokens", "completion_tokens", "flagship_output_tokens", "cost_microyuan")
LEVELS = ("critical", "major", "minor")


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _require(valid, message):
    if not valid:
        raise ValueError(message)


def _text(value):
    return isinstance(value, str) and value.strip() and "\x00" not in value


def _integer(n):
    return type(n) is int and n >= 0


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs), "JSON 含重复字段")
    return obj


def _records(path):
    data = Path(path).read_text(encoding="utf-8-sig")
    if Path(path).suffix.lower() == ".jsonl":
        rows = [json.loads(s, object_pairs_hook=_unique) for s in data.splitlines() if s.strip()]
    else:
        rows = json.loads(data, object_pairs_hook=_unique)
        if isinstance(rows, dict):
            rows = [rows]
    _require(isinstance(rows, list) and rows and all(isinstance(r, dict) for r in rows),
             "需要非空 JSON 对象数组或 JSONL")
    return rows


def _publish(directory, files):
    """Write complete UTF-8 files, refusing to replace an existing review or key."""
    directory = Path(directory).resolve()
    _require(not directory.is_relative_to(ROOT.parent), "评测输出须位于仓库外")
    directory.mkdir(parents=True, exist_ok=True)
    if any((directory / name).exists() for name in files):
        raise FileExistsError("目标文件已存在，请另选目录")
    for name, data in files.items():
        target = directory / name
        with NamedTemporaryFile(dir=directory, mode="w", encoding="utf-8", newline="\n", delete=False) as f:
            stage = Path(f.name)
            try:
                f.write(data.rstrip() + "\n")
                f.close()
                with target.open("xb"):
                    pass
                try:
                    os.replace(stage, target)
                except OSError:
                    target.unlink(missing_ok=True)
                    raise
            finally:
                f.close()
                stage.unlink(missing_ok=True)


def _sum(rows, field):
    values = [r[field] for r in rows]
    return sum(values) if all(v is not None for v in values) else None


def _usage(stages, source, zh, baseline):
    if not stages:
        return dict(prompt_tokens=pipeline._estimate(source), cached_tokens=None,
                    completion_tokens=pipeline._estimate(zh), cost_microyuan=None,
                    flagship_output_tokens=pipeline._estimate(zh) if baseline else None,
                    estimated=True)
    records = []
    for stage in stages:
        usage = stage.get("usage", stage)
        _require(isinstance(usage, dict), "用量记录须为对象")
        inputs = usage.get("prompt_tokens")
        output = usage.get("completion_tokens")
        cached = usage.get("cached_tokens")
        cost = stage.get("cost_microyuan", usage.get("cost_microyuan"))
        estimated = (inputs in (None, 0) and output in (None, 0) and "estimated_output" in stage)
        if estimated:
            inputs, output = stage.get("estimated_input"), stage["estimated_output"]
            cached = None
        _require(_integer(inputs) and _integer(output) and (cached is None or _integer(cached) and cached <= inputs)
                 and (cost is None or _integer(cost)), "Token 或微元成本数据无效")
        _require(baseline or "flagship" in stage or _text(stage.get("stage")),
                 "异构运行日志须注明 stage 或 flagship，避免错算旗舰用量")
        flagship = stage.get("flagship", baseline or stage.get("stage") != "draft")
        _require(type(flagship) is bool, "flagship 须为布尔值")
        records.append(dict(prompt_tokens=inputs, completion_tokens=output, cached_tokens=cached,
                            flagship_output_tokens=output if flagship else 0,
                            cost_microyuan=cost, estimated=estimated))
    return {**{k: _sum(records, k) for k in TOKENS}, "estimated": any(r["estimated"] for r in records)}


def _candidate(sample, row, folder, baseline):
    _require(("job_db" in row) != ("zh" in row), "每条候选须提供 zh 或 job_db，二选一")
    src = sample["source_en"]
    digest = _sha(src)
    stages = []
    if "job_db" in row:
        _require(_text(row["job_db"]) and "log" not in row, "作业库自带日志")
        path = (folder / row["job_db"]).resolve(strict=True)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            meta = db.execute("SELECT source_sha256,profile_id,book_id FROM job").fetchall()
        _require(meta == [(digest, sample["profile"], sample["book"])], "作业原文、体裁或书目与样本不符")
        result = pipeline.export_final(path, allow_warnings=True)
        zh, stages = result["text"], result["stats"]["stages"]
    else:
        zh = row["zh"]
        if "log" in row:
            _require(_text(row["log"]), "日志须提供文件路径")
            stages = _records(folder / row["log"])
            if len(stages) == 1 and "stages" in stages[0]:
                stages = stages[0]["stages"]
            _require(isinstance(stages, list) and stages and all(isinstance(s, dict) for s in stages),
                     "运行日志缺少阶段记录")
            for stage in stages:
                _require(stage.get("source_sha256", digest) == digest
                         and stage.get("sample_id", row["sample_id"]) == row["sample_id"]
                         and stage.get("system", row["system"]) == row["system"], "日志与候选不符")
    _require(_text(zh), "译稿不能为空")
    # The renderer never includes log metadata. Refuse labeled translations
    # rather than silently modifying the candidate that will be graded.
    identities = [row["system"], row.get("model"), *(r.get("model") for r in stages)]
    for identity in identities:
        _require(identity is None or _text(identity), "模型标识无效")
        if identity and re.search(r"(?im)^\s*(?:模型|系统|model|system)?[ \t]*[:：]?[ \t]*"
                                  + re.escape(identity) + r"[ \t]*(?:[:：]|$)", zh):
            raise ValueError("候选译稿含系统或模型标签，请先提供匿名正文")
    return zh, _usage(stages, src, zh, baseline)


def _objective(sample, zh, qe_scorer):
    scores = []

    def measure(pairs):
        values = list(qe_scorer(pairs))
        _require(len(values) == len(pairs) and all(type(v) in (int, float) and math.isfinite(v)
                                                   and 0 <= v <= 1 for v in values), "QE 分数或数量无效")
        scores.extend(values)
        return values

    source = sample["source_en"]
    report = qa_gate.run_gate(source, zh, profile=sample["profile"], book=sample["book"],
                              qe_scorer=measure if qe_scorer is not None else None)
    summary = report["summary"]
    return dict(mqm={k: summary[k] for k in LEVELS}, aligned=report["aligned"],
                paragraphs=len(qa_gate._body(source)), escalated=len(summary["escalate_paragraphs"]),
                qe_sum=sum(scores), qe_pairs=len(scores),
                qe_mean=sum(scores) / len(scores) if scores else None)


def _assign(samples, systems, seed):
    """Random cyclic Latin blocks. Each label count differs by at most one
    per system both globally and inside each genre, even for partial blocks."""
    rng = Random(seed)
    strata = defaultdict(list)
    for sid, row in sorted(samples.items()):
        strata[row["profile"]].append(sid)
    base = sorted(systems)
    rng.shuffle(base)
    order = []
    for ids in strata.values():
        rng.shuffle(ids)
        order.extend(ids)
    n = len(base)
    questions = []
    for offset in range(0, len(order), n):
        block = order[offset:offset+n]
        # Only shuffle whole assignments within a homogeneous full block.
        # A mixed block must keep its global cyclic rotation for balance.
        rotation = base
        if len(block) == n and samples[block[0]]["profile"] == samples[block[-1]]["profile"]:
            rotation = rng.sample(base, n)
        for j, sid in enumerate(block):
            questions.append((sid, dict(zip("ABC", rotation[j:] + rotation[:j]))))
    rng.shuffle(questions)
    return questions


def _literal(text):
    # Keep candidate Markdown, raw HTML and links inert in the reviewer sheet.
    return "\n".join("    " + line for line in text.splitlines())


def blind(samples, outputs, *, seed, out, baseline="direct_flagship", qe_scorer=None):
    """Create an organizer-only key and a separately shareable anonymous sheet."""
    _require(type(seed) is int, "seed 须为整数")
    manifest = {}
    profiles = set(list_profiles())
    for row in _records(samples):
        sid = row.get("sample_id")
        _require(_text(sid) and sid not in manifest and _text(row.get("source_en"))
                 and _text(row.get("book")) and _text(row.get("profile")) and row["profile"] in profiles,
                 "样本缺失字段、重复或体裁无效")
        src = source_text(row["source_en"])
        _require(src and qa_gate._body(src), "样本须含可评正文")
        traps = row.get("known_traps", [])
        _require(("reference_zh" not in row or _text(row["reference_zh"])) and
                 (_text(traps) or isinstance(traps, list) and all(_text(v) for v in traps)),
                 "参考译稿或已知陷阱格式无效")
        manifest[sid] = {**row, "source_en": src}

    entries = {}
    for row in _records(outputs):
        sid, name = row.get("sample_id"), row.get("system")
        _require(_text(sid) and sid in manifest and _text(name)
                 and re.fullmatch(r"[\w.-]+", name) and (sid, name) not in entries, "候选标签无效或重复")
        entries[sid, name] = row
    systems = sorted({name for _, name in entries})
    _require(2 <= len(systems) <= 3 and baseline in systems
             and len(entries) == len(manifest) * len(systems), "每篇须包含相同的 2–3 个系统及指定基线")
    questions = {}
    chinese, english, forms = [], [], []
    for number, (sid, mapping) in enumerate(_assign(manifest, systems, seed), 1):
        sample = manifest[sid]
        source = sample["source_en"]
        data = {}
        rendered = []
        for label, name in mapping.items():
            zh, usage = _candidate(sample, entries[sid, name], Path(outputs).parent, name == baseline)
            rendered.append(f"### {label}\n\n{_literal(zh)}")
            data[label] = dict(system=name, output_sha256=_sha(zh), usage=usage,
                               **_objective(sample, zh, qe_scorer))
        item = dict(sample_id=sid, source_sha256=_sha(source), profile=sample["profile"], candidates=data)
        qid = f"Q{number:04d}-" + _sha(_json([item, seed]))[:10]
        questions[qid] = item
        chinese.extend([f"## {qid}", *rendered, "记录各稿的和合本语感、声部和朗读停顿。"])
        english.append(f"## {qid}\n\n{_literal(source)}")
        forms.append(dict(question_id=qid, ratings={k: {"rank": None, **dict.fromkeys(COUNTS, 0)}
                                                    for k in mapping}))
    key = dict(schema_version="blind-v1", seed=seed, baseline=baseline, systems=systems, questions=questions)
    key["key_sha256"] = _sha(_json(key))
    template = json.dumps(forms, ensure_ascii=False, indent=2)
    sheet = "\n\n".join(["# 第一遍 · 只读中文", "先朗读所有中文，再翻到英文核对页。", *chinese,
                         "# 第二遍 · 逐篇核对原文",
                         "按英文核实人称、否定、条件和意象。逐项记下严重语义错误、术语错误与翻译腔。", *english,
                         "# 评分表", "复制下表另存为 JSON。rank 从 1 开始，越小越好，平手同名次。"
                         "serious_errors 为严重语义错误数，term_errors 为术语错误数，calques 为翻译腔处数。"
                         "beneficial 和 harmful 分别为对照共同底稿的有益和有害改动数，无底稿时均填 0。"
                         "语义严重错误单列，其他优势不能抵消。",
                         "```json\n" + template + "\n```"])
    _publish(out, {"blind_key.json": _json(key), "blind_review_sheet.md": sheet})
    return key

def _aggregate(rows, systems, baseline):
    result = {}
    for name in systems:
        items = rows[name]
        counts = Counter()
        for candidate, review, ranks in items:
            for other, rank in ranks.items():
                if other != name:
                    counts["wins" if review["rank"] < rank else "losses" if review["rank"] > rank else "ties"] += 1
            counts.update({k: review[k] for k in COUNTS})
            counts.update(candidate["mqm"])
        comparisons = sum(counts[k] for k in ("wins", "ties", "losses"))
        qs = sum(item["qe_pairs"] for item, _, _ in items)
        segments = sum(item["paragraphs"] for item, _, _ in items)
        escalated = sum(item["escalated"] for item, _, _ in items)
        usage = [item["usage"] for item, _, _ in items]
        result[name] = {
            "samples": len(items), "comparisons": comparisons,
            **{k: counts[k] for k in (*COUNTS, "wins", "ties", "losses")},
            "win_rate": counts["wins"] / comparisons, "tie_rate": counts["ties"] / comparisons,
            "loss_rate": counts["losses"] / comparisons,
            "preference": (counts["wins"] + .5 * counts["ties"]) / comparisons,
            "net_improvement": counts["beneficial"] - counts["harmful"],
            "mqm": {k: counts[k] for k in LEVELS},
            "escalated": escalated, "paragraphs": segments, "escalation_rate": escalated / segments,
            "unaligned": sum(not item["aligned"] for item, _, _ in items),
            "qe_pairs": qs, "qe_mean": sum(item["qe_sum"] for item, _, _ in items) / qs if qs else None,
            "estimated_samples": sum(u["estimated"] for u in usage),
            **{k: _sum(usage, k) for k in TOKENS},
        }
    base = result[baseline]
    for s in result.values():
        total, current = base["flagship_output_tokens"], s["flagship_output_tokens"]
        s["flagship_savings_rate"] = 1 - current / total if total and current is not None else None
        s["semantic_guard"] = s["serious_errors"] <= base["serious_errors"]
    # Favor quality and reduced flagship output only within the semantic guard.
    eligible = [r for r in result.values() if r["semantic_guard"] and r["flagship_savings_rate"] is not None]
    for s in result.values():
        s["pareto"] = None
        if s in eligible:
            s["pareto"] = not any(
                r["preference"] >= s["preference"] and r["flagship_savings_rate"] >= s["flagship_savings_rate"]
                and (r["preference"] > s["preference"] or r["flagship_savings_rate"] > s["flagship_savings_rate"])
                for r in eligible)
    return result


def _markdown(report):
    def pct(v):
        return f"{v:.2%}" if v is not None else "—"

    lines = ["# 盲评结果", "", f"本次基线为 {report['baseline']}。篇内两两比较，平手各计半胜。"
             "净改善为有益改动数减有害改动数。严重错误多于基线的系统不进入前沿。"
             "前沿比较偏好得分和相对基线的旗舰输出节省率。横线表示信息不足或不适用。"
             "缺失费用保留未知，估算不代表厂商账单。", ""]
    for label, table in [("全部", report["systems"]), *report["profiles"].items()]:
        lines.extend([f"## {label}", "",
                      "| 系统 | 篇数 | 胜 / 平 / 负率 | 严重语义错 | 术语错 | 翻译腔 | 净改善 | 偏好 | 旗舰输出节省 | 前沿 |",
                      "|---|---:|---|---:|---:|---:|---:|---:|---:|---|"])
        for name, r in table.items():
            rates = " / ".join(pct(r[k]) for k in ("win_rate", "tie_rate", "loss_rate"))
            front = "超出严重错误基线" if not r["semantic_guard"] else {None:"—", True:"是", False:"否"}[r["pareto"]]
            lines.append(f"| {name} | {r['samples']} | {rates} | {r['serious_errors']} | {r['term_errors']} | "
                         f"{r['calques']} | {r['net_improvement']} | {pct(r['preference'])} | "
                         f"{pct(r['flagship_savings_rate'])} | {front} |")
        lines.extend(["", "| 系统 | MQM 严重 / 主要 / 次要 | 升格率 | 未对齐篇数 | 平均 QE | 输入 | 缓存 | 输出 | 旗舰输出 | 成本（微元） | 含估算篇数 |",
                      "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"])
        for name, r in table.items():
            counts = " / ".join(str(r["mqm"][k]) for k in LEVELS)
            use = " | ".join(str(r[k]) if r[k] is not None else "—" for k in TOKENS)
            qe = f"{r['qe_mean']:.4f}" if r["qe_mean"] is not None else "—"
            lines.append(f"| {name} | {counts} | {pct(r['escalation_rate'])} | {r['unaligned']} | {qe} | "
                         f"{use} | {r['estimated_samples']} |")
        lines.append("")
    return "\n".join(lines)


def score(key_path, ratings, *, out):
    key = json.loads(Path(key_path).read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
    _require(isinstance(key, dict) and key.get("schema_version") == "blind-v1", "盲评密钥版本无效")
    digest = key.pop("key_sha256", None)
    _require(_sha(_json(key)) == digest, "揭盲映射校验失败")
    systems, baseline, questions = key["systems"], key["baseline"], key["questions"]
    seen = set()
    all_rows = defaultdict(list)
    profiles = defaultdict(lambda: defaultdict(list))
    for form in _records(ratings):
        qid = form.get("question_id")
        _require(_text(qid) and qid in questions and qid not in seen, "未知或重复题号")
        seen.add(qid)
        question = questions[qid]
        values = form.get("ratings")
        options = question["candidates"]
        _require(isinstance(values, dict) and values.keys() == options.keys(), "评分标签不完整")
        ranks = {}
        for label, review in values.items():
            _require(isinstance(review, dict) and _integer(review.get("rank"))
                     and 1 <= review["rank"] <= len(systems)
                     and all(_integer(review.get(k)) for k in COUNTS), "名次或错误计数无效")
            ranks[options[label]["system"]] = review["rank"]
        _require(min(ranks.values()) == 1, "每题至少有一个第一名")
        for label, candidate in options.items():
            name = candidate["system"]
            row = candidate, values[label], ranks
            all_rows[name].append(row)
            profiles[question["profile"]][name].append(row)
    _require(seen == questions.keys(), "缺少评阅结果，不能剔除未评题")
    report = dict(key_sha256=digest, seed=key["seed"], baseline=baseline,
                  systems=_aggregate(all_rows, systems, baseline),
                  profiles={p: _aggregate(items, systems, baseline) for p, items in sorted(profiles.items())})
    _publish(out, {"score_report.json": _json(report), "score_report.md": _markdown(report)})
    return report


def main():
    parser = argparse.ArgumentParser(description="生成匿名盲评材料或按篇揭盲计分")
    actions = parser.add_subparsers(dest="action", required=True)
    pack = actions.add_parser("blind")
    pack.add_argument("samples", type=Path)
    pack.add_argument("outputs", type=Path)
    pack.add_argument("--seed", type=int, required=True)
    pack.add_argument("--baseline", default="direct_flagship")
    pack.add_argument("--qe-model-dir", type=Path)
    reveal = actions.add_parser("score")
    reveal.add_argument("key", type=Path)
    reveal.add_argument("ratings", type=Path)
    for sub in (pack, reveal):
        sub.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "blind":
            qe = None
            if args.qe_model_dir is not None:
                from kb.optional_qe import OnnxBilingualQE
                qe = OnnxBilingualQE(args.qe_model_dir)
            result = blind(args.samples, args.outputs, seed=args.seed, out=args.out,
                           baseline=args.baseline, qe_scorer=qe)
            print(f"已生成 {len(result['questions'])} 题。仅分享 blind_review_sheet.md。")
        else:
            score(args.key, args.ratings, out=args.out)
            print("已生成 score_report.md 和 score_report.json。")
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, sqlite3.Error, ImportError) as exc:
        parser.exit(1, f"评测失败　{exc}\n")


if __name__ == "__main__":
    main()
