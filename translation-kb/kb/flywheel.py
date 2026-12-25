"""Local patch harvesting and review. Nothing writes to the distributed sources.

A repeat across articles suggests a reusable term. A single article suggests a
local decision. Only approved decisions and examples can enter a staged build.
"""
from collections import Counter, defaultdict
from contextlib import ExitStack, closing
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile, TemporaryDirectory

from . import ROOT, echo_guard, pipeline
from .canon import CANON_DB
from maintenance import build_knowledge as build

SCRATCH = Path(r"D:\AntigravityTemp\translation-kb-v2")
DESTINATIONS = {"decision": build.DECISIONS, "exemplar": build.SAMPLES}
STATES = ("READY_FOR_REVIEW", "CONFLICT_REVIEW", "BLOCKED_REGRESSION")


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _external(path):
    original = Path(path)
    path = original.resolve()
    if path.is_relative_to(ROOT.resolve()) or original.absolute().is_relative_to(ROOT.resolve()):
        raise ValueError("须使用 translation-kb 目录外的独立文件或目录")
    if path.is_file() and path.stat().st_nlink > 1:
        raise ValueError("请使用独立副本，不支持硬链接")
    return path


def _connect(path, write=False):
    db = sqlite3.connect(Path(path).resolve().as_uri() + ("?mode=rw" if write else "?mode=ro"), uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA trusted_schema=OFF")
    return db


def _publish(files, *, expected=None):
    """Pre-stage every file. Restore earlier destinations if a later replace fails."""
    original, pending = {}, {}
    published = []
    with ExitStack() as cleanup:
        def stage(path, data):
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
                name = Path(tmp.name)
                cleanup.callback(name.unlink, missing_ok=True)
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())
            return name

        for path, data in files.items():
            if path.exists():
                if expected is None or expected[path] is None:
                    raise FileExistsError(path)
                original[path] = stage(path, expected[path])
            elif expected is not None and expected[path] is not None:
                raise ValueError("晋升期间目标文件消失")
            pending[path] = stage(path, data)
        try:
            for path, temp in pending.items():
                if path in original:
                    if path.read_bytes() != original[path].read_bytes():
                        raise ValueError("晋升期间目标文件已被改动")
                    os.replace(temp, path)
                    published.append(path)
                else:
                    with path.open("xb"):
                        pass
                    published.append(path)
                    os.replace(temp, path)
        except BaseException:
            for path in reversed(published):
                if path in original:
                    os.replace(original[path], path)
                else:
                    path.unlink(missing_ok=True)
            raise


def _records(db):
    job = db.execute("SELECT status,verify_json FROM job").fetchone()
    # Keep legacy unverified terminology suggestions, never promote them to examples.
    if job["status"] != "ready_to_export" or (job["verify_json"] and not pipeline.release_allowed(db)):
        raise ValueError("仍有待审事项，不能提炼范例")
    for row in db.execute("""
        SELECT j.job_id,j.profile_id,j.book_id,j.chapter_id,j.source_sha256,j.verify_json,
               s.raw_en,s.draft_zh,s.final_zh,p.seg_no,p.patch_id,p.source_span,p.before_zh,
               p.after_zh,p.mqm_category,p.severity,p.reason
        FROM patches p JOIN segments s USING(seg_no) CROSS JOIN job j
        WHERE p.accepted=1 AND p.flywheel_exported=0 ORDER BY p.patch_id"""):
        item = dict(row)
        verify = json.loads(item.pop("verify_json") or "{}")
        item["critical"] = verify.get("summary", {}).get("critical")
        yield item


