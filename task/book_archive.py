"""Publish completed editions and hand off active SQLite tasks as private JSONL."""
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from contextlib import ExitStack, closing
from pathlib import Path

import archive_assets as assets
import archive_state as state
from shared import REPO, TASK, require


def catalog(store, tag):
    return state.read_json(store / "archives" / (assets.tag_name(tag) + ".json"))


def schema(db):
    for statement in state.EXTRA_SQL.split(";"):
        if statement.strip():
            db.execute(statement)


def trim(db, stage, entry):
    bid = entry["book_id"]
    version = review = 0
    if stage == "translations":
        version = db.execute("SELECT COALESCE(MAX(id),0) FROM translation_version WHERE book_id=?", (bid,)).fetchone()[0]
        review = db.execute("SELECT COALESCE(MAX(r.id),0) FROM unit_review r JOIN translation_version v "
                            "ON r.version_id=v.id WHERE v.book_id=?", (bid,)).fetchone()[0]
        db.execute("DELETE FROM unit_review WHERE version_id IN (SELECT id FROM translation_version WHERE book_id=?)", (bid,))
        db.execute("DELETE FROM translation_version WHERE book_id=?", (bid,))
        db.execute("DELETE FROM unit WHERE book_id=?", (bid,))
    else:
        db.execute("DELETE FROM attempt WHERE book_id=?", (bid,))
        db.execute("DELETE FROM locator WHERE book_id=? AND kind!='fulltext'", (bid,))
    db.execute("INSERT INTO archived_receipt SELECT request_key,payload_sha256,subject,revision,created_at FROM receipt WHERE subject=?", (bid,))
    db.execute("DELETE FROM receipt WHERE subject=?", (bid,))
    db.execute("INSERT INTO archived_book VALUES(?,?,?,?,?,?)", (bid,entry["tag"],entry["asset"],entry["sha256"],version,review))


def expand(db, stage, bid, bundle):
    """Keep current book metadata, priorities and full-text locators; restore cold rows."""
    ref = state.archived(db, bid)
    require(ref is not None, "book is already active: " + bid)
    with zipfile.ZipFile(bundle) as z:
        for table in state.TABLES[stage]:
            if table in ("baseline", "book", "priority_queue"):
                continue
            with z.open(f"tables/{stage}/{table}.jsonl") as f:
                items = map(json.loads, f)
                if table == "locator":
                    items = (r for r in items if r["kind"] != "fulltext")
                state.insert_rows(db, table, items)
    db.execute("DELETE FROM archived_receipt WHERE subject=?", (bid,))
    db.execute("DELETE FROM archived_book WHERE book_id=?", (bid,))


def previous(dest):
    return dest.with_name(".previous-" + dest.name)


def recover(dest):
    old = previous(dest)
    if old.exists() and not dest.exists():
        os.replace(old, dest)


def install(directory, dest, scratch):
    # The old tree stays available through an interrupted swap.
    dest.parent.mkdir(parents=True, exist_ok=True)
    recover(dest)
    old = previous(dest)
    if old.exists():
        require(dest.exists(), "missing active checkout")
        os.replace(old, scratch / ("superseded-" + dest.name))
    if dest.exists():
        os.replace(dest, old)
    try:
        os.replace(directory, dest)
    except BaseException:
        recover(dest)
        raise


def asset_entries(index):
    return [*index["books"], *index["resources"].values()]


def finish_prepare(store, transaction, scratch):
    """Roll forward an interrupted installation of a fully verified generation."""
    journal=state.read_json(transaction/"transaction.json")
    index=journal["index"]
    tag=assets.tag_name(index["tag"])
    stored=store/"assets"/tag
    stored.parent.mkdir(parents=True,exist_ok=True)
    if not stored.exists():
        os.replace(transaction/"assets",stored)
    for item in asset_entries(index):
        assets.verify_bundle(stored/item["asset"],item["sha256"])
    for stage in state.STAGES:
        dest=store/"active"/stage
        recover(dest)
        manifest=dest/"manifest.json"
        current=state.checksum(manifest) if manifest.exists() else None
        if current!=index["active"][stage]:
            require(current==journal["previous"][stage], "private manifest advanced during prepare")
            install(transaction/"active"/stage,dest,scratch)
    deps=store/"archives"/"dependencies.json"
    latest=state.read_json(deps) if deps.exists() else {}
    latest.update({k:{**v,"tag":tag} for k,v in index["resources"].items()})
    state.write_json(deps,latest)
    state.write_json(store/"archives"/(tag+".json"),index)
    os.replace(transaction,scratch/"installed-transaction")
    return index


