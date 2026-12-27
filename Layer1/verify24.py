import json,sys,hashlib
from pathlib import Path
import neural,retrieve
def score(d,c):
    if d['scope']['revision']!=c['revision']:raise ValueError('Wrong revision')
    ix=retrieve.index(d)
    groups=neural.pipeline(ix,c['title'],modes=neural.MODES)
    # Gold is used only after all four rankings are complete.
    target=None
    for i,x in ix[0].items():
        e=x['v'];j=c['line']-e['start_line']
        if e['path']==c['path'] and x['name'].lower()==c['method'].lower() and 0<=j<=e['end_line']-e['start_line']:
            ls=e['snippet'].split('\n')
            if j<len(ls) and '-'+ls[j] in c['patch'].splitlines():
                target=i;break
    return dict(target=target,count=len(ix[0]),ranks={m:next((k for k,x in enumerate(v,1) if x['id']==target),None) for m,v in groups.items()},
        top={m:[dict(id=x['id'],name=x['name'],path=x['path'],line=x['start'],score=x['score'],dense=x.get('dense'),logit=x.get('logit')) for x in v[:5]] for m,v in groups.items()})
def check():
    home=Path(__file__).resolve().parent
    for line in (home/'validation'/'frozen.sha256').read_text().splitlines():
        sha,name=line.split()
        if hashlib.sha256((home/name).read_bytes()).hexdigest()!=sha:raise ValueError(name)
