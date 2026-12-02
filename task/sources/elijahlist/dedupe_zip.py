"""Remove duplicate member names from published-pages.recovered.zip (keep last)."""
from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "published-pages.recovered.zip"
DST = ROOT / "published-pages.deduped.zip"


def dedupe(src: Path, dst: Path) -> tuple[int, int]:
    seen: dict[str, bytes] = {}
    with zipfile.ZipFile(src, "r") as zf:
        for info in zf.infolist():
            seen[info.filename] = zf.read(info.filename)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as out:
        for name in sorted(seen):
            out.writestr(name, seen[name])
    with zipfile.ZipFile(src, "r") as zf:
        raw_count = len(zf.namelist())
    return raw_count, len(seen)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--src", type=Path, default=SRC)
    p.add_argument("--dst", type=Path, default=DST)
    a = p.parse_args()
    before, after = dedupe(a.src, a.dst)
    bad = zipfile.ZipFile(a.dst).testzip()
    print(f"members {before} -> {after}; testzip={bad}")


if __name__ == "__main__":
    main()