"""Identify reusable, source-verified paragraphs in the Kim Clement editions.

match(article, paragraphs) uses zero-based target indices in matches; the
paragraph number in each citation is one-based in the Kim source edition.
"""

import gzip
import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path


KIM = Path(__file__).resolve().parent.parent / "kim-clement"
ARCHIVES = (
    "elijah-list",
    "prophecy-archive",
    "identity-network-selections",
    "newsletters-selections",
    "partner-emails-selections",
)
PUNCTUATION = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"'})
SPACE_BEFORE_PUNCT = re.compile(r"\s+([,.;:!?%\)\]])")
SPACE_AFTER_OPEN = re.compile(r"([\(\[])\s+")
CONTACT_GAP = re.compile(r"^(Email|Website):(?:Ã‚Â|Â)\s+", re.I)
PUBLICITY = re.compile(
    r"subscribe|donat(?:e|ion)|subscriber|click here|email list|visit our website|"
    r"to order|available (?:from|at)|online (?:store|shop)|shipping|advertis|"
    r"customer service|partner with us|support the (?:elijah|work|ministry)|"
    r"copyright|all rights reserved|(?:founder|director|president) of |"
    r"for more information|about (?:the author|our guest)|"
    r"\b(?:https?://|www\.|[\w.+-]+@[\w.-]+)",
    re.I,
)
SCRIPTURE_REFERENCE = re.compile(r"\b\d{1,3}:\d{1,3}\b")


def _key(text):
    # Compare words, numbers and their case exactly. Only undo equivalent
    # typography and whitespace introduced by extracting inline HTML.
    value = unicodedata.normalize("NFC", text).translate(PUNCTUATION)
    value = CONTACT_GAP.sub(r"\1: ", value)
    value = " ".join(value.split())
    return SPACE_AFTER_OPEN.sub(r"\1", SPACE_BEFORE_PUNCT.sub(r"\1", value))


def _read_rows(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class KimOverlap:
    def __init__(self, root=KIM):
        self.editions = {}
        self.parallel = defaultdict(list)
        for project in ARCHIVES:
            directory = Path(root) / project
            reviews = {r["id"]: r for r in _read_rows(directory / "对照审校.jsonl")}
            texts = {r["id"]: r for r in _read_rows(directory / "分篇译文.jsonl")}
            for source in _read_rows(directory / "核校底本.jsonl.gz"):
                ident = source["id"]
                record, review = texts[ident], reviews[ident]
                body = review["body"]
                if (record.get("review") != "self_reviewed"
                        or not (_sha("\n\n".join(source["paragraphs"])) == source["source_sha256"]
                                == record["source_sha256"] == review["source_sha256"])
                        or _sha(body) != review["body_sha256"]
                        or _sha(record["body"]) != record["body_sha256"]):
                    continue
                if record["body"] != body and not record["body"].startswith(
                        body + "\n\n〔根据原站链接或嵌图补入"):
                    continue
                en = tuple(_key(p) for p in source["paragraphs"])
                zh = body.split("\n\n")
                # Some newsletter reviews reconstruct multi-column reading
                # order. There is no safe positional alignment for those.
                if not en or len(en) != len(zh) or len(en) != record["translated_paragraphs"]:
                    continue
                edition = (project, ident)
                self.editions[edition] = (en, zh, record["title"], record["title_zh"],
                                          record.get("credit", ""), record.get("credit_zh", ""))
                for i, paragraph in enumerate(en):
                    # A signature, mailing-list footer or generic exhortation
                    # is insufficient evidence of an independent reprint.
                    if (len(paragraph) >= 120 and len(paragraph.split()) >= 22
                            and not PUBLICITY.search(paragraph)
                            and "〔" not in zh[i] and "译注" not in zh[i]):
                        self.parallel[paragraph].append((edition, i))

    def match(self, article, paragraphs):
        keys = tuple(_key(p) for p in paragraphs)
        same = ("elijah-list", "el-" + str(article["id"]))
        direct = self.editions.get(same)
        matches = {}
        candidates = set()
        title_zh = credit_zh = ""
        status = "none"

        def record(target, edition, pos):
            matches[target] = {"zh": self.editions[edition][1][pos],
                               "project": edition[0], "id": edition[1], "paragraph": pos + 1}
            candidates.add(edition)

        if direct:
            en, _, title, translated_title, credit, translated_credit = direct
            candidates.add(same)
            title_same = bool(title) and _key(article.get("title") or "") == _key(title)
            credit_same = bool(credit) and _key(article.get("displayed_author") or "") == _key(credit)
            if title_same:
                title_zh = translated_title
            if credit_same:
                credit_zh = translated_credit
            status = "exact" if keys == en and title_same and credit_same else "partial"
            for old, new, count in SequenceMatcher(None, en, keys, autojunk=False).get_matching_blocks():
                for offset in range(count):
                    record(new + offset, same, old + offset)

        other = []
        hits_by_edition = defaultdict(set)
        for i, paragraph in enumerate(keys):
            if i in matches:
                continue
            options = self.parallel.get(paragraph, ())
            # Exclude stock language found across many editions. Conflicting
            # Chinese renderings require editorial selection for this context.
            if not options or len(options) > 5:
                continue
            translations = {self.editions[edition][1][pos] for edition, pos in options}
            if len(translations) == 1:
                other.append((i, paragraph, options))
                for edition, _ in options:
                    hits_by_edition[edition].add(paragraph)
        for i, paragraph, options in other:
            # A single short Bible quotation or aphorism shared by different
            # writers does not establish an overlap with a Kim edition.
            corroborated = [item for item in options if len(hits_by_edition[item[0]]) >= 2]
            if corroborated:
                record(i, *corroborated[0])
            elif len(paragraph.split()) >= 60 and not SCRIPTURE_REFERENCE.search(paragraph):
                record(i, *options[0])
        if status == "none" and matches:
            status = "partial"
        return {"status": status, "publication_id": same[1] if direct else None,
                "title_zh": title_zh, "credit_zh": credit_zh, "matches": matches,
                "candidates": [{"project": p, "id": k} for p, k in sorted(candidates)]}
