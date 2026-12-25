"""Offline TBX-Basic and plain-text TMX 1.4b exchange.

Only independent memory databases are writable. TMX source identity is scoped
by profile; if multiple sources supply the same unit, the first translation
wins (jobs in caller order, then existing memory, then approved exemplars).
"""
from collections import defaultdict
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree as ET

from lookup import normalize
from . import DB, ROOT, pipeline
from .canon import CANON_DB, connect
from .config import list_profiles
from .grammar import paragraphs


KNOWLEDGE = ROOT / "data" / "knowledge-rules.sqlite3"
LANG = "{http://www.w3.org/XML/1998/namespace}lang"
PROFILES = frozenset(list_profiles())


def _external(path):
    original = Path(path)
    resolved = original.resolve()
    if (original.absolute().is_relative_to(ROOT) or resolved.is_relative_to(ROOT)
            or (resolved.exists() and any(p.exists() and resolved.samefile(p)
                                        for p in (DB, CANON_DB, KNOWLEDGE)))):
        raise ValueError("CAT 作业、输出和记忆库须位于 translation-kb 之外，禁止写入交付库")
    return resolved


def _new_output(path):
    if Path(path).is_symlink():
        raise ValueError("输出路径不能是符号链接")
    target = _external(path)
    if target.exists():
        raise FileExistsError("拒绝覆盖已有导出文件")
    return target


def _publish(target, root):
    # Reserve the destination exclusively only after the entire XML is ready.
    ET.indent(root)
    data = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8") + b"\n"
    try:
        ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValueError("术语或译文含不合法的 XML 字符") from exc
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as out:
        stage = Path(out.name)
        try:
            out.write(data)
            out.close()
            with target.open("xb"):
                pass
            try:
                os.replace(stage, target)
            except OSError:
                target.unlink(missing_ok=True)
                raise
        finally:
            out.close()
            stage.unlink(missing_ok=True)


def _entry(body, key, profile, level, note, boundary, sources, en, zh):
    node = ET.SubElement(body, "termEntry", id=key)
    for kind, value in (("profileScope", profile), ("constraintLevel", level), ("note", note),
                        ("boundary", boundary), ("sourceRef", " | ".join(dict.fromkeys(sources)))):
        ET.SubElement(node, "descrip", type=kind).text = value
    for language, terms in (("en", en), ("zh-Hans", zh)):
        lang = ET.SubElement(node, "langSet", {LANG: language})
        for i, term in enumerate(dict.fromkeys(terms)):
            tig = ET.SubElement(lang, "tig")
            ET.SubElement(tig, "term").text = term
            if language == "zh-Hans":
                ET.SubElement(tig, "termNote", type="administrativeStatus").text = (
                    "admittedTerm-admn-sts" if i else "preferredTerm-admn-sts")


