"""Compare independent extraction results for a single committed snapshot."""
import source_audit
import csv,io,json,collections,hashlib
from pathlib import Path
HOME=Path(__file__).resolve().parent

def dump(doc):
    return json.dumps(doc,ensure_ascii=False,separators=(',',':'))

def safe(v):
    return "'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v

def comparison(stage,s,stats):
    ids=s['parsers']
    files={};entries={};metrics=[]
    gold=json.loads((HOME/'parser_gold.json').read_text(encoding='utf8')) if s.get('parser_demo') else {}
    for key in ids:
        folder=stage if key==ids[0] else stage/key
        doc=json.loads((folder/'methods.json').read_text(encoding='utf8'))
        items=doc.pop('files')
        doc.update(stats[key])
        metric=collections.Counter()
        if doc['id']!=key:raise ValueError('parser id mismatch')
        for f in items:
            p=f['path']
            file=files.setdefault(p,dict(path=p,sha=f['sha'],runs={}))
            if file['sha']!=f['sha']:raise ValueError('source mismatch')
            methods=f['methods']
            file['runs'][key]=dict(state=f['state'],count=len(methods),notes=f['notes'],ms=f['ms'])
            metric[f['state']]+=1
            metric['ms']+=f['ms']
            metric['methods']+=len(methods)
            metric['empty']+=int(not methods)
            seen=collections.Counter()
            fixture=gold.get(Path(p).stem)
            if fixture and fixture['group'] in ('platform','syntax'):
                expected=fixture['expected']
                metric['expected']+=len(expected)
                unit=(HOME/'parser_demo'/p).read_bytes().split(b';',1)[0].split()[1].decode().casefold()
                lookup=[(n.casefold().removeprefix(unit+'.'),a,b,ar,r) for a,b,n,ar,r in methods]
                matches=len(set(lookup)&set(map(tuple,expected)))
                metric['correct']+=matches
                metric['extra']+=len(lookup)-matches
            for a,b,name,args,ret in sorted(methods):
                ident=(p,a,name.casefold())
                seen[ident]+=1
                row=entries.setdefault((*ident,seen[ident]),dict(path=p,start=a,name=name,runs={}))
                row['runs'][key]=[b,args,ret]
                metric['params']+=int(args not in ('','?'))
                metric['returns']+=int(ret not in ('','?'))
                metric['unknown']+=int('?' in (args,ret))
        metric['ms']=round(metric['ms'],2)
        doc['metrics']=dict(metric)
        metrics.append(doc)
    from intelligence import sources
    from itertools import groupby
    for item in files.values():
        if set(item['runs'])!=set(ids):raise ValueError('file list mismatch')
        item['issues']=any(v['state']!='ok' for v in item['runs'].values())
    rows=[entries[x] for x in sorted(entries)]
    original=sources(stage.parent/'clone',s['commit'],'cp950',True,s.get('languages'))[0]
    for p,group in groupby(rows,key=lambda r:r['path']):
        lines=original[p].splitlines()
        for row in group:
            runs=row['runs']
            row['state']='single' if len(ids)==1 else ('missing' if len(runs)<len(ids) else 'different' if len(set(map(tuple,runs.values())))>1 else 'same')
            a=row['start'];last=max(v[0] for v in runs.values())
            row['snippet']='\n'.join(lines[a-1:min(last,a+17)])[:1600]
            row['cut']=len(row['snippet'])>=1600 or last>a+17
    doc={k:s[k] for k in ('system','branch','commit','parsers','defines','preprocess','parser_demo')}
    doc.update(language_files=s.get('language_files',{}),languages=s.get('languages'),extensions=s.get('extensions',[]),metrics=metrics,files=list(files.values()),rows=rows)
    doc['coverage']=source_audit.from_git(stage,doc,original,files)
    doc['fingerprint']=hashlib.sha256(dump([doc['commit'],doc['extensions'],ids,doc['defines'],doc['preprocess'],[(r['path'],r['start'],r['name'],r['runs']) for r in rows]]).encode()).hexdigest()
    return doc

def write(z,doc):
    source_audit.export(z,doc,safe)
    blob=dump(doc)
    z.writestr('Parser.json',blob)
    template=(HOME/'parser.html').read_text(encoding='utf8')
    template=template.replace('<link rel="stylesheet" href="/parser.css">','<style>'+(HOME/'parser.css').read_text(encoding='utf8')+'</style>')
    template=template.replace('<script src="/parser.js"></script>','<script id="doc" type="application/json">'+blob.replace('<',r'\u003c')+'</script><script>'+(HOME/'parser.js').read_text(encoding='utf8')+'</script>')
    z.writestr('Parser.html',template)
    f=io.StringIO();w=csv.writer(f)
    w.writerow(['commit','path','name','start','comparison','parser','end','params','returns','status'])
    files={v['path']:v['runs'] for v in doc['files']}
    for r in doc['rows']:
        for k in doc['parsers']:
            w.writerow(map(safe,[doc['commit'],r['path'],r['name'],r['start'],r['state'],k,*r['runs'].get(k,['','','']),files[r['path']][k]['state']]))
    z.writestr('Methods.csv',f.getvalue().encode('utf-8-sig'))
    f=io.StringIO();w=csv.writer(f)
    w.writerow(['commit','path','parser','status','methods','ms','notes'])
    for v in doc['files']:
        for k,t in v['runs'].items():
            w.writerow(map(safe,[doc['commit'],v['path'],k,t['state'],t['count'],t['ms'],' / '.join(t['notes'])]))
    z.writestr('Files.csv',f.getvalue().encode('utf-8-sig'))