def _candidate(kind, key, samples):
    articles = {(s["book_id"], s["chapter_id"], s["source_sha256"]) for s in samples}
    identifier = hashlib.sha256(_json([kind, key]).encode("utf-8")).hexdigest()[:24]
    first = samples[0]
    notes = "；".join(dict.fromkeys(s["reason"] for s in samples))
    row = dict(candidate_id="fw-" + identifier, target_type=kind, approved=False,
               profile_id=first["profile_id"], freq=len(samples), article_count=len(articles),
               samples=samples, reason=notes)
    if kind == "exemplar":
        row.update(source_en=first["raw_en"], target_zh=first["final_zh"],
                   bad_draft_zh=first["draft_zh"], craft_notes=notes)
    else:
        row.update(source_span=first["source_span"], before_zh=first["before_zh"],
                   after_zh=first["after_zh"], mqm_category=first["mqm_category"])
        if kind == "qa_pattern":
            row["regex_zh"] = re.escape(first["before_zh"])
        elif kind == "decision":
            row["pattern_en"] = r"(?<!\w)" + re.escape(first["source_span"]) + r"(?!\w)"
            books = {s["book_id"] for s in samples}
            book = first["book_id"] if len(books) == 1 else ""
            chapter = first["chapter_id"] if book and len(articles) == 1 else None
            row.update(book_id=book, chapter_ref=str(chapter).zfill(3) if chapter else "",
                       scope_type="chapter" if chapter else "book" if book else "profile")
    return row


def _candidates(records, min_freq):
    groups, examples = defaultdict(list), defaultdict(list)
    for item in records:
        key = (item["profile_id"], build.normalized(item["source_span"]),
               item["after_zh"], item["mqm_category"])
        groups[key].append(item)
        if (type(item["critical"]) is int and item["critical"] == 0 and item["severity"] in ("critical", "major")
                and item["final_zh"] and item["draft_zh"]):
            examples[item["profile_id"], item["raw_en"], item["final_zh"]].append(item)
    for key, samples in sorted(groups.items()):
        if len(samples) < min_freq:
            continue
        kind = "decision"
        if key[-1].startswith("Terminology/") and len({s["source_sha256"] for s in samples}) > 1:
            kind = "lexicon"
        elif key[-1] == "Style/Register" and len({s["before_zh"] for s in samples}) == 1:
            kind = "qa_pattern"
        yield _candidate(kind, key, samples)
    for key, samples in sorted(examples.items()):
        # Multiple edits to the same paragraph count as one full example.
        occurrences = len({(s["job_id"], s["seg_no"]) for s in samples})
        if occurrences >= min_freq:
            yield dict(_candidate("exemplar", key, samples), freq=occurrences)


def harvest_patches(job_dbs, *, out_dir, kb_db=None, min_freq=1, mark_exported=False):
    if type(mark_exported) is not bool or type(min_freq) is not int or min_freq < 1:
        raise ValueError("导出标志须为布尔值，最低频次须为正整数")
    folder = _external(out_dir)
    files = (folder / "flywheel-candidates.json", folder / "flywheel-review.md")
    paths = sorted({_external(p) for p in job_dbs})
    if not paths or any(not p.is_file() for p in paths):
        raise ValueError("请提供有效的外部作业库")
    if any(p.exists() for p in files):
        raise FileExistsError("候选文件已存在，请另选目录")
    with closing(_connect(kb_db or build.TARGET)) as kb:
        fingerprint = kb.execute("SELECT value FROM kb_meta WHERE key='build_sha256'").fetchone()[0]
    with ExitStack() as stack:
        records, jobs = [], {}
        for path in paths:
            db = stack.enter_context(closing(_connect(path, mark_exported)))
            stack.enter_context(db)
            db.execute("BEGIN IMMEDIATE" if mark_exported else "BEGIN")
            job, = db.execute("SELECT job_id FROM job").fetchall()
            if job[0] in jobs:
                raise ValueError("同一作业有多个副本，请仅选择一个")
            jobs[job[0]] = db
            records.extend(_records(db))
        records.sort(key=lambda r: (r["job_id"], r["patch_id"]))
        rows = list(_candidates(records, min_freq))
        used = {(s["job_id"], s["patch_id"]) for row in rows for s in row["samples"]}
        result = dict(schema_version="flywheel-v1", kb_sha256=fingerprint, candidates=rows,
                      summary=dict(patches=len(used), candidates=len(rows), marked=len(used) if mark_exported else 0,
                                   types=dict(Counter(c["target_type"] for c in rows))))
        lines = ["# 终审补丁候选", "", "按原作与上下文复核。只有在 JSON 中明确批准后才能晋升。"]
        for row in rows:
            lines.extend(["", "## " + row["candidate_id"], "",
                          f"{row['profile_id']} · {row['target_type']} · {row['freq']} 次 · {row['article_count']} 篇",
                          "", "    " + _json({k:v for k,v in row.items() if k != "samples"})])
            for sample in row["samples"]:
                lines.append("    " + _json(sample))
        _publish({files[0]: (_json(result)+"\n").encode("utf-8"),
                  files[1]: ("\n".join(lines)+"\n").encode("utf-8")})
        if mark_exported:
            for job_id, patch_id in sorted(used):
                changed = jobs[job_id].execute("""UPDATE patches SET flywheel_exported=1
                    WHERE patch_id=? AND accepted=1 AND flywheel_exported=0""", (patch_id,))
                if changed.rowcount != 1:
                    raise ValueError("补丁状态已变化，请重新核对")
        return result


