"""Shared paths for the offline translation knowledge base."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "bible-style.sqlite3"
SOURCES = ROOT / "maintenance" / "sources"
