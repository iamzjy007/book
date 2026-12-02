"""Fetch missing {id}.html.txt into published-pages.deduped.zip via proxy."""
from __future__ import annotations

import argparse
import hashlib
import json
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
JSONL = ROOT / "articles.jsonl"
ZIP_PATH = ROOT / "published-pages.deduped.zip"
UA = "book-task-harvest/1.0 (+local research)"
DELAY = 0.35
ARTICLE_URL = "https://www.elijahlist.com/words/display_word/{id}"
ARTICLE_ALT = "https://www.elijahlist.com/words/display_word.html?ID={id}"


def configure_proxy(proxy: str | None) -> None:
    if not proxy:
        urllib.request.install_opener(urllib.request.build_opener())
        return
    handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
    urllib.request.install_opener(urllib.request.build_opener(handler))


def fetch_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def fetch_article(article_id: int) -> bytes:
    for url in (ARTICLE_URL.format(id=article_id), ARTICLE_ALT.format(id=article_id)):
        try:
            return fetch_bytes(url)
        except Exception:
            continue
    raise RuntimeError(f"fetch failed for {article_id}")


def missing_ids() -> list[int]:
    with zipfile.ZipFile(ZIP_PATH, "r") as zf:
        have = {n.removesuffix(".html.txt") for n in zf.namelist() if n.endswith(".html.txt")}
    ids = []
    for line in JSONL.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        aid = str(json.loads(line)["id"])
        if aid not in have:
            ids.append(int(aid))
    return sorted(ids)


def patch_jsonl(updates: dict[int, str]) -> None:
    lines = JSONL.read_text(encoding="utf-8").splitlines()
    out = []
    for line in lines:
        if not line.strip():
            continue
        rec = json.loads(line)
        aid = rec["id"]
        if aid in updates:
            rec["source_sha256"] = updates[aid]
            rec["source_copy"] = f"{ZIP_PATH.name}!{aid}.html.txt"
        out.append(json.dumps(rec, ensure_ascii=False))
    JSONL.write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--proxy", default="http://127.0.0.1:10808")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    missing = missing_ids()
    print(f"missing html in zip: {len(missing)}")
    if not missing:
        return
    if a.dry_run:
        print(missing)
        return
    configure_proxy(a.proxy)
    sha_updates: dict[int, str] = {}
    with zipfile.ZipFile(ZIP_PATH, "a", compression=zipfile.ZIP_DEFLATED) as zf:
        for i, aid in enumerate(missing, 1):
            raw = fetch_article(aid)
            name = f"{aid}.html.txt"
            zf.writestr(name, raw)
            sha_updates[aid] = hashlib.sha256(raw).hexdigest()
            print(f"{i}/{len(missing)} {aid} ({len(raw)} bytes)")
            time.sleep(DELAY)
    patch_jsonl(sha_updates)
    left = missing_ids()
    bad = zipfile.ZipFile(ZIP_PATH).testzip()
    with zipfile.ZipFile(ZIP_PATH, "r") as zf:
        n = len([n for n in zf.namelist() if n.endswith(".html.txt")])
    print(f"done; html members={n}; still missing={len(left)}; testzip={bad}")


if __name__ == "__main__":
    main()