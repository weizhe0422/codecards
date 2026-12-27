"""Evidence catalog and scoped, append-only decisions for Delphi SQL calls."""
import json,hashlib,sqlite3,zipfile,re
from pathlib import Path
from collections import Counter
from datetime import datetime
from contextlib import closing
import bridge

HOME=Path(__file__).resolve().parent

class ReviewError(ValueError):pass

def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def identity(repo,s):
    return digest([repo,s['system'],s['branch'],s['fab'],s['environment']])

def srcset(s,trace):
    data={k:s[k] for k in ('system','branch','fab','environment','commit','identity')}
    data.update(job=s['id'],trace=trace)
    return data

def fixtures():
    out=[]
    for p in sorted((HOME/'lab').glob('*.pas')):
        raw=p.read_text(encoding='utf8')
        trace=[]
        bridge.scan({p.name:raw.splitlines()},dict(wrappers=[]),trace)
        out.append(dict(system=p.stem,branch='demo',fab='SITE_'+p.stem[-1],environment='TEST',
                        identity='lab-'+p.stem,commit=digest(raw),job='lab',trace=trace))
    return out

def samples(manager,lab):
    if lab:return fixtures(),0
    seen=set()
    items=[]
    skipped=0
    for s in manager.list():
        if s['demo'] or s['state']!='done':continue
        if not s.get('identity'):
            skipped+=1
            continue
        if s['identity'] in seen:continue
        seen.add(s['identity'])
        try:
            zpath=manager.folder(s['id'])/'result.zip'
            if zpath.is_symlink():raise OSError()
            with zipfile.ZipFile(zpath) as z:trace=json.loads(z.read('observations.json'))
            items.append(srcset(s,trace))
        except (ValueError,KeyError,OSError,zipfile.BadZipFile):skipped+=1
    return items,skipped

def combine(items):
    groups={}
    for item in items:
        for obs in item['trace']:
            key=digest([obs['call'].casefold(),obs['arity']])[:24]
            g=groups.setdefault(key,dict(key=key,call=obs['call'],arity=obs['arity'],scopes=[],risk=bridge.verdict(obs['call'])))
            scope={k:v for k,v in item.items() if k!='trace'}
            scope['sites']=obs['sites']
            hints=Counter(str(a['pos']) for site in obs['sites'] for a in site['args'] if a['effects'])
            scope['positions']=dict(hints)
            g['scopes'].append(scope)
    for g in groups.values():
        g['positions']=sorted({int(x) for s in g['scopes'] for x in s['positions']})
        g['hits']=sum(len(s['sites']) for s in g['scopes'])
        g['systems']=len(set(s['system'] for s in g['scopes']))
        g['ops']=sorted({a['op'] for s in g['scopes'] for site in s['sites'] for a in site['args'] if a['op']})
        if len(g['positions'])>1 and g['risk']!='SINK':g['risk']='MIXED'
    return sorted(groups.values(),key=lambda g:(-g['systems'],-g['hits'],g['call']))

def assess(site,pos,mode):
    if mode in ('IGNORE','OFF'):return mode,[]
    if site['conditional']:return 'UNKNOWN',[]
    matches=[a for a in site['args'] if a['hint']]
    if len(matches)>1:return 'AMBIGUOUS',[]
    if not matches:return 'UNKNOWN',[]
    a=matches[0]
    if a['pos']!=pos:return 'POSITION',[]
    if not a['effects']:return 'UNKNOWN',[]
    if mode not in ('AUTO','QUERY' if a['op']=='SELECT' else 'WRITE'):return 'MODE',[]
    return 'MATCH',a['effects']

