"""Offline CLI for the v2 translation knowledge base and manual web workflow."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from tempfile import NamedTemporaryFile

import check_terms
from kb import canon
from kb.config import CONFIG, list_profiles
from kb.lexicon import scan_text
from kb.segmenter import parse_references
from kb.term_store import split_ref
from lookup import chapter


STAGES = ("draft", "polish_patch", "high_rewrite")


def read(path):
    return path.read_text(encoding="utf-8-sig")


def emit(value, out=None):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
    if not text.endswith("\n"):
        text += "\n"
    if not out:
        sys.stdout.write(text)
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    # Stage the complete UTF-8 file first, then reserve the target exclusively.
    with NamedTemporaryFile(dir=out.parent, delete=False) as tmp:
        staged = Path(tmp.name)
        try:
            tmp.write(text.encode("utf-8"))
            tmp.close()
            with out.open("xb"):
                pass
            try:
                os.replace(staged, out)
            except OSError:
                out.unlink(missing_ok=True)
                raise
        finally:
            tmp.close()
            staged.unlink(missing_ok=True)


def passage(args):
    """Return a single verified passage and explicit or inherited profile/book."""
    text = read(args.source)
    meta = {}
    if "<!-- packet-v2-source " in text:
        from kb.packet import read_markdown_source
        meta = read_markdown_source(text)
        text = meta["source"]
    elif text.lstrip().startswith("{"):
        meta = json.loads(text)
        if meta.get("schema_version") != "packet-v2" or not isinstance(meta.get("source"), str):
            raise ValueError("需要 packet-v2 翻译包或单篇英文原文")
        text = meta["source"]
        if hashlib.sha256(text.encode("utf-8")).hexdigest() != meta.get("source_sha256"):
            raise ValueError("待译原文摘要不符，请重新制包")
    elif text.startswith("# 单篇翻译包") or check_terms.STAMP.search(text):
        meta["book"], text = check_terms.read_packet(args.source)
    if len(re.findall(r"(?m)^# Chapter \d+ · ", text)) > 1:
        if args.chapter is None:
            raise ValueError("合订本请指定 --chapter")
        text = chapter(text, args.chapter)
    if not text.strip():
        raise ValueError("原文为空")
    profile = args.profile or meta.get("profile") or "prophetic"
    book = args.book or meta.get("book") or "other"
    if profile not in list_profiles() or not isinstance(book, str):
        raise ValueError("翻译包的体裁或作品代号无效")
    number = str(args.chapter) if args.chapter is not None else meta.get("chapter")
    if number is not None and not re.fullmatch(r"\d+", str(number)):
        raise ValueError("无效的篇号")
    heading = re.search(r"(?m)^# Chapter (\d+)\b", text)
    if heading and number is not None and int(heading[1]) != int(number):
        raise ValueError("篇号与原文标题不一致")
    if hasattr(args, "max_body_words") and args.max_body_words is None:
        args.max_body_words = meta.get("max_body_words")
    return text, profile, book, number


def show_canon(args):
    if args.ref is not None:
        refs = parse_references(args.ref)
        if not refs:
            raise ValueError("无法识别经文章节目")
        rows = {}
        with closing(canon.connect()) as db:
            for code, ch, lo, hi in refs:
                # Query ranges directly. A bridge may belong to multiple requested verses.
                found = db.execute("""SELECT * FROM verses WHERE code=? AND ch=?
                    AND first<=? AND last>=? ORDER BY first,edition""", (code, ch, hi, lo)).fetchall()
                if not found or lo < 1 or lo > hi or hi > max(row["last"] for row in found):
                    raise ValueError("经文章节目超出本地底本范围")
                for row in found:
                    rows[row["edition"], code, ch, row["first"]] = dict(row)
        result = list(rows.values())
        lines = []
        for row in result:
            span = str(row["first"]) if row["first"] == row["last"] else f"{row['first']}–{row['last']}"
            lines.append(f"{row['code']} {row['ch']}:{span} [{row['edition']}] {row['text']}")
    elif args.tsk is not None:
        result = canon.crossrefs(*split_ref(args.tsk.strip().upper()))
        lines = [f"{r['anchor_en']} → {r['target_refs']}" for r in result]
    else:
        result = canon.proper_names(args.name)
        lines = [f"{r['en_canonical']} → {r['zh_cuv']}（{r['first_ref']}）{r['disambig_note']}" for r in result]
    emit(result if args.json else "\n".join(lines) or "未检得对应记录")


def qe_options(args):
    if args.qe_threshold is not None:
        if not 0 <= args.qe_threshold <= 1 or not args.qe_model_dir:
            raise ValueError("--qe-threshold 需要本地模型目录，范围为 0 至 1")
    if args.qe_model_dir is None:
        return {}
    from kb.optional_qe import OnnxBilingualQE
    return dict(qe_scorer=OnnxBilingualQE(args.qe_model_dir), qe_threshold=args.qe_threshold)


def document(args):
    source, profile, book, number = passage(args)
    if args.command == "lexicon":
        result = scan_text(source, profile=profile, book=book, chapter=number)
        lines = [f"#{h['paragraph']} [{h['constraint_level']}] {h['fragment']} → {h['preferred_zh']}"
                 for group in result.values() for h in group]
        emit(result if args.json else "\n".join(lines) or "未检得词条")
        return 0
    if args.command == "gate":
        from kb.pipeline import gate_document
        draft = read(args.draft)
        if check_terms.CHAPTER.search(draft) and re.search(r"[\u3400-\u9fff]", draft):
            draft = check_terms.select_draft(source, draft)
        report = gate_document(source, draft, profile=profile, book=book, **qe_options(args))
        lines = [f"待核 {len(report['findings'])} 项"]
        for item in report["findings"]:
            lines.append(f"#{item['seg_no']} [{item['severity']}] {item['code']} {item['message']}")
        emit(report if args.json else "\n".join(lines))
        return 2 if args.strict and (report["findings"] or not report["aligned"]) else 0
    from kb import packet
    result = packet.build_packet(source, profile=profile, book=book, chapter=number,
                                 max_body_words=args.max_body_words)
    if args.command == "packet":
        emit(result if args.json else packet.render_markdown_packet(result), args.out)
    else:
        segments = [dict(s["triage"], seg_no=s["seg_no"], body_index=s["body_index"], kind=s["kind"])
                    for s in result["segments"]]
        lines = [f"#{s['seg_no']} {s['kind']} {s['risk_level']} ({s['risk_score']}) "
                 f"{s['route_mode']} {'、'.join(s['risk_reasons'])}" for s in segments]
        emit(dict(risk_summary=result["risk_summary"], segments=segments) if args.json else "\n".join(lines))
    return 0


def workflow(args):
    from kb import pipeline
    path = args.job
    action = args.action
    if action == "init":
        source, profile, book, number = passage(args)
        emit(pipeline.init_job(path, source, profile=profile, book=book, chapter=number,
                               max_body_words=args.max_body_words))
    elif action == "export-stage":
        request = pipeline.export_stage(path, args.stage)
        emit(request if args.json else request["prompt"], args.out)
    elif action == "import-stage":
        reply = read(args.reply)  # Pipeline rejects duplicate keys before binding the response.
        emit(pipeline.import_stage(path, args.stage, reply, model=args.model, provider=args.provider))
    elif action == "run":
        if args.live != args.confirm_live_budget or args.live == args.dry_run:
            raise ValueError("仅预览请用 --dry-run。实盘须同时明确 --live --confirm-live-budget。")
        if args.live and not args.ledger:
            raise ValueError("实盘必须指定 --ledger 外部预算账本")
        if args.approved_request_id is not None and not args.live:
            raise ValueError("--approved-request-id 仅用于实盘")
        state = pipeline.status(path)
        options = dict(models_cfg=args.models, routing_cfg=args.routing, ledger_db=args.ledger,
                       approved_request_id=args.approved_request_id,
                       allow_live=args.live, dry_run=args.dry_run, audit_dir=args.audit_dir, timeout=args.timeout)
        requests = []
        if state["pending"]["draft"]:
            requests = pipeline.run_draft(path, **options)
        elif state["status"] == "gated":
            requests = pipeline.run_polish(path, **options)
        emit(dict(dry_run=args.dry_run, status=pipeline.status(path)["status"], requests=requests))
    elif action == "gate":
        emit(pipeline.run_gate(path, **qe_options(args)))
    elif action == "export":
        result = pipeline.export_final(path, allow_warnings=args.allow_warnings)
        emit(result if args.json else result["text"], args.out)
    elif action == "verify":
        emit(pipeline.run_verify(path))
        if args.strict and pipeline.status(path)["status"] != "ready_to_export":
            return 2
    elif action == "reopen":
        emit(pipeline.reopen_segments(path, args.segs, reason=args.reason, reviewer=args.reviewer))
    elif action == "resolve":
        emit(pipeline.resolve_segment(path, args.seg, read(args.file), reason=args.reason, reviewer=args.reviewer))
    elif action == "status":
        emit(pipeline.status(path, ledger_db=args.ledger))
    return 0


def add_source(parser):
    parser.add_argument("source", type=Path, help="英文单篇、合订本或翻译包")
    parser.add_argument("--profile", choices=list_profiles(), help="体裁，未指定时沿用翻译包或 prophetic")
    parser.add_argument("--book", help="作品代号，如 lori 或 dydi")
    parser.add_argument("--chapter", type=int, help="合订本篇号")


def add_output(parser):
    parser.add_argument("--out", type=Path, help="另存为新 UTF-8 文件，禁止覆盖")


def add_qe(parser):
    parser.add_argument("--qe-model-dir", type=Path, help="显式加载本地双语 ONNX 模型与分词器")
    parser.add_argument("--qe-threshold", type=float, help="相似度低于此值时提示复核（0 至 1）")


def add_split(parser):
    parser.add_argument("--max-body-words", type=int, help="可选按完整句切分长正文，单句不截断")


def flywheel_command(args):
    from kb import flywheel
    if args.action == "harvest":
        result = flywheel.harvest_patches(args.jobs, out_dir=args.out_dir, min_freq=args.min_freq,
                                         mark_exported=args.mark_exported)
    elif args.action == "check":
        result = flywheel.check_impact(args.candidates)
        if not args.json:
            lines = [f"{r['candidate_id']}  {r['status']}  {', '.join(r['codes'])}"
                     for r in result["results"]]
            lines.append(json.dumps(result["summary"], ensure_ascii=False))
            result = "\n".join(lines)
    else:
        result = flywheel.promote_candidates(args.candidates, sources_dir=args.sources_dir,
                                             decisions_tsv=args.decisions_tsv, exemplars_tsv=args.exemplars_tsv,
                                             ids=args.ids, dry_run=not args.apply)
    emit(result)


def cat_command(args):
    from kb import cat_exchange
    if args.action == "export-tbx":
        result = cat_exchange.export_tbx(args.out, profile=args.profile,
                                         include_canon_names=args.include_canon_names)
    elif args.action == "export-tmx":
        result = cat_exchange.export_tmx(args.out, job_dbs=args.job, include_exemplars=args.include_exemplars,
                                         allow_warnings=args.allow_warnings)
    else:
        result = cat_exchange.import_tmx(args.tmx, args.target_db, default_profile=args.profile,
                                         default_book=args.book, verified_by=args.verified_by)
    emit(result)


def add_exchange_commands(commands):
    fly = commands.add_parser("flywheel", help="采集终审补丁、检查影响、预览或晋升", allow_abbrev=False)
    actions = fly.add_subparsers(dest="action", required=True)
    harvest = actions.add_parser("harvest", allow_abbrev=False, help="从外部作业采集待审候选")
    harvest.add_argument("jobs", nargs="+", type=Path)
    harvest.add_argument("--out-dir", type=Path, required=True)
    harvest.add_argument("--min-freq", type=int, default=1)
    harvest.add_argument("--mark-exported", action="store_true", help="文件写入成功后标记已采集补丁")
    check = actions.add_parser("check", allow_abbrev=False, help="检查词条冲突和黄金样例回归")
    check.add_argument("candidates", type=Path)
    check.add_argument("--json", action="store_true")
    promote = actions.add_parser("promote", allow_abbrev=False, help="默认仅预览审批通过的决策和范例")
    promote.add_argument("candidates", type=Path)
    promote.add_argument("--ids", nargs="+")
    promote.add_argument("--sources-dir", type=Path, help="仓库外的完整 sources 副本")
    promote.add_argument("--decisions-tsv", type=Path)
    promote.add_argument("--exemplars-tsv", type=Path)
    promote.add_argument("--apply", action="store_true", help="内存编译通过后写入外部副本")

    cat = commands.add_parser("cat", help="交换 TBX 术语与 TMX 翻译记忆", allow_abbrev=False)
    actions = cat.add_subparsers(dest="action", required=True)
    tbx = actions.add_parser("export-tbx", allow_abbrev=False, help="导出 TBX-Basic 术语")
    tbx.add_argument("--out", type=Path, required=True)
    tbx.add_argument("--profile", choices=["all", *list_profiles()], default="all")
    tbx.add_argument("--include-canon-names", action="store_true")
    tmx = actions.add_parser("export-tmx", allow_abbrev=False, help="导出 TMX 1.4b 句对")
    tmx.add_argument("--out", type=Path, required=True)
    tmx.add_argument("--job", nargs="+", default=(), type=Path)
    tmx.add_argument("--include-exemplars", action="store_true")
    tmx.add_argument("--allow-warnings", action="store_true", help="允许包含已终检但待复核的作业")
    ingest = actions.add_parser("import-tmx", allow_abbrev=False, help="导入已有的外部记忆库")
    ingest.add_argument("tmx", type=Path)
    ingest.add_argument("target_db", type=Path)
    ingest.add_argument("--profile", choices=list_profiles(), default="prophetic")
    ingest.add_argument("--book", default="other")
    ingest.add_argument("--verified-by", default="tmx-import")


def command_line():
    parser = argparse.ArgumentParser(description="翻译知识库 v2 离线查询、制包与审校")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, description in (("canon", "查经节、串珠或专名"), ("lexicon", "扫描词条"),
                              ("triage", "显示逐段风险与路由"), ("packet", "生成段落内联翻译包"),
                              ("gate", "比对原稿与译文")):
        sub = commands.add_parser(name, help=description)
        sub.add_argument("--json", action="store_true", help="输出结构化 JSON")
        if name == "canon":
            query = sub.add_mutually_exclusive_group(required=True)
            query.add_argument("--ref", help="如 诗篇 23:1-3")
            query.add_argument("--tsk", help="如 GEN.1.1")
            query.add_argument("--name", help="如 Goshen")
            continue
        add_source(sub)
        if name in ("packet", "triage"):
            add_split(sub)
        if name == "packet":
            add_output(sub)
        if name == "gate":
            add_qe(sub)
            sub.add_argument("draft", type=Path, help="中文译稿")
            sub.add_argument("--strict", action="store_true", help="有待核项时退出码为 2")
    jobs = commands.add_parser("pipeline", help="按篇操作离线作业",
                               description="网页协作顺序为 init、导出并导入 draft、gate、按需导出并导入 "
                                           "polish_patch 和 high_rewrite、verify、export。status 查看待办。")
    actions = jobs.add_subparsers(dest="action", required=True)
    for action in ("init", "export-stage", "import-stage", "gate", "run", "verify", "status", "reopen", "resolve", "export"):
        # argparse accepts partial long options by default. Budget consent must be explicit.
        sub = actions.add_parser(action, allow_abbrev=False)
        sub.add_argument("job", type=Path, help="源码目录以外的私有作业数据库路径")
        if action == "init":
            add_source(sub)
            add_split(sub)
        if action == "gate":
            add_qe(sub)
        if action in ("export-stage", "import-stage"):
            sub.add_argument("stage", choices=STAGES)
        if action in ("export-stage", "export"):
            add_output(sub)
            sub.add_argument("--json", action="store_true", help="输出完整请求或包含统计的终稿 JSON")
        if action == "import-stage":
            sub.add_argument("reply", type=Path, help="网页模型答复 JSON 文件")
            sub.add_argument("--provider", default="manual")
            sub.add_argument("--model", default="manual-web")
        if action == "run":
            mode = sub.add_mutually_exclusive_group()
            mode.add_argument("--dry-run", action="store_true", help="只预览当前阶段请求，不联网")
            mode.add_argument("--live", action="store_true", help="仅发送当前待执行的模型阶段")
            sub.add_argument("--confirm-live-budget", action="store_true", help="确认启用所配置的预算上限")
            sub.add_argument("--audit-dir", type=Path, help="外部脱敏审计目录")
            sub.add_argument("--timeout", type=float, default=120, help="单次请求超时秒数")
            sub.add_argument("--models", type=Path, default=CONFIG / "models.example.toml")
            sub.add_argument("--routing", type=Path, default=CONFIG / "routing.example.toml")
            sub.add_argument("--approved-request-id", help="仅发送匹配预览请求号的实盘请求")
        if action in ("run", "status"):
            sub.add_argument("--ledger", type=Path)
        if action == "verify":
            sub.add_argument("--strict", action="store_true", help="未通过终检时退出码为 2")
        if action in ("reopen", "resolve"):
            sub.add_argument("--reason", required=True)
        if action == "reopen":
            sub.add_argument("--segs", nargs="+", type=int, required=True)
            sub.add_argument("--reviewer", default="editor")
        if action == "resolve":
            sub.add_argument("--seg", type=int, required=True)
            sub.add_argument("--file", type=Path, required=True)
            sub.add_argument("--reviewer", required=True)
        if action == "export":
            sub.add_argument("--allow-warnings", action="store_true", help="明确允许导出待审稿")
    add_exchange_commands(commands)
    return parser


def main():
    parser = command_line()
    args = parser.parse_args()
    try:
        if args.command == "canon":
            show_canon(args)
        elif args.command == "pipeline":
            return workflow(args)
        elif args.command == "flywheel":
            flywheel_command(args)
        elif args.command == "cat":
            cat_command(args)
        else:
            return document(args)
    except (OSError, ValueError, sqlite3.Error, KeyError, RuntimeError) as exc:
        parser.exit(1, f"操作失败　{exc}\n")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
