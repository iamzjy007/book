"""Offline by default. Each accepted stage is one atomic SQLite commit.

A mock receives the masked transport request, without a web reply envelope. It returns
the requested JSON (dict or string), optionally with usage in the response.
Token counts without usage are estimates and are reported separately.
"""
from copy import deepcopy
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import time
import uuid

from . import ROOT, config, echo_guard, packet, providers, qa_gate
from .ledger import Ledger
from .segmenter import segment_document

STAGES = ("draft", "polish_patch", "high_rewrite")
ROUTES = dict(zip(STAGES, ("draft_low_med", "polish_patch", "high_direct_rewrite")))
FIELDS = ("source_span", "before_zh", "after_zh", "mqm_category", "severity",
          "reading", "reason", "preserves")
SCHEMA = (
    """CREATE TABLE job(job_id TEXT PRIMARY KEY, profile_id, book_id, chapter_id, source_sha256,
         kb_sha256, status, created_at DEFAULT CURRENT_TIMESTAMP, packet_json, gate_json, verify_json)""",
    """CREATE TABLE segments(seg_no INTEGER PRIMARY KEY, raw_en, clean_en, is_quote_block, risk_level,
         risk_reasons_json, route_mode, inline_kb_json, draft_zh, draft_model, qa_report_json, final_zh,
         polish_model, status, body_index, kind, notes)""",
    """CREATE TABLE stage_runs(run_id INTEGER PRIMARY KEY, seg_range, stage, provider, model,
         thinking_level, prompt_tokens, cached_tokens, completion_tokens, cost_microyuan, latency_ms,
         status, error_msg, created_at DEFAULT CURRENT_TIMESTAMP, request_id UNIQUE, response_sha256,
         estimated_input, estimated_output, ticket_id)""",
    """CREATE TABLE patches(patch_id INTEGER PRIMARY KEY, seg_no REFERENCES segments(seg_no), stage,
         model, mqm_category, severity, source_span, before_zh, after_zh, reading, reason, preserves,
         echo_guard_ok, accepted, flywheel_exported DEFAULT 0)""",
)


JOB_VERSION = 1
REVIEW_BANNER = "【待审副本，请勿发布】\n\n"
ADDITIONS = (
    "ALTER TABLE job ADD COLUMN revision_id INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE stage_runs ADD COLUMN revision_id INTEGER NOT NULL DEFAULT 0",
    """CREATE TABLE segment_revisions(
         rev_id INTEGER PRIMARY KEY, seg_no INTEGER NOT NULL REFERENCES segments(seg_no),
         revision_no INTEGER NOT NULL, action TEXT NOT NULL, before_zh TEXT, after_zh TEXT,
         reviewer TEXT NOT NULL, reason TEXT NOT NULL, created_at DEFAULT CURRENT_TIMESTAMP,
         UNIQUE(seg_no,revision_no,action))""",
    """CREATE TABLE stage_attempts(
         attempt_id INTEGER PRIMARY KEY, job_id TEXT NOT NULL, stage TEXT NOT NULL, batch_key TEXT NOT NULL,
         request_id TEXT NOT NULL, idempotency_key TEXT UNIQUE NOT NULL, ticket_id INTEGER,
         status TEXT NOT NULL, error_msg TEXT, created_at DEFAULT CURRENT_TIMESTAMP,
         updated_at DEFAULT CURRENT_TIMESTAMP, frozen_json TEXT NOT NULL)""",
    """CREATE UNIQUE INDEX one_pending ON stage_attempts(job_id,stage,batch_key)
         WHERE status IN ('claimed','reserved')""",
)


def _dump(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _external(path):
    path = Path(path).resolve()
    if path.is_relative_to(ROOT.resolve()):
        raise ValueError("作业库和账本必须位于 translation-kb 目录外")
    return path


def _upgrade(db, path):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == JOB_VERSION:
        return
    if version != 0:
        raise ValueError("不支持的作业库版本")
    # Validate every legacy column before creating a backup or making any change.
    with closing(sqlite3.connect(":memory:")) as ref:
        for sql in SCHEMA:
            ref.execute(sql)
            name = sql.split()[2].split("(")[0]
            query = f"PRAGMA table_info({name})"
            if list(map(tuple, db.execute(query))) != ref.execute(query).fetchall():
                raise ValueError("旧作业表结构不符")
    if (db.execute("PRAGMA quick_check").fetchone()[0] != "ok" or
            db.execute("SELECT count(*) FROM job").fetchone()[0] != 1 or
            db.execute("PRAGMA foreign_key_check").fetchone()):
        raise ValueError("旧作业库校验失败")
    backup = path.with_name(f"{path.name}.v0-{uuid.uuid4().hex}.bak")
    backup.touch(exist_ok=False)
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as src, closing(
            sqlite3.connect(backup)) as dest:
        src.backup(dest)
        if dest.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("旧作业备份校验失败")
    _install(db)


def _install(db):
    for sql in ADDITIONS:
        db.execute(sql)
    db.execute(f"PRAGMA user_version={JOB_VERSION}")


@contextmanager
def _open(path, write=False, *, create=False):
    path = _external(path)
    uri = Path(path).resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, timeout=30)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        if not write and db.execute("PRAGMA user_version").fetchone()[0] != JOB_VERSION:
            with _open(path, True):
                pass
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if write and not create:
            _upgrade(db, path)
        yield db


