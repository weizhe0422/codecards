"""Reverse lookup over immutable CodeCards snapshots. Never execute repository code."""
from collections import defaultdict,deque
from pathlib import Path
import json,zipfile,threading
from hashlib import sha256

HOME=Path(__file__).resolve().parent
ACTIONS={'READS','UPDATES','INSERTS','DELETES'}
MAX_ROWS=3000
MAX_DEPTH=30

def compact(doc):
    """Keep only identifiers, call contexts and short evidence for the cross-repo index."""
    cards={c['id']:dict(name=c['name'],kind=c['fields'].get('kind') or c['type'],ev=c['evidence_id']) for c in doc['cards']}
    covered=set(doc.get('impact_methods',[]))
    edges=[e for e in doc['edge'] if e['kind'] in ACTIONS|{'CALLS','DB_CALL'} and
           not (e['kind']=='DB_CALL' and 'call_sites' in doc)]
    needed={c['ev'] for c in cards.values()}|{e['evidence_id'] for e in edges+doc['binding']}
    def route(steps):
        needed.update(s['evidence_id'] for s in steps)
        return [[s.get('card_id'),s['evidence_id']] for s in steps]
    flows=[]
    for f in doc.get('flows',[]):
        if f['state']=='EXCLUDED':continue
        r=f.get('route')
        if r is None:
            # Old snapshots have value provenance only. Do not expand a shared sink blindly.
            r=[s for s in f['steps'] if s.get('card_id') and s['kind']!='branch'][:1]
        tail=f['steps'][-1]
        flags=[s for s in f['steps'] if s['kind']=='branch']
        flows.append(dict(id=f['id'],call=f['call'],arity=f.get('arity'),state=f['state'],
            service=f['service'],rule=f['rule_id'],reason=f['reason'],edge_ids=f['edge_ids'],
            effects=f.get('effects',[]),sql=(f.get('sql') or '')[:800],path=f['path'],line=f['line'],
            route=route(r)+route([tail]),conditions=f.get('conditions',[]),guards=route(flags)))
    sites=[]
    for x in doc.get('call_sites',[]):
        if not x.get('source_card'):continue
        needed.add(x['evidence_id'])
        sites.append(dict(unverified=x.get('fallback',False) and x.get('kind')=='DB_CALL',method=x['method'],arity=x['arity'],db=x['db'],proc=x['proc'],
            route=route(x['route'])+[[x['source_card'],x['evidence_id']]],fallback=x.get('fallback',False),
            conditions=[g['detail'] for g in x['guards']]))
    ev={x['id']:[x['path'],x['start_line'],x['snippet'][:360]] for x in doc['evidence'] if x['id'] in needed}
    return dict(scope=doc['scope'],cards=cards,edges=edges,binding=doc['binding'],ev=ev,flows=flows,
        sites=sites,covered=list(covered),text=doc.get('text_edges',[]),legacy='call_sites' not in doc,gaps=len(doc['gap']))

def namespace(meta):
    parts=[meta.get(k) for k in ('fab','environment','db')]
    if not all(v and v!='未核對' for v in parts):return None
    return tuple(parts)

def signature(value):
    return sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