def _unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("候选文件中存在重复 JSON 字段")
    return result


def _load(data):
    if isinstance(data, (str, Path)):
        data = json.loads(Path(data).read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_fields)
    if isinstance(data, dict):
        data = data.get("candidates", [data])
    if not isinstance(data, list) or not all(isinstance(c, dict) for c in data):
        raise ValueError("候选文件应包含候选对象数组")
    return data


def _text(value):
    return isinstance(value, str) and value.strip() and "\x00" not in value


def _echo(row):
    samples = row.get("samples", [])
    if not isinstance(samples, list):
        raise ValueError("候选样本格式错误")
    if samples:
        if not all(isinstance(s, dict) and s.get("profile_id") == row["profile_id"] for s in samples):
            raise ValueError("补丁来源体裁不符")
        if row["target_type"] == "exemplar":
            if row["bad_draft_zh"] != samples[0].get("draft_zh"):
                raise ValueError("范例与原初稿不同")
        elif row["before_zh"] != samples[0].get("before_zh"):
            raise ValueError("补丁与原初稿不同")
    exemplar = row["target_type"] == "exemplar"
    if exemplar:
        echo_guard.check_edit(row["source_en"], row["bad_draft_zh"], row["bad_draft_zh"],
                              row["target_zh"], row["craft_notes"])
    for s in samples or ([] if exemplar else [row]):
        if not isinstance(s, dict):
            raise ValueError("缺少补丁上下文")
        original = s.get("raw_en", row.get("source_span"))
        draft = s.get("draft_zh", row.get("before_zh"))
        before = s.get("before_zh")
        reason = s.get("reason", row.get("reason"))
        after = s.get("after_zh") if exemplar else row["after_zh"]
        span = s.get("source_span")
        if not all(map(_text, (original, draft, before, reason, after, span))):
            raise ValueError("候选缺少补丁证据")
        if span not in original or draft.count(before) != 1 or before == after:
            raise ValueError("候选补丁未能定位")
        if exemplar and (s.get("raw_en") != row["source_en"] or s.get("final_zh") != row["target_zh"]):
            raise ValueError("范例与终稿不同")
        if not exemplar and build.normalized(span) != build.normalized(row["source_span"]):
            raise ValueError("英文片段与样本不符")
        echo_guard.check_edit(original, draft, before, after, reason)