def prepare(store, args):
    tag = assets.tag_name(args.tag)
    index_file = store/"archives"/(tag+".json")
    transaction=store/".work"/("prepared-"+tag)
    if transaction.exists():
        with tempfile.TemporaryDirectory(dir=store/".work") as td:
            return finish_prepare(store,transaction,Path(td))
    if index_file.exists():
        index = catalog(store, tag)
        require(set(args.book or []) in (set(), {b["book_id"] for b in index["books"]}), "release already prepared with a different selection")
        if args.only_resource:
            require(not index["books"] and set(args.only_resource)==set(index["resources"]), "tag already prepared with different resources")
        for item in asset_entries(index):
            assets.verify_bundle(assets.locate(store, tag, item),item["sha256"])
        return index
    with tempfile.TemporaryDirectory(prefix="prepare-", dir=store/".work") as td, ExitStack() as stack:
        tmp = Path(td)
        output = tmp/"assets"
        output.mkdir()
        copies = {}
        before = {}
        for stage in state.STAGES:
            path = TASK/stage/"state.sqlite3"
            db = stack.enter_context(closing(sqlite3.connect(tmp/(stage+".sqlite3"))))
            db.row_factory = sqlite3.Row
            with closing(state.connect(path)) as source:
                source.backup(db, pages=512)
            db.execute("PRAGMA foreign_keys=ON")
            current = store/"active"/stage/"manifest.json"
            if current.is_file():
                require(state.exists(db,"archive_checkout") and db.execute("SELECT base FROM archive_checkout").fetchone()[0]
                        == state.checksum(current), "active checkout is behind its private manifest: " + stage)
            schema(db)
            copies[stage] = db
            before[stage] = state.snapshot(db,stage)
        t,s = copies["translations"],copies["sources"]
        eligible = assets.eligible(t)
        require(not (args.only_resource and (args.book or args.resources)), "select only resources or a book batch")
        selected = [] if args.only_resource else sorted(set(args.book or eligible))
        require((args.only_resource or selected) and set(selected) <= set(eligible), "no eligible selection; run candidates for latest-version review coverage")
        entries, owned = [],set()
        for bid in selected:
            entry, paths = assets.make_book(t,s,bid,output,tag)
            entries.append(entry)
            owned.update(paths)
        resources = assets.dependencies(output,owned,tmp,args.only_resource) if args.resources or args.only_resource else {}
        if args.only_resource:
            require(set(resources)==set(args.only_resource), "a requested resource is unavailable on this machine")
        index = {"format":1,"tag":tag,"repository":assets.PRIVATE_REPO,"books":entries,"resources":resources,
                 "before":before,"active":{}}
        for item in asset_entries(index):
            assets.verify_bundle(output/item["asset"],item["sha256"])
        for stage,db in copies.items():
            selected_entries = [e for e in entries if stage in e["stages"]]
            for entry in selected_entries:
                trim(db,stage,entry)
            db.commit()
            target = tmp/"active"/stage
            index["active"][stage] = state.snapshot(db,stage,target)
            fresh = tmp/("rebuilt-"+stage+".sqlite3")
            state.build(target,stage,fresh)
            with closing(state.connect(fresh,"rw")) as rebuilt:
                for entry in selected_entries:
                    expand(rebuilt,stage,entry["book_id"],output/entry["asset"])
                require(state.snapshot(rebuilt,stage)==before[stage], f"{stage} lossless round-trip failed")
                require(not list(rebuilt.execute("PRAGMA foreign_key_check")), "foreign-key mismatch")
        ready=tmp/"verified-generation"
        ready.mkdir()
        os.replace(tmp/"active",ready/"active")
        os.replace(output,ready/"assets")
        previous_hashes={}
        for stage in state.STAGES:
            manifest=store/"active"/stage/"manifest.json"
            previous_hashes[stage]=state.checksum(manifest) if manifest.exists() else None
        state.write_json(ready/"transaction.json",{"index":index,"previous":previous_hashes})
        os.replace(ready,transaction)
        return finish_prepare(store,transaction,tmp)


