"""Recompute canonical bilingual evidence and scoped ancient terminology, offline.

The reviewed TSV admits *pairs*, never an unverified translation. New statistical
candidates go to the review sheet. To accept one, inspect its aligned verses,
add its spelling and classification to the review TSV, and renew the input pin.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile

from kb import DB, ROOT, SOURCES
from kb.wordstudy import STOP, WEAK_CLUES


LEXICON = ROOT / "sources" / "lexicon"
REVIEW = Path(r"D:\AntigravityTemp\translation-kb-v2\canon_names_review_candidates.tsv")
INPUTS = {
    "legacy": (SOURCES / "scripture-terms.txt", "0c34ced7dcc9af9388f43876224d473dbc667806793b441d8e453162aba05801"),
    "apocrypha": (ROOT.parent / "bible/translation/glossary.json",
                   "e495f7b09ab7969d2aa8c5873702ac0b7a4755d333bedfb96149d9359333bf6d"),
    "history-patristics": (ROOT.parent / "bible/translation/history-patristics/glossary.json",
                           "0533e284d62c480834d2bd20bb421252c669f28eafb55c4ea8a7d5625e6fcf47"),
    "christian-text-translations": (ROOT.parent / "christian-text-translations/GLOSSARY.md",
                                    "27cf231dfdf69792bae57a1518c70272ac6aedaf84e1dbee4bdf3dcb330262da"),
    "policy": (LEXICON / "ancient-term-policy.tsv", "3d0b940c5ed5fc568d3211db78a4f3fd4dfc1c676c34ee9f995b91a869496559"),
    "admitted": (LEXICON / "canon-alignment-review.tsv", "8f6f6721b4dd8a673a0286f454a5634401d5ba3a38b13f294cc337f8bea2c378"),
}
BASE = "69a143aa7bc952286ddce635cbfe2f5dc9629370c2948a79ee319f95b890a44b"
CANON_FIELDS = ("entity_id en_canonical en_variants_json zh_cuv zh_alt_json kind first_ref freq "
                "disambig_note source_license refs_json provenance bilingual_count alt_refs_json").split()
ANCIENT_FIELDS = "id profile_scope constraint_level preferred_zh variants_zh triggers note boundary sources".split()
WORD = re.compile(r"\b[A-Za-z]+(?:-[A-Za-z]+)*\b")
JSON_SOURCES = ("apocrypha", "history-patristics")


def checked(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest.lower():
        raise ValueError(f"Input SHA-256 mismatch: {path.name}")
    return data


def dump(values):
    return json.dumps(list(dict.fromkeys(values)), ensure_ascii=False, separators=(",", ":"))


def write_tsv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            writer = csv.writer(out, delimiter="\t", lineterminator="\n")
            writer.writerow(fields)
            writer.writerows(rows)
        except BaseException:
            out.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def json_terms(doc):
    for section, entries in (("terms", doc["terms"]), *doc["context_terms"].items()):
        for key, value in entries.items():
            yield key, value, section


def conflicts(docs):
    groups = []
    for name in JSON_SOURCES:
        values = defaultdict(set)
        for key, value, _ in json_terms(docs[name]):
            values[key].add(value)
        groups.append(values)
    a, b = groups
    return [(key, sorted(a[key]), sorted(b[key])) for key in sorted(a.keys() & b.keys()) if a[key] != b[key]]


def markdown_terms(text):
    for number, line in enumerate(text.splitlines(), 1):
        if not line.startswith("| ") or line.startswith("| 原词 "):
            continue
        term, zh, note = (s.strip() for s in line.strip("|").split("|"))
        for part in term.split("/"):
            key = re.split(r"[（(]", part)[0].strip()
            yield key, zh, f"L{number}", f"{term} → {zh}。{note}"


def ancient(texts, docs):
    policies = {r["trigger"]: r for r in csv.DictReader(io.StringIO(texts["policy"]), delimiter="\t")}
    entries = defaultdict(list)
    variants = defaultdict(list)
    for name, doc in docs.items():
        for key, value, scope in json_terms(doc):
            entries[key].append((name, scope, value, ""))
        for key, alternatives in doc["accepted_variants"].items():
            variants[key].extend(alternatives)
    name = "christian-text-translations"
    for key, value, scope, note in markdown_terms(texts[name]):
        entries[key].append((name, scope, value, note))
    groups = defaultdict(list)
    for key in sorted(entries):
        normalized = tuple(re.findall(r"\w+(?:'\w+)?", key.casefold().replace("’", "'")))
        groups[normalized].append(key)
    rows = []
    for keys in groups.values():
        key = keys[0]
        records = [r for spelling in keys for r in entries[spelling]]
        if len(keys) > 1 and len({r[2] for r in records}) > 1:
            raise ValueError(f"Ambiguous normalized aliases: {keys}")
        policy = policies.get(key, {})
        level = policy.get("level")
        if level == "EXCLUDE":
            continue
        choices, origins, details = [], [], []
        if policy.get("boundary"):
            details.append(policy["boundary"])
        for origin, scope, raw, note in records:
            origins.append(f"ancient-glossary/{origin}")
            details.append(f"{origin}/{scope}={note or raw}")
            if note and policy.get("preferred_zh"):
                continue
            if not policy.get("preferred_zh"):
                value = re.split(r"[（(；，]", raw)[0]
                choices.extend(re.split(r"[、／/]", value))
            else:
                choices.append(raw)
        if policy.get("preferred_zh"):
            choices = [policy["preferred_zh"], *(policy["variants"] or "").split("|"),
                       *(s for s in choices if re.fullmatch("[一-鿿·]+", s))]
        choices.extend(form for spelling in keys for form in variants[spelling])
        choices = list(dict.fromkeys(s for s in choices if s))
        if not choices or any(re.search(r"[（）()；，、／/]", s) for s in choices):
            raise ValueError(f"Unclean glossary term: {key}")
        if policy.get("preferred_zh") and not all(any(s in raw + note for _, _, raw, note in records)
                                                  for s in choices):
            raise ValueError(f"Unsupported editorial choice: {key}")
        if not level:
            level = "HARD_LOCK" if key[0].isupper() and len(choices) == 1 else "CONTEXT_CHOICE"
        ident = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
        rows.append((f"ancient-{ident}", "ancient_lit", level, choices[0], dump(choices[1:]), dump(keys),
                     "依原语、底本及所标作品语境核对。", "；".join(details), dump(origins)))
    return rows


def corpus():
    checked(DB, BASE)
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("""
            SELECT e.code,e.ch,e.first,e.text,coalesce(z.text,'')
            FROM verses e LEFT JOIN verses z
              ON z.edition='cmn-cu89s' AND z.code=e.code AND z.ch=e.ch
                AND z.first=e.first
            WHERE e.edition='engwebp' AND e.text<>'' ORDER BY e.rowid
        """).fetchall()
    if len(rows) != 31098 or len({r[0] for r in rows}) != 66:
        raise ValueError("Incomplete WEB corpus")
    return [(f"{code}.{ch}.{v}", en, zh) for code, ch, v, en, zh in rows]


def candidates(rows):
    positions = defaultdict(list)
    for i, (_, en, _) in enumerate(rows):
        for word in set(WORD.findall(en)):
            positions[word].append(i)
    return positions


def ngrams(zh):
    return {s[i:j] for s in re.findall("[一-鿿]+", zh) for i in range(len(s))
            for j in range(i + 2, min(i + 6, len(s)) + 1)}


def seeds(texts):
    selected = {}
    for line in texts["legacy"].splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        kind, en, zh, code, cv = line.split("|")
        if kind in {"人名", "地名", "称号"}:
            selected[en] = (zh, kind, [], [], "", code + "." + cv.replace(":", "."))
    for row in csv.DictReader(io.StringIO(texts["admitted"]), delimiter="\t"):
        en, zh, kind = row["en"], row["zh"], row["kind"]
        if en in selected and (zh, kind) != selected[en][:2]:
            raise ValueError(f"Conflicting canonical form: {en}")
        selected[en] = (zh, kind, row["aliases"].split("|") if row["aliases"] else [],
                        row["variants"].split("|") if row["variants"] else [],
                        row["boundary"], selected[en][-1] if en in selected else None)
    return selected


def canonical(rows, positions, texts, docs, evidence):
    translations = defaultdict(set)
    for doc in docs.values():
        for en, zh, _ in json_terms(doc):
            translations[en].add(zh)
    result = []
    for en, (zh, kind, aliases, variants, boundary, original) in sorted(seeds(texts).items()):
        indices = positions.get(en, [])
        # Only count explicit Han characters. A single intra-name space can
        # separate two present characters; never synthesize a missing one.
        refs = [rows[i][0] for i in indices if zh in rows[i][2]]
        if not refs or (original and original not in refs):
            raise ValueError(f"Missing bilingual evidence: {en} / {zh}")
        alt_refs = {}
        if variants:
            split_form = re.compile(" ?".join(map(re.escape, zh)))
            for i in indices:
                ref, _, text = rows[i]
                if zh in text:
                    continue
                if split_form.search(text):
                    refs.append(ref)
                    continue
                for variant in variants:
                    if variant in text:
                        alt_refs.setdefault(variant, []).append(ref)
                        break
        support = len(refs) + sum(map(len, alt_refs.values()))
        if original:
            origin = "scripture-terms"
            refs.remove(original)
            refs.insert(0, original)
        elif zh in translations[en]:
            origin = "glossary+parallel"
        elif en in evidence and evidence[en] >= 2 and support >= max(3, 0.50 * len(indices)):
            origin = "reviewed+parallel"
        elif len(refs) >= 2 and variants and boundary:
            origin = "handoff+parallel"
        else:
            raise ValueError(f"Insufficient cross-verse support: {en} / {zh}, {len(refs)}/{len(indices)}")
        ident = hashlib.sha256(en.encode("utf-8")).hexdigest()[:16]
        result.append((f"canon-{ident}", en, dump(aliases), zh, dump(variants), kind,
                       refs[0], len(indices), boundary or "仅同一所指时采用，注意现代同名者。",
                       "engwebp + cmn-cu89s (Public Domain)", dump(refs[:5]), origin, support,
                       json.dumps(alt_refs, ensure_ascii=False, separators=(",", ":"))))
    return result


def alignment(rows, positions, reviewed):
    """Recalculate co-occurrence on the full corpus before using reviewed pairs.

    The highest scoring substring is a proposal only. Even a perfect score
    can reflect a relative, a title or a shared place rather than the name.
    Require explicit spelling review, then independent cross-verse support.
    """
    for en in reviewed:
        if not WORD.fullmatch(en):
            pattern = re.compile(r"\b" + re.escape(en) + r"\b", re.I)
            positions[en] = [i for i, (_, text, _) in enumerate(rows) if pattern.search(text)]
    counts = Counter()
    for _, _, zh in rows:
        counts.update(ngrams(zh))
    evidence, pending = {}, []
    for word, indices in sorted(positions.items()):
        if WORD.fullmatch(word) and (
                not word[0].isupper() or word.lower() in STOP or word.lower() in WEAK_CLUES
                or len(positions.get(word.lower(), ())) >= 0.3 * len(indices)):
            continue
        common = Counter()
        for i in indices:
            common.update(ngrams(rows[i][2]))
        if word in reviewed:
            evidence[word] = common[reviewed[word][0]]
            continue
        # Precision * recall, with longest spelling breaking ties.
        score, _, phrase, support = max(
            ((n*n/(counts[s]*len(indices)), len(s), s, n) for s, n in common.items() if n >= 2),
            default=(0, 0, "", 0))
        reason = "low-frequency" if len(indices) < 3 else "unverified"
        pending.append((word, phrase, len(indices), support, f"{score:.4f}",
                        dump(rows[i][0] for i in indices[:4]), reason))
    return evidence, pending


def extract(directory=LEXICON, review=REVIEW):
    texts = {name: checked(*pair).decode("utf-8-sig") for name, pair in INPUTS.items()}
    docs = {name: json.loads(texts[name]) for name in JSON_SOURCES}
    source = corpus()
    positions = candidates(source)
    evidence, pending = alignment(source, positions, seeds(texts))
    names = canonical(source, positions, texts, docs, evidence)
    terms = ancient(texts, docs)
    write_tsv(directory / "canon-proper-names.tsv", CANON_FIELDS, names)
    write_tsv(directory / "ancient-lit-terms.tsv", ANCIENT_FIELDS, terms)
    write_tsv(review, ["en", "candidate_only", "freq", "support", "score", "sample_refs", "reason"], pending)
    return dict(canon=len(names), provenance=dict(Counter(r[-3] for r in names)), ancient=len(terms),
                pending=len(pending), conflicts=conflicts(docs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=LEXICON)
    parser.add_argument("--review", type=Path, default=REVIEW)
    args = parser.parse_args()
    print(json.dumps(extract(args.out, args.review), ensure_ascii=False))
