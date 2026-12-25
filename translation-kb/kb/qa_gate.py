"""Offline source/draft checks. Paragraph numbers count body blocks from one."""
from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable, Sequence
from contextlib import closing
from functools import lru_cache
import json
import math
from pathlib import Path
import re
import sqlite3
import tomllib

import check_terms
from . import ROOT, DB
from .config import load_profile
from .grammar import paragraphs
from .providers import WEB_LITERAL, literal_value


RULES = tomllib.loads((ROOT / "config/qa_patterns.toml").read_text(encoding="utf-8"))
CUES = RULES["meaning"]
LEAK = re.compile(r"</?(?:think|unk)\b[^>]*>|__KB_LIT_|\[待翻译\]|〔待补译〕", re.I)
FLAG = re.compile(r"\[\?待审[：:]\s*([^\]\n]+)\]")
WORD = r"[A-Za-z]+(?:['’\-][A-Za-z]+)*"
ENGLISH = re.compile(rf"(?<![a-zA-Z]){WORD}(?:[ \t\n]+{WORD}){{4,}}")
CJK = re.compile(r"[\u3400-\u9fff]")
TRANSLATOR_NOTE = re.compile(r"（译者注[：:][^）]*）|\(译者注[：:][^)]*\)")
TITLE = re.compile(CUES["modern_title"], re.I)
SURNAME = re.compile(r"[ \t]+([A-Z][A-Za-z'’\-]+)\b")

# Reference numbers may be typeset with either punctuation or Chinese units.
NUMERAL = r"[零〇一二两三四五六七八九十百千万亿\d]+"
REFERENCE = re.compile(rf"(?<![零〇一二两三四五六七八九十百千万亿\d])({NUMERAL})\s*(?:[:：]|章|篇)\s*第?({NUMERAL})"
                       rf"(?:\s*[-–—至]\s*第?({NUMERAL}))?节?")
DIGITS = {ch: str(i) for i, ch in enumerate("零一二三四五六七八九")}
DIGITS.update({"〇": "0", "两": "2"})
UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000, "亿": 100000000}


def _value(token):
    total = group = 0
    digits = ""
    for char in token:
        if char not in UNITS:
            digits += DIGITS.get(char, char)
            continue
        unit = UNITS[char]
        if unit >= 10000:
            total += (group + int(digits or "0")) * unit
            group = 0
        else:
            group += int(digits or "1") * unit
        digits = ""
    return total + group + int(digits or "0")


@lru_cache(maxsize=1)
def _numbered_books():
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
        titles = [re.escape(name).replace(r"\ ", r"\s+") for name, in db.execute(
            "SELECT name FROM books WHERE edition='engwebp' AND name GLOB '[1-3] *'")]
    return re.compile(r"\b(?:" + "|".join(titles) + r")\b", re.I)


def _numbers_differ(en, zh):
    def refs(text):
        return [tuple(_value(part) for part in match.groups() if part)
                for match in REFERENCE.finditer(text)]

    if refs(en) != refs(zh):
        return True
    # Strip only attested numbered book titles. Retain the actual chapter.
    en = _numbered_books().sub(" ", en)
    en = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", REFERENCE.sub("", en))
    zh = re.sub(r"(?<=\d)[,，](?=\d{3}(?!\d))", "", REFERENCE.sub("", zh))
    numbers = Counter(int(n) for n in re.findall(r"(?<!\w)\d+(?=(?:st|nd|rd|th)?\b)", en, re.I))
    # Chinese numeral characters can be lexical, e.g. 一切, so do not demand
    # equality of all targets with source digits. English one/two may be 1/2.
    translated = Counter(_value(n) for n in re.findall(NUMERAL, zh))
    return bool(numbers - translated)


def _body(text):
    """Retain quotations, citations and URLs for integrity checks."""
    blocks = []
    if not text.strip():
        return blocks
    for block in paragraphs(text.replace("\r\n", "\n").replace("\r", "\n")):
        if block.startswith(("原文修正说明", "译者待核实问题", "译者注：")):
            break
        body = []
        for line in block.splitlines():
            line = line.strip()
            if (line.startswith(("#", "Date:", "日期：", "日期:")) or check_terms.CHAPTER.match(line)
                    or check_terms.DATE.fullmatch(line) or re.fullmatch(r"[-—]+.*[-—]+", line)):
                continue
            body.append(line)
        if body or not block.strip():
            blocks.append("\n".join(body).strip())
    return blocks


