"""Read-only v2 Scripture lookups. Verse numbers stay in their original editions."""
from contextlib import closing
from pathlib import Path
import sqlite3

from . import ROOT
from .morphology import normalize_text

CANON_DB = ROOT / "data" / "scripture-canon.sqlite3"


def connect(path: Path = CANON_DB) -> sqlite3.Connection:
    """Caller owns the connection. Opening a missing file never creates it."""
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def _rows(path, query, args):
    with closing(connect(path)) as db:
        return [dict(row) for row in db.execute(query, args)]


def verses(code: str, ch: int, v: int, *, edition: str | None = None,
           db_path: Path = CANON_DB) -> list[dict]:
    """Include a verse bridge if the requested coordinate lies inside it."""
    return _rows(db_path, """
        SELECT edition,code,ch,first,last,text FROM verses
        WHERE code=? AND ch=? AND ? BETWEEN first AND last
        AND (? IS NULL OR edition=?) ORDER BY edition,first""",
        (code.upper(), ch, v, edition, edition))


def normalize_anchor(anchor: str) -> str:
    # Four TSK rows have purely numeric anchors, which the English tokenizer omits.
    return normalize_text(anchor) or anchor.strip().casefold()


def crossrefs(code: str, ch: int, v: int, *, db_path: Path = CANON_DB) -> list[dict]:
    """TSK coordinates follow the KJV. Preserve the source's reference syntax."""
    return _rows(db_path, """
        SELECT * FROM tsk_crossrefs WHERE src_code=? AND src_ch=? AND src_v=?
        ORDER BY rowid""", (code.upper(), ch, v))


def by_anchor(anchor: str, *, db_path: Path = CANON_DB) -> list[dict]:
    return _rows(db_path, """
        SELECT * FROM tsk_crossrefs WHERE anchor_norm=? ORDER BY rowid""",
        (normalize_anchor(anchor),))


def proper_names(query: str, *, db_path: Path = CANON_DB) -> list[dict]:
    """Exact spelling or listed alias in either language, including homonyms."""
    return _rows(db_path, """
        SELECT p.* FROM proper_names_canon p JOIN name_alias a USING(entity_id)
        WHERE a.spelling=? ORDER BY p.entity_id""", (query.strip().casefold(),))