def export_tbx(out_path, *, profile="all", include_canon_names=False, kb_db=None, canon_db=None) -> dict:
    """Export all scopes, or one profile plus the shared vocabulary."""
    path = _new_output(out_path)
    if profile != "all" and profile not in PROFILES:
        raise ValueError("未知体裁")
    root = ET.Element("martif", {"type": "TBX-Basic", LANG: "en"})
    desc = ET.SubElement(ET.SubElement(root, "martifHeader"), "fileDesc")
    ET.SubElement(ET.SubElement(desc, "titleStmt"), "title").text = "Translation KB v2"
    ET.SubElement(ET.SubElement(desc, "sourceDesc"), "p").text = "translation-kb-v2 / " + profile
    body = ET.SubElement(ET.SubElement(root, "text"), "body")
    with closing(connect(kb_db or KNOWLEDGE)) as db:
        db.execute("BEGIN")
        triggers, refs = defaultdict(list), defaultdict(list)
        for ident, phrase in db.execute("SELECT entry_id,phrase FROM lexicon_trigger ORDER BY entry_id,pos"):
            triggers[ident].append(phrase)
        for ident, ref in db.execute("SELECT entry_id,ref_key FROM lexicon_ref ORDER BY entry_id,ref_key"):
            refs[ident].append(ref)
        for r in db.execute("""SELECT * FROM lexicon_entry WHERE (?='all' OR profile_scope IN ('all',?))
                               AND status IN ('verified','locked') ORDER BY id""", (profile, profile)):
            key = r["id"]
            _entry(body, key, r["profile_scope"], r["constraint_level"], r["note"], r["boundary"],
                   refs[key] + json.loads(r["sources_json"]), triggers[key],
                   [r["preferred_zh"], *json.loads(r["variants_json"])])
    lexical = len(body)
    if include_canon_names:
        with closing(connect(canon_db or CANON_DB)) as db:
            for r in db.execute("SELECT * FROM proper_names_canon ORDER BY entity_id"):
                variants = json.loads(r["zh_alt_json"])
                boundary = r["disambig_note"]
                choice = boundary.startswith("[CONTEXT_CHOICE]") or ("/" in r["kind"] and variants)
                _entry(body, r["entity_id"], "all", "CONTEXT_CHOICE" if choice else "HARD_LOCK",
                       r["kind"], boundary.removeprefix("[CONTEXT_CHOICE]").strip(),
                       [r["first_ref"], *json.loads(r["refs_json"]), r["source_license"]],
                       [r["en_canonical"], *json.loads(r["en_variants_json"])], [r["zh_cuv"], *variants])
    _publish(path, root)
    return dict(entries=len(body), lexicon_entries=lexical, canon_names=len(body)-lexical)


def _hash(profile, english):
    return hashlib.sha256(f"{profile}\0{normalize(english)}".encode("utf-8")).hexdigest()


def _job_units(path, warnings):
    path = _external(path)
    with closing(connect(path)) as db:
        db.execute("BEGIN")
        job = db.execute("SELECT * FROM job").fetchone()
        if not job or not job["verify_json"]:
            raise ValueError("缺少终检记录")
        report = json.loads(job["verify_json"])
        if report["summary"]["critical"] and not warnings:
            raise ValueError("作业存在未解决的严重告警")
        # Reuse the pipeline's final verification and subsegment ordering.
        final = pipeline._export_final(db, warnings, memory=True)
        source = json.loads(job["packet_json"])["source"]
        if hashlib.sha256(source.encode("utf-8")).hexdigest() != job["source_sha256"]:
            raise ValueError("作业原文摘要不一致")
        kinds = []
        for row in db.execute("SELECT kind, inline_kb_json FROM segments ORDER BY seg_no"):
            item = json.loads(row["inline_kb_json"])
            if item.get("sub_index") in (None, 1):
                if item.get("parent_seg_no") not in (None, len(kinds)+1):
                    raise ValueError("作业父段编号不匹配")
                kinds.append(row["kind"])
        for kind, en, zh in zip(kinds, paragraphs(source), paragraphs(final["text"]), strict=True):
            if kind not in ("divider", "metadata"):
                yield job["profile_id"], job["book_id"], en, zh, kind


def _units(job_dbs, kb_db, include_exemplars, allow_warnings):
    for path in job_dbs:
        yield from _job_units(path, allow_warnings)
    with closing(connect(kb_db or KNOWLEDGE)) as db:
        db.execute("BEGIN")
        yield from db.execute("""SELECT profile_id,book_id,source_en,target_zh,quote_type
                                FROM translation_memory ORDER BY tm_id""")
        if include_exemplars:
            yield from db.execute("""SELECT profile_id,'other',source_en,target_zh,'exemplar'
                                    FROM style_exemplars ORDER BY id""")


