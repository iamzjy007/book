"""Independent structural replay of the 16 units named in research/课题.md."""
import argparse,sys,collections,json,hashlib
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET
p=argparse.ArgumentParser()
p.add_argument('--kb',type=Path,required=True)
p.add_argument('--out',type=Path,required=True)
args=p.parse_args()
sys.path.insert(0,str(args.kb.resolve()))
from kb import ROOT
from kb.packet import build_packet,render_high_rewrite_prompt,render_draft_prompt
from kb.triage import WORD
src=ROOT.parent/"bible/The Ultimate Ethiopian Bible in English.epub"
unit_ids="c8BP c8C4 c8BX c8B1 c8FP c8E5 c8GT c8F8 c8MU c8JJ c8JU c8P2 c990 c978 c960 c96S".split()
out=[]
with ZipFile(src) as z:
    for i,unit in enumerate(unit_ids):
        pars=["".join(x.itertext()) for x in ET.fromstring(z.read("OEBPS/"+unit+".xhtml")).findall(".//{*}p")]
        s="\n\n".join(pars)
        for limit in (None,450):
            pk=build_packet(s,profile='ancient_lit',max_body_words=limit)
            units=pk['segments']
            hi=[x["seg_no"] for x in units if x["triage"]["risk_level"]=='HIGH']
            lo=[x["seg_no"] for x in units if x["triage"]["route_mode"] in ('quote_anchored','draft_then_patch')]
            out.append(dict(id=unit,book=['Tobit','Judith','Wisdom','1Macc'][i//4],original_p=len(pars),limit=limit,
                words=len(WORD.findall(s)),slices=len(units),high=len(hi),draft=len(lo),
                high_words=sum(len(WORD.findall(x['text'])) for x in units if x['seg_no'] in hi),
                source_chars=len(s),source_hash=pk['source_sha256'],
                all_high_chars=len(render_high_rewrite_prompt(pk,hi)) if hi else 0,
                all_draft_chars=len(render_draft_prompt(pk,lo)) if lo else 0,
                single_high_chars=[len(render_high_rewrite_prompt(pk,[n])) for n in hi],
                locks=[len(x['hard_locks']) for x in units],
                lock_ids=sorted(h['entry_id'] for x in units for h in x['hard_locks']),
                echo_refs=[e['ref'] for x in units for e in x['intertext']['parallel_echoes']]))
all_counts={}
for limit in (None,450):
    st=[r for r in out if r['limit']==limit]
    counts={k:sum(r[k] for r in st) for k in ('original_p','words','slices','high','draft','high_words','source_chars','all_high_chars','all_draft_chars')}
    counts.update(locks=sum(sum(r["locks"]) for r in st),maximum_locks=max(max(r["locks"]) for r in st),
                  max_request=max(r['all_high_chars'] for r in st),echoes=sum(len(r['echo_refs']) for r in st))
    all_counts[str(limit)]=counts
print(all_counts)
print('lock changes:',[a["id"] for a,b in zip(out[::2],out[1::2]) if a['lock_ids']!=b['lock_ids']])
args.out.write_text(json.dumps(dict(summary=all_counts,units=out),indent=2,ensure_ascii=False),encoding="utf-8")
