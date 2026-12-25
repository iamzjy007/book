"""Deterministic, paragraph-local routing. No model calls or mutable state."""
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import re
import sqlite3

from . import ROOT
from .qa_gate import CUES


KNOWLEDGE = ROOT / "data/knowledge-rules.sqlite3"
WORD = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*")
SENTENCE = re.compile(r"[^.!?。！？\n]+")
CRITICAL_SYNTAX = {"negated-speech", "condition", "ellipsis"}
PASS = {"metadata", "divider", "citation"}
ALTERATION = re.compile(r"\[[^]]*\]|〔[^〕]*〕|[À-ÖØ-öø-ɏ\u0300-\u036f\u0370-\u03ff\u1e00-\u1fff]")
NEGATIVE = re.compile(CUES["negative_en"], re.I)


def syntax_rules(db, profile):
    return [(name, re.compile(pattern, re.I), principle, boundary, severity)
            for name, pattern, principle, boundary, severity in db.execute("""
                SELECT name,regex_en,transfer_principle,boundary,severity FROM syntax_transfer_rules
                WHERE profile_scope IN ('all',?) ORDER BY id""", (profile,))]


def _alerts(text, rules):
    for name, pattern, principle, boundary, severity in rules:
        match = pattern.search(text)
        if match:
            yield dict(name=name, anchor=match[0], principle=principle, boundary=boundary, severity=severity)


def _diverges(echo):
    diff = echo.get("scope_diff", {})
    if diff.get("changed", diff.get("source") != diff.get("verse")):
        return True
    left, right = len(echo.get("source_only", [])), len(echo.get("verse_only", []))
    # At least a third of the combined content tokens are unmatched.
    return left and right and left + right >= len(echo.get("anchors", []))


def _score(text, profile, hits, intertext, alerts):
    reasons = []
    score = 0

    def add(points, reason):
        nonlocal score
        score += points
        reasons.append(f"+{points} {reason}")

    if any(_diverges(echo) for echo in intertext.get("parallel_echoes", ())):
        add(2, "互文的否定、条件、语气或实词范围有显著差异")

    words = len(WORD.findall(text))
    sentences = SENTENCE.findall(text)
    longest = max((len(WORD.findall(s)) for s in sentences), default=0)
    complexity = []
    if profile == "ancient_lit" and ALTERATION.search(text):
        complexity.append("校勘记号或非 ASCII 希腊、拉丁文字")
    if words >= 85:
        complexity.append(f"全段 {words} 词")
    if longest >= 45:
        complexity.append(f"长句 {longest} 词")
    if complexity:
        add(2, "、".join(complexity))

    names = {item["name"] for item in alerts}
    if len(names & CRITICAL_SYNTAX) >= 2 or any(len(NEGATIVE.findall(s)) >= 2 for s in sentences):
        add(2, "同句多重否定或否定、条件、省略交织")
    if 50 <= words <= 84 or len(re.findall(r"[;；—–]|--", text)) >= 2:
        add(1, "中长段或多处分号、破折号")
    if (sum(h["constraint_level"] in ("CONTEXT_CHOICE", "SOFT_HINT") for h in hits) >= 4
            or any(h.get("alternative_senses") for h in hits)):
        add(1, "多处语境提示或同分歧义")
    if ("voice" in names or text.count('"') >= 2 or
            (re.search(r"\b(?:MY|My|ME|Me|I)\b", text)
             and re.search(r"\b(?:he|she|they)\s+(?:said|says|replied|asked|answered)\b", text, re.I))):
        add(1, "引语、声部或叙述者切换")
    if any(q.get("version_tag") in ("AMPC", "NKJV") and q.get("has_commentary")
           for q in intertext.get("explicit_quotes", ())):
        add(1, "异版引文与评注混合")
    if "register" in names or any(
            h.get("category") == "decision" and re.search(r"笔误|疑错|修正|疑借|疑似",
                                                          h.get("preferred_zh", "") + h.get("boundary", ""))
            for h in hits):
        add(1, "语域、俚语或疑似笔误")
    return score, reasons


def triage_document(segments, lex_result, intertext_map, *, profile: str = "prophetic",
                    kb_db: Path | None = None) -> list[dict]:
    path = Path(kb_db or KNOWLEDGE).resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        row = db.execute("SELECT high_risk_threshold FROM profiles WHERE profile_id=?", (profile,)).fetchone()
        if row is None:
            raise ValueError(f"未知体裁 {profile}")
        threshold = row[0]
        rules = syntax_rules(db, profile)

    by_segment = defaultdict(list)
    for group, level in (("hard_locks", "HARD_LOCK"), ("context_choices", "CONTEXT_CHOICE"),
                         ("soft_hints", "SOFT_HINT")):
        for hit in lex_result.get(group, ()):
            by_segment[hit["paragraph"]].append({**hit, "constraint_level": level})

    results = []
    for seg in segments:
        parts = intertext_map.get(seg.seg_no, {})
        quotes = parts.get("explicit_quotes", [])
        alerts = [] if seg.kind in PASS else list(_alerts(seg.text, rules))
        score, reasons = 0, []
        if seg.kind in PASS:
            level, route = "NONE", "deterministic_pass"
        elif seg.kind == "heading":
            level, route = "LOW", "draft_then_patch"
        elif seg.kind == "quote_block" and quotes and all(
                q.get("exact_match") and q.get("is_direct_quote") and q.get("cuv_text") for q in quotes):
            level, route = "LOW", "quote_anchored"
        else:
            score, reasons = _score(seg.text, profile, by_segment[seg.seg_no], parts, alerts)
            level = "HIGH" if score >= threshold else "MED" if score else "LOW"
            route = "high_direct_rewrite" if level == "HIGH" else "draft_then_patch"
        results.append(dict(seg_no=seg.seg_no, body_index=seg.body_index, risk_level=level,
                            risk_score=score, risk_reasons=reasons, route_mode=route,
                            threshold=threshold, syntax_alerts=alerts))
    return results


def risk_summary(routes):
    counts = Counter(row["risk_level"] for row in routes)
    levels = ("LOW", "MED", "HIGH")
    translated = sum(counts[level] for level in levels)
    return dict(counts={level: counts[level] for level in (*levels, "NONE")},
                ratios={level: counts[level] / translated if translated else 0.0 for level in levels},
                routes=dict(Counter(row["route_mode"] for row in routes)))