def _job(db):
    return db.execute("SELECT * FROM job").fetchone()


def _rows(db):
    return db.execute("SELECT * FROM segments ORDER BY seg_no").fetchall()


def init_job(job_db, source, *, profile, book="other", chapter=None, canon_db=None, kb_db=None,
             max_body_words=None):
    path = _external(job_db)
    if path.exists():
        raise FileExistsError("作业文件已存在，请使用原作业继续")
    data = packet.build_packet(source, profile=profile, book=book, chapter=chapter,
                               canon_db=canon_db, kb_db=kb_db, max_body_words=max_body_words)
    if not data["segments"]:
        raise ValueError("原稿为空")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb"):
        pass
    try:
        with _open(path, True, create=True) as db:
            for sql in SCHEMA:
                db.execute(sql)
            _install(db)
            for item in data["segments"]:
                route = item["triage"]
                mode = route["route_mode"]
                state = {"deterministic_pass": "passed", "high_direct_rewrite": "pending_high",
                         "draft_then_patch": "pending_draft", "quote_anchored": "pending_draft"}[mode]
                text = item["text"]
                db.execute("""INSERT INTO segments(seg_no,raw_en,clean_en,is_quote_block,risk_level,
                    risk_reasons_json,route_mode,inline_kb_json,final_zh,status,body_index,kind)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (item["seg_no"], text, text.strip(), item["kind"] == "quote_block", route["risk_level"],
                     _dump(route["risk_reasons"]), mode, _dump(item), text if state == "passed" else None,
                     state, item["body_index"], item["kind"]))
            pending = db.execute("SELECT 1 FROM segments WHERE status='pending_draft'").fetchone()
            db.execute("""INSERT INTO job(job_id,profile_id,book_id,chapter_id,source_sha256,kb_sha256,
                       status,packet_json) VALUES(?,?,?,?,?,?,?,?)""",
                       (uuid.uuid4().hex, profile, book, data["chapter"], data["source_sha256"],
                        data["kb_sha256"], "initialized" if pending else "drafted", _dump(data)))
    except BaseException:
        # Only the empty file just created exclusively by this call.
        if path.is_file() and not path.stat().st_size:
            path.unlink()
        raise
    return status(path)


def _pending(job, rows):
    out = {stage: [] for stage in STAGES}
    for row in rows:
        state = row["status"]
        if state == "pending_draft":
            out["draft"].append(row["seg_no"])
        if job["status"] == "gated":
            if state == "pending_patch":
                out["polish_patch"].append(row["seg_no"])
            elif state in ("pending_high", "escalated_rewrite"):
                out["high_rewrite"].append(row["seg_no"])
    return out


def _estimate(text):
    # A transparent offline proxy, not a model-specific tokenizer.
    return len(re.findall(r"[\u3400-\u9fff]|[A-Za-z0-9_]+|[^\s\w]", text))


def _stats(db, rows):
    runs = [dict(r) for r in db.execute("""SELECT stage,provider,model,seg_range,thinking_level,
            prompt_tokens,cached_tokens,completion_tokens,cost_microyuan,estimated_input,estimated_output,
            latency_ms,ticket_id,request_id FROM stage_runs ORDER BY run_id""")]
    for run in runs:
        run["seg_nos"] = json.loads(run.pop("seg_range"))
    totals = {k: sum(r[k] for r in runs) for k in ("prompt_tokens", "cached_tokens",
              "completion_tokens", "estimated_input", "estimated_output", "cost_microyuan")}
    translated = [r for r in rows if r["route_mode"] != "deterministic_pass"]
    risk = Counter(r["risk_level"] for r in rows)
    escalated = [r["seg_no"] for r in rows if r["draft_zh"] is not None and
                 json.loads(r["qa_report_json"] or "{}").get("escalate")]
    full = _estimate(_dump({"segments": [{"seg_no": r["seg_no"], "zh": r["final_zh"]}
                                         for r in translated]}))
    flagship = sum(r["estimated_output"] for r in runs if r["stage"] != "draft")
    ready = translated and all(r["final_zh"] is not None for r in translated)
    return dict(stages=runs, **totals, risk_counts=dict(risk), route_counts=dict(Counter(
                r["route_mode"] for r in rows)), translatable=len(translated),
                high_ratio=risk["HIGH"] / max(1, len(translated)), escalated_segments=escalated,
                escalated_ratio=len(escalated) / max(1, len(translated)),
                patch_count=db.execute("SELECT count(*) FROM patches WHERE accepted=1").fetchone()[0],
                full_rewrite_estimate=full if ready else None, flagship_output_estimate=flagship,
                estimated_savings_ratio=1 - flagship / full if ready else None)


def status(job_db, ledger_db=None):
    with _open(job_db) as db:
        job, rows = _job(db), _rows(db)
        stats = _stats(db, rows)
        billing = dict(billing_scope="accepted_stages_only")
        if ledger_db is not None:
            from .ledger import billing_summary
            charged = [r for r in stats["stages"] if r["ticket_id"] is not None]
            tickets = {r["ticket_id"]: r["request_id"] for r in charged}
            if len(tickets) != len(charged):
                raise ValueError("验收票据重复，请核对是否混用了多个账本")
            billing = dict(billing_scope="job_ledger", **billing_summary(_external(ledger_db), job["job_id"], tickets))
            if billing["accepted_cost_microyuan"] != stats["cost_microyuan"]:
                raise ValueError("账本与作业验收金额不一致")
        attempts = [dict(r) for r in db.execute(
            "SELECT attempt_id,stage,batch_key,request_id,ticket_id,status,error_msg FROM stage_attempts ORDER BY attempt_id")]
        return dict(revision_id=job["revision_id"], attempts=attempts, **billing, job_id=job["job_id"], status=job["status"], profile=job["profile_id"],
                    book=job["book_id"], pending=_pending(job, rows), stats=stats,
                    open_segments=[r["seg_no"] for r in rows if r["status"] == "reopened"],
                    qa=json.loads(job["verify_json"] or job["gate_json"] or "null"))


def _combine(findings, aligned=True):
    counts = Counter(f["severity"] for f in findings)
    escalated = sorted({f["seg_no"] for f in findings if f["auto_escalate"]})
    return dict(schema_version="qa-gate-v1", aligned=aligned, findings=findings,
                summary=dict(critical=counts["critical"], major=counts["major"], minor=counts["minor"],
                             escalate_paragraphs=sorted({f["paragraph"] for f in findings
                                                         if f["auto_escalate"] and f["paragraph"] is not None}),
                             escalate_seg_nos=escalated))


def _check(pairs, profile, book, qe_scorer=None, qe_threshold=None):
    """Run the legacy gate only on paired body segments, preserving both IDs."""
    findings = []
    aligned = True
    extra = {}
    if qe_threshold is not None:
        if qe_scorer is None or not 0 <= qe_threshold <= 1:
            raise ValueError("语义评分阈值须配合评分器使用，范围为 0 至 1")
        extra["qe_threshold"] = qe_threshold
    if qe_scorer is not None:
        # Keep the scorer's input dense, excluding titles and bypassed HIGH segments.
        body = [(s["text"], zh) for s, zh in pairs if s["body_index"] is not None]
        scores = list(qe_scorer(body)) if body else []
        if len(scores) != len(body) or not all(math.isfinite(s) and 0 <= s <= 1 for s in scores):
            raise ValueError("语义评分条数或分值无效")
        scores = iter(scores)
    for item, zh in pairs:
        if item["kind"] == "heading":
            # A translated title has a source block ID but no body index.
            for pattern, code, severity in (
                (qa_gate.LEAK, "EMPTY_OR_LEAKED_PLACEHOLDER", "critical"),
                (qa_gate.FLAG, "MODEL_UNCERTAINTY_FLAG", "major"),
            ):
                for match in pattern.finditer(zh):
                    findings.append(dict(code=code, severity=severity, paragraph=None,
                                         seg_no=item["seg_no"], mqm_category="Accuracy/Untranslated",
                                         source_span=item["text"], target_span=match[0],
                                         message="标题仍有待译或待审标记。", auto_escalate=True))
            continue
        hard = [(h["fragment"], h["preferred_zh"]) for h in item.get("hard_locks", ())]
        single = None
        if qe_scorer is not None:
            single = lambda _, score=next(scores): [score]
        report = qa_gate.run_gate(item["text"], zh, profile=profile, book=book,
                                  segment_role=item["kind"], locked_terms=hard, qe_scorer=single, extra_qa_patterns=extra)
        aligned &= report["aligned"]
        for f in report["findings"]:
            findings.append({**f, "paragraph": item["body_index"], "seg_no": item["seg_no"]})
    return {**_combine(findings, aligned), "profile": profile}


def gate_document(source, draft, *, profile="prophetic", book="other", qe_scorer=None, qe_threshold=None):
    original, translated = segment_document(source), segment_document(draft)
    en = [asdict(s) for s in original if s.body_index is not None]
    zh = [s.text for s in translated if s.body_index is not None]
    structure = qa_gate.structure_findings(original, translated)
    if len(en) == len(zh) and (en or original) and not structure:
        headings = zip((asdict(s) for s in original if s.kind == "heading"),
                       (s.text for s in translated if s.kind == "heading"))
        return _check([*headings, *zip(en, zh)], profile, book, qe_scorer, qe_threshold)
    if structure and len(en) == len(zh):
        return {**_combine(structure, False), "profile": profile}
    index = min(len(en), len(zh))
    seg_no = en[index]["seg_no"] if index < len(en) else (en[-1]["seg_no"] + 1 if en else 1)
    failure = dict(code="PARAGRAPH_COUNT_MISMATCH", severity="critical", paragraph=index+1,
                   seg_no=seg_no, mqm_category="Accuracy/Structure", source_span="", target_span="",
                   message=f"正文段数无法对齐（{len(en)} / {len(zh)}）", auto_escalate=True)
    return {**_combine([failure, *structure], False), "profile": profile}


def run_gate(job_db, *, kb_db=None, qe_scorer=None, qe_threshold=None):
    with _open(job_db, True) as db:
        job = _job(db)
        if job["gate_json"]:
            return json.loads(job["gate_json"])
        if job["status"] != "drafted":
            raise ValueError("尚有初译段未完成")
        if kb_db is not None:
            with closing(sqlite3.connect(Path(kb_db).resolve().as_uri()+"?mode=ro", uri=True)) as kb:
                row = kb.execute("SELECT value FROM kb_meta WHERE key='build_sha256'").fetchone()
                if not row or row[0] != job["kb_sha256"]:
                    raise ValueError("知识库版本与作业不一致")
        rows = [r for r in _rows(db) if r["status"] == "drafted"]
        pairs = [(json.loads(r["inline_kb_json"]), r["draft_zh"]) for r in rows]
        report = _check(pairs, job["profile_id"], job["book_id"], qe_scorer, qe_threshold)
        for row in rows:
            n = row["seg_no"]
            upgrade = n in report["summary"]["escalate_seg_nos"]
            details = dict(escalate=upgrade, findings=[f for f in report["findings"] if f["seg_no"] == n])
            db.execute("UPDATE segments SET status=?,qa_report_json=? WHERE seg_no=?",
                       ("escalated_rewrite" if upgrade else "pending_patch", _dump(details), n))
        unfinished = db.execute("SELECT 1 FROM segments WHERE final_zh IS NULL").fetchone()
        db.execute("UPDATE job SET status=?,gate_json=?", ("gated" if unfinished else "polished", _dump(report)))
        return report


def _blocked(report):
    summary = report["summary"]
    return bool(summary["critical"] or summary["escalate_seg_nos"] or
                any(f["code"] == "MODEL_UNCERTAINTY_FLAG" for f in report["findings"]))


def release_allowed(db, *, allow_warnings=False, memory=False):
    job = _job(db)
    if job["status"] not in ("ready_to_export", "needs_review") or not job["verify_json"]:
        return False
    report = json.loads(job["verify_json"])
    flagged = any(qa_gate.FLAG.search(r["final_zh"] or "") for r in _rows(db))
    if memory and (flagged or any(f["code"] == "MODEL_UNCERTAINTY_FLAG" for f in report["findings"])):
        return False
    return allow_warnings or (job["status"] == "ready_to_export" and not flagged and not _blocked(report))


def run_verify(job_db):
    with _open(job_db, True) as db:
        job = _job(db)
        if job["status"] not in ("polished", "ready_to_export", "needs_review"):
            raise ValueError("须先完成全部终审段")
        rows = _rows(db)
        pairs = [(json.loads(r["inline_kb_json"]), r["final_zh"])
                 for r in rows if r["route_mode"] != "deterministic_pass"]
        report = _check(pairs, job["profile_id"], job["book_id"])
        flagged = any(qa_gate.FLAG.search(r["final_zh"] or "") for r in rows)
        state = "needs_review" if flagged or _blocked(report) else "ready_to_export"
        db.execute("UPDATE job SET status=?,verify_json=?", (state, _dump(report)))
        return report


def _revision(db, row, revision, action, after, reviewer, reason):
    if not all(isinstance(v, str) and v.strip() for v in (reviewer, reason)):
        raise ValueError("须记录审校人及理由")
    db.execute("""INSERT INTO segment_revisions(seg_no,revision_no,action,before_zh,after_zh,reviewer,reason)
                  VALUES(?,?,?,?,?,?,?)""",
               (row["seg_no"], revision, action, row["final_zh"], after, reviewer.strip(), reason.strip()))


def reopen_segments(job_db, seg_nos, *, reason, reviewer="editor"):
    ids = list(seg_nos)
    if not ids or any(type(n) is not int for n in ids) or len(ids) != len(set(ids)):
        raise ValueError("须指定不重复的整数段号")
    with _open(job_db, True) as db:
        job = _job(db)
        if job["status"] not in ("polished", "ready_to_export", "needs_review"):
            raise ValueError("须先完成本轮终审或修订")
        revision = job["revision_id"] + 1
        for n in ids:
            row = db.execute("SELECT * FROM segments WHERE seg_no=?", (n,)).fetchone()
            if not row or row["status"] != "final":
                raise ValueError("段号无效或该段不可修订")
            _revision(db, row, revision, "reopen", None, reviewer, reason)
            db.execute("UPDATE segments SET status='reopened' WHERE seg_no=?", (n,))
        db.execute("UPDATE job SET revision_id=?,status='revising',verify_json=NULL", (revision,))
    return status(job_db)


def resolve_segment(job_db, seg_no, new_zh, *, reason, reviewer):
    if (type(seg_no) is not int or not isinstance(new_zh, str) or not new_zh.strip()
            or re.search(r"\n\s*\n", new_zh.replace("\r\n", "\n").replace("\r", "\n"))):
        raise ValueError("须提交单段非空译文")
    with _open(job_db, True) as db:
        job = _job(db)
        row = db.execute("SELECT * FROM segments WHERE seg_no=?", (seg_no,)).fetchone()
        if job["status"] != "revising" or not row or row["status"] != "reopened":
            raise ValueError("该段未打开或已由其他审校人提交")
        _, literals = providers.mask_literals(row["raw_en"], mask_phone_numbers=True)
        zh = new_zh.strip()
        if "__KB_LIT_" in zh:
            zh = providers.restore_literals(zh, literals)
        _, actual = providers.mask_literals(zh, mask_phone_numbers=True)
        if Counter(actual.values()) != Counter(literals.values()):
            raise ValueError("修订译文的字面量与原文不一致")
        _revision(db, row, job["revision_id"], "resolve", zh, reviewer, reason)
        db.execute("UPDATE segments SET final_zh=?,status='final' WHERE seg_no=?", (zh, seg_no))
        if not db.execute("SELECT 1 FROM segments WHERE status='reopened'").fetchone():
            db.execute("UPDATE job SET status='polished',verify_json=NULL")
    return status(job_db)


def export_final(job_db, *, allow_warnings=False):
    with _open(job_db) as db:
        return _export_final(db, allow_warnings)


def _export_final(db, allow_warnings, *, memory=False):
    job = _job(db)
    if not release_allowed(db, allow_warnings=allow_warnings, memory=memory):
        raise ValueError("定稿未验证或仍有待审事项")
    rows = _rows(db)
    if any(r["final_zh"] is None for r in rows):
        raise ValueError("存在未完成段落")
    paragraphs = []
    previous = None
    seen = set()
    for r in rows:
        item = json.loads(r["inline_kb_json"])
        parent, pos = item.get("parent_seg_no"), item.get("sub_index")
        if parent is not None and parent == previous:
            if pos != last_index + 1:
                raise ValueError("子段顺序不连续")
            paragraphs[-1] += r["final_zh"]
        else:
            if parent is not None:
                if pos != 1 or parent in seen:
                    raise ValueError("父段映射不连续")
                seen.add(parent)
            paragraphs.append(r["final_zh"])
        previous, last_index = parent, pos
    review = not release_allowed(db)
    prefix = REVIEW_BANNER if review and not memory else ""
    return dict(text=prefix + "\n\n".join(paragraphs), status="needs_review" if review else job["status"],
                stats=_stats(db, rows), qa=json.loads(job["verify_json"]),
                notes={str(r["seg_no"]): r["notes"] for r in rows if r["notes"]})


def _mask_prompt(full, prefix, phones):
    """Give every literal a unique ID. Only the segment's own IDs may be returned."""
    if not full.startswith(prefix + "\n\n"):
        raise ValueError("提示词前缀与冻结版本不一致")
    body = json.loads(full[len(prefix)+2:])
    table = {}

    def mask(value):
        if isinstance(value, dict):
            return {k: mask(v) for k, v in value.items()}
        if isinstance(value, list):
            return [mask(v) for v in value]
        if not isinstance(value, str):
            return value
        text, mapping = providers.mask_literals(value, phones)
        def assign(match):
            key = f"__KB_LIT_{len(table)}__"
            table[key] = mapping[match[0]]
            return key
        return re.sub(r"__KB_LIT_\d+__", assign, text)

    masked = mask(body)
    segments = {s["seg_no"]: s for s in masked["segments"]}
    prefix = providers.mask_literals(prefix, phones)[0].replace("__KB_LIT_", "__KB_SYS_")
    return prefix + "\n\n" + _dump(masked), segments, table


def _request_id(fields, binding):
    return _sha(_dump(dict(fields, dispatch=binding)))


def _request(db, stage, binding=None):
    if stage not in STAGES:
        raise ValueError("未知模型阶段")
    job, rows = _job(db), _rows(db)
    ids = _pending(job, rows)[stage]
    if stage != "draft" and job["status"] in ("initialized", "drafted"):
        raise ValueError("须先完成初译和门控")
    data = json.loads(job["packet_json"])
    prompt, segments, table = "", {}, {}
    if ids:
        if stage == "draft":
            full = packet.render_draft_prompt(data, ids)
        elif stage == "polish_patch":
            drafts = {r["seg_no"]: r["draft_zh"] for r in rows if r["status"] == "pending_patch"}
            full = packet.render_patch_polish_prompt(data, drafts, json.loads(job["gate_json"]), ids)
        else:
            final = {r["seg_no"]: r["final_zh"] for r in rows if r["status"] == "final"}
            full = packet.render_high_rewrite_prompt(data, ids, neighbor_zh=final)
        prompt, segments, table = _mask_prompt(full, data["system_prefix"],
                                                (binding or {}).get("mask_phone_numbers", False))
        if list(segments) != ids:
            raise ValueError("提示词段号与作业不一致")
    fields = dict(job_id=job["job_id"], stage=stage, seg_nos=ids, batch_id=_sha(_dump(ids)),
                  revision_id=job["revision_id"], source_sha256=job["source_sha256"],
                  prompt_version="packet-v2.1", profile=job["profile_id"], cache_key=data["system_sha256"])
    rid = _request_id(dict(fields, prompt=prompt), binding)
    if binding is None and prompt:
        prompt = packet.bind_web_prompt(prompt, rid, job["source_sha256"])
    request = dict(fields, prompt=prompt, request_id=rid)
    return request, segments, table


def export_stage(job_db, stage):
    with _open(job_db) as db:
        return _request(db, stage)[0]


def _restore(value, template, table, *, partial=False):
    if not isinstance(value, str) or "__KB_SYS_" in value:
        raise ValueError("无效的译文或占位符")
    keys = set(re.findall(r"__KB_LIT_\d+__", template))
    if partial:
        keys.intersection_update(re.findall(r"__KB_LIT_\d+__", value))
    return providers.restore_literals(value, {key: table[key] for key in keys})


def _translated(db, stage, payload, segments, table, model):
    items = payload.get("segments")
    if not isinstance(items, list):
        raise ValueError("答复缺少 segments")
    seen = set()
    for item in items:
        n = item.get("seg_no") if isinstance(item, dict) else None
        if type(n) is not int or n in seen or n not in segments:
            raise ValueError("答复段号重复或不在请求范围内")
        seen.add(n)
        zh = _restore(item.get("zh"), segments[n]["text"], table).strip()
        if not zh or re.search(r"\n\s*\n", zh):
            raise ValueError("译文必须为单个非空段落")
        if stage == "draft":
            db.execute("UPDATE segments SET draft_zh=?,draft_model=?,status='drafted' WHERE seg_no=?",
                       (zh, model, n))
        else:
            notes = item.get("notes", "")
            if not isinstance(notes, str) or "__KB_" in notes:
                raise ValueError("改写说明无效")
            db.execute("""UPDATE segments SET final_zh=?,polish_model=?,notes=?,status='final'
                          WHERE seg_no=?""", (zh, model, notes, n))
    if seen != segments.keys():
        raise ValueError("答复未覆盖全部请求段落")


def _patch(db, payload, segments, table, model):
    changes = defaultdict(list)
    patches = payload.get("patches")
    if not isinstance(patches, list):
        raise ValueError("答复缺少 patches")
    for item in patches:
        n = item.get("seg_no") if isinstance(item, dict) else None
        if type(n) is not int or n not in segments:
            raise ValueError("补丁段号无效")
        if not all(isinstance(item.get(k), str) and item[k].strip() for k in FIELDS):
            raise ValueError("补丁字段不完整")
        if item["severity"] not in ("critical", "major", "minor"):
            raise ValueError("补丁严重度无效")
        s = segments[n]
        edit = dict(item)
        edit["source_span"] = _restore(item["source_span"], s["text"], table, partial=True)
        edit["before_zh"] = _restore(item["before_zh"], s["draft_zh"], table, partial=True)
        edit["after_zh"] = _restore(item["after_zh"], item["before_zh"], table)
        changes[n].append(edit)
    for n, segment in segments.items():
        row = db.execute("SELECT * FROM segments WHERE seg_no=?", (n,)).fetchone()
        raw, draft = row["raw_en"], row["draft_zh"]
        replacements = []
        for edit in changes[n]:
            before, after = edit["before_zh"], edit["after_zh"]
            if edit["source_span"] not in raw or draft.count(before) != 1:
                raise ValueError("补丁缺少原文依据或待改文字不唯一")
            if before == after or "\n" in after or "\r" in after:
                raise ValueError("补丁内容无效")
            start = draft.index(before)
            replacements.append((start, start+len(before), edit))
        final, bound = draft, len(draft)
        for start, end, edit in sorted(replacements, key=lambda r: r[0], reverse=True):
            if end > bound:
                raise ValueError("补丁范围重叠")
            before, after = edit["before_zh"], edit["after_zh"]
            echo_guard.check_edit(raw, draft, before, after, edit["reason"])
            final = final[:start] + after + final[end:]
            bound = start
            db.execute("""INSERT INTO patches(seg_no,stage,model,mqm_category,severity,source_span,
                before_zh,after_zh,reading,reason,preserves,echo_guard_ok,accepted)
                VALUES(?,'polish_patch',?,?,?,?,?,?,?,?,?,1,1)""",
                (n, model, *(edit[k] for k in ("mqm_category", "severity", "source_span",
                                              "before_zh", "after_zh", "reading", "reason", "preserves"))))
        if replacements:
            for h in json.loads(row["inline_kb_json"])["hard_locks"]:
                term = h["preferred_zh"]
                if final.count(term) < draft.count(term):
                    raise ValueError(f"补丁触及锁定词「{term}」")
        db.execute("UPDATE segments SET final_zh=?,polish_model=?,status='final' WHERE seg_no=?",
                   (final, model, n))


def _parse(stage, payload):
    if isinstance(payload, str):
        from .transport import _json
        payload = _json(payload)
    if stage == "polish_patch" and payload == []:
        payload = {"patches": []}
    if not isinstance(payload, dict) or payload.get("stage", stage) != stage:
        raise ValueError("答复格式或阶段无效")
    return payload


def _commit(db, stage, payload, model, provider, *, usage=(0, 0, 0), thinking="off",
            latency=0, ticket=None, cost=0, sent=None, binding=None):
    payload = _parse(stage, payload)
    request, segments, table = _request(db, stage, binding)
    if sent is None:
        rid = payload.get("request_id")
        if not isinstance(rid, str) or not rid:
            raise ValueError("网页回复必须含 request_id，请重新导出")
    else:
        # Only the trusted client knows which request this transport completed.
        rid = sent["request_id"]
    digest = _sha(_dump(payload))
    prior = db.execute("SELECT * FROM stage_runs WHERE request_id=?", (rid,)).fetchone()
    if prior:
        if (sent is None and prior["stage"] == stage and prior["revision_id"] == request["revision_id"]
                and prior["response_sha256"] == digest):
            return
        raise ValueError("旧修订、重复提交或答复与已存结果不同")
    if not segments or rid != request["request_id"]:
        raise ValueError("答复 request_id 与当前请求不符")
    if stage == "polish_patch":
        _patch(db, payload, segments, table, model)
    else:
        _translated(db, stage, payload, segments, table, model)
    response = {k: v for k, v in payload.items() if k in ("segments", "patches")}
    db.execute("""INSERT INTO stage_runs(seg_range,stage,provider,model,thinking_level,prompt_tokens,
        cached_tokens,completion_tokens,cost_microyuan,latency_ms,status,request_id,response_sha256,
        estimated_input,estimated_output,ticket_id,revision_id)
        VALUES(?,?,?,?,?,?,?,?,?,?,'completed',?,?,?,?,?,?)""",
        (_dump(request["seg_nos"]), stage, provider, model, thinking, *usage, cost, latency,
         request["request_id"], digest, _estimate(request["prompt"]), _estimate(_dump(response)), ticket, request["revision_id"]))
    if stage == "draft":
        db.execute("UPDATE job SET status='drafted'")
    elif not db.execute("SELECT 1 FROM segments WHERE final_zh IS NULL").fetchone():
        db.execute("UPDATE job SET status='polished'")


def import_stage(job_db, stage, payload, *, model="manual-web", provider="manual"):
    with _open(job_db, True) as db:
        _commit(db, stage, payload, model, provider)
    return status(job_db)

def _claim(db, request, frozen):
    key = uuid.uuid4().hex
    try:
        return db.execute("""INSERT INTO stage_attempts(job_id,stage,batch_key,request_id,
            idempotency_key,status,frozen_json) VALUES(?,?,?,?,?,'claimed',?)""",
            (request["job_id"], request["stage"], request["batch_id"], request["request_id"],
             key, _dump(frozen))).lastrowid
    except sqlite3.IntegrityError as error:
        raise ValueError("同批请求仍未决，请先人工对账") from error


def _transition(db, attempt, old, new, ticket, error=None):
    changed = db.execute("""UPDATE stage_attempts SET status=?,ticket_id=?,error_msg=?,
        updated_at=CURRENT_TIMESTAMP WHERE attempt_id=? AND status=?""",
        (new, ticket, error, attempt, old)).rowcount
    if changed != 1:
        raise ValueError("尝试状态已变更，拒绝迟到答复")


def _mock_response(callback, request, ledger, ticket):
    try:
        payload = _parse(request["stage"], callback(deepcopy(request)))
        usage = payload.get("usage", {})
        counts = tuple(usage.get(k, 0) for k in ("prompt_tokens", "cached_tokens", "completion_tokens"))
        writes = usage.get("cache_creation_input_tokens", 0)
        if any(type(v) is not int or v < 0 for v in (*counts, writes)) or counts[1]+writes > counts[0]:
            raise ValueError("模拟用量无效")
    except BaseException:
        if ledger:
            ledger.settle(ticket, "mock_failed", 0, 0, 0)
        raise
    cost = 0
    if ledger:
        ledger.settle(ticket, "mock", *counts, cache_write_tokens=writes)
        with closing(sqlite3.connect(ledger.path.as_uri()+"?mode=ro", uri=True)) as charged:
            cost = charged.execute("SELECT actual_microyuan FROM costs WHERE usage_id=?", (ticket,)).fetchone()[0]
    return payload, counts, cost


def _dispatch(job_db, stage, models_cfg, routing_cfg, ledger_db, dry_run, mock_fn,
              allow_live, audit_dir, timeout, approved_request_id):
    from . import transport
    if type(allow_live) is not bool or type(dry_run) is not bool:
        raise ValueError("实盘与预览参数须为布尔值")
    if allow_live and (mock_fn is not None or dry_run or ledger_db is None):
        raise ValueError("实盘须绑定独立账本，不能与预览或 Mock 混用")
    models = deepcopy(models_cfg) if isinstance(models_cfg, dict) else config.load_models(models_cfg)
    routing = deepcopy(routing_cfg) if isinstance(routing_cfg, dict) else config.load_routing(routing_cfg)
    path = _external(ledger_db) if ledger_db is not None else None
    if path and path.exists() and path.samefile(job_db):
        raise ValueError("作业库与账本必须分离")
    with _open(job_db, write=not dry_run) as db:
        job = _job(db)
        route = routing["routes"][job["profile_id"]]
        if route.get("optional_logic_audit"):
            raise ValueError("尚未启用 logic_audit 阶段，请显式清空 optional_logic_audit")
        model_key = route[ROUTES[stage]][0]
        rates = models["models"][model_key]
        provider = models["providers"][rates["provider"]]
        cap = routing["budget"]["default_run_cap_microyuan"]
        binding = dict(model_key=model_key, model=rates, provider=provider, budget=cap,
                       endpoint=transport.endpoint_id(models, model_key),
                       mask_phone_numbers=provider.get("mask_phone_numbers", False))
        request, _, _ = _request(db, stage, binding)
        if not request["seg_nos"]:
            return []
        target, body = providers.stage_payload(models, model_key, request)
        # Bind approval to the actual provider projection as well as the core request.
        binding["payload_sha256"] = _sha(_dump(body))
        request.pop("request_id")
        request["request_id"] = _request_id(request, binding)
        request.update(provider=target.provider, model=target.model, thinking=target.thinking,
                       max_output_tokens=target.max_output_tokens, dry_run=dry_run)
        if dry_run:
            return [request]
        if approved_request_id is not None and request["request_id"] != approved_request_id:
            raise ValueError("approved-request-id 与当前请求不符，请重新预览")
        if allow_live:
            if provider.get("free_tier_guard", False) is not False:
                raise ValueError("free_tier_guard 尚无法核实免费额度，拒绝实盘")
            if (stage == "high_rewrite" and approved_request_id is None and
                    db.execute("SELECT 1 FROM stage_runs WHERE stage='polish_patch'").fetchone()):
                raise ValueError("补丁已改变邻段，须重新预览并提供 --approved-request-id")
        elif not callable(mock_fn):
            raise ValueError("默认禁止真实模型调用，请使用 dry-run、离线 Mock 或网页导入")
        # Keep only validated routing metadata and digests, never the manuscript or secrets.
        frozen = dict(endpoint=binding["endpoint"], model=target.model, provider=target.provider,
                      budget=cap, rates_sha256=_sha(_dump(rates)), payload_sha256=binding["payload_sha256"])
        attempt = _claim(db, request, frozen)

    ticket = None

    def reserved(value):
        nonlocal ticket
        ticket = value
        with _open(job_db, True) as db:
            _transition(db, attempt, "claimed", "reserved", ticket)

    started = time.perf_counter()
    identity = dict(attempt_id=str(attempt), batch_key=request["batch_id"])
    try:
        if allow_live:
            result = transport.send_stage(
                request, models_cfg=models, model_key=model_key, routing_cfg=routing, ledger_db=path,
                job_id=request["job_id"], allow_live=True, audit_dir=audit_dir, timeout=timeout,
                on_reserved=reserved, expected_endpoint_id=binding["endpoint"], **identity)
            if ticket is None or ticket != result["ticket_id"]:
                raise ValueError("预留票据与结算不符")
            counts = tuple(result["usage"][k] for k in ("prompt_tokens", "cached_tokens", "completion_tokens"))
            payload, cost = result["payload"], result["cost_microyuan"]
        else:
            ledger = Ledger(path, cap) if path else None
            if ledger:
                reserved(ledger.reserve(target.provider, target.model, request["job_id"], stage,
                                        len(request["prompt"].encode("utf-8")), target.max_output_tokens,
                                        rates, request_id=request["request_id"], **identity))
            payload, counts, cost = _mock_response(mock_fn, request, ledger, ticket)
        with _open(job_db, True) as db:
            _transition(db, attempt, "reserved" if ticket else "claimed", "accepted", ticket)
            _commit(db, stage, payload, target.model, ("" if allow_live else "mock/")+target.provider,
                    usage=counts, thinking=target.thinking, latency=round((time.perf_counter()-started)*1000),
                    ticket=ticket, cost=cost, sent=request, binding=binding)
    except BaseException as error:
        # An uncertain send must remain blocked even if the caller later switches ledgers.
        state = "failed"
        if ticket is not None:
            with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as charged:
                row = charged.execute("SELECT status FROM usage WHERE id=?", (ticket,)).fetchone()
                if not row or row[0] == "reserved":
                    state = "reserved"
        with _open(job_db, True) as db:
            db.execute("""UPDATE stage_attempts SET status=?,ticket_id=?,error_msg=?,updated_at=CURRENT_TIMESTAMP
                          WHERE attempt_id=? AND status IN ('claimed','reserved')""",
                       (state, ticket, type(error).__name__, attempt))
        raise
    return [{k: v for k, v in request.items() if not allow_live or k != "prompt"}]


def run_draft(job_db, *, models_cfg, routing_cfg, ledger_db=None, dry_run=False, mock_fn=None,
              allow_live=False, audit_dir=None, timeout=120, approved_request_id=None):
    return _dispatch(job_db, "draft", models_cfg, routing_cfg, ledger_db, dry_run, mock_fn,
                     allow_live, audit_dir, timeout, approved_request_id)


def run_polish(job_db, *, models_cfg, routing_cfg, ledger_db=None, dry_run=False,
               mock_patch_fn=None, mock_rewrite_fn=None, allow_live=False, audit_dir=None, timeout=120,
               approved_request_id=None):
    if allow_live and (mock_patch_fn is not None or mock_rewrite_fn is not None):
        raise ValueError("实盘不能与 Mock 混用")
    requests = []
    for stage, callback in (("polish_patch", mock_patch_fn), ("high_rewrite", mock_rewrite_fn)):
        requests.extend(_dispatch(job_db, stage, models_cfg, routing_cfg, ledger_db, dry_run, callback,
                                  allow_live, audit_dir, timeout, approved_request_id))
        if requests and (allow_live or dry_run or approved_request_id is not None):
            break  # A patch changes the next request's neighbor context.
    return requests
