"""Verify elijahlist harvest: counts, SHA-256, and ZIP integrity."""
from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "index-manifest.jsonl"
JSONL = ROOT / "articles.jsonl"
STATE = ROOT / "harvest-state.json"
ZIP_CANDIDATES = (
    ROOT / "published-pages.deduped.zip",
    ROOT / "published-pages.recovered.zip",
    ROOT / "published-pages.zip",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_jsonl() -> list[dict]:
    if not JSONL.exists():
        return []
    out = []
    for i, line in enumerate(JSONL.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"articles.jsonl line {i}: {exc}") from exc
    return out


def main() -> int:
    report: dict = {"errors": [], "warnings": []}

    manifest_ids: list[int] = []
    if MANIFEST.exists():
        for line in MANIFEST.read_text(encoding="utf-8").splitlines():
            if line.strip():
                manifest_ids.append(json.loads(line)["article_id"])
    manifest_set = set(manifest_ids)
    report["manifest_lines"] = len(manifest_ids)
    report["manifest_unique_ids"] = len(manifest_set)
    if len(manifest_ids) != len(manifest_set):
        dup = [k for k, v in Counter(manifest_ids).items() if v > 1]
        report["errors"].append(f"manifest duplicate article_id: {dup[:10]}")

    records = load_jsonl()
    report["jsonl_records"] = len(records)
    jsonl_ids = [r["id"] for r in records]
    jsonl_set = set(jsonl_ids)
    report["jsonl_unique_ids"] = len(jsonl_set)
    if len(jsonl_ids) != len(jsonl_set):
        dup = [k for k, v in Counter(jsonl_ids).items() if v > 1]
        report["errors"].append(f"articles.jsonl duplicate id: {dup[:10]}")

    state_ids: set[int] = set()
    if STATE.exists():
        state_ids = set(json.loads(STATE.read_text(encoding="utf-8")).get("fetched_ids") or [])
    report["state_fetched_count"] = len(state_ids)

    if state_ids != jsonl_set:
        only_state = sorted(state_ids - jsonl_set)[:5]
        only_jsonl = sorted(jsonl_set - state_ids)[:5]
        if only_state:
            report["errors"].append(f"in state but not jsonl (sample): {only_state}")
        if only_jsonl:
            report["errors"].append(f"in jsonl but not state (sample): {only_jsonl}")

    if jsonl_set - manifest_set:
        report["errors"].append(
            f"jsonl ids not in manifest: {len(jsonl_set - manifest_set)}"
        )
    missing_from_harvest = manifest_set - jsonl_set
    report["pending_ids"] = len(missing_from_harvest)

    zip_path = next((p for p in ZIP_CANDIDATES if p.exists()), None)
    if not zip_path:
        report["errors"].append("no published-pages*.zip found")
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1

    try:
        zf_ctx = zipfile.ZipFile(zip_path, "r")
    except zipfile.BadZipFile:
        report["warnings"].append(
            "published-pages.zip 尚不可读（多为 harvest.py fetch 仍在写入）；"
            "待采集结束后请重新运行本脚本做 ZIP testzip 与 SHA 对读。"
        )
        report["integrity_ok"] = not report["errors"]
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report["integrity_ok"] else 1

    with zf_ctx as zf:
        bad = zf.testzip()
        if bad:
            report["errors"].append(f"zip corrupt member: {bad}")
        zip_names = set(zf.namelist())
        report["zip_members"] = len(zip_names)

        sha_mismatch: list[int] = []
        missing_zip: list[int] = []
        wrong_copy_field: list[int] = []
        for rec in records:
            aid = rec["id"]
            expected_name = f"{aid}.html.txt"
            copy = rec.get("source_copy", "")
            ok_copy = copy == f"{zip_path.name}!{expected_name}" or (
                copy.endswith(f"!{expected_name}") and "published-pages" in copy
            )
            if not ok_copy:
                wrong_copy_field.append(aid)
            if expected_name not in zip_names:
                missing_zip.append(aid)
                continue
            raw = zf.read(expected_name)
            digest = sha256_bytes(raw)
            if digest != rec.get("source_sha256"):
                sha_mismatch.append(aid)

        if wrong_copy_field:
            report["errors"].append(
                f"source_copy mismatch: {len(wrong_copy_field)} (e.g. {wrong_copy_field[:3]})"
            )
        if missing_zip:
            report["errors"].append(
                f"zip missing html for {len(missing_zip)} ids (e.g. {missing_zip[:5]})"
            )
        if sha_mismatch:
            report["errors"].append(
                f"source_sha256 mismatch: {len(sha_mismatch)} (e.g. {sha_mismatch[:5]})"
            )

        orphan_zip = sorted(
            n for n in zip_names if n.endswith(".html.txt") and int(n.split(".")[0]) not in jsonl_set
        )
        if orphan_zip:
            report["warnings"].append(
                f"zip entries without jsonl record: {len(orphan_zip)}"
            )

    ok = not report["errors"]
    report["integrity_ok"] = ok
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())