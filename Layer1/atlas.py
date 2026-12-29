"""Portable evidence-backed viewer. No remote resources or model calls."""
import json, zipfile
from pathlib import Path
from jobs import InputError
import card_contract

HERE=Path(__file__).resolve().parent

def receipt(doc, source):
    files,manifest,_,sha=source
    if not sha or sha!=doc['scope']['revision']:
        raise ValueError('Commit 與此次建卡不符')
    rows={}
    failures=[]
    for e in doc['evidence']:
        p=e['path']
        if p not in rows:rows[p]=files.get(p,'').splitlines()
        lines=rows[p]
        a,b=e['start_line'],e['end_line']
        if manifest.get(p)!=e['sha256'] or not 1<=a<=b<=len(lines) or '\n'.join(lines[a-1:b])!=e['snippet']:
            failures.append(e['id'])
    return dict(snapshot=doc['scope']['snapshot'],revision=sha,count=len(doc['evidence']),failed=failures)

def payload(doc,proof=None,engine=''):
    card_contract.validate(doc)
    if proof and (proof.get('snapshot')!=doc['scope']['snapshot'] or proof.get('revision')!=doc['scope']['revision']
        or proof.get('count')!=len(doc['evidence'])):raise ValueError('核對結果屬於其他快照')
    return dict(doc=doc,proof=proof,engine=engine)

def page(data,offline=False,job='',primary=True):
    import source_view
    data=dict(data)
    search=data.pop('sourceIndex',None)
    template=(HERE/'atlas.html').read_text(encoding='utf8')
    if offline:
        css=(HERE/'atlas.css').read_text(encoding='utf8')+'\n'+(HERE/'toolbar.css').read_text(encoding='utf8')
        js=(HERE/'atlas.js').read_text(encoding='utf8')
        csp="""<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; object-src 'none'">"""
        template=template.replace('<!--policy-->',csp).replace('<link rel="stylesheet" href="/atlas.css">','<style>'+css+'</style>').replace('<script src="/atlas.js"></script>','<script>'+js+'</script>')
    data=dict(data,job=job if not offline else '',primary=primary,offline=offline)
    page=template.replace('@PAYLOAD@',json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c'))

    return source_view.decorate(page,search,offline)

def add(z,stage,parsers,clone,sha):
    from intelligence import sources
    original=sources(clone,sha,'cp950',True)
    for i,engine in enumerate(parsers):
        base=stage/engine if i else stage
        prefix='parsers/'+engine+'/' if i else ''
        d=json.loads((base/'layer1.json').read_bytes())
        r=receipt(d,original)
        z.writestr(prefix+'evidence-check.json',json.dumps(r))
        info=payload(d,r,engine)
        if (base/'SourceIndex.json').exists():info['sourceIndex']=json.loads((base/'SourceIndex.json').read_bytes())
        z.writestr(prefix+'FlowMap.html',page(info,True).encode('utf8'))

def read(manager,j,k):
    with manager.lock:
        p=manager.folder(j)/'result.zip'
        s=manager.items[j]
        engines=s.get('parsers',[])
        if s.get('state')!='done' or not engines or p.is_symlink():
            raise InputError('沒有可讀取的建卡結果。')
        if not k or k=='primary':k=engines[0]
        if k not in engines:raise InputError('此任務未使用指定的解析器。')
        main=k==engines[0]
    prefix='' if main else 'parsers/'+k+'/'
    with zipfile.ZipFile(p) as z:
        d=json.loads(z.read(prefix+'layer1.json'))
        name=prefix+'evidence-check.json'
        proof=json.loads(z.read(name)) if name in z.namelist() else None
        info=payload(d,proof,k)
        if prefix+'SourceIndex.json' in z.namelist():info['sourceIndex']=json.loads(z.read(prefix+'SourceIndex.json'))
    return info,main
