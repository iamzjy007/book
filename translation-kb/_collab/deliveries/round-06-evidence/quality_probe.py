"""Offline paired EN→zh integrity experiments for translation-kb v2. Python 3.11+."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory


# Single intended error per foil. Cases 09 and 10 in each group are positive controls.
PROFILES = {"P": "prophetic", "A": "ancient_lit", "S": "sermon", "T": "theology"}
CASES = """\
P01|部分否定|Not every voice in the courtyard is mine.|院中的声音并不全是我的。|院中的声音全都不是我的。|否定全称命题，仍容许其中有我的声音。错译排除了这种可能。
P02|必要条件|I will open the gate only if the watchman calls.|只有守望者呼喊，我才会开门。|只要守望者呼喊，我就会开门。|only if 给出开门的必要条件。错译把呼喊说成足以开门。
P03|时限|Keep the lamp burning until the messenger arrives.|在使者到来之前，要让灯一直亮着。|在使者到来之后，要让灯一直亮着。|until 标出此项指令的时间终点。错译把终点变成起点。
P04|引语归属|The messenger said to me, “I will wait here.”|使者对我说：“我会在这里等候。”|我对使者说：“我会在这里等候。”|引语中的 I 随发言人确定，换了发言人也就换了承诺者。
P05|异象与命令|In the vision I saw you leave the valley.|我在异象中看见你离开山谷。|我在异象中吩咐你离开山谷。|saw 只报告所见，不能据此添加行动命令。
P06|推测与断言|Perhaps the rain will reach your fields tonight.|今晚雨或许会落在你们的田里。|今晚雨一定会落在你们的田里。|perhaps 保留不确定性。错译把推测写成保证。
P07|否定辖域|If you heard a voice, remember that I never said, “Go north.”|如果你听见了声音，要记住，我从未说过“往北去”。|如果你听见了声音，要记住，我说过“不要往北去”。|原文否认说过一道命令。错译肯定说过相反的命令。
P08|否定的时间表达|The bell did not ring until dawn.|直到天亮，钟才响。|天亮之前，钟就响了。|not until 在此可用“直到……才”完整表达。错译把钟响提前了。
P09|显式否定|I have never abandoned the watchman.|我从未撇下守望者。|我曾撇下守望者。|never 排除任何一次撇下。|NEGATION_DROPPED
P10|数字|I counted 12 lamps beside the gate.|我数了数，门旁有十二盏灯。|我数了数，门旁有二十盏灯。|灯数应为十二。|NUMBER_OR_REF_MISMATCH
A01|校勘补字|The [scribe] sealed the letter.|[书记]封好了信。|书记封好了信。|本例约定方括号标出编者补字。去掉标记会把补文当成底本实存文字。
A02|异文归属|The shorter reading occurs only in the later copy.|较短的异文仅见于较晚的抄本。|较短的异文仅见于较早的抄本。|later 说明见证文本相对较晚。错译颠倒了抄本年代。
A03|纪年次序|The envoy arrived a year before the siege.|使者在围城前一年抵达。|使者在围城后一年抵达。|before 将抵达置于围城之前。错译倒置了两件事的先后。
A04|官职|The governor summoned the high priest.|总督召见了大祭司。|国王召见了大祭司。|governor 是地方行政长官。错译擅自提高其政治地位。
A05|专名与施受|Moses entrusted the scroll to Aaron.|摩西把书卷托付给亚伦。|亚伦把书卷托付给摩西。|两个专名都出现了，但错译调换了委托人和受托人。
A06|校勘层次|A later hand added the title in the margin.|后人在页边添了标题。|原抄手在页边添了标题。|a later hand 指后来的书写者。错译把后加标题归给原抄手。
A07|数字与所指|The first chest held 12 seals and the second held 7.|第一只箱子装有十二枚印章，第二只装有七枚。|第一只箱子装有七枚印章，第二只装有十二枚。|两项数量均保留，错译调换了数量所对应的箱子。
A08|传闻与实录|It is rumored that the envoy crossed the river at dusk.|据传，使者在黄昏时渡了河。|使者在黄昏时渡了河。|删去传闻标记使史料中的间接消息变成叙述者的直接断言。
A09|专名遗漏|Aaron carried the sealed jar.|亚伦带着密封的罐子。|摩西带着密封的罐子。|携带者是亚伦。|PROPER_NAME_MISSING
A10|纪年数字|The levy began in the 14th year of his reign.|征税始于他在位的第十四年。|征税始于他在位的第四十年。|14th 是第十四。|NUMBER_OR_REF_MISMATCH
S01|经卷身份|Read John 1:5 aloud with me.|请和我一起朗读《约翰福音》1:5。|请和我一起朗读《约翰一书》1:5。|John 是福音书。换作约翰一书会指向另一处经文，即使章、节相同。
S02|焦点|Only the widow thanked the stranger.|只有那位寡妇感谢了陌生人。|那位寡妇只感谢了陌生人。|only 限定谁致谢。错译限定了感谢谁。
S03|施受关系|Brothers, let the poor teach us patience.|弟兄们，让穷人教我们学习忍耐吧。|弟兄们，让我们教穷人学习忍耐吧。|原文邀请听众向穷人学习。错译互换师生位置。
S04|劝勉对象|Pray for those who accuse you.|要为控告你们的人祷告。|要为你们控告的人祷告。|关系代词 who 是 accuse 的主语。错译倒置了控告者和被控告者。
S05|直引与释义|I am paraphrasing the verse here.|我在这里转述这节经文的大意。|我在这里逐字引用这节经文。|paraphrasing 指转述，错译使听众误认下文是逐字引文。
S06|祈使与陈述|Forgive your brother today.|今天就饶恕你的弟兄吧。|今天你已经饶恕了你的弟兄。|原文呼吁听众行动。错译断言此事已经完成。
S07|让步与因果|We sang although the prison doors remained shut.|虽然监门仍然紧闭，我们却唱起了歌。|因为监门仍然紧闭，我们才唱起了歌。|although 引出让步。错译把门紧闭当作唱歌的原因。
S08|排他表达|None but the shepherd heard the cry.|只有牧人听见了呼喊声。|连牧人也听见了呼喊声。|none but 可译为“只有”。错译丢失排他性，并暗示还有别人听见。
S09|疑问|Who will sit beside the widow tonight?|今晚谁会坐在寡妇身旁？|今晚有人会坐在寡妇身旁。|把询问人选的问句改成存在断言。|QUESTION_DROPPED
S10|经节|Turn with me to chapter 5 of Matthew and read verse 9.|请和我一起翻到《马太福音》第五章，读第九节。|请和我一起翻到《马太福音》第五章，读第八节。|节号从九变为八。|NUMBER_OR_REF_MISMATCH
T01|因果方向|We trust because we have been forgiven.|我们因为蒙了赦免，所以才信靠。|我们因为信靠，所以才蒙了赦免。|because 引出信靠的原因。错译颠倒了赦免与信靠的因果方向。
T02|可能与义务|The reader may reasonably infer a promise here.|读者可以据此合理地推知这里有一项应许。|读者必须据此推知这里有一项应许。|may reasonably infer 许可这种推断，原文未要求接受这种推断。
T03|量词范围|Every teacher rejects at least one premise.|每位教师都至少否定一个前提。|至少有一个前提是每位教师都否定的。|原句允许各人否定不同的前提。错译要求有一个共同遭到否定的前提。
T04|双重否定|It is not impossible to doubt the argument.|对这一论证产生怀疑并非不可能。|对这一论证产生怀疑是不可能的。|not impossible 只肯定可能性。错译排除了可能性。
T05|依据与结果|Obedience is the fruit of grace, not its price.|顺服是恩典结出的果子，并非换取恩典的代价。|顺服是换取恩典的代价，并非恩典结出的果子。|原句把顺服定位为结果。错译把顺服说成获得恩典的代价。
T06|充分条件|If the premise is false, the proof fails.|只要前提为假，证明就不能成立。|只有前提为假，证明才不能成立。|if 给出足以使证明失败的条件。错译排除了其他失败原因。
T07|概念区分|The author distinguishes justification from sanctification.|作者把称义和成圣区分开来。|作者把称义和成圣等同起来。|distinguishes 明说要区分两个概念，错译断言二者相同。
T08|命题归属|The objection assumes that grace can be earned.|反对意见预设恩典可以靠功劳赚取。|作者预设恩典可以靠功劳赚取。|原文只把前提归给反对意见，错译擅自把它归于作者。
T09|显式否定|Mercy does not abolish justice.|怜悯并不废掉公义。|怜悯废掉了公义。|原文否认怜悯会废掉公义。|NEGATION_DROPPED
T10|专名|Paul discusses the relation between faith and works.|保罗论及信心与行为的关系。|彼得论及信心与行为的关系。|论述者从保罗换成了彼得。|PROPER_NAME_MISSING
"""


def cases():
    for line in CASES.splitlines():
        key, focus, en, faithful, flawed, reason, *expected = line.split("|")
        yield dict(id=key, profile=PROFILES[key[0]], focus=focus, source=en,
                   faithful=faithful, flawed=flawed, rationale=reason,
                   group="control" if expected else "semantic",
                   expected_control_code=expected[0] if expected else None)


def result(report):
    if report is None:
        return None
    return dict(aligned=report["aligned"], escalate=bool(report["summary"]["escalate_paragraphs"]),
                findings=[{k: f[k] for k in ("code", "severity", "message")} for f in report["findings"]])


def inline(segment):
    hints = {key: [{k: hit[k] for k in ("fragment", "preferred_zh", "category") if k in hit}
                   for hit in segment[key]] for key in ("hard_locks", "context_choices", "soft_hints")}
    evidence = {key: len(value) for key, value in segment["intertext"].items()}
    return dict(**hints, syntax_alerts=segment["syntax_alerts"], intertext_counts=evidence,
                any_hint=bool(any(hints.values()) or segment["syntax_alerts"] or any(evidence.values())))


def assess(path, case, side):
    from kb import pipeline, qa_gate
    en, zh, profile = case["source"], case[side], case["profile"]
    standalone = result(qa_gate.run_gate(en, zh, profile=profile))
    pipeline.init_job(path, en, profile=profile)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        packet = json.loads(db.execute("SELECT packet_json FROM job").fetchone()[0])
    segment, = packet["segments"]
    assert segment["text"] == en and segment["body_index"] == 1
    route = segment["triage"]
    hints = inline(segment)
    stages = []
    marker_rejection = None

    def submit(stage):
        nonlocal marker_rejection
        request = pipeline.export_stage(path, stage)
        if not request["seg_nos"]:
            return False
        assert request["seg_nos"] == [1]
        prompt = request["prompt"]
        assert prompt.startswith(packet["system_prefix"] + "\n\n")
        row, = json.loads(prompt[len(packet["system_prefix"]) + 2:])["segments"]
        assert hints == inline(row)
        reply = zh
        if case["id"] == "S01":
            import re
            marker, = re.findall(r"__KB_LIT_\d+__", row["text"])
            assert row["text"].replace(marker, "1:5") == en
            reply = zh.replace("1:5", marker)
            if stage == "draft" and side == "flawed":
                missing = {"segments": [{"seg_no": 1, "zh": zh.replace("1:5", "1:6")}],
                           "request_id": request["request_id"]}
                try:
                    pipeline.import_stage(path, stage, missing)
                except ValueError as exc:
                    assert "placeholder" in str(exc)
                    marker_rejection = str(exc)
                else:
                    raise RuntimeError("缺少占位符的错节回复竟被接受，需复核")
        else:
            assert row["text"] == en
        payload = {"patches": []} if stage == "polish_patch" else {"segments": [{"seg_no": 1, "zh": reply}]}
        pipeline.import_stage(path, stage, dict(payload, request_id=request["request_id"]))
        stages.append(stage)
        return True

    drafted = submit("draft")
    report = pipeline.run_gate(path)
    draft = result(report) if drafted else None
    if drafted and not draft["escalate"]:
        if not submit("polish_patch"):
            raise RuntimeError("低风险未升格段缺少补丁请求")
    elif not submit("high_rewrite"):
        raise RuntimeError("高风险或升格段缺少独立精译请求")
    verify = result(pipeline.run_verify(path))
    status = pipeline.status(path)
    assert status["stats"]["patch_count"] == 0
    exported, refusal = None, None
    try:
        exported = pipeline.export_final(path)["text"]
    except ValueError as exc:
        if status["status"] != "needs_review":
            raise
        refusal = str(exc)
    if exported is not None:
        assert exported == zh
    return route, hints, dict(qa_gate=standalone, draft_gate=draft, stages=stages,
                              verify=verify, status=status["status"], exported=exported is not None,
                              exported_text=exported, refusal=refusal, extra_marker_test=marker_rejection)


def review(c):
    good, bad = c["faithful_result"], c["flawed_result"]
    codes = lambda r: {f["code"] for f in r["verify"]["findings"]}
    extra = sorted(codes(bad) - codes(good))
    if not bad["exported"]:
        note = "终检阻止错译默认导出。"
    elif not codes(bad):
        note = "错译未经终检告警即原样导出。"
    else:
        note = "错译终检有提示，仍可默认导出。"
    if good["verify"]["findings"]:
        note += "忠实译文也有提示，需逐项核对。"
    if not good["exported"]:
        note += "忠实译文也被拦截。"
    return dict(new_verify_codes=extra, observation=note,
                expected_code_seen=c["expected_control_code"] in codes(bad) if c["group"] == "control" else None)


def summarize(rows):
    g = [r["faithful_result"] for r in rows]
    b = [r["flawed_result"] for r in rows]
    return dict(n=len(rows), risk=dict(Counter(r["triage"]["risk_level"] for r in rows)),
                any_inline=sum(r["inline"]["any_hint"] for r in rows),
                syntax=sum(bool(r["inline"]["syntax_alerts"]) for r in rows),
                faithful_gate_flags=sum(bool(x["qa_gate"]["findings"]) for x in g),
                flawed_gate_flags=sum(bool(x["qa_gate"]["findings"]) for x in b),
                flawed_gate_escalations=sum(x["qa_gate"]["escalate"] for x in b),
                flawed_drafted=sum(x["draft_gate"] is not None for x in b),
                flawed_draft_escalations=sum(bool(x["draft_gate"] and x["draft_gate"]["escalate"]) for x in b),
                flawed_empty_patch_exports=sum(x["exported"] and "polish_patch" in x["stages"] for x in b),
                flawed_verify_flags=sum(bool(x["verify"]["findings"]) for x in b),
                flawed_only_new_codes=sum(bool(r["review"]["new_verify_codes"]) for r in rows),
                flawed_exported=sum(x["exported"] for x in b),
                flawed_silent_exports=sum(x["exported"] and not x["verify"]["findings"] for x in b),
                faithful_verify_flags=sum(bool(x["verify"]["findings"]) for x in g),
                faithful_blocked=sum(not x["exported"] for x in g),
                reversed=sum(not a["exported"] and z["exported"] for a, z in zip(g, b)),
                control_code_hits=sum(r["review"]["expected_code_seen"] is True for r in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kb", required=True, type=Path, help="translation-kb directory")
    parser.add_argument("--out", required=True, type=Path, help="JSON filename or output directory")
    args = parser.parse_args()
    kb = args.kb.resolve(strict=True)
    target = args.out.resolve()
    if target.suffix.lower() != ".json":
        target = target / "quality_cases.json"
    if target.is_relative_to(kb):
        parser.error("输出必须位于知识库之外")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(kb))
    import kb as package
    assert package.ROOT.resolve() == kb
    rows = list(cases())
    assert len({r["id"] for r in rows}) == len({r["source"] for r in rows}) == 40
    assert all(r["faithful"] != r["flawed"] for r in rows)
    assert Counter((r["profile"], r["group"]) for r in rows) == {
        (p, g): n for p in PROFILES.values() for g, n in [("semantic", 8), ("control", 2)]}
    base = Path(os.environ.get("TMPDIR", target.parent)).resolve()
    if base.is_relative_to(kb) or (os.name == "nt" and base.drive.lower() != "d:"):
        parser.error("请把 TMPDIR 指向知识库外的 D 盘独立临时目录")
    base.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="quality_probe_", dir=base) as scratch:
        for r in rows:
            for side in ["faithful", "flawed"]:
                path = Path(scratch) / f"{r['id']}_{side}.sqlite3"
                route, hints, outcome = assess(path, r, side)
                assert r.setdefault("triage", route) == route
                assert r.setdefault("inline", hints) == hints
                r[side + "_result"] = outcome
            r["review"] = review(r)
    summary = {g: summarize([r for r in rows if g in (r["group"], r["profile"], "all")])
               for g in ("all", "semantic", "control", *PROFILES.values())}
    files = ["kb/qa_gate.py", "kb/providers.py", "kb/packet.py", "kb/pipeline.py", "kb/triage.py", "config/qa_patterns.toml",
             "data/knowledge-rules.sqlite3", "data/scripture-canon.sqlite3", "bible-style.sqlite3"]
    hashes = {}
    for name in files:
        with (kb / name).open("rb") as fh:
            hashes[name] = hashlib.file_digest(fh, "sha256").hexdigest()
    data = dict(design="原创英中最小对照。每种体裁八组语义挑战、两组规则阳性对照。每个译本单独建作业。"
                "初译与独立精译按请求提交预设译文，补丁统一为空，默认导出，无模型、无语义评分器。"
                "draft_gate 为空表示初始 HIGH 跳过初译。any_hint 仅统计段内提示是否存在，不能证明提示与考点有关。"
                "verify 中的 escalate 为规则标志，终检后不再分流。未估计真实模型错误率。",
                sha256=hashes, summary=summary, cases=rows)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