def _unbalanced(zh):
    pairs = dict(zip("（(【[「『“‘《", "）)】]」』”’》"))
    stack = []
    for char in zh:
        if char in pairs:
            stack.append(pairs[char])
        elif char in pairs.values() and (not stack or stack.pop() != char):
            return True
    return bool(stack)


def _register_rules(profile, extra):
    patterns = {}
    for code, default in RULES["register"].items():
        additional = extra.get(code, ())
        if isinstance(additional, str):
            additional = [additional]
        options = [default, *additional]
        if code == "MODERN_SLANG_OR_CORP":
            options.extend(map(re.escape, profile["qa_extra_forbidden_terms"]))
        patterns[code] = re.compile("|".join(f"(?:{part})" for part in options))
    return patterns


class _Report:
    def __init__(self, profile, aligned):
        self.profile = profile
        self.aligned = aligned
        self.findings = []

    def add(self, p, code, severity, category, source, target, message, **details):
        checks = self.profile["qa_enabled_checks"]
        if "*" in checks or code in checks:
            self.findings.append(dict(paragraph=p, code=code, severity=severity, mqm_category=category,
                                      source_span=source[:200], target_span=target[:200],
                                      message=message, **details))

    def result(self):
        counts = Counter(f["severity"] for f in self.findings)
        major = Counter(f["paragraph"] for f in self.findings if f["severity"] == "major")
        escalate = {f["paragraph"] for f in self.findings
                    if f["severity"] == "critical" or f["code"] == "MODEL_UNCERTAINTY_FLAG"
                    or major[f["paragraph"]] >= 2}
        for finding in self.findings:
            finding["auto_escalate"] = finding["paragraph"] in escalate
        summary = {level: counts[level] for level in ("critical", "major", "minor")}
        summary["escalate_paragraphs"] = sorted(escalate)
        return dict(schema_version="qa-gate-v1", profile=self.profile["profile_id"], aligned=self.aligned,
                    summary=summary, findings=sorted(self.findings, key=lambda f: f["paragraph"]))


def _target_checks(report, p, zh, register, whitelist):
    if not zh or LEAK.search(zh):
        report.add(p, "EMPTY_OR_LEAKED_PLACEHOLDER", "critical", "Accuracy/Omission", "", zh,
                   "译文为空或含未还原的占位符。")
    for flag in FLAG.finditer(zh):
        reason = flag[1].strip()
        report.add(p, "MODEL_UNCERTAINTY_FLAG", "major", "Other/Uncertainty", "", flag[0],
                   f"模型请求复核：{reason}", reason=reason)
    text = WEB_LITERAL.sub(lambda m: m[0][len(literal_value(m[0])):], FLAG.sub("", zh))
    if _unbalanced(re.sub(r"(?<=[a-zA-Z])’(?=[a-zA-Z])", "'", text)):
        report.add(p, "UNBALANCED_PUNCTUATION", "minor", "Fluency/Punctuation", "", text,
                   "括号或引号未成对闭合。")
    residual = whitelist.sub(" ", text)
    for match in ENGLISH.finditer(residual):
        report.add(p, "UNTRANSLATED_ENGLISH", "major", "Accuracy/Untranslated", "", match[0],
                   "中文段中残留连续英文。")
    for term in report.profile["qa_exempt_terms"]:
        text = text.replace(term, " ")
    for code, pattern in register.items():
        match = pattern.search(text)
        if match:
            severity = "minor" if code == "CALQUE_PHRASING" else "major"
            report.add(p, code, severity, "Style/Register", "", match[0], f"请核对语域「{match[0]}」。")


def _literals(text):
    for raw in WEB_LITERAL.findall(text):
        yield literal_value(raw)


