"""Compile v2 sources into an independent SQLite database, or compare every row."""
import argparse
from contextlib import closing
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile
import tomllib

from kb import DB, ROOT, SOURCES
from kb.config import CONFIG, list_profiles, load_profile
from kb.term_store import split_ref, tokens
from .migrate_v1_to_v2 import (V2, LEGACY_SHA, IDIOMS, DECISIONS, SAMPLES, SYNTAX,
                               EXAMPLE_FIELDS, digest, encode, legacy)


TARGET = ROOT / "data/knowledge-rules.sqlite3"
ANCIENT = "lexicon/ancient-lit-terms.tsv"
SEEDS = "exemplars/seed-exemplars.tsv"
DECISION_FIELDS = ("id scope_type book_id chapter_ref pattern_en locked_zh rationale counter_example "
                   "status label origin profile_scope").split()
SYNTAX_FIELDS = ("id profile_scope layer name regex_en transfer_principle example_bad example_good severity "
                 "boundary").split()
SCHEMA = (
    """CREATE TABLE profiles(profile_id TEXT PRIMARY KEY, name TEXT, genre TEXT, guide_path TEXT,
        ot_weight REAL, nt_weight REAL, cuv_density REAL, allow_typo_fix INTEGER,
        high_risk_threshold INTEGER, config_json TEXT)""",
    """CREATE TABLE lexicon_entry(id TEXT PRIMARY KEY, profile_scope TEXT, category TEXT,
        constraint_level TEXT CHECK(constraint_level IN ('HARD_LOCK','CONTEXT_CHOICE','SOFT_HINT')),
        preferred_zh TEXT, variants_json TEXT, note TEXT, boundary TEXT, evidence_grade TEXT,
        status TEXT, version TEXT, updated_at TEXT, sources_json TEXT)""",
    """CREATE TABLE lexicon_trigger(entry_id TEXT REFERENCES lexicon_entry(id), pos INTEGER,
        phrase TEXT, norm_phrase TEXT, case_sensitive INTEGER, PRIMARY KEY(entry_id,pos),
        UNIQUE(entry_id,norm_phrase,case_sensitive)) WITHOUT ROWID""",
    """CREATE TABLE lexicon_trigger_token(entry_id TEXT, pos INTEGER, token_pos INTEGER, token TEXT,
        PRIMARY KEY(entry_id,pos,token_pos),
        FOREIGN KEY(entry_id,pos) REFERENCES lexicon_trigger(entry_id,pos)) WITHOUT ROWID""",
    "CREATE INDEX token_lookup ON lexicon_trigger_token(token,token_pos)",
    """CREATE TABLE lexicon_context(entry_id TEXT REFERENCES lexicon_entry(id),
        kind TEXT CHECK(kind IN ('cue','exclude')), phrase TEXT, window_mode TEXT,
        PRIMARY KEY(entry_id,kind,phrase,window_mode)) WITHOUT ROWID""",
    """CREATE TABLE lexicon_ref(entry_id TEXT REFERENCES lexicon_entry(id),
        ref_type TEXT CHECK(ref_type IN ('scripture','glossary','decision')), ref_key TEXT,
        PRIMARY KEY(entry_id,ref_type,ref_key)) WITHOUT ROWID""",
    """CREATE TABLE syntax_transfer_rules(id INTEGER PRIMARY KEY, profile_scope TEXT, layer TEXT,
        name TEXT UNIQUE, regex_en TEXT, transfer_principle TEXT, example_bad TEXT, example_good TEXT,
        severity TEXT, boundary TEXT)""",
    """CREATE TABLE qa_patterns(id INTEGER PRIMARY KEY, profile_scope TEXT, category TEXT,
        regex_zh TEXT, mqm_code TEXT UNIQUE, severity TEXT, suggestion TEXT)""",
    """CREATE TABLE style_exemplars(id TEXT PRIMARY KEY, profile_id TEXT REFERENCES profiles(profile_id),
        tone TEXT, genre_tags TEXT, source_en TEXT, target_zh TEXT, bad_draft_zh TEXT,
        craft_notes TEXT, approved_by TEXT)""",
    """CREATE TABLE editorial_decisions(id TEXT PRIMARY KEY,
        scope_type TEXT CHECK(scope_type IN ('chapter','book','profile','global')), book_id TEXT,
        chapter_ref TEXT, pattern_en TEXT, locked_zh TEXT, rationale TEXT, counter_example TEXT,
        status TEXT, label TEXT, origin TEXT, profile_scope TEXT)""",
    """CREATE TABLE usage_stats(book_id TEXT, entry_id TEXT REFERENCES lexicon_entry(id),
        form_zh TEXT, count_paragraphs INTEGER, first_ref TEXT, updated_at TEXT,
        PRIMARY KEY(book_id,entry_id,form_zh)) WITHOUT ROWID""",
    """CREATE TABLE translation_memory(tm_id TEXT PRIMARY KEY, profile_id TEXT REFERENCES profiles(profile_id),
        book_id TEXT, source_hash TEXT, source_en TEXT, target_zh TEXT, quote_type TEXT,
        verified_by TEXT, created_at TEXT)""",
    "CREATE TABLE kb_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL) WITHOUT ROWID",
)
QA = {"ARCHAIC_REGISTER": ("anti_archaic", "major"), "CALQUE_PHRASING": ("anti_calque", "minor"),
      "MODERN_SLANG_OR_CORP": ("anti_slang", "major")}


