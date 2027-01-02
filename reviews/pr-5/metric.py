"""Compare the PR's own benchmark with per-button success on 30 identical and 30 distinct captions."""
import sys,importlib.util
from pathlib import Path
from test_captions import Workspace,form,unit,codes,button
import team
checkout=Path(team.__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('audit',checkout/'tools/check_captions.py')
audit=importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
ctx=Workspace()
ctx.setUp()
try:
    files={}
    groups=[['查詢']*30,['分站('+mark+')' for mark in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ1234']]
    for group,titles in enumerate(groups):
        for i,t in enumerate(titles):
            n=group*30+i
            cls=f'TPanelForm{n}'
            files[f'U{n}.pas']=unit().replace('TfrmLot',cls).replace('uLot',f'U{n}')
            files[f'U{n}.dfm']=form(button(codes(t)),cls=cls)
    state=ctx.index(files)
    print('check_captions.py',audit.measure(ctx.repo,checkout))
    results={q:[c['name'] for c in ctx.go('state',q=q)['cards']] for q in set(sum(groups,[]))}
    for g,titles in enumerate(groups):
        methods=[f'TPanelForm{g*30+i}.One' for i in range(30)]
        found=sum(m in results[q] for m,q in zip(methods,titles))
        first=sum(results[q][:1]==[m] for m,q in zip(methods,titles))
        any_title=sum(bool(set(results[q])&{m for m,t in zip(methods,titles) if t==q}) for q in titles)
        print('unique captions',len(set(titles)),'buttons',len(titles),'any same-caption method',any_title,'intended method in top20',found,'intended method top1',first)
finally:ctx.doCleanups()
