"""Reproduce translation-kb runtime boundary cases with stdlib only, no external calls.

Run under Python 3.11+ with -B -X utf8. --out is a new JSON file or an existing
directory. Writes are limited to that result and a fresh temporary directory.
"""
import argparse
from contextlib import closing, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import xml.etree.ElementTree as ET


def offline(event, _args):
    if event.startswith("socket."):
        raise RuntimeError("Network operations prohibited in this probe")


def rejection(call):
    try:
        call()
        return None
    except (ValueError, RuntimeError) as exc:
        return type(exc).__name__ + ": " + str(exc)


def sql(db, query):
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(query)]


def body(request):
    return json.loads(request["prompt"].rsplit("\n\n", 1)[1])


def run(kb, tmp):
    import cli
    from kb import cat_exchange, config, pipeline as p, providers, transport
    from kb.ledger import Ledger

    def new(name, source, profile="prophetic", **options):
        job = tmp / (name + ".sqlite3")
        p.init_job(job, source, profile=profile, **options)
        return job

    def cli_json(*args):
        stream = io.StringIO()
        saved = sys.argv
        try:
            sys.argv = ["cli.py", *map(str, args)]
            with redirect_stdout(stream):
                code = cli.main()
        finally:
            sys.argv = saved
        return code, json.loads(stream.getvalue())

    def reply(*texts):
        return {"segments": [{"seg_no": n, "zh": zh} for n, zh in enumerate(texts, 1)]}

    models = config.load_models(kb / "config/models.example.toml")
    routes = config.load_routing(kb / "config/routing.example.toml")
    opts = dict(models_cfg=models, routing_cfg=routes)
    lamp = "The lantern glowed."
    lamp_zh = "灯亮了。"
    other = "The door opened."
    flag = "[?待审：需查原文]"
    result = {}
    tracked = ["cli.py", "kb/qa_gate.py", "kb/packet.py", "kb/pipeline.py", "kb/transport.py",
               "kb/providers.py", "kb/config.py", "kb/ledger.py", "kb/cat_exchange.py",
               "config/models.example.toml", "config/routing.example.toml"]
    result["environment"] = {
        "python": sys.version.split()[0], "sqlite": sqlite3.sqlite_version,
        "file_sha256": {f: hashlib.sha256((kb / f).read_bytes()).hexdigest() for f in tracked},
        "scope": "Synthetic offline cases only; all cost figures are simulated microyuan."
    }

    # Verbatim CLI strict gate, including an ordinary failed integrity-check control.
    strict = []
    for name, original, translation in [
        ("heading_lost", "# At dusk\n\n" + lamp, lamp_zh),
        ("citation_lost", "Jesus wept.\n\nJohn 11:35", "耶稣哭了。"),
        ("citation_changed", "Jesus wept.\n\nJohn 11:35", "耶稣哭了。\n\nJohn 11:36"),
        ("negation_lost_control", "The lantern did not glow.", lamp_zh),
        ("unchanged_short_english", lamp, lamp),
    ]:
        en, zh = tmp / "source.txt", tmp / "draft.txt"
        en.write_text(original, encoding="utf-8")
        zh.write_text(translation, encoding="utf-8")
        code, report = cli_json("gate", en, zh, "--strict", "--json")
        strict.append(dict(case=name, source=original, target=translation, exit=code,
                           aligned=report["aligned"], codes=[f["code"] for f in report["findings"]]))
    result["strict_gate"] = strict

    # Use an escalated HIGH segment so the final uncertainty flag has passed both stages.
    job = new("uncertain", lamp)
    p.import_stage(job, "draft", reply(lamp_zh + flag))
    gate = p.run_gate(job)
    p.import_stage(job, "high_rewrite", reply(lamp_zh + flag))
    code, report = cli_json("pipeline", "verify", job)
    tmx = tmp / "memory.tmx"
    item = dict(gate=gate["summary"], verify=report["summary"], verify_exit=code,
                status=p.status(job)["status"])
    item["export_error"] = rejection(lambda: p.export_final(job))
    if not item["export_error"]:
        item["export"] = p.export_final(job)["text"]
    item["tmx_error"] = rejection(lambda: cat_exchange.export_tmx(tmx, job_dbs=[job]))
    if tmx.exists():
        item["tmx_translations"] = [tu.findall("tuv/seg")[1].text for tu in ET.parse(tmx).findall("body/tu")]
    result["unresolved_flag"] = item

    # Control: critical means blocking. Check whether a corrected resubmission is supported.
    job = new("critical", lamp)
    p.import_stage(job, "draft", reply(lamp_zh + flag))
    p.run_gate(job)
    p.import_stage(job, "high_rewrite", reply("[待翻译]"))
    code, report = cli_json("pipeline", "verify", job)
    result["critical_control"] = dict(
        verify=report["summary"], verify_exit=code, status=p.status(job)["status"],
        pending=p.status(job)["pending"], export_error=rejection(lambda: p.export_final(job)),
        corrected_resubmission_error=rejection(lambda: p.import_stage(job, "high_rewrite", reply(lamp_zh))))

    # Two different single-segment manuscripts. Exercise default web export/import and replay.
    a, b = new("web_a", lamp), new("web_b", other)
    req_a = p.export_stage(a, "draft")
    rid = req_a["request_id"]
    wrong = reply(lamp_zh)
    item = dict(origin=lamp, destination=other, exported_prompt_has_request_id=rid in req_a["prompt"],
                id_mismatch_error=rejection(lambda: p.import_stage(b, "draft", dict(wrong, request_id=rid))))
    answer = tmp / "web.json"
    answer.write_text(json.dumps(wrong), encoding="utf-8")
    code, state = cli_json("pipeline", "import-stage", b, "draft", answer)
    repeat = p.import_stage(b, "draft", wrong)
    item.update(import_without_id_exit=code, status=state["status"],
                stages_after_identical_replay=len(repeat["stats"]["stages"]))
    p.run_gate(b)
    p.import_stage(b, "polish_patch", {"patches": []})
    item.update(verify=p.run_verify(b)["summary"], export=p.export_final(b)["text"])
    result["manual_job_binding"] = item

    # Compare preview to what the next dispatch would build after patch acceptance.
    job = new("mixed", lamp + "\n\n" + other, profile="theology")
    p.import_stage(job, "draft", reply(lamp_zh, "门开了。" + flag))
    p.run_gate(job)
    preview = p.run_polish(job, dry_run=True, **opts)
    first = preview[-1]
    p.import_stage(job, "polish_patch", {"patches": []})
    second = p.run_polish(job, dry_run=True, **opts)[0]
    p.import_stage(job, "high_rewrite", {"segments": [{"seg_no": 2, "zh": "门开了。"}]})
    p.run_verify(job)
    result["mixed_preview"] = dict(
        stages=[v["stage"] for v in preview], id_changed=first["request_id"] != second["request_id"],
        neighbor_before=body(first)["segments"][0]["neighbor_zh"],
        neighbor_after=body(second)["segments"][0]["neighbor_zh"],
        configured_logic_audit=routes["routes"]["theology"]["optional_logic_audit"],
        accepted_stages=[s["stage"] for s in p.status(job)["stats"]["stages"]], status=p.status(job)["status"])

    # Observe the scope of masking and request sizing using only fictitious data.
    source = "Write to editor@example.invalid or visit https://example.invalid and call +1 202-555-0106."
    maskjob = new("mask", source)
    masked = p.run_draft(maskjob, dry_run=True, **opts)[0]
    _, data = providers.stage_payload(models, "deepseek_v4_pro", masked)
    text = json.dumps(data, ensure_ascii=False)
    result["masking"] = dict(source=source, masked_text=body(masked)["segments"][0]["text"],
        visible_in_provider_payload={s: s in text for s in ("editor@example.invalid", "https://example.invalid",
                                                           "202-555-0106", "Write to")},
        missing_placeholder_error=rejection(lambda: p.import_stage(maskjob, "draft", reply("请联系编辑。"))))
    split = new("split", " ".join([lamp] * 12), max_body_words=3)
    dry = p.run_draft(split, dry_run=True, **opts)
    result["batching"] = dict(sentences=12, max_body_words=3, requests=len(dry),
                              segments_per_request=[len(r["seg_nos"]) for r in dry])

    # Failure after syntactically valid metered output. No live transport, no sockets.
    job = new("billing", lamp + "\n\n" + other)
    ledger = tmp / "ledger.sqlite3"
    metered = dict(**opts, ledger_db=ledger)
    usage = dict(prompt_tokens=100, cached_tokens=0, completion_tokens=10)
    malformed = dict(reply(lamp_zh), usage=usage)  # second segment missing
    proper = dict(reply(lamp_zh, "门开了。"), usage=usage)
    err = rejection(lambda: p.run_draft(job, mock_fn=lambda req: malformed, **metered))
    state = p.status(job)
    item = dict(error=err, first_job_cost=state["stats"]["cost_microyuan"],
                pending_after_failure=state["pending"]["draft"],
                persisted_drafts=sql(job, "select count(*) as n from segments where draft_zh is not null")[0]["n"])
    p.run_draft(job, mock_fn=lambda req: proper, **metered)
    skipped = p.run_draft(job, mock_fn=lambda req: proper, **metered)
    charges = sql(ledger, "select id, status, actual_microyuan from usage join costs on usage.id=costs.usage_id order by id")
    item.update(ledger=charges, ledger_total=sum(r["actual_microyuan"] for r in charges),
                job_total=p.status(job)["stats"]["cost_microyuan"], repeat_dispatch_count=len(skipped),
                unit_prices=models["models"]["deepseek_v4_pro"], usage_per_call=usage)
    result["mock_billing"] = item

    # Two reservations sharing the very same identifiers, as after an uncertain interruption.
    ledger = tmp / "reservations.sqlite3"
    prices = dict(input_microyuan_per_1m=1_000_000, output_microyuan_per_1m=2_000_000,
                  cached_input_microyuan_per_1m=500_000, cache_write_input_microyuan_per_1m=1_250_000)
    account = Ledger(ledger, 100)
    hold = ("test", "model", "same-job", "draft", 20, 10, prices)
    ticket = account.reserve(*hold)
    after_one = account.remaining_budget_microyuan()
    restarted = Ledger(ledger, 100)
    after_reopen = restarted.remaining_budget_microyuan()
    duplicate = rejection(lambda: restarted.reserve(*hold))
    after_two = restarted.remaining_budget_microyuan()
    third = rejection(lambda: restarted.reserve(*hold))
    bill = transport._usage("anthropic", {"usage": dict(input_tokens=10, cache_read_input_tokens=4,
                             cache_creation_input_tokens=6, output_tokens=5)})
    def pay():
        restarted.settle(ticket, "completed", bill["prompt_tokens"], bill["cached_tokens"],
                         bill["completion_tokens"], cache_write_tokens=bill["cache_creation_input_tokens"])
    pay()
    result["reservation"] = dict(
        cap=100, remaining_after_first=after_one, remaining_after_reopen=after_reopen,
        second_same_job_stage_error=duplicate, remaining_after_second=after_two, third_error=third,
        rates=prices, normalized_bill=bill, repeat_settle_error=rejection(pay),
        rows=sql(ledger, "select usage.*, costs.* from usage join costs on usage.id=costs.usage_id order by id"))
    for row in result["reservation"]["rows"]:
        row.pop("stamp", None)
    # Locate feature flag consumers, excluding the config loader and tests.
    result["config_usage"] = {}
    for key in ("free_tier_guard", "optional_logic_audit"):
        files = sorted((kb / "kb").glob("*.py")) + [kb / "cli.py"]
        result["config_usage"][key] = {f.relative_to(kb).as_posix(): lines for f in files if
            (lines := [n for n, line in enumerate(f.read_text(encoding="utf-8-sig").splitlines(), 1) if key in line])}
    result["config_usage"]["bailian_example_guard"] = models["providers"]["bailian"]["free_tier_guard"]
    result["config_usage"]["pipeline_stages"] = p.STAGES
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kb", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    kb = args.kb.resolve(strict=True)
    out = args.out.resolve()
    if out.is_dir():
        out /= "runtime_results.json"
    if out.is_relative_to(kb) or out.exists():
        parser.error("Choose a new result file outside the knowledge base.")
    default_temp = Path(os.environ.get("KB_REPLAY_TEMP", r"D:\CodexTemp\translation-kb-audit-01a297c5-20261221\isolated-temp"))
    root = default_temp if os.name == "nt" else Path(tempfile.gettempdir())
    if root.resolve().is_relative_to(kb):
        parser.error("Use a temporary directory outside the knowledge base.")
    root.mkdir(parents=True, exist_ok=True)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(kb))
    sys.addaudithook(offline)
    with tempfile.TemporaryDirectory(dir=root, prefix="runtime-probe-") as directory:
        os.environ.update(TEMP=directory, TMP=directory, TMPDIR=directory)
        tempfile.tempdir = directory
        results = run(kb, Path(directory).resolve())
    with out.open("x", encoding="utf-8") as stream:
        json.dump(results, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    print(out)
