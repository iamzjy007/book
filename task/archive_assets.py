"""Immutable private release attachments. All archives carry a per-member digest."""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

from archive_state import TABLES, checksum, connect, line, read_json, record, rows, slug, within
from shared import REPO, TASK, require

PRIVATE_REPO = "iamzjy007/bookRelease"
REUSE = ("prophecy-archive", "elijah-list", "identity-network-selections",
         "newsletters-selections", "partner-emails-selections")
PARALLEL_FILES = ("分篇译文.jsonl", "对照审校.jsonl", "核校底本.jsonl.gz")
PRIORITY_EDITIONS = {
    "root:pistis-sophia": "pistis-sophia",
    "root:apocryphon-john": "apocryphon-john",
    "eclavis_a10:ECCA-818": "visio-pauli",
    "eclavis_a10:ECCA-850": "apocalypse-paul-coptic",
}
PRIORITY_DRAFTS = "task/translations/drafts/priority-apocrypha/"


def original_path(artifact):
    return artifact.get("local_path") or artifact.get("path")


def tag_name(tag):
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", tag), "invalid release tag")
    return tag


def files_in(root):
    return sorted(p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def eligible(db):
    return [r[0] for r in db.execute("""
      SELECT b.id FROM book b WHERE status='translated_self_reviewed'
      AND EXISTS(SELECT 1 FROM unit WHERE book_id=b.id)
      AND NOT EXISTS(SELECT 1 FROM unit WHERE book_id=b.id AND (body IS NULL OR status!='self_reviewed'))
      AND NOT EXISTS(SELECT 1 FROM review_queue WHERE book_id=b.id)
      ORDER BY b.id""")]


class Bundle:
    def __init__(self, path):
        self.path = path
        self.archive = zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED, allowZip64=True)
        self.members = {}

    def write(self, name, chunks, expected=None):
        require(name not in self.members and name != "checksums.json", "duplicate archive member: " + name)
        info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        digest = hashlib.sha256()
        with self.archive.open(info, "w", force_zip64=True) as out:
            for data in chunks:
                digest.update(data)
                out.write(data)
        value = digest.hexdigest()
        require(not expected or expected == value, "frozen file changed: " + name)
        self.members[name] = value

    def file(self, name, path, expected=None):
        require(path.is_file() and not path.is_symlink(), "missing source file: " + str(path))
        initial = path.stat()
        with path.open("rb") as f:
            self.write(name, iter(lambda: f.read(1024 * 1024), b""), expected)
        final = path.stat()
        require((initial.st_mtime_ns, initial.st_size) == (final.st_mtime_ns, final.st_size),
                "file changed during snapshot: " + str(path))

    def finish(self):
        info = zipfile.ZipInfo("checksums.json", (1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        self.archive.writestr(info, line(self.members))
        self.archive.close()
        return {"asset": self.path.name, "sha256": checksum(self.path), "bytes": self.path.stat().st_size}


def verify_bundle(path, expected):
    require(checksum(path) == expected, "attachment checksum mismatch: " + str(path))
    with zipfile.ZipFile(path) as z:
        members = json.loads(z.read("checksums.json"))
        require(len(z.namelist()) == len(members) + 1 and set(z.namelist()) == set(members) | {"checksums.json"},
                "attachment member list differs")
        for name, digest in members.items():
            with z.open(name) as f:
                h = hashlib.sha256()
                for block in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(block)
            require(h.hexdigest() == digest, "attachment member differs: " + name)


def make_book(t, s, bid, out, tag):
    book = t.execute("SELECT * FROM book WHERE id=?", (bid,)).fetchone()
    edition = json.loads(book["edition_json"])
    scope = edition["completeness"]
    require(scope["verified"] and scope["scope"], "missing verified edition scope: " + bid)
    originals = {}
    for a in edition["artifacts"]:
        require(original_path(a) and a.get("sha256"), "freeze a local original before archiving: " + bid)
        p = within(REPO, original_path(a))
        originals[p] = a["sha256"]
    require(originals, "empty source edition")
    source_id = book["source_record"].removeprefix("sqlite:sources/")
    same_source = source_id == bid and s.execute(
        "SELECT 1 FROM book WHERE id=? AND status='fulltext_online'", (bid,)).fetchone() is not None
    meta = {"book_id": bid, "title": book["title"], "revision": book["revision"], "scope": scope,
            "source_id": source_id, "source_revision": None, "source_sha256": book["source_sha256"],
            "stages": ["translations"], "tag": tag}
    if same_source:
        meta["stages"].append("sources")
        meta["source_revision"] = s.execute("SELECT revision FROM book WHERE id=?", (bid,)).fetchone()[0]
    owned = set(originals)
    group = bid.split(":")[-1]
    if bid in PRIORITY_EDITIONS:
        reader = within(REPO, PRIORITY_DRAFTS + PRIORITY_EDITIONS[bid] + ".md")
        text = reader.read_text("utf8")
        bodies = t.execute("SELECT id,body FROM unit WHERE book_id=? ORDER BY seq", (bid,))
        expected = "".join("\n## " + uid + "\n\n" + body + "\n" for uid, body in bodies)
        require(text[text.index("\n## "):] == expected, "reader differs from latest database edition: " + bid)
        owned.add(reader)
        for name in ("README.md", "复校术语.md", "Astra复校记录.md"):
            owned.add(within(REPO, PRIORITY_DRAFTS + name))
    if bid.startswith("modern:kim-clement:"):
        folder = within(TASK / "translations" / "kim-clement", group)
        owned.update(files_in(folder))
        parallel = folder / "分篇译文.jsonl"
        if parallel.exists():
            with parallel.open(encoding="utf8") as f:
                texts = {}
                for text in map(json.loads, f):
                    key = text["id"]
                    require(key not in texts, "duplicate reader unit")
                    texts[key] = hashlib.sha256(text["body"].encode()).hexdigest()
            require(texts == dict(t.execute("SELECT id,body_sha256 FROM unit WHERE book_id=?", (bid,))),
                    "reader differs from latest database edition: " + bid)
        if same_source:
            owned.update(files_in(within(TASK / "sources" / "kim-clement", group)))
    name = slug(bid) + f'-r{book["revision"]}.zip'
    bundle = Bundle(out / name)
    try:
        for stage in meta["stages"]:
            db = t if stage == "translations" else s
            for table in TABLES[stage]:
                if table != "baseline":
                    bundle.write(f"tables/{stage}/{table}.jsonl", (line(record(r)) for r in rows(db, table, bid)))
        bundle.write("edition.json", [line(meta)])
        def paragraphs():
            yield ("# " + book["title"] + "\n\n").encode()
            for u in t.execute("SELECT id,body FROM unit WHERE book_id=? ORDER BY seq", (bid,)):
                yield ("### " + u["id"] + "\n\n" + u["body"] + "\n\n").encode()
        bundle.write("reading/translation.md", paragraphs())
        for path in sorted(owned):
            rel = path.relative_to(REPO).as_posix()
            bundle.file("files/" + rel, path, originals.get(path))
        meta.update(bundle.finish())
    finally:
        bundle.archive.close()
    return meta, owned


def project_bundle(name, filemap, out):
    bundle = Bundle(out / (name + ".zip"))
    try:
        for member, path in sorted(filemap.items()):
            bundle.file(member, path)
        return bundle.finish()
    finally:
        bundle.archive.close()


def regular_files(paths):
    return {"files/" + p.relative_to(REPO).as_posix(): p for p in paths}


def dependencies(out, archived_paths, scratch, selected=None):
    """Keep active materials separate so ordinary book tasks fetch no serial data."""
    assets = {}
    selected = set(selected or ("kim-reuse","kim-working-files","elijah-inputs","elijah-work"))
    kim = TASK / "translations/kim-clement"
    reuse = [kim/group/name for group in REUSE for name in PARALLEL_FILES]
    if "kim-reuse" in selected and all(p.is_file() for p in reuse):
        assets["kim-reuse"] = project_bundle("kim-reuse", regular_files(reuse), out)
    others = [p for folder in (kim, TASK/"sources/kim-clement") for p in files_in(folder)
              if p not in archived_paths]
    if "kim-working-files" in selected and others:
        assets["kim-working-files"] = project_bundle("kim-working-files", regular_files(others), out)
    serial = TASK/"sources/elijahlist"
    inputs = [serial/n for n in ("articles.jsonl", "published-pages.zip", "index-manifest.jsonl", "harvest-state.json")]
    if "elijah-inputs" in selected and all(p.is_file() for p in inputs):
        inputs.extend(serial/name for name in ("published-pages.recovered.zip","published-pages.deduped.zip")
                      if (serial/name).is_file())
        stamps={p:(p.stat().st_size,p.stat().st_mtime_ns) for p in inputs}
        assets["elijah-inputs"] = project_bundle("elijah-inputs", regular_files(inputs), out)
        require(all((p.stat().st_size,p.stat().st_mtime_ns)==stamp for p,stamp in stamps.items()),
                "the source harvest advanced during the snapshot; retry after the current write")
    ledger = TASK/"translations/elijahlist/任务.sqlite3"
    if "elijah-work" in selected and ledger.is_file():
        copy = scratch/"serial.sqlite3"
        with closing(connect(ledger)) as src, closing(sqlite3.connect(copy)) as dst:
            src.backup(dst, pages=512)
            require(dst.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "serial snapshot integrity")
        from translations.elijahlist.reader import LATEST, article_md, next_ready, stats
        with closing(connect(copy)) as snapshot:
            snapshot.row_factory = sqlite3.Row
            counts = stats(snapshot)
            upcoming = next_ready(snapshot)
            pending = {str(row[0]) for row in snapshot.execute(
                "SELECT s.id FROM source_article s LEFT JOIN result r USING(id,version) "
                "WHERE s.status='ready' AND r.id IS NULL")}
            require(not pending or upcoming, "sync the serial queue before archiving")
            for row in snapshot.execute("SELECT r.* " + LATEST):
                data = json.loads(row["payload"])
                require(len(data["english"]) == len(data["paragraphs"]) == row["paragraphs"]
                        and data["review_note"].strip() and data["version"] == row["version"],
                        f"incomplete serial result {row['id']}")
                reader = within(ledger.parent, row["file"])
                if reader.exists():
                    text = article_md(data).replace("\r\n", "\n").replace("\r", "\n")
                    require(reader.read_text("utf8") == text, f"local reader differs: {reader}")
        files = {}
        files["files/" + ledger.relative_to(REPO).as_posix()] = copy
        checkpoints = Path(os.getenv("LOCALAPPDATA") or Path.home()/".cache")/"ElijahListTranslations/work"
        for folder in checkpoints.glob("*"):
            if folder.name.partition("-")[0] in pending and folder.is_dir() and not folder.is_symlink():
                for p in folder.glob("*.json"):
                    if p.name.startswith(("draft-", "review-")):
                        files["work/"+p.relative_to(checkpoints).as_posix()] = p
        assets["elijah-work"] = dict(project_bundle("elijah-work", files, out),
                                    finished=counts["finished"], ready=counts["ready"],
                                    next_id=upcoming["id"] if upcoming else None,
                                    checkpoints=len(files)-1)
    return assets


def gh(*args, capture=True):
    program = os.environ.get("BOOK_GH") or shutil.which("gh")
    require(program, "GitHub CLI is required for remote releases; set BOOK_GH to your authenticated gh executable")
    return subprocess.run([program, *map(str, args)], check=True, capture_output=capture, text=True,
                          encoding="utf-8", errors="replace").stdout


def private_remote():
    info = json.loads(gh("repo", "view", PRIVATE_REPO, "--json", "nameWithOwner,isPrivate"))
    require(info["nameWithOwner"].lower() == PRIVATE_REPO.lower() and info["isPrivate"], "expected private archive repository")


def locate(store, tag, entry):
    name = entry["asset"]
    require(name == Path(name).name, "invalid attachment filename")
    path = within(store, f"assets/{tag_name(tag)}/{name}")
    if not path.is_file():
        private_remote()
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as td:
            gh("release", "download", tag, "-R", PRIVATE_REPO, "--pattern", name, "--dir", td)
            downloaded = Path(td)/name
            verify_bundle(downloaded, entry["sha256"])
            os.replace(downloaded, path)
    require(checksum(path) == entry["sha256"], "cached attachment differs: " + name)
    return path


def extract_files(path, root, workers=None, prefixes=("files/",), skip=()):
    """Install missing or identical files, never replace a divergent local edit."""
    with zipfile.ZipFile(path) as z:
        hashes = json.loads(z.read("checksums.json"))
        for name, digest in hashes.items():
            if not name.startswith(prefixes) or name in skip:
                continue
            prefix, rel = name.split("/", 1)
            target_root = workers if prefix == "work" else root
            require(target_root is not None, "missing worker directory")
            dest = within(target_root, rel)
            if dest.exists():
                require(dest.is_file() and checksum(dest) == digest, "local file differs: " + str(dest))
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
                tmp = Path(f.name)
            try:
                with tmp.open("wb") as f:
                    with z.open(name) as src:
                        shutil.copyfileobj(src, f)
                require(checksum(tmp) == digest, "extracted file differs: " + name)
                try:
                    os.link(tmp, dest)
                except FileExistsError:
                    require(checksum(dest) == digest, "concurrent local change: " + str(dest))
            finally:
                tmp.unlink(missing_ok=True)
