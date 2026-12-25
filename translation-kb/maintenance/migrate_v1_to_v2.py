"""Export the pinned v1 catalog into editable, deterministic UTF-8 sources.

Run from translation-kb with python -B -m maintenance.migrate_v1_to_v2.
No v1 table is written. Rerun with --check to detect source drift.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
import csv
import hashlib
import io
import itertools
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile
import tomllib

from kb import DB, ROOT, SOURCES
from kb.book_usage import BOOKS
from kb.grammar import read_pattern_rows
from kb.term_store import all_terms, tokens
from lookup import chapter, normalize
from scripture import ALLUSIONS


V2 = ROOT / "sources"
LEGACY_SHA = "69a143aa7bc952286ddce635cbfe2f5dc9629370c2948a79ee319f95b890a44b"
RULES_SHA = "b97ad4605bf41be36ae789ba4143d694f1ff6dbef311e76bb5fb5fc0d19a43d0"
IDIOMS = "lexicon/bible-idioms.tsv"
DECISIONS = "decisions/editorial-decisions.tsv"
SAMPLES = "decisions/reviewed-exemplars.tsv"
SYNTAX = "syntax-transfer.tsv"
EXAMPLE_FIELDS = "id profile_id tone genre_tags source_en target_zh bad_draft_zh craft_notes approved_by".split()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@contextmanager
def legacy():
    if digest(DB) != LEGACY_SHA:
        raise ValueError("Unexpected legacy database SHA-256")
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        yield db


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def expand(pattern):
    """Expand finite literal alternatives only. Refuse unhandled regex syntax."""
    parts = re.split(r"\(\?:([a-zA-Z |]+)\)", pattern.removeprefix(r"\b").removesuffix(r"\b"))
    if any(not re.fullmatch("[a-zA-Z |]*", p) for p in parts):
        raise ValueError(f"Requires reviewed literal expansion: {pattern}")
    return ["".join(items) for items in itertools.product(*(p.split("|") for p in parts))]


def idioms(db):
    # Preserve the detailed idiom identities used by usage_example. A shared
    # spelling alone is insufficient evidence for merging distinct readings.
    rows = {}
    index = defaultdict(set)
    counts = Counter()

    def add(key, layer, triggers, zh, refs, *, variants=(), cues=(), exclude=(),
            note="", boundary="", level="CONTEXT_CHOICE", optional_articles=False):
        primary = tokens(triggers[0])
        candidates = set(index[primary])
        if optional_articles and primary[:1] == ("the",):
            candidates.update(index[primary[1:]])
        common = [k for k in candidates if set(refs).intersection(rows[k]["refs"])]
        if not common and layer == "word_senses":
            # Secondary triggers can overlap too. Require the same translation,
            # or a nested wording with corroborating evidence. Keep competing
            # contextual readings apart, particularly affirmative vs negative.
            candidates = {k for phrase in triggers for k in index[tokens(phrase)]
                          if rows[k]["category"] == "idiom"}
            for k in candidates:
                other = rows[k]
                preferred = other["preferred_zh"]
                unqualified = not any((*cues, *exclude, *other["cues"], *other["exclude"]))
                if zh == preferred or (unqualified and zh in preferred):
                    common.append(k)
        if layer != "idiom" and len(common) == 1:
            entry = rows[common[0]]
            counts[layer + "_merged"] += 1
            if boundary and zh != entry["preferred_zh"]:
                boundary = f"{refs[0]}「{zh}」{boundary}"
        else:
            if key in rows:
                raise ValueError(f"Duplicate source identity {key}")
            entry = rows[key] = dict(id=key, profile_scope="all", category=layer,
                                     constraint_level=level, preferred_zh=zh, variants_zh=[],
                                     triggers=[], refs=[], cues=[], exclude=[], note="", boundary="", sources=[])
        counts[layer] += 1
        entry["sources"].append(layer + ":" + key)
        for field, data in (("triggers", triggers), ("refs", refs), ("cues", cues),
                            ("exclude", exclude), ("variants_zh", [zh, *variants])):
            for item in data:
                if field == "variants_zh" and item == entry["preferred_zh"]:
                    continue
                if item and item not in entry[field]:
                    entry[field].append(item)
        for field, value in (("note", note), ("boundary", boundary)):
            if value and value != entry[field]:
                entry[field] = " ".join(filter(None, [entry[field], value]))
        for phrase in triggers:
            index[tokens(phrase)].add(entry["id"])

    for term in all_terms(db):
        add(term.id, "idiom", term.triggers, term.preferred, term.refs, variants=term.variants,
            cues=term.cues, exclude=term.exclude, note=term.note)
    for row in db.execute("SELECT rowid,* FROM word_senses ORDER BY rowid"):
        n, code, ch, v, en, zh, forms, cues, exclusions, usage = row
        ref = f"{code}.{ch}.{v}"
        add(f"sense-{n:03}", "word_senses", [en, *forms.split(";")], zh, [ref],
            cues=cues.split(";"), exclude=exclusions.split(";"), boundary=usage)
    for n, en, zh, code, ch, v in db.execute(
            "SELECT rowid,en,zh,code,ch,v FROM terms WHERE kind='搭配' ORDER BY rowid"):
        add(f"phrase-{n:03}", "terms", [en], zh, [f"{code}.{ch}.{v}"],
            optional_articles=True, level="SOFT_HINT")
    books = dict(db.execute("SELECT name,code FROM books WHERE edition='cmn-cu89s'"))
    for n, (pattern, ref, zh, boundary) in enumerate(ALLUSIONS, 1):
        book, numbers = ref.rsplit(" ", 1)
        add(f"allusion-{n:03}", "allusion", expand(pattern), zh,
            [books[book] + "." + numbers.replace(":", ".")], boundary=boundary, level="SOFT_HINT")
    qa = tomllib.loads((ROOT / "config/qa_patterns.toml").read_text(encoding="utf-8"))
    for n, echo in enumerate(qa["echo"], 1):
        add(f"echo-{n:03}", "echo_guard", expand(echo["source"]), echo["preferred"], [],
            note="经评阅的并列译法。", level="HARD_LOCK")
    counts["entries"] = len(rows)
    return list(rows.values()), dict(counts)


def decisions(db):
    # The legacy rules SQL is an input artifact, never executed here.
    if digest(SOURCES / "rules.sql") != RULES_SHA:
        raise ValueError("Unexpected rules.sql SHA-256")
    rules, examples, texts = [], [], {}
    for n, book, label, pattern, advice, scope, origin in db.execute("SELECT * FROM rules ORDER BY id"):
        sample = re.fullmatch(r"第(\d+)篇第(\d+)段", label)
        if sample:
            if book not in texts:
                texts[book] = (ROOT.parent / (BOOKS[book] + ".txt")).read_text(encoding="utf-8-sig")
            number, position = map(int, sample.groups())
            original = chapter(texts[book], number).split("\n\n")[position].strip()
            if not re.fullmatch(pattern, normalize(original)):
                raise ValueError(f"Unverified exemplar {label}")
            examples.append(dict(zip(EXAMPLE_FIELDS, (
                f"review-{book}-{number:03}-{position}", "prophetic", "评阅样板", f"{book}|{label}",
                original, advice, "", scope, origin), strict=True)))
            continue
        # A citation to multiple chapters documents a book-wide comparison.
        # A single reviewed chapter must not silently leak to the whole book.
        chapter_ref = ""
        if book == "all":
            kind = "global"
        else:
            numbered = re.search(r"第(\d+)篇", origin)
            reviewed = re.search(rf"\b{re.escape(book)}\s+(\d+)(?![\d、])", origin, re.I)
            if numbered or reviewed:
                chapter_ref = (numbered or reviewed)[1].zfill(3)
            kind = "chapter" if chapter_ref else "book"
        rules.append(dict(id=f"rule-{n:03}", scope_type=kind, book_id="" if book == "all" else book,
                          chapter_ref=chapter_ref, pattern_en=pattern, locked_zh=advice,
                          rationale=scope, counter_example="", status="verified", label=label,
                          origin=origin, profile_scope="all" if book == "all" else "prophetic"))
    return rules, examples


def syntax(db):
    raw = read_pattern_rows()
    if raw != list(db.execute("SELECT name,layer,expression,question,boundary FROM syntax_patterns ORDER BY position")):
        raise ValueError("Syntax source differs from the pinned database")
    return [dict(id=i, profile_scope="all", layer=layer, name=name, regex_en=regex,
                 transfer_principle=question, example_bad="", example_good="", severity="minor", boundary=boundary)
            for i, (name, layer, regex, question, boundary) in enumerate(raw, 1)]


def render(rows):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: encode(v) if isinstance(v, list) else v for k, v in row.items()})
    return buf.getvalue().encode("utf-8")


def migrate(sources=V2, *, check=False):
    with legacy() as db:
        terms, counts = idioms(db)
        rules, samples = decisions(db)
        patterns = syntax(db)
    counts.update(decisions=len(rules), exemplars=len(samples), syntax=len(patterns))
    for name, rows in ((IDIOMS, terms), (DECISIONS, rules), (SAMPLES, samples), (SYNTAX, patterns)):
        data = render(rows)
        path = Path(sources) / name
        if check:
            if path.read_bytes() != data:
                raise ValueError(f"Export differs from v1: {path}")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, prefix=".migration-", delete=False) as out:
            temp = Path(out.name)
            try:
                out.write(data)
                out.close()
                os.replace(temp, path)
            finally:
                out.close()
                temp.unlink(missing_ok=True)
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=V2)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    print(encode(migrate(args.sources, check=args.check)))
