"""Live search on completed jobs and independently reproducible evaluation."""
import html
import argparse,hashlib,json,os,threading,zipfile
from pathlib import Path
import gap_model,issue_bench as b,retrieve
from discovery import ReviewError
from jobs import InputError
# The frozen snippet renderer calls the legacy tokenizer by its earlier name.
b.terms=b.tokens
from retrieval_eval import evaluate_run

HOME=b.HOME
ROOT=HOME/'retrieval'
LOCK=threading.Lock()
MODES=('old','offline','local')

def verify():
    for s in (ROOT/'frozen.sha256').read_text().splitlines():
        sha,name=s.split()
        if hashlib.sha256((HOME/name).read_bytes()).hexdigest()!=sha:
            raise ValueError('檢索基準程式已變動 '+name)

def expand(text,cfg,key):
    try:return retrieve.model_terms(text,cfg,key),''
    except ReviewError as e:return [],str(e)
    except (ValueError,TypeError,OSError,UnicodeError):return [],'模型服務或設定異常。'

def search(manager,desk,obj):
    text=obj.get('text')
    if not isinstance(text,str) or not 1<=len(text.strip())<=2000:raise InputError('請輸入 1 至 2000 字的工單描述。')
    j=obj.get('job');engine=obj.get('engine')
    if not isinstance(j,str) or engine not in b.ENGINES:raise InputError('請選擇工作與 Parser。')
    method=obj.get('neural','off')
    if method not in ('off','dense','cross','both','compare'):raise InputError('未知的模型模式。')
    if not LOCK.acquire(False):raise InputError('正在處理上一筆檢索。')
    try:
        with manager.lock:
            p=manager.folder(j)/'result.zip'
            job=manager.items[j];engines=job.get('parsers',[])
            if job['state']!='done' or engine not in engines or p.is_symlink():raise InputError('找不到已完成的工作或指定的 Parser。')
        main=engines[0]==engine
        try:
            with zipfile.ZipFile(p) as z:
                d=json.loads(z.read('layer1.json' if main else 'parsers/'+engine+'/layer1.json'))
        except (ValueError,OSError,zipfile.BadZipFile,KeyError):raise InputError('無法讀取快照。')
        words=[];warning='';model=''
        if obj.get('llm') is True:
            if not desk.busy.acquire(False):raise InputError('模型使用中，請稍後再試。')
            try:
                with desk.lock:
                    if not desk.cfg['url'] or desk.version!=obj.get('version'):raise InputError('設定已變更，請重新載入並核對目的地。')
                    cfg,key=dict(desk.cfg),desk.key
                words,warning=expand(text,cfg,key)
                if words:model=cfg['model']
            finally:desk.busy.release()
        ix=retrieve.index(d)
        old=b.rank(d,text)[:10]
        for hit in old:
            v=ix[0][hit['id']]['v']
            lines=v['snippet'].split('\n')
            matches=set(hit['terms'])
            j0=max(range(len(lines)),key=lambda i:len(set(b.tokens(lines[i])) & matches))
            lo=max(0,j0-2)
            hit.update(first=lo+v['start_line'],focus=j0+v['start_line'],snippet='\n'.join(lines[lo:lo+5])[:1200])
        baseline=retrieve.retrieve(ix,text)
        offline=baseline[:10]
        groups={};note=''
        if method!='off':
            import pilot
            groups,note=pilot.infer(d,text,words,pilot.ARMS if method=='compare' else [method])
        if hasattr(manager,'semantic'):
            import semantic_cards as sc
            rows=sc.compile_semantics(d)['cards']
            active=manager.semantic.approved(j,engine,d,rows)
            groups['semantic']=sc.rank(ix,rows,text,baseline,sc.search_text(d,active))[:10]
            groups['approvedCount']=len(active)
        return dict(**groups,neural_warning=note,old=old,offline=offline,job=j,main=main,revision=d['scope']['revision'],count=len(ix[0]),engine=engine,
            model=model,words=words,warning=warning,top=retrieve.retrieve(ix,text,words)[:10] if words else offline)
    finally:LOCK.release()