def download_check(store,index):
    tag = index["tag"]
    details = json.loads(assets.gh("release","view",tag,"-R",assets.PRIVATE_REPO,"--json","assets"))
    remote = {item["name"]:item for item in details["assets"]}
    expected = {"index.json":state.checksum(store/"archives"/(tag+".json"))}
    expected.update({item["asset"]:item["sha256"] for item in asset_entries(index)})
    checkpoint = store/".work"/("download-"+tag+".json")
    previous = state.read_json(checkpoint) if checkpoint.is_file() else {}
    for name,digest in expected.items():
        item=remote.get(name)
        require(item and item["state"]=="uploaded", "remote attachment is incomplete: "+name)
        server_digest=item.get("digest")
        require(not server_digest or server_digest=="sha256:"+digest, "remote digest differs: "+name)
        identity=[item["id"],digest]
        if previous.get(name)==identity:
            continue
        with tempfile.TemporaryDirectory(dir=store/".work") as td:
            assets.gh("release","download",tag,"-R",assets.PRIVATE_REPO,"--pattern",name,"--dir",td)
            path=Path(td)/name
            if name=="index.json":
                require(state.checksum(path)==digest,"remote index differs")
            else:
                assets.verify_bundle(path,digest)
        previous[name]=identity
        state.write_json(checkpoint,previous)
    checkpoint.unlink(missing_ok=True)


def publish(store,tag):
    index = catalog(store,tag)
    assets.private_remote()
    view_args=("release","view",tag,"-R",assets.PRIVATE_REPO,"--json","isDraft,assets")
    try:
        details=json.loads(assets.gh(*view_args))
    except subprocess.CalledProcessError as exc:
        stderr=(exc.stderr or "").lower()
        if "release not found" not in stderr and "http 404" not in stderr:
            raise
        notes = "分书原文、译文、审校记录和换机资料。附件校验值见 index.json。"
        serial = index["resources"].get("elijah-work")
        if serial and "finished" in serial and not index["books"]:
            notes = (f"《以利亚名录》累计快照，已定稿 {serial['finished']:,} 篇，"
                     f"待译 {serial['ready']-serial['finished']:,} 篇。"
                     "使用 book 的 task/translations/elijahlist/run.py status 恢复专库，"
                     "verify 校验，export 按需导出。续译采用 translation-kb。校验值见 index.json。")
        assets.gh("release","create",tag,"-R",assets.PRIVATE_REPO,"--draft","--title",tag,
                  "--verify-tag","--notes",notes)
        details=json.loads(assets.gh(*view_args))
    remote = {item["name"]:item for item in details["assets"]}
    with tempfile.TemporaryDirectory(dir=store/".work") as td:
        manifest = Path(td)/"index.json"
        shutil.copyfile(store/"archives"/(tag+".json"),manifest)
        local = [assets.locate(store,tag,e) for e in asset_entries(index)]+[manifest]
        for path in local:
            item=remote.get(path.name)
            if item and item["state"]=="uploaded":
                require(item["size"]==path.stat().st_size, "existing release asset has a different size: "+path.name)
                continue
            require(details["isDraft"], "published release is incomplete; use a new tag")
            if item:
                require(item["state"]=="starter" and not item["size"], "unexpected remote asset state: "+path.name)
            assets.gh("release","upload",tag,path,"-R",assets.PRIVATE_REPO,*(["--clobber"] if item else []))
    download_check(store,index)
    if details["isDraft"]:
        assets.gh("release","edit",tag,"-R",assets.PRIVATE_REPO,"--draft=false")
    state.write_json(store/".verified"/(tag+".json"),{"index":state.checksum(store/"archives"/(tag+".json"))})


def verified(store,tag):
    marker = store/".verified"/(tag+".json")
    require(marker.is_file() and state.read_json(marker)["index"] == state.checksum(store/"archives"/(tag+".json")),
            "publish and download-verify the private release before retiring live data")