def _inspect(row, profiles, triggers, examples):
    cid = row.get("candidate_id")
    profile = row.get("profile_id")
    kind = row.get("target_type")
    codes, hits = [], []
    required = {
        "decision": ("source_span", "after_zh", "before_zh", "reason", "pattern_en"),
        "lexicon": ("source_span", "after_zh", "before_zh", "reason"),
        "qa_pattern": ("regex_zh",),
        "exemplar": ("source_en", "target_zh", "bad_draft_zh", "craft_notes"),
    }
    if (not _text(cid) or not re.fullmatch(r"[\w.-]+", cid) or not _text(profile) or profile not in profiles
            or not _text(kind) or kind not in required or not all(_text(row.get(k)) for k in required[kind])):
        codes.append("INVALID_FIELDS")
    for field in ("pattern_en", "regex_zh"):
        if field not in row:
            continue
        try:
            if not _text(row[field]):
                raise ValueError
            pattern = re.compile(row[field], re.I if field == "pattern_en" else 0)
            if pattern.search(""):
                raise ValueError
            if field == "pattern_en" and _text(row.get("source_span")) and not pattern.search(row["source_span"]):
                codes.append("PATTERN_MISSES_SOURCE")
            if field == "regex_zh" and kind == "qa_pattern":
                collisions = [dict(exemplar_id=k, target_zh=zh) for k, zh in examples if pattern.search(zh)]
                if collisions:
                    codes.append("REGRESSION_HITS_EXEMPLAR")
                    hits.extend(collisions)
        except (re.error, ValueError, OverflowError, RecursionError):
            codes.append("INVALID_REGEX")
    if kind in ("decision", "lexicon") and _text(row.get("source_span")):
        key = build.normalized(row["source_span"])
        if not key:
            codes.append("INVALID_FIELDS")
        for phrase, owner, entry in triggers:
            if key and owner in ("all", profile) and (
                    f" {phrase} " in f" {key} " or f" {key} " in f" {phrase} "):
                hits.append(dict(entry_id=entry, trigger=phrase, profile_scope=owner))
        if hits:
            codes.append("CONFLICT_EXISTING_TRIGGER")
    if kind in ("decision", "lexicon", "exemplar") and "INVALID_FIELDS" not in codes:
        try:
            _echo(row)
        except ValueError as exc:
            codes.append("ECHO_GUARD_REJECTED")
            hits.append(dict(error=str(exc)))
    if kind == "decision":
        book, chapter = row.get("book_id", ""), row.get("chapter_ref", "")
        scope = row.get("scope_type")
        if (scope not in ("profile", "book", "chapter") or not isinstance(book, str)
                or not isinstance(chapter, str) or (scope == "chapter") != bool(chapter)
                or (scope in ("chapter", "book")) != bool(book)
                or chapter and not chapter.isdecimal()):
            codes.append("INVALID_SCOPE")
    blocked = bool(set(codes) - {"CONFLICT_EXISTING_TRIGGER"})
    state = STATES[2] if blocked else STATES[1] if codes else STATES[0]
    return dict(candidate_id=cid, status=state, blocked=blocked, codes=codes or ["SAFE_NEW"], hits=hits)


def check_impact(candidates_or_path, *, kb_db=None, canon_db=None):
    rows = _load(candidates_or_path)
    with closing(_connect(kb_db or build.TARGET)) as db, closing(_connect(canon_db or CANON_DB)) as canon:
        profiles = {k for k, in db.execute("SELECT profile_id FROM profiles")}
        examples = list(db.execute("SELECT id,target_zh FROM style_exemplars ORDER BY id"))
        triggers = list(db.execute("""SELECT t.norm_phrase,e.profile_scope,e.id FROM lexicon_trigger t
            JOIN lexicon_entry e ON t.entry_id=e.id ORDER BY e.id,t.pos"""))
        for key, name, aliases in canon.execute(
                "SELECT entity_id,en_canonical,en_variants_json FROM proper_names_canon ORDER BY entity_id"):
            triggers.extend((term, "all", key) for term in sorted({build.normalized(t) for t in
                                                                 [name, *json.loads(aliases)]}))
    identifiers = [r.get("candidate_id") for r in rows if _text(r.get("candidate_id"))]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("候选 ID 重复")
    results = [_inspect(row, profiles, triggers, examples) for row in rows]
    counts = Counter(r["status"] for r in results)
    return dict(results=results, summary={k: counts[k] for k in STATES}, exemplars_checked=len(examples))


def _promotion(row):
    cid = row["candidate_id"]
    if row["target_type"] == "decision":
        return dict(id=cid, scope_type=row["scope_type"], book_id=row.get("book_id", ""),
                    chapter_ref=row.get("chapter_ref", ""), pattern_en=row["pattern_en"],
                    locked_zh=row["after_zh"], rationale=row["reason"], counter_example=row["before_zh"],
                    status="verified", label=row["source_span"], origin="flywheel/" + cid,
                    profile_scope=row["profile_id"])
    return dict(id=cid, profile_id=row["profile_id"], tone="终审复核", genre_tags=row["profile_id"],
                source_en=row["source_en"], target_zh=row["target_zh"], bad_draft_zh=row["bad_draft_zh"],
                craft_notes=row["craft_notes"], approved_by="flywheel/" + cid)


