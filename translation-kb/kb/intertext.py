"""Edition-aware Scripture evidence for v2. Retrieval never edits a passage."""
from contextlib import closing
from itertools import islice
from pathlib import Path
import re

from . import ROOT
from .canon import CANON_DB, connect, normalize_anchor
from .morphology import normalize_text, normalize_token
from .parallel_text import local_alignment, scope_terms, windows
from .segmenter import Segment, Reference, _parser, references
from .wordstudy import STOP, WEAK_CLUES, WORD


_KB = ROOT / "data/knowledge-rules.sqlite3"
_TSK_PROFILES = {"ancient_lit", "sermon", "theology"}
_QUOTED = re.compile(r'“[^”]+”|"[^"]+"|‘[^’]+’|「[^」]+」')
_VERSIONS = {"KJV": "engkjv", "WEB": "engwebp"}
_MAX_VERSES = 8


def _content(text):
    for token in WORD.finditer(text):
        for key in normalize_token(token[0]).split():
            if key not in STOP and key not in WEAK_CLUES and len(key) > 1:
                yield key, token[0]


def _scope(text):
    return scope_terms(normalize_text(text))


def _wording(text):
    # No stemming, synonym replacement or deletion of scripture-only words.
    return re.findall(r"\w+(?:'\w+)?", text.casefold().replace("’", "'"))


class _Analyzer:
    def __init__(self, db, path, weights, include_tsk):
        self.db = db
        self.parser = _parser(path)
        self.weights = weights
        self.tsk = include_tsk
        self.names = dict(db.execute("SELECT code,name FROM books WHERE edition='cmn-cu89s'"))
        self.editions = {row[0] for row in db.execute("SELECT DISTINCT edition FROM books")}

    def _anchor(self, r: Reference, edition):
        """Collect each bridge once, without assuming identical verse divisions."""
        if r.code not in self.names:
            return None
        data = {}
        truncated = r.hi - r.lo + 1 > _MAX_VERSES
        complete = not truncated
        for key in ("cmn-cu89s", edition):
            rows = list(self.db.execute("""
                SELECT first,last,text FROM verses WHERE edition=? AND code=? AND ch=?
                AND first<=? AND last>=? ORDER BY first""", (key, r.code, r.ch, r.hi, r.lo)))
            if not rows or any(not text for _, _, text in rows):
                return None
            if rows[0][0] > r.lo or rows[-1][1] < r.hi:
                return None
            complete &= (rows[0][0] == r.lo and rows[-1][1] == r.hi and
                         all(a[1]+1 == b[0] for a, b in zip(rows, rows[1:])))
            data[key] = " ".join(text for first, _, text in rows if first < r.lo + _MAX_VERSES)
        span = str(r.lo) if r.lo == r.hi else f"{r.lo}-{r.hi}"
        return dict(ref=f"{r.code}.{r.ch}.{span}", ref_zh=f"{self.names[r.code]} {r.ch}:{span}",
                    cuv_text=data["cmn-cu89s"], en_text=data[edition], edition=edition,
                    complete_verses=complete, truncated=truncated,
                    excerpt_note=f"仅列前 {_MAX_VERSES} 节供查证，请核对完整范围。" if truncated else "")

    def _explicit(self, seg):
        linked = seg.kind == "quote_block" and seg.citation_ref
        refs = references(seg.citation_ref if linked else seg.text, self.parser)
        refs = list(islice(refs, 4))
        content = self.parser[1].sub("", seg.text)
        quoted = list(_QUOTED.finditer(content))
        commentary = bool(quoted and _wording(_QUOTED.sub("", content)))
        results = {}
        for r in refs[:3]:
            requested = _VERSIONS.get(r.version, "engwebp")
            edition = requested if requested in self.editions else "engwebp"
            item = self._anchor(r, edition)
            if not item:
                continue
            same_words = _wording(item["en_text"]) == _wording(content)
            # Attribution adjacency alone cannot turn author commentary into a quotation.
            direct = bool(quoted or same_words)
            # A WEB fallback for an unavailable translation is only a reference.
            verified = (len(refs) == 1 and same_words and item["complete_verses"]
                        and (not r.version or _VERSIONS.get(r.version) == edition))
            item.update(version_tag=r.version, is_direct_quote=direct, exact_match=verified,
                        has_commentary=commentary or (not direct and bool(_wording(content))))
            results[item["ref"]] = item
        return list(results.values())

    def _candidates(self, text):
        query = list(_content(text))
        if len(query) < 4:
            return
        keys = dict.fromkeys(key for key, _ in query)
        expression = " OR ".join('"' + key + '"' for key in keys)
        # rank is FTS5's default BM25. One joint candidate pool for all editions.
        rows = self.db.execute("""
            WITH hits AS (SELECT rowid,rank FROM word_concordance_fts
                WHERE word_concordance_fts MATCH ? ORDER BY rank LIMIT 24)
            SELECT v.code,v.ch,v.first,v.last,v.edition,v.text,b.testament
            FROM hits JOIN verses v ON v.rowid=hits.rowid JOIN books b USING(edition,code)
            WHERE v.edition IN ('engwebp','engkjv') ORDER BY hits.rank,v.rowid""", (expression,))
        for rank, (code, ch, first, last, edition, english, testament) in enumerate(rows, 1):
            target = list(_content(english))
            raw, pairs = local_alignment(query, target)
            anchors = [query[i][0] for i, _ in pairs]
            if raw < 13 or len(set(anchors)) < 4:
                continue
            item = self._anchor(Reference(code, ch, first, last, None, 0, 0), edition)
            if not item:
                continue
            left, right = map(set, zip(*pairs))
            source_scope, verse_scope = _scope(text), _scope(english)
            item.update(score=raw * self.weights[testament], raw_score=raw, bm_rank=rank,
                        anchors=anchors, source_only=[v for i, (_, v) in enumerate(query) if i not in left],
                        verse_only=[v for j, (_, v) in enumerate(target) if j not in right],
                        scope_diff=dict(source=source_scope, verse=verse_scope, changed=source_scope != verse_scope))
            yield item

    def _parallel(self, seg, explicit):
        if seg.kind == "quote_block" and explicit and all(
                item["is_direct_quote"] and not item["has_commentary"] for item in explicit):
            return []
        text = seg.text
        if explicit:
            text = self.parser[1].sub(" ", text)
            if any(item["is_direct_quote"] for item in explicit):
                text = _QUOTED.sub(" ", text)
        seen = {item["ref"] for item in explicit}
        hits = [item for window in windows(text) for item in self._candidates(window)]
        result = []
        for item in sorted(hits, key=lambda v: (-v["score"], v["bm_rank"], v["ref"], v["edition"])):
            if item["ref"] not in seen:
                seen.add(item["ref"])
                result.append(item)
                if len(result) == 2:
                    break
        return result

    def _leads(self, text, hits):
        normalized = " " + normalize_text(text) + " "
        leads = {}
        for item in hits:
            code, chapter, span = item["ref"].split(".")
            bounds = span.split("-")
            rows = self.db.execute("""
                SELECT src_v,anchor_en,anchor_norm,target_refs FROM tsk_crossrefs
                WHERE src_code=? AND src_ch=? AND src_v BETWEEN ? AND ? ORDER BY src_v,rowid""",
                (code, int(chapter), int(bounds[0]), int(bounds[-1])))
            for v, anchor, key, refs in rows:
                ref = f"{code}.{chapter}.{v}"
                leads[ref, anchor] = (f" {key} " not in normalized,
                    dict(src_ref=ref, anchor=anchor, target_refs=refs.split("|"),
                         note="仅作互文查证，严禁凭主题联系擅改正文"))
        return [lead for _, lead in sorted(leads.values(), key=lambda x: x[0])[:3]]

    def analyze(self, seg):
        explicit = self._explicit(seg) if seg.kind in {"citation", "body", "quote_block"} else []
        echoes = self._parallel(seg, explicit) if seg.kind in {"body", "quote_block"} else []
        leads = self._leads(seg.text, explicit + echoes) if self.tsk else []
        return dict(explicit_quotes=explicit, parallel_echoes=echoes, tsk_leads=leads)