def activate(store,tag):
    index = catalog(store,tag)
    verified(store,tag)
    for stage in state.STAGES:
        path = TASK/stage/"state.sqlite3"
        require(state.checksum(store/"active"/stage/"manifest.json")==index["active"][stage], "private stage has advanced: "+stage)
        with closing(state.connect(path,"rw")) as db:
            db.execute("BEGIN IMMEDIATE")
            with db:
                schema(db)
                base = db.execute("SELECT base FROM archive_checkout").fetchone()
                if base and base[0]==index["active"][stage]:
                    continue
                require(state.snapshot(db,stage)==index["before"][stage], f"{stage} advanced since prepare; keep local progress")
                for e in index["books"]:
                    if stage in e["stages"]:
                        trim(db,stage,e)
                require(state.snapshot(db,stage)==index["active"][stage], "cutover content differs")
                db.execute("DELETE FROM archive_checkout")
                db.execute("INSERT INTO archive_checkout VALUES(?)",(index["active"][stage],))
            db.execute("VACUUM")


def handoff(store,stage):
    path = TASK/stage/"state.sqlite3"
    dest = store/"active"/stage
    recover(dest)
    current = state.checksum(dest/"manifest.json")
    with closing(state.connect(path,"rw")) as db, tempfile.TemporaryDirectory(dir=store/".work") as td:
        db.execute("BEGIN IMMEDIATE")
        with db:
            require(state.exists(db,"archive_checkout"), "activate a verified checkout before handoff")
            base = db.execute("SELECT base FROM archive_checkout").fetchone()[0]
            temp = Path(td)
            new = temp/"new"
            after = state.snapshot(db,stage,new)
            require(current in (base,after), "private manifest and local progress diverged; preserve both and reconcile before exporting")
            if current != after:
                install(new,dest,temp)
            db.execute("UPDATE archive_checkout SET base=?",(after,))
            return after


def refresh(store,stage):
    path = TASK/stage/"state.sqlite3"
    manifest = store/"active"/stage
    recover(manifest)
    if not path.exists():
        return str(state.active_db(stage,store))
    incoming = state.checksum(manifest/"manifest.json")
    with tempfile.TemporaryDirectory(dir=store/".work") as td, closing(state.connect(path,"rw")) as db:
        require(state.exists(db,"archive_checkout"), "existing legacy database requires verified activation")
        if db.execute("SELECT base FROM archive_checkout").fetchone()[0]==incoming:
            return str(path)
        fresh = Path(td)/"incoming.sqlite3"
        state.build(manifest,stage,fresh)
        db.execute("ATTACH DATABASE ? AS incoming",(str(fresh),))
        db.execute("BEGIN IMMEDIATE")
        with db:
            base = db.execute("SELECT base FROM main.archive_checkout").fetchone()[0]
            require(state.snapshot(db,stage)==base, "unexported local changes; refusing to replace them")
            tables = state.TABLES[stage]+state.EXTRA
            for table in reversed(tables):
                db.execute("DELETE FROM main."+table)
            for table in tables:
                db.execute(f"INSERT INTO main.{table} SELECT * FROM incoming.{table}")
            require(state.snapshot(db,stage)==incoming, "refresh content differs")
            db.execute("UPDATE main.archive_checkout SET base=?",(incoming,))
    return str(path)


def materialize(store,name,root=REPO,workers=None):
    item = state.read_json(store/"archives"/"dependencies.json")[name]
    path = assets.locate(store,item["tag"],item)
    workers = workers or Path(os.getenv("LOCALAPPDATA") or Path.home()/".cache")/"ElijahListTranslations/work"
    # Earlier serial bundles also included the tracked README. The program checkout owns it.
    skip=("files/task/translations/elijahlist/README.md",) if name=="elijah-work" else ()
    assets.extract_files(path,root,workers,("files/","work/"),skip)