def screen(data,token=''):
    page=(HOME/'retrieval.html').read_text(encoding='utf8')
    fallback=''
    if not token and 'rows' in data:
        k=data['engines'][0]
        fallback='<div class="panel pad"><h2>工單排名 · '+html.escape(k)+'</h2><p>各欄依序為 2.2、2.3 離線及地端流程。名次愈小愈好。完整互動請在瀏覽器開啟。</p>'
        for group,label in [('blind','盲測'),('dev','回歸')]:
            fallback+='<h3>'+label+'</h3>'
            for x in data['rows']:
                if x['group']!=group:continue
                ranks=' → '.join(str(x['results'][k][m]['rank'] or '—') for m in MODES)
                fallback+='<p>#'+html.escape(x['id']+' '+x['zh'])+'　<b>'+html.escape(ranks)+'</b>'+('（降級離線）' if x['error'] else '')+'</p>'
        fallback+='</div>'
    page=page.replace('@STATIC@',fallback)
    if not token:
        css=(HOME/'retrieval.css').read_text(encoding='utf8')
        js=(HOME/'retrieval.js').read_text(encoding='utf8')
        page=page.replace('<link rel="stylesheet" href="/retrieval.css">','<style>'+css+'</style>')
        page=page.replace('<script src="/retrieval.js"></script>','<script>'+js+'</script>')
    return page.replace('@TOKEN@',token).replace('@JSON@',json.dumps(data,ensure_ascii=False).replace('<',r'\u003c'))

def metrics(rows,engine,mode):
    runs=[x['results'][engine] for x in rows]
    ranks=[r[mode]['rank'] for r in runs]
    return dict(n=len(rows),built=sum(bool(r['target']) for r in runs),top1=ranks.count(1),
        top5=sum(0<(p or 0)<=5 for p in ranks),top20=sum(0<(p or 0)<=20 for p in ranks),
        mrr=round(sum(1/p for p in ranks if p)/len(rows),4))

def evaluate(engines,cache,cfg=None,loader=None):
    verify()
    rows=[]
    for group,folder,filename in [('dev','benchmark','cases'),('blind','retrieval','holdout')]:
        for c in b.read(HOME/folder/(filename+'.json')):
            n=c['id']
            if cfg:words,error=expand(c['title'],cfg,os.environ.get('CODECARDS_API_KEY',''))
            else:words,error=cache['items'][n]['words'],cache['items'][n]['error']
            row=dict(c,group=group,words=words,error=error,results={})
            for k in engines:
                if loader:doc=loader(c,k)
                else:
                    # CLI only. Restore the legacy suite path even on parse failure.
                    root=b.ROOT
                    try:
                        b.ROOT=HOME/folder
                        doc=b.scan(c,k)
                    finally:b.ROOT=root
                r=evaluate_run(doc,c,words)
                row['results'][k]=r
                print(n,k,[r[m]['rank'] for m in MODES],error,flush=True)
            rows.append(row)
    out=dict(engines=engines,model=(cfg or cache)['model'],mode='live' if cfg else 'replay',rows=rows,summary={})
    for g in ('dev','blind'):
        subset=[x for x in rows if x['group']==g]
        out['summary'][g]={k:{m:metrics(subset,k,m) for m in MODES} for k in engines}
    return out

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--engine',choices=b.ENGINES+['all'],default='tree')
    p.add_argument('--out',type=Path,default=Path('retrieval-report'))
    p.add_argument('--live-model',type=Path,help='OpenAI 相容內網設定 JSON。金鑰從 CODECARDS_API_KEY 讀取')
    a=p.parse_args();cfg=gap_model.parse(b.read(a.live_model)) if a.live_model else None
    engines=b.ENGINES if a.engine=='all' else [a.engine]
    data=evaluate(engines,b.read(ROOT/'terms.json'),cfg)
    a.out.mkdir(exist_ok=True,parents=True)
    b.write(a.out/'scores.json',data)
    (a.out/'report.html').write_text(screen(data),encoding='utf8')
    print(json.dumps(data['summary'],indent=2))
    if not cfg:
        baseline=b.read(ROOT/'results.json')
        def ranks(d):
            return {(x['id'],k):[x['results'][k][m]['rank'] for m in MODES] for x in d['rows'] for k in engines}
        if ranks(data)!=ranks(baseline):raise SystemExit('與封存名次不符，請檢查輸出。')
    elif any(x['error'] for x in data['rows']):raise SystemExit('已產生報告，部分工單降級。')

if __name__=='__main__':main()