def analyze_document(segments, *, profile: str = "prophetic", canon_db: Path | None = None,
                     kb_db: Path | None = None, include_tsk: bool | None = None) -> dict[int, dict]:
    """Retrieve independently for each seg_no, sharing only read-only connections."""
    with closing(connect(kb_db or _KB)) as kb:
        row = kb.execute("SELECT ot_weight,nt_weight FROM profiles WHERE profile_id=?", (profile,)).fetchone()
        if row is None:
            raise ValueError(f"未知体裁 {profile}")
        weights = dict(zip(("OT", "NT"), row, strict=True))
    if include_tsk is None:
        include_tsk = profile in _TSK_PROFILES
    with closing(connect(canon_db or CANON_DB)) as db:
        db.execute("BEGIN")
        analyzer = _Analyzer(db, canon_db, weights, include_tsk)
        result = {}
        for seg in segments:
            if seg.seg_no in result:
                raise ValueError(f"重复段号 {seg.seg_no}")
            result[seg.seg_no] = analyzer.analyze(seg)
        return result


def analyze_segment(seg: Segment, *, profile: str = "prophetic", canon_db: Path | None = None,
                    kb_db: Path | None = None, include_tsk: bool | None = None) -> dict:
    return analyze_document([seg], profile=profile, canon_db=canon_db,
                            kb_db=kb_db, include_tsk=include_tsk)[seg.seg_no]
