"""Test a constrained citation normalization without changing the project or manuscripts."""
from pathlib import Path
import argparse,json,re,sys,collections
p=argparse.ArgumentParser()
p.add_argument('--kb',type=Path,required=True)
p.add_argument('--out',type=Path,required=True)
a=p.parse_args()
sys.path.insert(0,str(a.kb.resolve()))
from kb import ROOT
from kb.book_usage import BOOKS
from kb.lexicon import scan_text
from kb.segmenter import segment_document,parse_references
from kb.pipeline import gate_document
from kb.qa_gate import run_gate
from kb.triage import WORD
from kb.packet import build_packet,render_high_rewrite_prompt
from lookup import chapter
from revision import chinese_chapter
from zipfile import ZipFile
from xml.etree import ElementTree as ET

alias = re.compile(r"^(.*?\d+\s*[:：][0-9,，、\s–—\-]+?)[,， ]*(扩充本经典版（AMPC）|AMPC（经典版扩充本）|NKJV（新英王钦定本）)\s*$")
def reformat(block):
    m=alias.fullmatch(block)
    if not m: return block
    short="NKJV" if "NKJV" in m[2] else "AMPC"
    simple=m[1].strip()+" "+short
    return simple if segment_document(simple)[0].kind=="citation" else block

def parts(t):
    return [s for s in segment_document(t) if s.body_index is not None]
def read(tail):
    data=(ROOT.parent/(BOOKS["lori"]+tail+".txt")).read_text(encoding="utf-8-sig")
    return {int(s[:3]):"# Chapter "+s for s in re.split(r"(?m)^# Chapter ",data)[1:]}
en,zh=read(""),read("_zh")
audit=[]
for n in sorted(en.keys() & zh.keys()):
    try: s,t=chapter(en[n],n),chinese_chapter(zh[n],n)
    except ValueError: continue
    original=segment_document(t)
    clean=[reformat(x.text) for x in original]
    corrected="\n\n".join(clean)
    def refs(blocks):
        return [r for x in blocks if x.kind=="citation" for r in parse_references(x.text)]
    standard=refs(segment_document(s))
    changed=sum(u.text!=v for u,v in zip(original,clean,strict=True))
    before,after=gate_document(s,t,book="lori"),gate_document(s,corrected,book="lori")
    audit.append(dict(chapter=n,changed=changed,qa=run_gate(s,t,book='lori')['aligned'],
                      before=before["aligned"],after=after["aligned"],
                      ref_match_before=standard==refs(original),
                      ref_match_after=standard==refs(segment_document(corrected))))
metrics={k:sum(row[k] for row in audit) for k in audit[0] if k!='chapter'}
metrics.update(n=len(audit),changed_docs=sum(bool(r["changed"]) for r in audit),
  newly_aligned=sum(not r["before"] and r["after"] for r in audit),
  lost_alignment=sum(r["before"] and not r["after"] for r in audit),
  recovered_and_refs=sum(not r["before"] and r["after"] and r["ref_match_after"] for r in audit))
cases={}
for text in ["AI can assist translators.", "Joshua approached Ai.", "Kim Clement spoke.",
             "Elon Musk spoke.", "I spoke to Elon.", "Job opportunities are growing.",
             "Read Romans 5:1.", "Romans 5:1", "John 3:16", "Read John 3:16.",
             "Mark the day.", "Mark the evangelist came.", "Mark wrote the Gospel.",
             "May the LORD bless you.", "My Anointed Ones", "The children use AI."]:
    cases[text]={k:[(h["fragment"],h["preferred_zh"]) for h in v] for k,v in scan_text(text).items()}
with ZipFile(ROOT.parent/'bible/The Ultimate Ethiopian Bible in English.epub') as z:
    doc=''.join(ET.fromstring(z.read("OEBPS/c95S.xhtml")).find(".//{*}p").itertext())
lengths=[]
for limit in (None,450):
    packet=build_packet(doc,profile="ancient_lit",max_body_words=limit)
    ids=[r["seg_no"] for r in packet["segments"]]
    lengths.append(dict(words=len(WORD.findall(doc)),source_chars=len(doc),limit=limit,
           locks=[len(r["hard_locks"]) for r in packet["segments"]],
           all_high=all(r["triage"]["risk_level"]=="HIGH" for r in packet["segments"]),
           all_at_once=len(render_high_rewrite_prompt(packet,ids)),
           one_by_one=[len(render_high_rewrite_prompt(packet,[i])) for i in ids]))
data=dict(citation_summary=metrics,chapters=audit,lexical=cases,maccabees=lengths)
print(metrics,lengths)
a.out.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
