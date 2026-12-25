"""Summarize the saved audit cohorts; rerun after changing the inputs."""
import json,collections,random,statistics,sys
from pathlib import Path
p=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent
rows=sum([json.loads((p/f).read_text(encoding='utf-8'))['queries'] for f in ('retrieval_results.json','retrieval_replication.json')],[])
assert len(set(r['ref'] for r in rows))==len(rows)
for label in ('exact','old_sw','v1','v2','v2_then_exact','self_web'):
 print(label,sum(r[label][:1]==[r['ref']] for r in rows),sum(bool(r[label]) and r['ref']!=r[label][0] for r in rows),sum(not r[label] for r in rows))
def hit(r,label):return r[label][:1]==[r['ref']]
ids=collections.defaultdict(list)
for r in rows: ids[r['ref'].split('.')[0]].append(r)
for a,b in [('v2','v1'),('v2_then_exact','v2')]:
 blocks=[(sum(hit(r,a)-hit(r,b) for r in v),len(v)) for v in ids.values()]
 rng=random.Random(42)
 draws=[rng.choices(blocks,k=66) for _ in range(10000)]
 diffs=sorted(sum(n for n,d in sample)/sum(d for n,d in sample) for sample in draws)
 print(a,b,[(k,round(diffs[k]*100,4)) for k in [249,9749]])
d=json.loads((p/'corpus_results.json').read_text(encoding='utf-8'))
q=[r for group in d.values() for r in group['chapters'] if not r.get('skip')]
x=[r['all_prompts']/r['source_chars'] for r in q]
print(len(q),statistics.median(x),sum(r['all_prompts'] for r in q)/sum(r['source_chars'] for r in q))
print('sum',sum(r['all_prompts'] for r in q),sum(r['source_chars'] for r in q))
print('gt',[(n,sum(r['all_prompts']>n for r in q)) for n in [50000,80000,100000]])
print('unseen',[(k,len([r for r in data['chapters'] if r.get('skip')=='no_body']))for k,data in d.items()])