class Index:
    def __init__(self,items,issues=()):
        self.notes=list(issues)
        self.meta={};self.docs={}
        self.incoming=defaultdict(list)
        self.events=defaultdict(list)
        self.targets=defaultdict(list)
        self.names={}
        self.missing=0
        self.local=defaultdict(list);self.defs=defaultdict(list)
        for job,branch,d in items:
            scope=d['scope']
            self.meta[job]=meta=dict(job=job,system=scope['system'],branch=branch,fab=scope['fab'],
                environment=scope['environment'],db=scope.get('db_service') or '',commit=scope['revision'],
                snapshot=scope['snapshot'],gaps=d['gaps'],legacy=d['legacy'])
            self.docs[job]=d
            if d['legacy']:self.notes.append(meta['system']+' 使用舊版快照，建議重掃以包含外部呼叫與精確路徑。')
            for cid,c in d['cards'].items():
                if c['kind'] in ('procedure','function'):
                    name=c['name'].upper()
                    # OWNER.PACKAGE.ROUTINE also answers to PACKAGE.ROUTINE.
                    for key in {name,name.partition('.')[2] if name.count('.')>1 else name}:
                        self.local[job,key].append(cid)
                        if namespace(meta):self.defs[namespace(meta),key].append((job,cid))
                    self.add('procedure',name,'DEFINITION',[self.step(job,cid,c['ev'])],expand=False)
        for j,d in self.docs.items():self.populate(j,d)
        if self.missing:self.notes.append(f'{self.missing} 個程序呼叫點未能唯一連結，資料表影響可能低估。請從程序名稱查閱原因。')
        self.version=signature([self.meta,self.notes])
    def step(self,j,cid,ev,name=None):
        doc=self.docs[j]
        path,line,text=doc['ev'][ev]
        return dict(job=j,card=cid,name=name or doc['cards'][cid]['name'],path=path,line=line,text=text)
    def add(self,kind,name,op,route,expand=True,**kw):
        if not name or not route:return
        key=(kind,name.upper())
        self.names.setdefault(key,name)
        self.targets[key].append(dict(op=op,route=route,expand=expand,**kw))
    def populate(self,j,d):
        def steps(route):return [self.step(j,cid,ev) for cid,ev in route if cid]
        cards=d['cards'];ns=namespace(self.meta[j])
        for b in d['binding']:
            self.events[j,b['target']].append(self.step(j,b['target'],b['evidence_id'],b['event']))
        by_edge={};used=set()
        for f in d['flows']:
            used.add((f['path'],f['line'],f['call'].upper()))
            route=steps(f['route'])
            if not route:continue
            info=dict(flow=f['id'],conditions=f['conditions'],service=f['service'],rule=f['rule'],
                effects=f['effects'] if f['state']=='LINKED' else [],sql=f['sql'],guards=steps(f['guards']),arity=f['arity'],state=f['state'],note=f['reason'])
            self.add('component',f['call'],'CALL',route,False,**info)
            if f['state']=='LINKED':
                for edge in f['edge_ids']:by_edge[edge]=(route,info)
        seen_db=set()
        for x in d['sites']:
            route=steps(x['route'])
            if not route:continue
            last=route[-1]
            if x['method'] and (last['path'],last['line'],x['method'].upper()) not in used:
                self.add('component',x['method'],'CALL',route,x['fallback'],arity=x['arity'],
                    conditions=x['conditions'],note='元件呼叫位置，未推定資料讀寫。')
            if not x['db'] or not x['proc']:continue
            proc=x['proc'].upper()
            seen_db.add((last['card'],last['line'],proc))
            local=self.local.get((j,proc),[])
            options=[(j,c) for c in local] if local else self.defs.get((ns,proc),[])
            if x.get('unverified'):
                options=[]
                note='僅有字面呼叫點，未解析控制流程，停止跨程序追蹤。'
            elif len(options)==1:
                dest=options[0]
                note='同一快照內的候選呼叫' if dest[0]==j else '跨 Repo 候選，請核對部署版本與 DB 路由。'
                self.incoming[dest].append((route,x['fallback'],x['conditions']))
            elif len(options)>1:note='同名程序定義不唯一，未延伸資料表影響。'
            elif not ns:note='未指定站點、環境或資料庫別名，僅保留呼叫。'
            else:note='同範圍沒有相符的程序定義，僅保留呼叫。'
            if len(options)!=1:self.missing+=1
            self.add('procedure',proc,'CALL',route,x['fallback'],note=note,conditions=x['conditions'],
                     state='LINKED' if len(options)==1 else 'UNRESOLVED')
        covered=set(d.get('covered',[]))
        text=set(d.get('text',[]))
        for e in d['edges']:
            a,b=e['src'],e['dst']
            caller=self.step(j,a,e['evidence_id'])
            name=cards[b]['name']
            if e['kind'] in ACTIONS:
                if e['id'] in by_edge:
                    route,info=by_edge[e['id']]
                    self.add('table',name,e['kind'],route,False,**info)
                else:
                    # Direct PL/SQL evidence and older bridge traces with no flow IDs.
                    generic=cards[a]['kind']=='method'
                    form=caller['path'].lower().endswith('.dfm')
                    self.add('table',name,e['kind'],[caller],not generic,
                             note='SQL 寫在表單元件裡，由這個方法執行，請核對實際執行路徑。' if form and generic else
                                  '表單元件自己的 SQL，沒看到直接執行它的方法。' if form else
                                  '依字串內容還原的候選關聯，請核對實際執行路徑。' if e['id'] in text else
                                  '舊版元件證據，請重掃以確認入口。' if generic else '')
            else:
                if (a,caller['line'],name.upper()) in seen_db:continue
                self.incoming[j,b].append(([caller],True,[]))
                kind='component' if cards[b]['kind']=='method' else 'procedure'
                if kind!='component' or a not in covered:self.add(kind,name,'CALL',[caller])
    def catalog(self):
        targets=[dict(kind=k[0],name=self.names[k],hits=len(v)) for k,v in self.targets.items()]
        targets.sort(key=lambda x:(x['kind'],-x['hits'],x['name']))
        return dict(version=self.version,targets=targets,scopes=list(self.meta.values()),notes=self.notes)
    def query(self,kind,name):
        key=(kind,name.upper())
        rows=[];truncated=False;cycles=False
        for seed in self.targets.get(key,[]):
            # One shortest route per upstream method for each access site. Context-bound
            # calls already have a path and must never inherit unrelated callers.
            queue=deque([(seed['route'],seed['expand'],seed.get('conditions',[]),0)])
            seen=set()
            while queue and len(rows)<MAX_ROWS:
                path,expand,guards,depth=queue.popleft()
                start=path[0];origin=(start['job'],start['card'])
                if expand and origin in seen:continue
                if expand:seen.add(origin)
                parents=self.incoming.get(origin,[]) if expand else []
                bindings=self.events.get(origin,[]) if seed['op']!='DEFINITION' else []
                local=False
                for prefix,more,conditions in parents:
                    if prefix[0]['job']==origin[0]:local=True
                    if depth>=MAX_DEPTH or len(queue)>=MAX_ROWS:
                        truncated=True;continue
                    if any((s['job'],s['card'])==(prefix[0]['job'],prefix[0]['card']) for s in path):
                        cycles=True;continue
                    queue.append((prefix+path,more,conditions+guards,depth+1))
                if bindings or not local or depth>=MAX_DEPTH or not queue:
                    for event in bindings or [None]:
                        if len(rows)>=MAX_ROWS:truncated=True;break
                        chain=([event] if event else [])+path
                        row=dict(seed,route=chain,conditions=guards,origin=origin[0],
                            cross=origin[0]!=path[-1]['job'],entry=chain[0]['name'])
                        row.pop('expand')
                        rows.append(row)
            if queue:truncated=True;break
        return dict(kind=kind,name=self.names.get(key,name),rows=rows,truncated=truncated,cycles=cycles,version=self.version)

