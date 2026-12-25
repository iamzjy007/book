"""Shared paths for the offline translation knowledge base."""
import os
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "bible-style.sqlite3"
SOURCES = ROOT / "maintenance" / "sources"


def scratch_dir() -> Path:
    """Return an absolute, writable temp root (D:\\AntigravityTemp\\translation-kb-v2 on Windows when D: exists)."""
    override = os.environ.get("TRANSLATION_KB_TEMP")
    if override:
        path = Path(override).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path
    if os.name == "nt" and Path("D:/").exists():
        path = Path(r"D:\AntigravityTemp\translation-kb-v2")
        path.mkdir(parents=True, exist_ok=True)
        return path
    path = (Path(tempfile.gettempdir()) / "translation-kb-v2").resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path