def structure_findings(original, translated):
    """Check the two non-body block streams before pairing any paragraphs."""
    from .segmenter import parse_references

    def signature(block):
        if block.kind == "heading":
            return bool(block.text.strip("# \t\n—-"))
        return parse_references(block.text)

    findings = []
    for kind in ("heading", "citation"):
        left, right = ([s for s in seq if s.kind == kind] for seq in (original, translated))
        for i in range(max(len(left), len(right))):
            a = left[i] if i < len(left) else None
            b = right[i] if i < len(right) else None
            if a and b and (key := signature(a)) and key == signature(b):
                continue
            findings.append(dict(code="STRUCTURE_MISMATCH", severity="critical", paragraph=None,
                                 seg_no=(a or b).seg_no, mqm_category="Accuracy/Structure",
                                 source_span=a.text[:200] if a else "", target_span=b.text[:200] if b else "",
                                 message=f"第 {i+1} 个 {kind} 块缺失、多出、为空或出处不符。",
                                 auto_escalate=True))
    return findings


_ED = RULES["editorial"]
_MARKER = re.compile(r"\[([^\[\]\n]+)\]|〔([^〔〕\n]+)〕|［([^［］\n]+)］|<([^<>\n]+)>|†([^†\n]+)†")
_HTML = re.compile(rf"</?{_ED['html']}(?:\s+[^<>]*)?/?>|<([\w:-]+)\b[^<>]*>(?=[\s\S]*?</\1>)", re.I)
_FOOT = re.compile(rf"\[{_ED['footnote']}\]")
_LINK = re.compile(r"\[([^\]\n]*)\]\([^()\n]*\)")


def _markers(text):
    text = _LINK.sub(r"\1", _HTML.sub("", FLAG.sub("", text)))
    clause = offset = 0
    for match in _MARKER.finditer(text):
        inner = match[match.lastindex].strip()
        kind = ("addition", "addition", "addition", "conjecture", "crux")[match.lastindex - 1]
        if not inner or (kind == "addition" and re.fullmatch(_ED["footnote"], inner)):
            continue
        if kind == "conjecture" and (inner.startswith("/") or re.fullmatch(
                r"[\d\s.,+\-*/=]+|[A-Za-z]", inner) or re.search(r"\w\s*=\s*['\"]", inner)):
            continue
        if kind == "addition" and re.fullmatch(_ED["lacuna"], inner, re.I):
            kind = "lacuna"
        clause += len(re.findall(r"[.!?;。！？；]+", text[offset:match.start()]))
        offset = match.end()
        # Allow translation and word reordering within a sentence, retaining
        # marker order and numeric anchors inside each marked span.
        yield clause, kind, tuple(re.findall(r"\d+", inner))


def _reference_data(text):
    from .segmenter import _parser, references
    refs = list(references(text, _parser(None)))
    for start, end in sorted({(r.start, r.end) for r in refs}, reverse=True):
        text = text[:start] + " " + text[end:]
    return [(r.code, r.ch, r.lo, r.hi) for r in refs], text


def _foreign(text):
    from .segmenter import _EDITION_CODE
    text = re.sub(rf"\b{_EDITION_CODE}\b", " ", _FOOT.sub("", REFERENCE.sub("", text)), flags=re.I)
    return " ".join(re.findall(WORD, text.casefold().replace("’", "'")))


