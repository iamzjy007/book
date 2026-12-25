"""Local KJV Textfile 930105 queries against WEB. No imports into the canon."""
import argparse, collections, gzip, hashlib, json, random, re, sqlite3, sys, time
from pathlib import Path
from contextlib import closing

parser = argparse.ArgumentParser()
parser.add_argument('--kb', type=Path, required=True)
parser.add_argument('--kjv', type=Path)
parser.add_argument('--out', type=Path, required=True)
parser.add_argument('--replication', action='store_true', help='Next 12 per book, excluding the discovery cohort')
args = parser.parse_args()
root = args.kb.resolve()
sys.path.insert(0, str(root))
from kb import DB
from kb.canon import connect
from kb.intertext import analyze_document, _content
from kb.segmenter import Segment
from kb.parallel_text import ranked
from research.beads import CODES
from research.evaluate_parallel import exact

def sha(b):
    return hashlib.sha256(b).hexdigest()

path = args.kjv or root.parents[3] / "kjv.gz"
raw = path.read_bytes()
assert sha(raw) == "7f0db8c5cdf298ba99c60ede495c3909548b525fe6fa32679ff9188e9474b9ca"
names = "Ge Exo Lev Num Deu Josh Jdgs Ruth 1Sm 2Sm 1Ki 2Ki 1Chr 2Chr Ezra Neh Est Job Psa Prv Eccl SSol Isa Jer Lam Eze Dan Hos Joel Amos Obad Jonah Mic Nahum Hab Zep Hag Zec Mal Mat Mark Luke John Acts Rom 1Cor 2Cor Gal Eph Phi Col 1Th 2Th 1Tim 2Tim Titus Phmn Heb Jas 1Pet 2Pet 1Jn 2Jn 3Jn Jude Rev"
mapping = dict(zip(names.split(), CODES, strict=True))
kjv = {}
for line in gzip.decompress(raw).decode('latin1').splitlines()[1:]:
    n,ch,v,text = re.fullmatch(r"(.+?)(\d+):(\d+) (.*)", line).groups()
    key = (mapping[n], int(ch), int(v))
    assert key not in kjv
    kjv[key] = text
assert len(kjv)==31102
with closing(connect()) as db:
    web = {(c,ch,v): t for c,ch,v,t in db.execute(
        "SELECT code,ch,first,text FROM verses WHERE edition='engwebp' AND first=last AND text<>''")}
    assert not db.execute("select 1 from books where edition='engkjv'").fetchone()
def identifier(key):
    return ".".join(map(str,key))
def order(k):
    return sha(("external-audit-20261221/" + identifier(k)).encode())
# Per-book equal sampling from all KJV rows, without conditioning on WEB availability.
offset=12 if args.replication else 0
keys = [k for code in CODES for k in sorted((k for k in kjv if k[0]==code), key=order)[offset:offset+12]]
assert len(keys)==792 if not args.replication else len(keys)>750
def run(texts, profile):
    segs = [Segment(i,i,"body",t) for i,t in enumerate(texts,1)]
    start=time.perf_counter()
    result=analyze_document(segs,profile=profile,include_tsk=False)
    return [[e["ref"] for e in result[i]["parallel_echoes"]] for i in range(1,len(segs)+1)],round(time.perf_counter()-start,3)
v2,secs=run([kjv[k] for k in keys],"ancient_lit")
biased,_=run([kjv[k] for k in keys],"prophetic")
control,_=run([web.get(k,"") for k in keys],"ancient_lit")
pairs=[]
with closing(sqlite3.connect(DB.as_uri()+"?mode=ro",uri=True)) as db:
    for k,new,pro,same in zip(keys,v2,biased,control,strict=True):
        source=kjv[k]
        v1=exact(db,source)
        r=ranked(db,source)
        sw=r[0].ref if r and r[0].supported else None
        combined=v1 or sw
        pairs.append(dict(ref=identifier(k),web=k in web,words=len(re.findall(r"[a-z]+",source.lower())),
                          content_words=len(list(_content(source))),exact=[identifier(v1)] if v1 else [],
                          old_sw=[identifier(sw)] if sw else [],v1=[identifier(combined)] if combined else [],
                          v2=new,prophetic=pro,self_web=same))
def outcome(row,label):
    values=row[label]
    return 'none' if not values else 'hit' if row['ref']==values[0] else 'other'
def summary(rows,label):
    return dict(n=len(rows),**collections.Counter(outcome(r,label) for r in rows),
                top2=sum(r['ref'] in r[label] for r in rows))
for r in pairs:
    r["v2_then_exact"]=r["v2"] or r["exact"]
    r["v2_then_v1"]=r["v2"] or r["v1"]
summary_all={name:summary([r for r in pairs if r["web"] or name!="self_web"],name)
             for name in ("exact","old_sw","v1","v2","prophetic","self_web","v2_then_exact","v2_then_v1")}
groups={s:summary([r for r in pairs if lo<=r['content_words']<=hi],'v2')
        for lo,hi,s in [(0,4,"0-4"),(5,9,"5-9"),(10,10000,"10+")]}
paired=collections.Counter((outcome(r,"v1"),outcome(r,"v2")) for r in pairs)
clusters=[[r for r in pairs if r['ref'].partition('.')[0]==code] for code in CODES]
diff=[sum((outcome(r,'v2')=='hit')-(outcome(r,'v1')=='hit') for r in cluster)/len(cluster) for cluster in clusters]
rng=random.Random(20261221)
dist=sorted(sum(rng.choices(diff,k=66))/66 for _ in range(10000))
out=dict(sha256=sha(raw),offset=offset,summary=summary_all,by_content=groups,
         paired={a+'->'+b:n for (a,b),n in sorted(paired.items())},
         delta_top1_vs_combined=[round(x,5) for x in (sum(diff)/66,dist[249],dist[9749])],
         changed_by_profile=sum(r['v2']!=r['prophetic'] for r in pairs),seconds_v2=secs)
print(json.dumps(out,indent=2))
out["queries"]=pairs
args.out.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
