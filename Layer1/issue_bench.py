"""Offline, revision-pinned issue retrieval benchmark for CodeCards."""
import argparse,collections,hashlib,json,math,re,sys,tempfile,time,zipfile
from pathlib import Path
from card_contract import validate
from build_cards import compile_cards
HOME=Path(__file__).resolve().parent
ROOT=HOME/'benchmark'
ENGINES=['tree','builtin','ast']
def read(path):return json.loads(Path(path).read_bytes())
def write(path,obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
def scan(ticket,engine):
    manifest=read(ROOT/'manifest.json')[ticket['id']]
    with tempfile.TemporaryDirectory() as td,zipfile.ZipFile(ROOT/'fixtures.zip') as z:
        tmp=Path(td); repo=tmp/'repo';(repo/'source').mkdir(parents=True)
        for name,sha in manifest.items():
            if not re.fullmatch(r'source/[^/\\]+\.(?:pas|dfm|inc)',name,re.I):raise ValueError(name)
            content=z.read(sha)
            if hashlib.sha256(content).hexdigest()!=sha:raise ValueError('fixture hash '+name)
            (repo/name).write_bytes(content)
        cfg=tmp/'config.json'
        write(cfg,dict(system='HeidiSQL',fab='BENCH',environment='TEST',revision=ticket['revision'],wrappers=[],parser=engine,preprocess=True,defines=['WIN32','VER340'],fallback_encoding='cp1252'))
        compile_cards(repo,cfg,tmp/'run',cards_only=True)
        d=read(tmp/'run/layer1.json');validate(d)
        return d

# Ranking sees only the user's query and pre-change card records. No answers or patches.
STOP=set('a an and are as at be been but by cannot do does for from get have if in is it of on or ran seem that the there this to when while with wrong not only'.split())
def tokens(text):
    text=re.sub(r'([a-z])([A-Z])',r'\1 \2',text)
    text=re.sub(r'([A-Z])([A-Z][a-z])',r'\1 \2',text)
    for w in re.findall(r'[a-z0-9]+|[\u3400-\u9fff]+',text.lower()):
        if not w.isascii():
            if len(w)==1:yield w
            for j in range(len(w)-1):yield w[j:j+2]
            continue
        if len(w)<2 or w in STOP:continue
        if w.endswith('ies') and len(w)>5:w=w[:-3]+'y'
        elif w.endswith('ing') and len(w)>5:w=w[:-3]
        elif w.endswith('ed') and len(w)>5:w=w[:-2]
        elif w.endswith('s') and not w.endswith(('ss','us')) and len(w)>3:w=w[:-1]
        if w.endswith(('ll','nn')):w=w[:-1]
        if w not in STOP:yield w

def rank(d,query):
    q=set(tokens(query))
    ev={v['id']:v for v in d['evidence']};hints=collections.defaultdict(list)
    for x in d.get('ui_label',[]):hints[x['target']].append(x['caption'])
    for x in d['binding']:hints[x['target']].append(x['event'])
    for x in d.get('sql_route',[]):
        for key in ('entry','getter','config','executor'):
            hints[x[key]].extend([x['branch'],x['setting'],x['prefix']])
    for e in d['edge']:
        if e['kind']!='CALLS':hints[e['src']].append(e.get('literal') or '')
    docs=[];freq=collections.Counter();n=0
    for c in d['cards']:
        if c['type']!='CODE':continue
        n+=1;v=ev[c['evidence_id']]
        labels=set(tokens(' '.join(hints[c['id']])))
        name=set(tokens(c['name'].split('.')[-1]))
        body=collections.Counter(tokens(v['snippet']))
        hit=q.intersection(body.keys()|labels|name)
        if not hit:continue
        freq.update(hit);size=sum(body.values())
        # Saturate repeated text, penalize long bodies, prioritize UI and method names.
        weights={w:3.5*(w in name)+2.5*(w in labels)+body[w]*2.2/(body[w]+1.2*(0.3+0.7*size/150)) for w in sorted(hit)}
        docs.append((c,v,weights))
    ranked=[]
    for c,v,weights in docs:
        score=sum(weight*math.log(1+(n-freq[w]+.5)/(freq[w]+.5)) for w,weight in weights.items())
        ranked.append(dict(id=c['id'],name=c['name'],path=v['path'],start=v['start_line'],end=v['end_line'],score=round(score,5),terms=list(weights)))
    return sorted(ranked,key=lambda r:(-r['score'],r['path'],r['start'],r['id']))

def evaluate(d,case):
    if d['scope']['revision']!=case['revision']:raise ValueError('卡片版本與工單的修復前版本不一致。')
    ev={v['id']:v for v in d['evidence']}
    def matches(x):
        return x['path']==case['path'] and x['start']<=case['line']<=x['end'] and (not case.get('method') or x['name'].lower()==case['method'].lower())
    def display(x,line):
        v=ev[cards[x['id']]['evidence_id']];lines=v['snippet'].split('\n')
        first=max(0,line-v['start_line']-3)
        return dict(x,snippet='\n'.join(lines[first:first+7]),first=first+v['start_line'],focus=line)
    cards={x['id']:x for x in d['cards'] if x['type']=='CODE'}
    def query(text):
        hits=rank(d,text)
        pos=next((i for i,x in enumerate(hits,1) if matches(x)),None)
        def preview(x):
            v=ev[cards[x['id']]['evidence_id']]
            scored=[(len(set(tokens(l)).intersection(x['terms'])),-i) for i,l in enumerate(v['snippet'].split('\n'))]
            return dict(display(x,x['start']-max(scored)[1]),correct=matches(x))
        return dict(rank=pos,total=len(hits),top=[preview(x) for x in hits[:5]])
    title=query(case['title'])
    detail=query(case['title']+' '+case['keywords']) if case.get('keywords') else title
    target=None
    for c in cards.values():
        v=ev[c['evidence_id']]
        x=dict(id=c['id'],path=v['path'],name=c['name'],start=v['start_line'],end=v['end_line'])
        if matches(x):
            target=display(x,case['line']);break
    return dict(title=title,detail=detail,target=target,count=len(cards),snapshot=d['scope']['snapshot'])

def benchmark(cache=None,engines=ENGINES):
    data=[]
    for c in read(ROOT/'cases.json'):
        row=dict(c,results={})
        for k in engines:
            d=read(cache/(c['id']+'-'+k+'.json')) if cache else scan(c,k)
            validate(d)
            outcome=evaluate(d,c)
            outcome['lineVerified']=check_line(c,outcome)
            row['results'][k]=outcome
            print(c['id'],k,outcome['count'],bool(outcome['target']),outcome['title']['rank'],outcome['detail']['rank'],flush=True)
        data.append(row)
    return data

def check_line(case,res):
    t=res['target']
    if not t:return False
    i=case['line']-t['first'];lines=t['snippet'].split('\n')
    return 0<=i<len(lines) and ('-'+lines[i]) in case['patch'].splitlines()

def screen(data,live=False):
    s=(HOME/'bench.html').read_text(encoding='utf8')
    if not live:
        s=s.replace('<link rel="stylesheet" href="/bench.css">','<style>'+(HOME/'bench.css').read_text(encoding='utf8')+'</style>')
        s=s.replace('<script src="/bench.js"></script>','<script>'+(HOME/'bench.js').read_text(encoding='utf8')+'</script>')
        s=s.replace('@TOKEN@','')
    return s.replace('@DATA@',json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c'))

def custom(doc,o):
    validate(doc)
    if not all(isinstance(o.get(x,''),str) and len(o.get(x,''))<=limit for x,limit in [('title',600),('keywords',600),('path',500),('method',300),('revision',80),('id',60)]):
        raise ValueError('請檢查工單欄位長度。')
    if not o.get('title','').strip() or not o.get('path','').strip() or type(o.get('line'))!=int or not 1<=o['line']<=10000000:
        raise ValueError('請輸入報案文字、原始碼相對路徑與正整數行號。')
    c={x:o.get(x,'').strip() for x in ['id','title','keywords','method','path','revision']}
    c['line']=o['line'];c['path']=c['path'].replace('\\','/')
    if c['revision']!=doc['scope']['revision']:raise ValueError('請選擇與工單相符的修復前快照。')
    if c['path'] not in {v['path'] for v in doc['evidence']}|{g['path'] for g in doc['gap']}:
        raise ValueError('此快照找不到該路徑，請確認大小寫及相對路徑。')
    if o.get('snapshot') and o['snapshot']!=doc['scope']['snapshot']:raise ValueError('快照指紋不符，請確認解析器與建卡設定。')
    return dict(c,result=evaluate(doc,c))

def job_test(manager,o):
    from jobs import InputError
    try:
        j=o.get('job')
        if not isinstance(j,str):raise ValueError('請先選擇已完成的建卡工作。')
        with manager.lock:
            zpath=manager.folder(j)/'result.zip'
            if manager.items[j]['state']!='done' or zpath.is_symlink():raise ValueError('無可用的快照。')
        with zipfile.ZipFile(zpath) as z:d=json.loads(z.read('layer1.json'))
        return custom(d,o)
    except (zipfile.BadZipFile,KeyError,OSError):raise InputError('無法讀取工作快照。')
    except ValueError as ex:raise InputError(str(ex))

def regression(data,base):
    failed=[]
    if {c['id'] for c in data}!=set(base) or len(data)!=len(base):raise ValueError('案例清單變更，請先審查基準。')
    for c in data:
        if not c['results']:raise ValueError('缺少解析結果')
        for k,r in c['results'].items():
            old=base[c['id']][k]
            for name in ('title','detail'):
                def tier(v):return 1 if v==1 else 2 if v and v<=5 else 3 if v and v<=20 else 4 if v else 5
                if tier(r[name]['rank'])>tier(old[name]):failed.append([c['id'],k,name])
            if old['matched'] and not check_line(c,r):failed.append([c['id'],k,'source'])
    return failed

def main():
    p=argparse.ArgumentParser(description='從修復前快照重建程式卡並回測工單檢索')
    p.add_argument('--engine',choices=ENGINES+['all'],default='all')
    p.add_argument('--out',type=Path,default=Path('issue-results'))
    p.add_argument('--suite',type=Path,help='JSON list of internal tickets with a relative layer1 file')
    args=p.parse_args();args.out.mkdir(parents=True,exist_ok=True)
    if args.suite:
        rows=[];failed=False
        for case in read(args.suite):
            base=args.suite.resolve().parent
            f=(base/case['layer1']).resolve()
            if base not in f.parents or f.suffix.lower()!='.json':raise ValueError('限案例目錄中的 JSON 快照')
            row=custom(read(f),case);rows.append(row)
            r=row['result']['title']['rank']
            print(case['id'], 'rank', r if r else 'miss', flush=True)
            if not r or r>int(case.get('max_rank',5)):failed=True
        if not rows:raise ValueError('未提供案例')
        write(args.out/'internal.json',rows)
        return int(failed)
    data=benchmark(engines=ENGINES if args.engine=='all' else [args.engine])
    write(args.out/'results.json',data)
    (args.out/'report.html').write_text(screen(data),encoding='utf8')
    failed=regression(data,read(ROOT/'baseline.json'))
    print('Regression:',failed or 'PASS',args.out.resolve())
    return int(bool(failed))
if __name__=='__main__':sys.exit(main())