def _source_checks(report, p, en, zh, names, role):
    for missing in Counter(_literals(en)) - Counter(_literals(zh)):
        report.add(p, "LITERAL_LOST", "critical", "Accuracy/Omission", missing, zh, "网址或邮箱未原样保留。")
    en = WEB_LITERAL.sub("", en)
    zh = WEB_LITERAL.sub("", FLAG.sub("", zh))
    source_refs, plain_en = _reference_data(en)
    target_refs, plain_zh = _reference_data(zh)
    if [r[0] for r in source_refs] != [r[0] for r in target_refs]:
        report.add(p, "SCRIPTURE_BOOK_MISMATCH", "critical", "Accuracy/Mistranslation", en, zh,
                   "经卷身份或引用顺序与原文不符。")
    if list(_markers(en)) != list(_markers(zh)):
        report.add(p, "EDITORIAL_MARKER_LOST", "critical", "Accuracy/Omission", en, zh,
                   "请核对校勘符号的类型、位置和所包数字。")
    permitted = RULES["short_foreign"].get(report.profile["profile_id"], {}).get(role, ())
    phrase = _foreign(plain_en)
    if (phrase and not CJK.search(plain_zh) and phrase == _foreign(plain_zh)
            and phrase not in {item.casefold() for item in permitted}):
        report.add(p, "UNTRANSLATED_ENGLISH", "critical", "Accuracy/Untranslated", en, zh,
                   "译段仍为英文原文。")
    if ([r[1:] for r in source_refs] != [r[1:] for r in target_refs]
            or _numbers_differ(plain_en, plain_zh)):
        report.add(p, "NUMBER_OR_REF_MISMATCH", "major", "Accuracy/Mistranslation", en, zh,
                   "数字或经文章节目与原文不符。")
    words = len(re.findall(WORD, en))
    chars = len(CJK.findall(TRANSLATOR_NOTE.sub("", zh)))
    if words >= 20 and chars / words < report.profile["length_ratio_min"]:
        report.add(p, "UNDER_TRANSLATION", "major", "Accuracy/Omission", en, zh,
                   f"原文 {words} 词，译文仅 {chars} 字，请核对漏译。")
    if words >= 15 and chars / words > report.profile["length_ratio_max"]:
        report.add(p, "OVER_TRANSLATION", "minor", "Accuracy/Addition", en, zh,
                   f"原文 {words} 词，译文 {chars} 字，请核对扩写或擅补经文。")
    if re.search(CUES["negative_en"], en, re.I) and not re.search(CUES["negative_zh"], zh):
        report.add(p, "NEGATION_DROPPED", "critical", "Accuracy/Omission", en, zh, "请核对否定是否丢失。")
    if re.search(CUES["question_en"], en, re.I) and not re.search(CUES["question_zh"], zh):
        report.add(p, "QUESTION_DROPPED", "major", "Accuracy/Omission", en, zh, "请核对疑问语气是否丢失。")

    # Do not turn the book name in an attribution into a personal name.
    patterns, biblical = names
    for pattern, preferred, person in patterns:
        if preferred in zh:
            continue
        # An unrelated modern namesake must not hide a biblical mention later in the paragraph.
        match = None
        for match in pattern.finditer(en):
            modern = person and possible_namesake(en, match.start(), match.end(), biblical)
            if not modern:
                break
        if match is None:
            continue
        severity = "minor" if modern or len(preferred) == 1 else "critical"
        note = "疑似现代同名者，仅当确指圣经人物时采用核定译名" if modern else "未找到核定译名"
        report.add(p, "PROPER_NAME_MISSING", severity, "Terminology/Inconsistent", match[0], zh,
                   f"{note}「{preferred}」。")
    for echo in RULES["echo"]:
        match = re.search(echo["source"], en, re.I)
        if match and echo["preferred"] not in zh:
            report.add(p, "IDIOM_MISMATCH", "major", "Terminology/Inconsistent", match[0], zh,
                       f"请核对已评定的「{echo['preferred']}」。")


def possible_namesake(text, start, end, biblical):
    surname = SURNAME.match(text, end)
    return bool(TITLE.search(text, 0, start) or
                (surname and surname[1].casefold() not in biblical))


def _name_patterns(db, locked_terms):
    terms = {en: (zh, kind) for en, zh, kind in db.execute(
        "SELECT en,zh,kind FROM terms WHERE kind IN ('人名','地名','称号') ORDER BY en")}
    biblical = {name.casefold() for name in (*terms, *CUES["surname_exclusions"])}
    locked = dict(locked_terms)
    terms.update((en, (zh, "locked")) for en, zh in locked.items())
    patterns = []
    for en, (zh, kind) in terms.items():
        if not en.strip() or not zh.strip():
            raise ValueError("锁定词及其译名不能为空")
        # Keep lower-case common nouns like mark and job out of the canon.
        variants = re.escape(en) + "|" + re.escape(en.upper())
        pattern = rf"\b(?:{variants})\b(?!\.?\s*\d+\s*[:：])"
        if en not in locked and en in RULES["exclude_after_name"]:
            pattern += f"(?!{RULES['exclude_after_name'][en]})"
        patterns.append((re.compile(pattern, re.I if en in locked else 0), zh,
                         kind == "人名" and " " not in en))
    return patterns, biblical


