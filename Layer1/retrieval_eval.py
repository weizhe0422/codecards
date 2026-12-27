"""Score only after rankers have completed. Frozen for the first holdout."""
from issue_bench import rank,terms
from retrieve import index,retrieve
def evaluate_run(doc,case,extra):
    text=case['title']
    ix=index(doc)
    old=rank(doc,text)
    off=retrieve(ix,text)
    on=retrieve(ix,text,extra) if extra else off
    # Label-dependent access starts here. Only method cards rank.
    if doc['scope']['revision']!=case['revision']:raise ValueError('wrong revision')
    def good(x):
        return (x['path']==case['path'] and x['start']<=case['line']<=x['end'] and
            x['name'].casefold()==case['method'].casefold())
    found=None
    for i,c in ix[0].items():
        v=c['v']
        if good(dict(path=v['path'],name=c['name'],start=v['start_line'],end=v['end_line'])):
            j=case['line']-v['start_line'];lines=v['snippet'].split('\n')
            if 0<=j<len(lines) and '-'+lines[j] in case['patch'].splitlines():
                lo=max(0,j-3);found=dict(id=i,name=c['name'],path=v['path'],start=v['start_line'],end=v['end_line'],first=lo+v['start_line'],focus=case['line'],snippet='\n'.join(lines[lo:lo+7]))
                break
    def report(ls):
        top=[]
        for x in ls[:5]:
            item=dict(x)
            if 'snippet' not in item:
                v=ix[0][x['id']]['v'];s=v['snippet'].split('\n')
                j=-max((len(set(terms(l))&set(x['terms'])),-i) for i,l in enumerate(s))[1]
                lo=max(0,j-2)
                item.update(first=lo+v['start_line'],focus=j+v['start_line'],snippet='\n'.join(s[lo:lo+5])[:1200])
            top.append(item)
        return dict(rank=next((k for k,x in enumerate(ls,1) if found and x['id']==found['id']),None),top=top)
    return dict(count=len(ix[0]),target=found,old=report(old),offline=report(off),local=report(on))
