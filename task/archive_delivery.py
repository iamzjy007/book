"""Transfer a prepared generation to the private checkout and publish its Git manifests."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from archive_assets import PRIVATE_REPO, private_remote
from archive_state import checksum, read_json, within
from shared import require

IGNORE = "/assets/\n/.work/\n/.verified/\n/retired/\n/active/.previous-*/\n*.sqlite3\n*.sqlite3-*\n"
ATTRIBUTES = "*.jsonl text eol=lf\n*.json text eol=lf\n*.md text eol=lf\n"


def validate_remote(store):
    url=subprocess.check_output(["git","-C",str(store),"remote","get-url","origin"],text=True).strip()
    if url.startswith("git@github.com:"):
        repo=url.split(":",1)[1]
    else:
        u=urlsplit(url)
        require(u.hostname=="github.com", "unexpected archive remote host")
        repo=u.path.lstrip("/")
    require(repo.removesuffix(".git").lower()==PRIVATE_REPO.lower(), "unexpected archive remote")


def git(store,*args,check=True,capture=True):
    program=os.environ.get("BOOK_GH") or shutil.which("gh")
    require(program,"set BOOK_GH to the authenticated GitHub CLI executable")
    env=dict(os.environ,GH_PROMPT_DISABLED="1",GIT_TERMINAL_PROMPT="0",GCM_INTERACTIVE="Never")
    env["PATH"]=str(Path(program).resolve().parent)+os.pathsep+env.get("PATH","")
    return subprocess.run(["git","-C",str(store),"-c","credential.helper=",
                           "-c","credential.helper=!gh auth git-credential",*args],
                          check=check,capture_output=capture,text=True,encoding="utf8",env=env)


def install_file(src,dst,digest):
    if dst.exists():
        require(checksum(dst)==digest,"preserve differing local file: "+str(dst))
        return
    require(checksum(src)==digest,"source file changed: "+str(src))
    dst.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dst.parent,delete=False) as f:
        temp=Path(f.name)
    try:
        shutil.copyfile(src,temp)
        require(checksum(temp)==digest,"transfer checksum mismatch")
        os.link(temp,dst)
    finally:
        temp.unlink(missing_ok=True)


def copy_generation(src,dest,tag):
    require(src.resolve()!=dest.resolve(),"source and destination coincide")
    index=read_json(src/"archives"/(tag+".json"))
    require(index["tag"]==tag and index["repository"]==PRIVATE_REPO,"unexpected generation")
    for stage,digest in index["active"].items():
        require(stage in ("sources","translations"),"unexpected stage")
        base=src/"active"/stage
        manifest=read_json(base/"manifest.json")
        for rel,(h,_) in manifest["files"].items():
            install_file(within(base,rel),within(dest/"active"/stage,rel),h)
        install_file(base/"manifest.json",dest/"active"/stage/"manifest.json",digest)
    for entry in [*index["books"],*index["resources"].values()]:
        rel="assets/"+tag+"/"+entry["asset"]
        install_file(within(src,rel),within(dest,rel),entry["sha256"])
    for rel in ("archives/"+tag+".json","archives/dependencies.json"):
        install_file(src/rel,dest/rel,checksum(src/rel))


def stage_manifests(store,tag):
    validate_remote(store)
    private_remote()
    index=read_json(store/"archives"/(tag+".json"))
    for stage,digest in index["active"].items():
        require(checksum(store/"active"/stage/"manifest.json")==digest, "active manifest differs from the prepared release: "+stage)
    require(git(store,"branch","--show-current").stdout.strip()=="main","switch the private checkout to main before delivery")
    require(not git(store,"diff","--cached","--name-only").stdout.strip(),"private index has staged changes; preserve them first")
    git(store,"fetch","origin","main")
    if git(store,"rev-parse","--verify","HEAD",check=False).returncode:
        git(store,"reset","--mixed","FETCH_HEAD")
    else:
        git(store,"merge","--ff-only","FETCH_HEAD")
    if not (store/"README.md").exists():
        git(store,"restore","--source=HEAD","--worktree","--","README.md")
    for name,lines in [(".gitignore",IGNORE),(".gitattributes",ATTRIBUTES)]:
        p=store/name
        old=p.read_text("utf8") if p.exists() else ""
        missing=[v for v in lines.splitlines() if v not in old.splitlines()]
        if missing:
            p.write_bytes(((old.rstrip("\n")+"\n" if old else "")+"\n".join(missing)+"\n").encode())
    files=git(store,"ls-files","-z","--","assets","retired",".work",".verified").stdout
    require(not files,"private checkout unexpectedly tracks local archives or caches")
    git(store,"add","--","active/sources","active/translations","archives",".gitignore",".gitattributes")
    if git(store,"diff","--cached","--quiet",check=False).returncode:
        git(store,"-c","user.name=Book archive","-c","user.email=book-archive@localhost",
            "commit","-m","Archive handoff "+tag)
    head=git(store,"rev-parse","HEAD").stdout.strip()
    ref="refs/tags/"+tag
    existing=git(store,"ls-remote","--refs","origin",ref).stdout.split()
    if existing:
        require(existing[0]==head, "this release tag already points to a different commit")
    else:
        git(store,"push","origin",head+":"+ref)
    git(store,"fetch","--no-tags","origin",ref+":"+ref)
    return head


def track_manifests(store,head):
    git(store,"push","origin",head+":refs/heads/main")
    remote=git(store,"ls-remote","origin","refs/heads/main").stdout.split()[0]
    require(head==remote,"private branch changed after push; inspect before activation")
    return head
