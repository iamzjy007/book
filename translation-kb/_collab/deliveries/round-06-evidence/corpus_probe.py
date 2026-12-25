"""Replay all paired chapters locally. No live jobs, no raw manuscript in results."""
import argparse, collections, json, re, statistics, sys, time
from pathlib import Path
a=argparse.ArgumentParser()
a.add_argument('--kb',type=Path,required=True)
a.add_argument('--out',type=Path,required=True)
opt=a.parse_args()
root=opt.kb.resolve()
sys.path.insert(0,str(root))
from kb import qa_gate as qa, pipeline as flow, packet
from kb.book_usage import BOOKS
from kb.segmenter import segment_document
from kb.triage import WORD
from lookup import chapter
from revision import chinese_chapter

def split(name,tail):
    text=(root.parent/(BOOKS[name]+tail+'.txt')).read_text(encoding='utf-8-sig')
    return {int(p[:3]):'# Chapter '+p for p in re.split(r'(?m)^# Chapter ',text)[1:]}
def stats(xs):
    return dict(total=sum(xs),median=statistics.median(xs),p95=sorted(xs)[int(len(xs)*.95)],max=max(xs)) if xs else {}
def sample(book):
    raw,zh=split(book,''),split(book,'_zh')
    count=collections.Counter()
    alerts=collections.Counter()
    names=collections.Counter()
    lengths=collections.defaultdict(list)
    rows=[]
    for n in sorted(raw.keys() & zh.keys()):
        entry={'n':n}
        rows.append(entry)
        try:
            en,cn=chapter(raw[n],n),chinese_chapter(zh[n],n)
        except ValueError:
            entry['skip']='no_body';count['no_body']+=1;continue
        count['readable']+=1
        ea,ca=qa._body(en),qa._body(cn)
        if len(ea)==len(ca) and ea:
            old=qa.run_gate(en,cn,book=book)
            count['qa_aligned_docs']+=1
            count['qa_body']+=len(ea)
            count['qa_escalated']+=len(old['summary']['escalate_paragraphs'])
        else:
            count['qa_mismatch']+=1
        doc=packet.build_packet(en,book=book)
        units=doc['segments']
        eb=[s for s in units if s['body_index']]
        cb=[s.text for s in segment_document(cn) if s.body_index]
        entry.update(en=len(eb),zh=len(cb))
        t=lambda u:u['triage']['risk_level']
        count['v2_body_total']+=len(eb)
        count.update(t(u) for u in eb)
        count['work_units']+=sum(t(u)!='NONE' for u in units)
        count['words']+=sum(len(WORD.findall(s['text'])) for s in eb)
        count['high_words']+=sum(len(WORD.findall(s['text'])) for s in eb if t(s)=='HIGH')
        count['body_with_echo']+=sum(bool(u['intertext']['parallel_echoes']) for u in eb)
        count['explicit']+=sum(bool(u['intertext']['explicit_quotes']) for u in eb)
        count['quote_anchored']+=sum(u['triage']['route_mode']=='quote_anchored' for u in eb)
        if len(eb)!=len(cb) or not eb:
            count['v2_mismatch']+=1
            entry['skip']='v2_mismatch';continue
        count['v2_aligned_docs']+=1
        count['v2_aligned_body']+=len(eb)
        pairs=list(zip(eb,cb))
        prev=flow._check([(dict(s,hard_locks=[]),v) for s,v in pairs],"prophetic",book)
        tested=flow._check(pairs,"prophetic",book)
        def escalated(rep):
            return set(rep['summary']['escalate_seg_nos'])
        diff=escalated(tested)-escalated(prev)
        count['no_locks_escalated']+=len(escalated(prev))
        count['frozen_locks_escalated']+=len(escalated(tested))
        count['added_by_locks']+=len(diff)
        count['lost_by_locks']+=len(escalated(prev)-escalated(tested))
        drafted=[u['seg_no'] for u in eb if t(u)!='HIGH']
        count['draftable_body']+=len(drafted)
        count['escalated_after_draft']+=len(set(drafted)&escalated(tested))
        count['docs_any_escalated']+=bool(escalated(tested))
        alerts.update(f['code'] for f in tested['findings'])
        for f in tested['findings']:
            if f['code']=='PROPER_NAME_MISSING' and f['seg_no'] in diff:
                names[f['source_span']]+=1
        # On these historical translations estimate request lengths at empty-patch policy.
        # Use the unmasked renderer (before provider formatting); count Unicode characters only.
        mapping={s['seg_no']:v for s,v in pairs}
        src=''.join(s['text'] for s in eb)
        patch_ids=[i for i in drafted if i not in escalated(tested)]
        high_ids=[i for i in mapping if i not in patch_ids]
        draft=packet.render_draft_prompt(doc,drafted) if drafted else ""
        polish=packet.render_patch_polish_prompt(doc,mapping,tested,patch_ids) if patch_ids else ""
        high=packet.render_high_rewrite_prompt(doc,high_ids,{i:mapping[i] for i in patch_ids}) if high_ids else ""
        cost=dict(source_chars=len(src),prefix_chars=len(doc['system_prefix']),draft_chars=len(draft),
                  patch_chars=len(polish),rewrite_chars=len(high),all_prompts=len(draft+polish+high),
                  final_chars=sum(map(len,cb)),rewrite_target_chars=sum(len(mapping[i]) for i in high_ids))
        for k,v in cost.items():
            lengths[k].append(v)
        lengths['prompt_to_source_char_ratio'].append(round(cost['all_prompts']/max(len(src),1),3))
        entry.update(higher=high_ids,raised=sorted(escalated(tested)),added=sorted(diff),**cost)
    return dict(counts=dict(count),findings=dict(alerts),added_name_forms=names.most_common(30),
                lengths={k:stats(v) for k,v in lengths.items()},chapters=rows)
result={}
for book in ['lori','dydi']:
    result[book]=sample(book)
    print(book,json.dumps({k:v for k,v in result[book].items() if k!='chapters'},ensure_ascii=False),flush=True)
opt.out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