def sources_hashes(sources):
    paths = {f"sources/{p}": sources / p for p in (ANCIENT, IDIOMS, SEEDS, SAMPLES, DECISIONS, SYNTAX)}
    for name in ["core-constitution", *(f"{profile.replace('_', '-')}-addon" for profile in list_profiles())]:
        filename = f"guides/{name}.md"
        paths[f"sources/{filename}"] = sources / filename
    for path in [CONFIG / "book_aliases_zh.tsv", CONFIG / "qa_patterns.toml", *sorted((CONFIG / "profiles").glob("*.toml")),
                 SOURCES / "rules.sql", SOURCES / "syntax-patterns.txt"]:
        paths[path.relative_to(ROOT).as_posix()] = path
    return {"sha256:" + key: digest(path) for key, path in paths.items()}


def read_rows(path, required):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t", strict=True)
        fields = reader.fieldnames or []
        if len(set(fields)) != len(fields) or not set(required) <= set(fields):
            raise ValueError(f"Invalid TSV header: {path}")
        count = 0
        for count, row in enumerate(reader, 1):
            if None in row or any(v is None or "\x00" in v for v in row.values()):
                raise ValueError(f"Malformed row: {path}:{reader.line_num}")
            yield row
        if not count:
            raise ValueError(f"Empty TSV: {path}")


def strings(row, key):
    result = json.loads(row[key])
    if (not isinstance(result, list) or not all(isinstance(s, str) and s.strip() for s in result)
            or len(set(result)) != len(result)):
        raise ValueError(f"Invalid {row['id']}.{key}")
    return result


def normalized(phrase):
    return " ".join(re.findall(r"[^\W_]+(?:'[^\W_]+)?", phrase.casefold().replace("’", "'")))


def compact(text):
    return re.sub(r"[\s\[\]]", "", text)


def verify_verses(old, row, refs, variants, triggers):
    """Require CUV attestation in every cited verse and WEB trigger across the references.

    Reviewed authorial allusions are deliberate departures from the literal WEB.
    """
    if not refs:
        raise ValueError(f"Missing scripture evidence: {row['id']}")
    found = False
    for ref in refs:
        code, chapter, verse = split_ref(ref)
        pair = dict(old.execute("""SELECT edition,text FROM verses
                                 WHERE edition IN ('engwebp','cmn-cu89s') AND code=? AND ch=?
                                 AND first<=? AND last>=?""", (code, chapter, verse, verse)))
        zh = compact(pair.get("cmn-cu89s") or "")
        en = tokens(pair.get("engwebp") or "")
        if not en or not any(compact(form) and compact(form) in zh for form in [row["preferred_zh"], *variants]):
            raise ValueError(f"Missing bilingual attestation: {row['id']} {ref}")
        sentence = " " + " ".join(en) + " "
        found |= any(" " + " ".join(tokens(form)) + " " in sentence for form in triggers)
    if not found and row["category"] != "allusion":
        raise ValueError(f"No attested WEB trigger: {row['id']}")