class Registry:
    def __init__(self,manager):
        self.manager=manager
        self.path=manager.root/'registry.sqlite'
        with closing(sqlite3.connect(self.path)) as c:
            c.executescript('''
            CREATE TABLE IF NOT EXISTS revisions(
              seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, review TEXT NOT NULL,
              scope TEXT NOT NULL, signature TEXT NOT NULL, rule TEXT NOT NULL,
              actor TEXT NOT NULL, note TEXT NOT NULL, source_job TEXT NOT NULL, summary TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS lookup ON revisions(scope,signature,seq);
            ''')
    def history(self,lab):
        with closing(sqlite3.connect(self.path)) as c:
            c.row_factory=sqlite3.Row
            h=[]
            for r in c.execute('SELECT * FROM revisions ORDER BY seq DESC'):
                if r['scope'].startswith('lab-')!=lab:continue
                h.append(dict(dict(r),rule=json.loads(r['rule']),summary=json.loads(r['summary'])))
            return h
    def active(self,identity):
        with closing(sqlite3.connect(self.path)) as c:
            return [json.loads(row[0]) for row in c.execute('''SELECT rule FROM revisions WHERE seq IN
            (SELECT max(seq) FROM revisions WHERE scope=? GROUP BY signature) ORDER BY seq''',(identity,))
                    if json.loads(row[0])['mode']!='OFF']
    def view(self,lab):
        items,skipped=samples(self.manager,lab)
        groups=combine(items)
        history=self.history(lab)
        live={}
        for r in history:live.setdefault((r['scope'],r['signature']),r)
        for g in groups:
            for s in g['scopes']:
                r=live.get((s['identity'],g['key']))
                s['version']=r['seq'] if r else 0
                s['rule']=r['rule'] if r else None
            g['revision']=digest(g)
        return dict(groups=groups,history=history,skipped=skipped,scope_count=len(items))
    def locate(self,obj):
        lab=obj.get('lab') is True
        g=next((g for g in self.view(lab)['groups'] if g['key']==obj.get('key')),None)
        if not g or obj.get('revision')!=g['revision']:raise ReviewError('分析或規則已變更，請重新整理並重新試算。')
        chosen=obj.get('scopes')
        if not isinstance(chosen,list) or not chosen or not all(isinstance(x,str) for x in chosen):raise ReviewError('請選擇至少一個適用範圍。')
        g['scopes']=[s for s in g['scopes'] if s['identity'] in chosen]
        if len(chosen)!=len(g['scopes']):raise ReviewError('範圍不符，請重新整理。')
        return g
    def preview(self,obj):
        g=self.locate(obj)
        mode=obj.get('mode')
        pos=obj.get('pos')
        svc=obj.get('service','')
        if not isinstance(svc,str) or len(svc)>100 or any(ord(c)<32 for c in svc):raise ReviewError('服務名稱不正確。')
        if mode not in ('QUERY','WRITE','AUTO','IGNORE','OFF'):raise ReviewError('未知的操作類型。')
        if mode in ('IGNORE','OFF'):pos=1;svc=''
        if type(pos)!=int or not 1<=pos<=min(g['arity'],32):raise ReviewError('參數位置超出範圍。')
        totals=Counter()
        rows=[]
        issues=[]
        if mode not in ('IGNORE','OFF') and not svc.strip():issues.append('須填入已查證的邏輯服務名稱。')
        if mode not in ('IGNORE','OFF') and g['risk']=='SINK':issues.append('疑似紀錄、顯示或格式化用途。這版只允許排除或停用此類規則。')
        for s in g['scopes']:
            count=Counter()
            for site in s['sites']:
                status,edges=assess(site,pos,mode)
                count[status]+=1
                totals[status]+=1
                totals['edges']+=len(edges)
                rows.append(dict(system=s['system'],path=site['path'],line=site['start'],status=status,edges=edges))
            if mode not in ('IGNORE','OFF') and not count['MATCH']:issues.append(s['system']+' 沒有可驗證的命中。')
        if any(totals[k] for k in ('MODE','POSITION','AMBIGUOUS')):issues.append('有位置、模式或多個 SQL 參數衝突。請縮小套用範圍或調整條件。')
        rule=dict(call=g['call'],arity=g['arity'],sql_arg=pos,mode=mode,service=svc.strip())
        sig=digest([g['revision'],[s['identity'] for s in g['scopes']],rule,dict(totals)])
        return dict(rule=rule,totals=dict(totals),rows=rows,issues=issues,token=sig)
    def publish(self,obj):
        actor=obj.get('actor')
        note=obj.get('note')
        if not all(isinstance(x,str) and x.strip() and len(x)<=n for x,n in ((actor,80),(note,500))):
            raise ReviewError('請填寫覆核人及驗證依據。')
        with self.manager.lock,closing(sqlite3.connect(self.path)) as db:
            db.execute('BEGIN IMMEDIATE')
            try:
                g=self.locate(obj)
                result=self.preview(obj)
                if result['issues']:raise ReviewError(' '.join(result['issues']))
                if result['token']!=obj.get('token'):raise ReviewError('設定變更後須重新試算。')
                stamp=datetime.now().astimezone().isoformat(timespec='seconds')
                for s in g['scopes']:
                    rule=result['rule'].copy()
                    meta={k:s[k] for k in ('system','fab','environment','branch','commit')}
                    meta['trial']=result['totals']
                    cur=db.execute('INSERT INTO revisions(ts,review,scope,signature,rule,actor,note,source_job,summary) VALUES(?,?,?,?,?,?,?,?,?)',
                        (stamp,result['token'],s['identity'],g['key'],'{}',actor.strip(),note.strip(),s['job'],json.dumps(meta)))
                    rule['id']='registry.v'+str(cur.lastrowid)
                    db.execute('UPDATE revisions SET rule=? WHERE seq=?',(json.dumps(rule),cur.lastrowid))
                db.commit()
            except Exception:
                db.rollback()
                raise
        return dict(ok=True,changed=len(g['scopes']))
