"""Conservative English normalization for a shared WEB/KJV search index."""
from functools import lru_cache
import re

from . import ROOT
from .wordstudy import FORMS, WORD


@lru_cache(maxsize=1)
def _lexicon() -> tuple[dict[str, str], set[tuple[str, str]]]:
    forms = FORMS.copy()
    compounds = set()
    rows = (ROOT / "config" / "morphology.tsv").read_text(encoding="utf-8-sig")
    for number, line in enumerate(rows.splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        root, sep, variants = line.partition("\t")
        if not sep or not re.fullmatch("[a-z]+(?: [a-z]+)?", root) or not variants.strip():
            raise ValueError(f"Invalid morphology row {number}")
        if " " in root:
            compounds.add(tuple(root.split()))
        words = variants.split()
        if "*" in words:
            # Restrict suffix stripping to attested stems. E.g. forest, harvest,
            # tempest, priest and comparatives must never lose their endings.
            words.remove("*")
            stem = root.removesuffix("e")
            words.extend((stem + "eth", stem + "est"))
        for word in words:
            if not re.fullmatch("[a-z]+", word) or forms.setdefault(word, root) != root:
                raise ValueError(f"Invalid or conflicting form on row {number}: {word}")
    return forms, compounds


def normalize_token(token: str) -> str:
    """Normalize one word. Expansions can contain a space."""
    key = token.strip().casefold().replace("’", "'")
    return _lexicon()[0].get(key, key)


def normalize_tokens(text: str) -> tuple[str, ...]:
    """Use the legacy English tokenizer, expanding compounds into FTS tokens."""
    forms, compounds = _lexicon()
    words = WORD.findall(text.lower().replace("’", "'"))
    result = []
    i = 0
    while i < len(words):
        word = words[i]
        if i + 1 < len(words) and (word, words[i + 1]) in compounds:
            # The expanded phrase and the original compound must index alike.
            result.extend((word, words[i + 1]))
            i += 2
        else:
            result.extend(forms.get(word, word).split())
            i += 1
    return tuple(result)


def normalize_text(text: str) -> str:
    return " ".join(normalize_tokens(text))
