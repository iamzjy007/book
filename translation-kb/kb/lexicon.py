"""Read-only, token-based Aho–Corasick lookup across the two v2 databases.

Paragraph numbers follow the original blank-line blocks (including headings).
Offsets are relative to the indicated block. Evidence and usage are copied into
the result so callers cannot modify the cached index.
"""
from collections import defaultdict, deque
from contextlib import closing
from dataclasses import dataclass, field
from functools import lru_cache
import json
from pathlib import Path
import re
import sqlite3
import unicodedata

from . import ROOT
from .qa_gate import CUES, RULES, possible_namesake
from .terms import DIVINE_PRONOUN
from .segmenter import segment_document


DATA = ROOT / "data"
TOKEN = re.compile(r"[\w\u0300-\u036f]+")
CLAUSE = re.compile(r"[^.!?;:\n]+")
GROUPS = {"HARD_LOCK": "hard_locks", "CONTEXT_CHOICE": "context_choices", "SOFT_HINT": "soft_hints"}
EXCLUSIONS = {term: re.compile(expr) for term, expr in RULES["exclude_after_name"].items()}


def _tokens(text):
    return tuple(TOKEN.findall(unicodedata.normalize("NFC", text)))


def _fold(word):
    # Some Greek letters decompose when casefolded, even from NFC input.
    return unicodedata.normalize("NFC", word.casefold())


class Automaton:
    """Transitions and failure links over complete words, never substrings."""

    def __init__(self):
        self.edges = [{}]
        self.fail = [0]
        self.output = [[]]

    def add(self, words, entry):
        if not words:
            raise ValueError("词条触发词不能为空")
        state = 0
        for word in words:
            if word not in self.edges[state]:
                self.edges[state][word] = len(self.edges)
                self.edges.append({})
                self.fail.append(0)
                self.output.append([])
            state = self.edges[state][word]
        self.output[state].append((len(words), entry))

    def _step(self, state, word):
        while state and word not in self.edges[state]:
            state = self.fail[state]
        return self.edges[state].get(word, 0)

    def compile(self):
        queue = deque(self.edges[0].values())
        while queue:
            state = queue.popleft()
            for word, child in self.edges[state].items():
                queue.append(child)
                dest = self._step(self.fail[state], word)
                self.fail[child] = dest
                self.output[child].extend(self.output[dest])

    def find(self, words):
        state = 0
        for end, word in enumerate(words, 1):
            state = self._step(state, word)
            for size, entry in self.output[state]:
                yield end - size, end, entry


@dataclass
class _Entry:
    key: str
    scope: str
    category: str
    level: str
    zh: str
    variants: list
    note: str
    boundary: str
    canonical: str = ""
    refs: list = field(default_factory=list)
    sources: list = field(default_factory=list)
    conditions: list = field(default_factory=list)
    usage: dict = field(default_factory=lambda: defaultdict(list))
    weight: float = 1.0


def _evidence(entry, local, adjacent):
    """None vetoes a match. A lack of positive evidence yields only a hint."""
    score = 0
    needs_cue = False
    for kind, nearby, sensitive, phrase in entry.conditions:
        needs_cue |= kind == "cue"
        windows = [local[sensitive]]
        if nearby:
            windows.extend(w[sensitive] for w in adjacent)
        for window in windows:
            if any(window[i:i+len(phrase)] == phrase for i in range(len(window)-len(phrase)+1)):
                if kind == "exclude":
                    return None
                score += 2 if window is windows[0] else 1
                break
    return (not needs_cue or score > 0), score