def serial_inputs(command):
    """On a new machine retrieve only the dependencies needed by this entry point."""
    store=state.store_dir()
    required={"elijah-work":[TASK/"translations/elijahlist/任务.sqlite3"]}
    ledger = required["elijah-work"][0]
    dependencies = store/"archives/dependencies.json"
    if ledger.is_file() and dependencies.is_file():
        entry = state.read_json(dependencies).get("elijah-work", {})
        if entry.get("checkpoint_rows"):
            from translations.elijahlist import handoff
            with closing(state.connect(ledger)) as db:
                installed = handoff.exists(db) and db.execute("SELECT count(*) FROM handoff").fetchone()[0]
            if not installed:
                (store/".work").mkdir(exist_ok=True)
                with tempfile.TemporaryDirectory(dir=store/".work") as td:
                    root = Path(td)
                    materialize(store, "elijah-work", root, root/"workers")
                    handoff.merge_snapshot(ledger, root/"task/translations/elijahlist/任务.sqlite3")
    if command not in ("status","scale","resume","export","index"):
        required["elijah-inputs"]=[TASK/"sources/elijahlist"/n for n in ("articles.jsonl","published-pages.zip","index-manifest.jsonl")]
        required["kim-reuse"]=[TASK/"translations/kim-clement"/g/n for g in assets.REUSE for n in assets.PARALLEL_FILES]
    for name,files in required.items():
        if any(not p.is_file() for p in files):
            if (store/"archives/dependencies.json").is_file():
                materialize(store,name)
            elif (TASK/"translations/state.sqlite3").is_file():
                with closing(state.connect(TASK/"translations/state.sqlite3")) as db:
                    require(not state.exists(db,"archive_checkout"), "missing private serial materials; set BOOK_RELEASE_DIR")


def reopen(store,stage,bid):
    path = state.active_db(stage,store)
    with closing(state.connect(path,"rw")) as db:
        ref = state.archived(db,bid)
        if not ref:
            return
        bundle = assets.locate(store,ref["tag"],ref)
        db.execute("BEGIN IMMEDIATE")
        with db:
            current = state.archived(db,bid)
            require(current and current["sha256"]==ref["sha256"], "archive pointer changed")
            expand(db,stage,bid,bundle)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private",type=Path,help="private bookRelease checkout; defaults to BOOK_RELEASE_DIR or sibling")
    sub = p.add_subparsers(dest="command",required=True)
    sub.add_parser("candidates")
    for cmd in ("prepare","publish","activate","verify-release","retire-files","check","deliver"):
        c=sub.add_parser(cmd)
        c.add_argument("tag")
        if cmd=="prepare":
            c.add_argument("--book",action="append",help="repeat to select a finalized edition")
            c.add_argument("--resources",action="store_true",help="also snapshot active material, serial and reuse dependencies")
            c.add_argument("--only-resource",action="append",choices=("elijah-work","elijah-inputs","kim-reuse","kim-working-files"),
                           help="publish a task snapshot independently of a finished book")
        if cmd=="deliver":
            c.add_argument("--from-store",type=Path,help="copy an already verified local preparation into this private checkout")
    for cmd in ("handoff","refresh"):
        sub.add_parser(cmd).add_argument("--stage",choices=state.STAGES)
    c=sub.add_parser("reopen")
    c.add_argument("stage",choices=state.STAGES)
    c.add_argument("book")
    c=sub.add_parser("files")
    c.add_argument("tag")
    c.add_argument("book")
    c.add_argument("--destination",type=Path,default=REPO)
    c=sub.add_parser("materialize")
    c.add_argument("name")
    c.add_argument("--destination",type=Path,default=REPO)
    c.add_argument("--worker-directory",type=Path)
    a = p.parse_args()
    store = state.store_dir(a.private)
    require(store!=REPO and REPO not in store.parents, "private data belongs outside the public checkout")
    if a.command=="candidates":
        with closing(state.connect(TASK/"translations/state.sqlite3")) as db:
            print("\n".join(assets.eligible(db)))
        return
    require(store.is_dir(), "private checkout does not exist: "+str(store))
    (store/".work").mkdir(exist_ok=True)
    if hasattr(a,"tag"):
        assets.tag_name(a.tag)
    with state.file_lock(store/".work"/"archive.lock"):
        if a.command=="deliver":
            from archive_delivery import copy_generation,stage_manifests,track_manifests,validate_remote
            validate_remote(store)
            if a.from_store and a.from_store.resolve()!=store:
                copy_generation(a.from_store.resolve(),store,a.tag)
            head=stage_manifests(store,a.tag)
            publish(store,a.tag)
            print("Private manifests:",track_manifests(store,head),flush=True)
            activate(store,a.tag)
            retire_files(store,a.tag)
        elif a.command=="prepare":
            from archive_delivery import validate_remote
            if (store/".git").exists():
                validate_remote(store)
            idx=prepare(store,a)
            print(json.dumps({"tag":a.tag,"books":len(idx["books"]),"resources":list(idx["resources"])},ensure_ascii=False))
        elif a.command=="publish":
            from archive_delivery import stage_manifests
            stage_manifests(store,a.tag)
            publish(store,a.tag)
        elif a.command=="verify-release":
            assets.private_remote()
            download_check(store,catalog(store,a.tag))
            d=json.loads(assets.gh("release","view",a.tag,"-R",assets.PRIVATE_REPO,"--json","isDraft"))
            require(not d["isDraft"],"release is still a draft")
            state.write_json(store/".verified"/(a.tag+".json"),{"index":state.checksum(store/"archives"/(a.tag+".json"))})
        elif a.command=="activate":
            activate(store,a.tag)
        elif a.command=="retire-files":
            retire_files(store,a.tag)
        elif a.command=="check":
            idx=catalog(store,a.tag)
            for item in asset_entries(idx):
                assets.verify_bundle(assets.locate(store,a.tag,item),item["sha256"])
            with tempfile.TemporaryDirectory(dir=store/".work") as td:
                for stage in state.STAGES:
                    db=Path(td)/(stage+".sqlite3")
                    state.build(store/"active"/stage,stage,db)
                    subprocess.run([sys.executable,"-B","-X","utf8",str(TASK/"workflow.py"),"verify","--stage",stage,"--db",str(db)],check=True)
        elif a.command in ("handoff","refresh"):
            op=handoff if a.command=="handoff" else refresh
            for stage in ((a.stage,) if a.stage else state.STAGES):
                print(stage,op(store,stage))
        elif a.command=="reopen":
            reopen(store,a.stage,a.book)
        elif a.command=="materialize":
            materialize(store,a.name,a.destination.resolve(),a.worker_directory)
        elif a.command=="files":
            book=next((b for b in catalog(store,a.tag)["books"] if b["book_id"]==a.book),None)
            require(book,"book missing from this release")
            assets.extract_files(assets.locate(store,a.tag,book),a.destination.resolve())


