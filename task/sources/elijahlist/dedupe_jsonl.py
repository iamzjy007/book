"""Keep last record per id in articles.jsonl; sync harvest-state fetched_ids."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
JSONL = ROOT / "articles.jsonl"
STATE = ROOT / "harvest-state.json"
BACKUP = ROOT / "articles.jsonl.pre-dedupe"


def main() -> None:
    lines = [l for l in JSONL.read_text(encoding="utf-8").splitlines() if l.strip()]
    by_id: dict[int, dict] = {}
    order: list[int] = []
    for line in lines:
        rec = json.loads(line)
        aid = rec["id"]
        if aid not in by_id:
            order.append(aid)
        by_id[aid] = rec
    if len(lines) == len(by_id):
        print(f"no duplicates ({len(by_id)} records)")
    else:
        BACKUP.write_text("\n".join(lines) + "\n", encoding="utf-8")
        out = "\n".join(json.dumps(by_id[i], ensure_ascii=False) for i in order) + "\n"
        JSONL.write_text(out, encoding="utf-8")
        print(f"deduped {len(lines)} -> {len(by_id)} lines; backup {BACKUP.name}")
    state = json.loads(STATE.read_text(encoding="utf-8"))
    state["fetched_ids"] = sorted(by_id)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"state synced: {len(by_id)} ids")


if __name__ == "__main__":
    main()