def _read(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("BEGIN")
    return db


def _version(path):
    path = Path(path).resolve(strict=True)
    stat = path.stat()
    return path, stat.st_ino, stat.st_size, stat.st_mtime_ns


class _Index:
    def __init__(self, canon, kb, profile):
        self.exact, self.folded = Automaton(), Automaton()
        self.biblical = {name.casefold() for name in CUES["surname_exclusions"]}
        self.profile = profile
        row = kb.execute("SELECT ot_weight,nt_weight FROM profiles WHERE profile_id=?", (profile,)).fetchone()
        if row is None:
            raise ValueError(f"未知体裁 {profile}")
        weights = dict(zip(("OT", "NT"), row))
        books = list(canon.execute("SELECT code,testament,name,usfm FROM books WHERE edition='engwebp'"))
        self.weights = {code: weights[testament] for code, testament, _, _ in books}
        titles = {s for code, _, name, usfm in books for s in (code, name, usfm)}
        self.citation = re.compile(
            r"\s*(?:" + "|".join(map(re.escape, sorted(titles))) +
            r")\.?\s*\d+\s*[:：]\s*\d+[a-c]?[\d ,、a-c–—\-]*(?:\s*\(?[A-Z]{2,8}\)?)?\.?\s*", re.I)
        self._canon(canon)
        self._knowledge(kb)
        self.exact.compile()
        self.folded.compile()

    def _weight(self, entry):
        def value(ref):
            return self.weights.get(ref.partition(".")[0], 1.0)
        entry.refs.sort(key=value, reverse=True)
        if entry.refs:
            entry.weight = value(entry.refs[0])

    def _canon(self, db):
        for r in db.execute("SELECT * FROM proper_names_canon ORDER BY entity_id"):
            name, kind = r["en_canonical"], r["kind"]
            # A person and a region may share the same approved Chinese spelling.
            # Leave the choice open when their distinct senses also have different forms.
            variants = json.loads(r["zh_alt_json"])
            level = "CONTEXT_CHOICE" if "/" in kind and variants else "HARD_LOCK"
            boundary = r["disambig_note"]
            if boundary.startswith("[CONTEXT_CHOICE]"):
                level = "CONTEXT_CHOICE"
                boundary = boundary.removeprefix("[CONTEXT_CHOICE]").strip()
            entry = _Entry(r["entity_id"], "all", kind, level, r["zh_cuv"],
                           variants, "", boundary, name,
                           json.loads(r["refs_json"]), [r["source_license"]])
            self._weight(entry)
            for phrase in (name, *json.loads(r["en_variants_json"])):
                self.biblical.add(phrase.casefold())
                words = _tokens(phrase)
                if len(words) == 1:
                    self.exact.add(words, entry)
                    if phrase.upper() != phrase:
                        self.exact.add(_tokens(phrase.upper()), entry)
                else:
                    self.folded.add(_tokens(phrase.casefold()), entry)

    def _knowledge(self, db):
        entries = {}
        for r in db.execute("""SELECT * FROM lexicon_entry WHERE profile_scope IN ('all',?)
                               AND status IN ('verified','locked') ORDER BY id""", (self.profile,)):
            entries[r["id"]] = _Entry(r["id"], r["profile_scope"], r["category"],
                                      r["constraint_level"], r["preferred_zh"],
                                      json.loads(r["variants_json"]), r["note"], r["boundary"],
                                      sources=json.loads(r["sources_json"]))
        for key, kind, ref in db.execute("SELECT entry_id,ref_type,ref_key FROM lexicon_ref ORDER BY entry_id,ref_key"):
            if key in entries:
                target = entries[key].refs if kind == "scripture" else entries[key].sources
                if ref not in target:
                    target.append(ref)
        for key, kind, phrase, mode in db.execute(
                "SELECT entry_id,kind,phrase,window_mode FROM lexicon_context"):
            if key in entries:
                sensitive = bool(DIVINE_PRONOUN.search(phrase))
                words = _tokens(phrase if sensitive else phrase.casefold())
                entries[key].conditions.append((kind, mode == "adjacent", sensitive, words))
        for row in db.execute("""SELECT book_id,entry_id,form_zh,count_paragraphs,first_ref
                                 FROM usage_stats ORDER BY count_paragraphs DESC, form_zh"""):
            book, key, zh, count, ref = row
            if key in entries:
                entries[key].usage[book].append(dict(form_zh=zh, count_paragraphs=count, first_ref=ref))
        for entry in entries.values():
            self._weight(entry)
        dotted = set()
        for key, phrase, sensitive in db.execute(
                "SELECT entry_id,phrase,case_sensitive FROM lexicon_trigger ORDER BY entry_id,pos"):
            if key in entries:
                if "." in phrase:
                    dotted.add(re.escape(phrase))
                if sensitive:
                    self.exact.add(_tokens(phrase), entries[key])
                else:
                    self.folded.add(_tokens(phrase.casefold()), entries[key])
        self.dotted = re.compile(r"(?<!\w)(?:" + "|".join(sorted(dotted)) + r")(?!\w)", re.I) if dotted else None
        self.decisions = []
        for r in db.execute("""SELECT * FROM editorial_decisions WHERE profile_scope IN ('all',?)
                               AND status IN ('verified','locked') ORDER BY id""", (self.profile,)):
            entry = _Entry(r["id"], r["profile_scope"], "decision",
                           "HARD_LOCK" if r["status"] == "locked" else "CONTEXT_CHOICE",
                           r["locked_zh"], [], r["label"], r["rationale"], sources=[r["origin"]])
            self.decisions.append((r["book_id"], r["chapter_ref"], re.compile(r["pattern_en"], re.I), entry))

    def _matches(self, block, book, chapter):
        # Keep positions in the original paragraph and replace metadata with spaces.
        def clean(match):
            line = match[0]
            if line.lstrip().startswith(("#", "Date:", "URL:", "Video:")) or self.citation.fullmatch(line):
                return " " * len(line)
            return line

        text = re.sub(r"[^\n]+", clean, block)
        clauses = []
        # Preserve periods within attested abbreviations, e.g. initials in names.
        segmented = self.dotted.sub(lambda m: m[0].replace(".", " "), text) if self.dotted else text
        for clause in CLAUSE.finditer(segmented):
            positions = list(TOKEN.finditer(text, *clause.span()))
            if positions:
                exact = tuple(unicodedata.normalize("NFC", m[0]) for m in positions)
                clauses.append((positions, (tuple(map(_fold, exact)), exact)))
        for i, (positions, tracks) in enumerate(clauses):
            adjacent = []
            for j in (i-1, i+1):
                if 0 <= j < len(clauses):
                    a, b = sorted((i, j))
                    if "\n" not in text[clauses[a][0][-1].end():clauses[b][0][0].start()]:
                        side = slice(-10, None) if j < i else slice(10)
                        adjacent.append(tuple(words[side] for words in clauses[j][1]))
            for machine, words in ((self.exact, tracks[1]), (self.folded, tracks[0])):
                for lo, hi, entry in machine.find(words):
                    start, end = positions[lo].start(), positions[hi-1].end()
                    level = entry.level
                    if entry.canonical:
                        exclude = EXCLUSIONS.get(entry.canonical)
                        if exclude and exclude.match(text, end):
                            continue
                        if "人名" in entry.category and possible_namesake(text, start, end, self.biblical):
                            level = "SOFT_HINT"
                    local = tuple(track[max(0, lo-10):hi+10] for track in tracks)
                    evidence = _evidence(entry, local, adjacent)
                    if evidence is not None:
                        supported, score = evidence
                        yield start, end, entry, level if supported else "SOFT_HINT", score
        for owner, number, pattern, entry in self.decisions:
            if (owner and owner != book) or (number and number != chapter):
                continue
            for match in pattern.finditer(text.replace("’", "'")):
                yield *match.span(), entry, entry.level, 0

    def scan(self, block, book, chapter, paragraph):
        # Resolve nested spans before sorting the selected readings by evidence.
        # Equal contextual readings remain suggestions, never two competing locks.
        def priority(hit):
            start, end, entry, level, score = hit
            return (start-end, level == "SOFT_HINT", -score, entry.scope != self.profile,
                    level != "HARD_LOCK", -entry.weight, start, entry.key)

        by_span = defaultdict(list)
        for hit in sorted(self._matches(block, book, chapter), key=priority):
            by_span[hit[:2]].append(hit)
        occupied = set()
        for (start, end), matches in by_span.items():
            if not occupied.isdisjoint(range(start, end)):
                continue
            occupied.update(range(start, end))
            winner = matches[0]
            _, _, entry, level, score = winner
            alternatives = {h[2].key: h[2].zh for h in matches[1:]
                            if priority(h)[:-1] == priority(winner)[:-1] and h[2].zh != entry.zh}
            if alternatives:
                level = "SOFT_HINT"
            yield dict(entry_id=entry.key, category=entry.category, constraint_level=level,
                       paragraph=paragraph, start=start, end=end, fragment=block[start:end],
                       en_canonical=entry.canonical or block[start:end], preferred_zh=entry.zh,
                       variants_zh=list(entry.variants), refs=list(entry.refs), sources=list(entry.sources),
                       note=entry.note, boundary=entry.boundary,
                       book_usage=[dict(row) for row in entry.usage.get(book, ())],
                       weight=entry.weight, cue_score=score, alternative_senses=alternatives)


@lru_cache(maxsize=8)
def _index(canon_version, kb_version, profile):
    # Only in-memory data is cached. Atomic rebuilds invalidate the cache, and
    # no open SQLite handle prevents replacing a database under Windows.
    with closing(_read(canon_version[0])) as canon, closing(_read(kb_version[0])) as kb:
        return _Index(canon, kb, profile)


def scan_text(text: str, *, profile: str = "prophetic", book: str = "other",
              canon_db: Path | None = None, kb_db: Path | None = None,
              chapter: str | None = None) -> dict:
    """Scan a passage or the source section of a packet, without a hit limit."""
    index = _index(_version(canon_db or DATA / "scripture-canon.sqlite3"),
                   _version(kb_db or DATA / "knowledge-rules.sqlite3"), profile)
    result = {group: [] for group in GROUPS.values()}
    chapter = str(chapter).zfill(3) if chapter is not None else None
    for seg in segment_document(text, canon_db=canon_db):
        heading = re.match(r"# Chapter (\d+)\b", seg.text)
        if heading:
            chapter = heading[1].zfill(3)
        if seg.body_index is None:
            continue
        for hit in index.scan(seg.text, book, chapter, seg.seg_no):
            hit.update(seg_no=seg.seg_no, body_index=seg.body_index)
            result[GROUPS[hit["constraint_level"]]].append(hit)
    for hits in result.values():
        hits.sort(key=lambda h: (-h["cue_score"], -h["weight"], h["paragraph"], h["start"]))
    return result