def _destination(path):
    # Reject protected names both before and after resolution, including
    # external seed copies. Never follow a leaf symlink for replacement.
    raw = Path(path)
    actual = _external(raw)
    for option in (raw, actual):
        if (option.suffix.casefold() != ".tsv" or option.name.casefold() == "seed-exemplars.tsv"
                or "guides" in {component.casefold() for component in option.parts} or option.is_symlink()):
            raise ValueError("禁止晋升到指南、种子或非独立 TSV 文件")
    return actual


def _extend(data, rows):
    original = data.decode("utf-8-sig")
    fields = next(csv.reader(io.StringIO(original), delimiter="\t"))
    if fields != list(rows[0]):
        raise ValueError("底稿字段与晋升目标不匹配")
    buf = io.StringIO(newline="")
    buf.write(original)
    if not original.endswith("\n"):
        buf.write("\n")
    csv.DictWriter(buf, fieldnames=fields, delimiter="\t", lineterminator="\n").writerows(rows)
    return buf.getvalue().encode("utf-8")


def promote_candidates(candidates_path, *, sources_dir=None, decisions_tsv=None, exemplars_tsv=None,
                       ids=None, dry_run=True):
    """Review first. Writes require an explicit external destination and approval."""
    candidates = _load(candidates_path)
    impact = check_impact(candidates)
    if type(dry_run) is not bool:
        raise ValueError("dry_run 必须为布尔值")
    explicit = {k: _destination(path) for k, path in (
        ("decision", decisions_tsv), ("exemplar", exemplars_tsv)) if path is not None}
    if len(set(explicit.values())) != len(explicit):
        raise ValueError("裁决与范例文件不能相同")
    if not all(_text(r.get("candidate_id")) for r in candidates):
        raise ValueError("候选 ID 必须为非空字符串")
    selected = {r["candidate_id"] for r in candidates} if ids is None else set(ids)
    additions = {k: [] for k in DESTINATIONS}
    for candidate, check in zip(candidates, impact["results"], strict=True):
        cid, kind = candidate.get("candidate_id"), candidate.get("target_type")
        if cid not in selected:
            continue
        if candidate.get("approved") is not True or check["blocked"]:
            raise ValueError(f"候选未获批准或回归检验未通过 {cid}")
        if kind not in DESTINATIONS:
            raise ValueError("仅允许晋升已审定的裁决和范例")
        additions[kind].append(_promotion(candidate))
        selected.remove(cid)
    if selected:
        raise ValueError("找不到指定候选 ID")

    base = Path(sources_dir or build.V2).resolve()
    targets = {k: explicit.get(k, base / name) for k, name in DESTINATIONS.items()}
    report = dict(dry_run=dry_run, rows=additions, impact=impact,
                  targets={k: str(v) for k, v in targets.items() if additions[k]})
    if dry_run or not any(additions.values()):
        return report
    for kind, rows in additions.items():
        if rows:
            targets[kind] = _destination(targets[kind])
    if len(set(targets.values())) != len(targets):
        raise ValueError("裁决与范例文件不能相同")
    SCRATCH.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=SCRATCH, prefix="test_promote_") as tmp:
        staged = Path(tmp)
        for key in build.sources_hashes(base):
            prefix = "sha256:sources/"
            if key.startswith(prefix):
                name = key[len(prefix):]
                dest = staged / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes((base / name).read_bytes())
        updates, expected = {}, {}
        for kind, name in DESTINATIONS.items():
            target = targets[kind]
            if additions[kind]:
                expected[target] = original = target.read_bytes() if target.is_file() else None
                data = original if original is not None else (staged / name).read_bytes()
                contents = _extend(data, additions[kind])
                updates[target] = contents
                (staged / name).write_bytes(contents)
            elif target.is_file():
                (staged / name).write_bytes(target.read_bytes())
        with closing(sqlite3.connect(":memory:")) as db:
            report["compiled"] = build.compile_into(db, staged)
        _publish(updates, expected=expected)
    return report