class Store:
    def __init__(self,manager):
        self.manager=manager
        self.lock=threading.Lock()
        self.cached=None;self.key=None;self.demo=None
    def get(self,lab=False):
        with self.lock:
            if lab:
                if not self.demo:
                    from impact_demo import fixtures
                    self.demo=Index(fixtures())
                return self.demo
            items=[];seen=set();issues=[];files=[];latest=set()
            for s in self.manager.list():
                if s.get('demo'):continue
                scope=s.get('identity')
                if not scope:
                    if s['state']=='done':issues.append('部分早期紀錄缺少範圍，請重掃。')
                    continue
                if scope in seen:continue
                if s['state']!='done':
                    if scope not in latest:issues.append(s['system']+' / '+s['fab']+' 最新工作尚未成功，僅列可用的上次成功結果。')
                    latest.add(scope);continue
                seen.add(scope)
                try:
                    p=self.manager.folder(s['id'])/'result.zip'
                    if p.is_symlink() or not p.is_file():raise OSError()
                    stat=p.stat()
                    files.append((s['id'],s['branch'],p,stat.st_size,stat.st_mtime_ns))
                except (ValueError,OSError,RuntimeError):issues.append(s['system']+' 結果遺失，已略過。')
            fingerprint=(files,issues[:])
            if self.cached and self.key==fingerprint:return self.cached
            for j,branch,p,_,_ in files:
                try:
                    with zipfile.ZipFile(p) as z:
                        if 'impact.json' in z.namelist():d=json.loads(z.read('impact.json'))
                        else:d=compact(json.loads(z.read('cards.json')))
                    items.append((j,branch,d))
                except (KeyError,TypeError,ValueError,OSError,zipfile.BadZipFile,RuntimeError):
                    issues.append(j[:10]+' 無法讀取，已略過。')
            self.cached=Index(items,issues)
            self.key=fingerprint
            return self.cached