def retire_files(store,tag):
    """Move verified cold files individually. Shared source editions and live reuse inputs stay accessible."""
    idx=catalog(store,tag)
    verified(store,tag)
    keep=set()
    with closing(state.connect(TASK/"translations/state.sqlite3")) as db:
        for row in db.execute("SELECT id,edition_json FROM book WHERE edition_json IS NOT NULL"):
            if not state.archived(db,row["id"]):
                for item in json.loads(row["edition_json"]).get("artifacts",[]):
                    if assets.original_path(item):
                        keep.add(assets.original_path(item))
        for item in idx["books"]:
            ref=state.archived(db,item["book_id"])
            require(ref and ref["sha256"]==item["sha256"],"activate the matching edition first")
    for e in idx["books"]:
        group=e["book_id"].split(":")[-1]
        if e["book_id"] in assets.PRIORITY_EDITIONS:
            name=assets.PRIORITY_EDITIONS[e["book_id"]]
            roots=[]
            exact={assets.PRIORITY_DRAFTS+name+".md","task/sources/priority-apocrypha/"+name+".json"}
        elif e["book_id"].startswith("modern:kim-clement:"):
            roots=["task/translations/kim-clement/"+group+"/"]
            if "sources" in e["stages"]:
                roots.append("task/sources/kim-clement/"+group+"/")
            exact=set()
        else:
            continue
        with zipfile.ZipFile(assets.locate(store,tag,e)) as z:
            for member,digest in json.loads(z.read("checksums.json")).items():
                if not member.startswith("files/"):
                    continue
                rel=member[6:]
                if (rel not in exact and not rel.startswith(tuple(roots))) or rel in keep:
                    continue
                if group in assets.REUSE and rel=="task/translations/kim-clement/"+group+"/"+Path(rel).name and Path(rel).name in assets.PARALLEL_FILES:
                    continue
                src=state.within(REPO,rel)
                if not src.exists():
                    continue
                require(state.checksum(src)==digest,"local edition has changed: "+rel)
                dest=state.within(store,"retired/"+tag+"/"+rel)
                require(not dest.exists(),"existing relocated file: "+str(dest))
                dest.parent.mkdir(parents=True,exist_ok=True)
                shutil.move(str(src),str(dest))


if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,KeyError,sqlite3.Error,subprocess.CalledProcessError,zipfile.BadZipFile) as exc:
        sys.exit(str(exc))