def export_tmx(out_path, *, job_dbs=(), kb_db=None, include_exemplars=False,
               allow_warnings=False) -> dict:
    """Export verified jobs, a memory database and optionally golden sentence pairs."""
    path = _new_output(out_path)
    root = ET.Element("tmx", version="1.4")
    ET.SubElement(root, "header", creationtool="translation-kb-v2", creationtoolversion="2.0",
                  segtype="paragraph", adminlang="en", srclang="en", datatype="plaintext",
                  attrib={"o-tmf": "sqlite"})
    body = ET.SubElement(root, "body")
    seen = {}
    duplicates = conflicts = 0
    for profile, book, en, zh, kind in _units(job_dbs, kb_db, include_exemplars, allow_warnings):
        if profile not in PROFILES or not en.strip() or not zh.strip():
            raise ValueError("翻译记忆体裁无效或段落为空")
        digest = _hash(profile, en)
        if digest in seen:
            duplicates += 1
            conflicts += int(zh != seen[digest])
            continue
        seen[digest] = zh
        tu = ET.SubElement(body, "tu", tuid="tm-" + digest[:16])
        for key, value in (("profile_id", profile), ("book_id", book), ("source_hash", digest),
                           ("quote_type", kind or "body")):
            ET.SubElement(tu, "prop", type=key).text = value
        for lang, text in (("en", en), ("zh-Hans", zh)):
            ET.SubElement(ET.SubElement(tu, "tuv", {LANG: lang}), "seg").text = text
    _publish(path, root)
    return dict(units=len(seen), duplicates=duplicates, conflicts=conflicts)


def _load_tmx(path):
    # Decode before inspecting declarations, including UTF-16 with a BOM.
    data = Path(path).read_bytes()
    codec = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    text = data.decode(codec)
    if "\0" in text or re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, re.I):
        raise ValueError("禁止 DTD、DOCTYPE 和 ENTITY 声明")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError("TMX 的 XML 格式错误") from exc
    if root.tag != "tmx" or len(root.findall("body")) != 1:
        raise ValueError("需要包含单个 body 的 TMX 文件")
    return root.find("body").findall("tu")


def _parse_unit(tu, default_profile, default_book):
    props = {}
    for node in tu.findall("prop"):
        key = node.get("type")
        if key in ("profile_id", "profile", "book_id", "book", "quote_type"):
            key = {"profile": "profile_id", "book": "book_id"}.get(key, key)
            if key in props or len(node) or not (node.text or "").strip():
                return None
            props[key] = node.text.strip()
    profile = props.get("profile_id", default_profile)
    if profile not in PROFILES:
        return None
    pair = {}
    for variant in tu.findall("tuv"):
        lang = variant.get(LANG, variant.get("lang", "")).casefold().replace("_", "-")
        if lang == "en" or lang.startswith("en-"):
            side = "en"
        elif lang in ("zh", "zh-cn", "zh-sg", "zh-hans") or lang.startswith("zh-hans-"):
            side = "zh"
        else:
            continue
        segments = variant.findall("seg")
        # Reject inline tags instead of silently truncating a marked-up segment.
        if side in pair or len(segments) != 1 or len(segments[0]) or not (segments[0].text or "").strip():
            return None
        pair[side] = segments[0].text
    if pair.keys() != {"en", "zh"}:
        return None
    return (profile, props.get("book_id", default_book), pair["en"], pair["zh"],
            props.get("quote_type", "body"))


def import_tmx(tmx_path, target_kb_db, *, default_profile="prophetic", default_book="other",
               verified_by="tmx-import") -> dict:
    """Append only new normalized English units. Treat external hashes as untrusted."""
    path = _external(target_kb_db)
    if not path.is_file():
        raise ValueError("目标记忆库必须已存在")
    if default_profile not in PROFILES or not default_book.strip() or not verified_by.strip():
        raise ValueError("无效的默认体裁、书目或核验人")
    units = _load_tmx(tmx_path)
    inserted = skipped = invalid = 0
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='translation_memory'").fetchone():
            raise ValueError("目标库缺少 translation_memory 表")
        seen = {row[0] for row in db.execute("SELECT source_hash FROM translation_memory")}
        for tu in units:
            item = _parse_unit(tu, default_profile, default_book)
            if item is None:
                invalid += 1
                continue
            profile, book, en, zh, quote = item
            digest = _hash(profile, en)
            if digest in seen:
                skipped += 1
                continue
            db.execute("""INSERT INTO translation_memory(tm_id,profile_id,book_id,source_hash,
                       source_en,target_zh,quote_type,verified_by,created_at)
                       VALUES(?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)""",
                       ("tm-" + digest[:16], profile, book, digest, en, zh, quote, verified_by))
            seen.add(digest)
            inserted += 1
    return dict(inserted=inserted, skipped=skipped, invalid=invalid)