def _idioms(db, report, pairs, book, source):
    names = dict(db.execute("SELECT code,name FROM books WHERE edition='cmn-cu89s'"))
    # Retain the following attribution when deciding if this is an authorial
    # paragraph. The citation itself still participates in integrity checks.
    body = dict(check_terms.numbered_body("\n\n".join(en for en, _ in pairs)))
    for p, (en, zh) in enumerate(pairs, 1):
        if p not in body:
            continue
        audit = check_terms.audit_terms(WEB_LITERAL.sub("", en), WEB_LITERAL.sub("", FLAG.sub("", zh)), names, db=db)
        if not audit["aligned"]:
            continue
        for hit in audit["findings"]:
            usage = check_terms.usage_hint(hit["term"], book, source, db=db)
            observed = f" 同书用例：{usage}。" if usage else ""
            report.add(p, "IDIOM_MISMATCH", "major", "Terminology/Inconsistent", hit["source"], zh,
                       f"可参「{hit['preferred']}」（{hit['reference']}）。{hit['note']}{observed}")


def run_gate(source: str, draft: str, *, profile: str = "prophetic", book: str = "other",
             db_path: Path | None = None, locked_terms: Sequence[tuple[str, str]] = (),
             extra_qa_patterns: dict | None = None, segment_role: str = "body",
             qe_scorer: Callable[[list[tuple[str, str]]], list[float]] | None = None) -> dict:
    """Return an MQM report. Extra patterns extend register codes with regex(es),
    english_whitelist with literal strings, and qe_threshold with a score in [0, 1].
    Never compare shifted paragraphs when body block counts differ.
    """
    settings = load_profile(profile)
    extra = extra_qa_patterns or {}
    register = _register_rules(settings, extra)
    whitelist = [*CUES["english_whitelist"], *extra.get("english_whitelist", ())]
    exempt = re.compile(r"\b(?:" + "|".join(map(re.escape, whitelist)) + r")\b", re.I | re.ASCII)
    english, chinese = _body(source), _body(draft)
    aligned = len(english) == len(chinese) and bool(english)
    report = _Report(settings, aligned)
    if not aligned:
        report.add(min(len(english), len(chinese)) + 1, "PARAGRAPH_COUNT_MISMATCH", "critical",
                   "Accuracy/Structure", "", "", f"英文 {len(english)} 段，中文 {len(chinese)} 段，须先对齐。")
    for p in range(max(1, len(chinese), len(english))):
        _target_checks(report, p+1, chinese[p] if p < len(chinese) else "", register, exempt)
    if not aligned:
        return report.result()
    pairs = list(zip(english, chinese))
    with closing(sqlite3.connect(Path(db_path or DB).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        names = _name_patterns(db, locked_terms)
        for p, (en, zh) in enumerate(pairs, 1):
            _source_checks(report, p, en, zh, names, segment_role)
        # A stand-alone names database need not include the v1 idiom index.
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='idiom'").fetchone():
            _idioms(db, report, pairs, book, source)
    if qe_scorer is not None:
        threshold = extra.get("qe_threshold", CUES["qe_threshold"])
        if not 0 <= threshold <= 1:
            raise ValueError("qe_threshold 必须介于 0 和 1 之间")
        scores = qe_scorer(pairs)
        for p, ((en, zh), score) in enumerate(zip(pairs, scores, strict=True), 1):
            if not math.isfinite(score):
                raise ValueError("语义评分必须是有限数值")
            if score < threshold:
                report.add(p, "SEMANTIC_DRIFT_SUSPECT", "major", "Accuracy/Mistranslation", en, zh,
                           f"语义相似度 {score:.3f} 低于 {threshold}，请复核。", score=score)
    return report.result()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet_or_en", type=Path)
    parser.add_argument("draft_zh", type=Path)
    parser.add_argument("--profile", default="prophetic")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true", help="有待核项时返回 2")
    args = parser.parse_args()
    try:
        book = "other"
        source = args.packet_or_en.read_text(encoding="utf-8-sig")
        draft = args.draft_zh.read_text(encoding="utf-8-sig")
        if check_terms.STAMP.search(source) or "\n## 待译原文\n" in source:
            book, source = check_terms.read_packet(args.packet_or_en)
            if CJK.search(draft):
                draft = check_terms.select_draft(source, draft)
        report = run_gate(source, draft, book=book, profile=args.profile)
    except (OSError, ValueError, sqlite3.Error, re.error) as error:
        parser.exit(1, f"{error}\n")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"待核 {len(report['findings'])} 项，升格段号 {report['summary']['escalate_paragraphs']}")
        for item in report["findings"]:
            print(f"第 {item['paragraph']} 段 [{item['severity']}] {item['code']} {item['message']}")
    if args.strict and (report["findings"] or not report["aligned"]):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