def compile_lexicon(db, old, sources):
    common = "id profile_scope constraint_level preferred_zh variants_zh triggers note boundary sources".split()
    seen = {}
    for filename, ancient in ((IDIOMS, False), (ANCIENT, True)):
        fields = common if ancient else common + ["category", "refs", "cues", "exclude"]
        for row in read_rows(sources / filename, fields):
            key, zh, level = row["id"], row["preferred_zh"], row["constraint_level"]
            profile = row["profile_scope"]
            if not key.strip() or not zh.strip() or profile != ("ancient_lit" if ancient else "all"):
                raise ValueError(f"Invalid scope or blank entry: {key}")
            variants, triggers, provenance = (strings(row, k) for k in ("variants_zh", "triggers", "sources"))
            if not triggers or not provenance or zh in variants:
                raise ValueError(f"Invalid vocabulary: {key}")
            category = "ancient_lit" if ancient else row["category"]
            if ancient:
                refs, kind = provenance, "glossary"
            elif category == "echo_guard":
                refs, kind = provenance, "decision"
            else:
                refs, kind = strings(row, "refs"), "scripture"
                verify_verses(old, row, refs, variants, triggers)
            status = "locked" if level == "HARD_LOCK" else "verified"
            db.execute("INSERT INTO lexicon_entry VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (key, profile, category, level, zh, encode(variants), row["note"], row["boundary"],
                        kind, status, "v2.0", None, encode(provenance)))
            db.executemany("INSERT INTO lexicon_ref VALUES (?,?,?)", [(key, kind, ref) for ref in refs])
            conditions = []
            for field, mode in (("cues", "cue"), ("exclude", "exclude")):
                for text in strings(row, field) if not ancient else ():
                    conditions.append((mode, text.removeprefix("~"),
                                       "adjacent" if text.startswith("~") else "clause"))
            db.executemany("INSERT INTO lexicon_context VALUES (?,?,?,?)", [(key, *c) for c in conditions])
            emitted = set()
            for phrase in triggers:
                sensitive = bool(re.search(r"\b(?:My|Me|Your|His|LORD)\b", phrase)
                                 or (ancient and phrase[0].isupper()))
                norm = normalized(phrase)
                if not norm:
                    raise ValueError(f"Empty normalized trigger for {key}")
                if (norm, sensitive) in emitted:
                    continue  # equivalent punctuation variants remain available in TSV
                identity = (profile, norm, sensitive, tuple(sorted(conditions)))
                if identity in seen:
                    raise ValueError(f"Conflicting trigger {phrase}: {seen[identity]} and {key}")
                seen[identity] = key
                pos = len(emitted)
                emitted.add((norm, sensitive))
                db.execute("INSERT INTO lexicon_trigger VALUES (?,?,?,?,?)", (key, pos, phrase, norm, sensitive))
                db.executemany("INSERT INTO lexicon_trigger_token VALUES (?,?,?,?)",
                               [(key, pos, n, token) for n, token in enumerate(norm.split())])


