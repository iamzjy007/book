"""Offline recreation of the assessment; never updates the project or the original reports."""
import argparse, os, sys, json, subprocess, tempfile, hashlib
from pathlib import Path
from datetime import datetime
here=Path(__file__).resolve().parent
p=argparse.ArgumentParser()
p.add_argument('--kb',type=Path,required=True)
p.add_argument('--full',action='store_true',help='include two-book, KJV and EPUB replays')
p.add_argument('--out',type=Path)
args=p.parse_args()
kb=args.kb.resolve(strict=True)
base=Path('D:/CodexTemp')
if not base.is_dir():
    p.error('Run in the original Windows environment with a writable D: drive.')
out=(args.out or here/('复跑-'+datetime.now().strftime('%Y%m%d-%H%M%S'))).resolve()
if out.exists() or out.is_relative_to(kb.parent) or out.drive.casefold()!='d:':
    p.error('Use a new D: output folder outside the book repository.')
out.mkdir(parents=True)
files=json.loads((here/'snapshot.json').read_text(encoding='utf-8'))['sha256']
drift=[]
for f,sig in files.items():
    path=kb/f
    if not path.is_file():
        drift.append((f,'missing'))
    else:
        with path.open('rb') as fp:
            if hashlib.file_digest(fp,'sha256').hexdigest()!=sig:
                drift.append((f,'changed'))
print('Snapshot drift:',len(drift),'(new results should be interpreted against this list)')
jobs=[('quality','quality_cases'),('runtime','runtime_results'),('evaluation','evaluation_results')]
if args.full:
    jobs.extend([('retrieval','retrieval_results'),('retrieval','retrieval_replication'),
                 ('boundary','boundary_results'),('ancient','ancient_results'),('corpus','corpus_results')])
summary={}
with tempfile.TemporaryDirectory(dir=base,prefix='kb-review-') as tmp:
    env=dict(os.environ,TEMP=tmp,TMP=tmp,TMPDIR=tmp,KB_REPLAY_TEMP=tmp,PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
    for name in ('TRANSLATION_USAGE_LOG','TRANSLATION_CHAT_URL','TRANSLATION_API_KEY','TRANSLATION_MODEL','TRANSLATION_THINKING'):
        env.pop(name,None)
    for probe,key in jobs:
        target=out/(key+'.json')
        command=[sys.executable,'-B','-X','utf8',str(here/(probe+'_probe.py')),'--kb',str(kb),'--out',str(target)]
        if key=='retrieval_replication':command.append('--replication')
        print('Running',key,flush=True)
        subprocess.run(command,env=env,cwd=kb,check=True,stdout=subprocess.DEVNULL)
        def read(f):
            d=json.loads(f.read_text(encoding='utf-8'))
            d.pop('seconds_v2',None)
            return d
        summary[key]=read(target)==read(here/target.name)
        print('Same result, excluding retrieval time:',summary[key])
    if args.full:
        subprocess.run([sys.executable,'-B','-X','utf8',str(here/'aggregate.py'),str(out)],cwd=kb,env=env,check=True)
(out/'comparison.json').write_text(json.dumps(dict(drift=drift,match=summary),indent=2,ensure_ascii=False),encoding='utf-8')
print('Results:',out)