def compile_editorial(db, sources):
    for name in list_profiles():
        p = load_profile(name)
        guide = f"sources/guides/{name.replace('_', '-')}-addon.md"
        db.execute("INSERT INTO profiles VALUES (?,?,?,?,?,?,?,?,?,?)", (
            name, p["display_name"], p["genre"], guide, p["ot_weight"], p["nt_weight"], p["cuv_density"],
            p["allow_typo_fix"], p["high_risk_threshold"], encode(p)))
    qa = tomllib.loads((CONFIG / "qa_patterns.toml").read_text(encoding="utf-8"))
    if qa["register"].keys() != QA.keys():
        raise ValueError("Unexpected QA register categories")
    for i, (code, pattern) in enumerate(qa["register"].items(), 1):
        category, severity = QA[code]
        re.compile(pattern)
        db.execute("INSERT INTO qa_patterns VALUES (?,?,?,?,?,?,?)",
                   (i, "all", category, pattern, code, severity, "结合体裁与原文核对语域。"))
    db.execute("INSERT INTO kb_meta VALUES ('qa_config_json',?)", (encode(qa),))
    for row in read_rows(sources / SYNTAX, SYNTAX_FIELDS):
        re.compile(row["regex_en"], re.I)
        db.execute("INSERT INTO syntax_transfer_rules VALUES (?,?,?,?,?,?,?,?,?,?)",
                   [row[k] for k in SYNTAX_FIELDS])
    for filename in (SEEDS, SAMPLES):
        for row in read_rows(sources / filename, EXAMPLE_FIELDS):
            if not all(row[k].strip() for k in ("source_en", "target_zh", "approved_by")):
                raise ValueError(f"Incomplete exemplar: {row['id']}")
            db.execute("INSERT INTO style_exemplars VALUES (?,?,?,?,?,?,?,?,?)", [row[k] for k in EXAMPLE_FIELDS])
    for row in read_rows(sources / DECISIONS, DECISION_FIELDS):
        re.compile(row["pattern_en"], re.I)
        scope = row["scope_type"]
        if ((scope == "chapter") != bool(row["chapter_ref"])
                or (scope in ("book", "chapter")) != bool(row["book_id"])
                or row["profile_scope"] not in ["all", *list_profiles()]):
            raise ValueError(f"Inconsistent scope: {row['id']}")
        db.execute("INSERT INTO editorial_decisions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                   [row[k] for k in DECISION_FIELDS])


def compile_usage(db, old):
    groups = old.execute("""SELECT book,term_id,form,count(*),min(printf('%03d.%04d',chapter,paragraph))
                            FROM usage_example GROUP BY book,term_id,form ORDER BY book,term_id,form""")
    db.executemany("INSERT INTO usage_stats VALUES (?,?,?,?,?,NULL)", groups)


def validate(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Knowledge database integrity failure")


def tables(db):
    return [name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]


def ordered_rows(db, table):
    columns = list(db.execute(f'PRAGMA table_info("{table}")'))
    order = ",".join(str(i + 1) for i in range(len(columns)))
    return db.execute(f'SELECT * FROM "{table}" ORDER BY {order}')


def compile_into(db, sources):
    hashes = sources_hashes(sources)
    db.execute("PRAGMA foreign_keys=ON")
    with legacy() as old, db:
        db.execute("BEGIN IMMEDIATE")
        for statement in SCHEMA:
            db.execute(statement)
        compile_editorial(db, sources)
        compile_lexicon(db, old, sources)
        compile_usage(db, old)
        if hashes != sources_hashes(sources):
            raise ValueError("Inputs changed during compilation")
        db.executemany("INSERT INTO kb_meta VALUES (?,?)", sorted(hashes.items()))
        db.execute("INSERT INTO kb_meta VALUES ('schema_version','v2.0')")
        db.execute("INSERT INTO kb_meta VALUES ('sha256:bible-style.sqlite3',?)", (LEGACY_SHA,))
        signature = hashlib.sha256()
        counts = {}
        for name in tables(db):
            signature.update(encode(name).encode("utf-8"))
            for row in ordered_rows(db, name):
                signature.update(encode(row).encode("utf-8"))
        db.execute("INSERT INTO kb_meta VALUES ('build_sha256',?)", (signature.hexdigest(),))
        counts = {name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0] for name in tables(db)}
        validate(db)
    return counts


def check(path=TARGET, *, sources=V2):
    """Recompile in memory, then compare schema, source hashes and ordered rows."""
    with closing(sqlite3.connect(":memory:")) as expected, closing(sqlite3.connect(
            Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as actual:
        actual.execute("BEGIN")
        validate(actual)
        counts = compile_into(expected, Path(sources))
        query = "SELECT type,name,sql FROM sqlite_master ORDER BY type,name"
        if actual.execute(query).fetchall() != expected.execute(query).fetchall():
            raise ValueError("Database schema mismatch")
        for name in tables(expected):
            if ordered_rows(actual, name).fetchall() != ordered_rows(expected, name).fetchall():
                raise ValueError(f"Source mismatch in {name}")
        return counts


def build(path=TARGET, *, sources=V2):
    path = Path(path).resolve()
    if path == DB.resolve() or (path.exists() and path.samefile(DB)):
        raise ValueError("Legacy database is read-only")
    if path.suffix.lower() not in {".db", ".sqlite3", ".sqlite"}:
        raise ValueError("Expected a database file")
    if path.exists() and path.stat().st_size:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as current:
            if "kb_meta" not in tables(current) or not current.execute(
                    "SELECT 1 FROM kb_meta WHERE key='schema_version' AND value='v2.0'").fetchone():
                raise ValueError("Refusing to overwrite an unrelated database")
            if current.execute("SELECT 1 FROM translation_memory LIMIT 1").fetchone():
                raise ValueError("Refusing to replace a database containing translation memory")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=".rules-", delete=False) as out:
        tmp = Path(out.name)
    try:
        with closing(sqlite3.connect(tmp)) as db:
            counts = compile_into(db, Path(sources))
        os.replace(tmp, path)
        return counts
    finally:
        tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=TARGET)
    parser.add_argument("--sources", type=Path, default=V2)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    print(encode((check if args.check else build)(args.output, sources=args.sources)))
