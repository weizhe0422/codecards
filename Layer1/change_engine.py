"""Compare immutable code cards and project their changes onto the impact catalog."""
from collections import defaultdict
from pathlib import Path
import difflib, re, sqlite3
from impact import Index,compact,ACTIONS
from code_index import SUPPORTED
import plsql

WRITES=ACTIONS-{'READS'}
MAX_CHANGES=1000
MAX_ROUTES=5000
MAX_PATCH=10000

def projection(doc):
    """Record dependencies by name and source card, never by ordinal across commits."""
    ev={x['id']:x for x in doc['evidence']}
    cards={c['id']:c for c in doc['cards']}
    result={}
    for cid,c in cards.items():
        if c['type']!='CODE':continue
        e=ev[c['evidence_id']]
        result[cid]=dict(name=c['name'],kind='component' if c['fields']['language']=='Delphi' else 'procedure',
           file=e['path'],line=e['start_line'],end=e['end_line'],code=e['snippet'],deps=set(),conditions=set(),
           signature=c['fields'].get('signature_raw') or '',errors=[],sql=[])
    byid={e['id']:e for e in doc['edge']}
    def add(cid,op,name):
        if cid in result:result[cid]['deps'].add((op,name))
    for e in doc['edge']:
        op=e['kind'];dst=cards[e['dst']]
        if op=='RAISES':
            result[e['src']]['errors'].append([dst['fields']['guard_raw'] or '',str(dst['fields']['error_number']),dst['name']])
            add(e['src'],op,str(dst['fields']['error_number'])+' '+dst['name'])
        elif op in ACTIONS or op in ('CALLS','DB_CALL'):add(e['src'],op,dst['name'])
    for f in doc.get('flows',[]):
        if f['state']=='EXCLUDED':continue
        ids={t.get('card_id') for t in f['steps']+f.get('route',[])} & result.keys()
        for cid in ids:
            result[cid]['conditions'].update(f.get('conditions',[]))
            add(cid,'VIA',f['call'])
            if f.get('sql'):
                query=dict(sql=f['sql'][:1800],method=f['call'],conditions=f.get('conditions',[]),
                           file=f['path'],line=f['line'],service=f.get('service'),state=f['state'])
                if len(result[cid]['sql'])<10 and query not in result[cid]['sql']:result[cid]['sql'].append(query)
            if f['state']!='LINKED':add(cid,'CHECK',f['reason'] or 'SQL 規則尚未確認')
            for eid in f['edge_ids']:
                e=byid[eid]
                add(cid,e['kind'],cards[e['dst']]['name'])
    for x in doc.get('call_sites',[]):
        if x['db']:add(x['source_card'],'DB_CALL',x['proc'] or '動態名稱待查')
        if x['source_card'] in result:
            result[x['source_card']]['conditions'].update(g['detail'] for g in x['guards'])
    for item in result.values():
        item['deps']=sorted(item['deps'])
        item['conditions']=sorted(item['conditions'])
    return list(result.values())

def file_remainder(out,items,paths):
    spans=defaultdict(set)
    for x in items:
        spans[x['file']].update(range(x['line'],x['end']+1))
    other={}
    con=sqlite3.connect(out/'index'/'index.sqlite')
    try:
        for path,content in con.execute('SELECT path,content FROM files'):
            if path in paths and content is not None:
                other[path]='\n'.join(s for n,s in enumerate(content.splitlines(),1)
                                     if n not in spans[path] and s.strip())
    finally:con.close()
    return other

def ddl(text):
    # Explicit table DDL only. Ignore SQL comments and quoted strings through the PL/SQL lexer.
    try:tokens=list(plsql._tokens(text))
    except ValueError:return []
    k=[t.key for t in tokens];out=set()
    for i,v in enumerate(k[:-2]):
        if v in ('CREATE','ALTER','DROP','TRUNCATE') and k[i+1]=='TABLE' and plsql._ID.fullmatch(k[i+2]):
            name,_=plsql._name(k,i+2)
            if name:out.add((v,name))
    return sorted(out)

def difference(a,b):
    old=a['code'] if a else '';new=b['code'] if b else ''
    lines=list(difflib.unified_diff(old.splitlines(),new.splitlines(),fromfile='BASE',tofile='TARGET',lineterm='',n=2)) if max(len(old),len(new))<160000 else []
    patch='\n'.join(lines)
    if not lines and old!=new:patch='內容過長，請開啟原始版本比對。'
    def info(x):return {k:v for k,v in x.items() if k!='code'} if x else None
    status='ADD' if not a else 'DELETE' if not b else 'MOVE' if old==new and a['file']!=b['file'] else 'MODIFY'
    deps=set((a or {}).get('deps',[]))|set((b or {}).get('deps',[]))
    actions={op for op,_ in deps}
    risk='P1' if actions&(WRITES|{'DROP','ALTER','TRUNCATE','CREATE'}) or status=='DELETE' else 'P2'
    if status=='MOVE':risk='P3'
    obj=b or a
    if obj['kind']=='file' and not actions:risk='REVIEW'
    return dict(kind=obj['kind'],name=obj['name'],status=status,old=info(a),new=info(b),priority=risk,
                patch=patch[:MAX_PATCH],clipped=len(patch)>MAX_PATCH or not lines and old!=new,
                deps=sorted(deps),conditions=sorted(set((a or {}).get('conditions',[])+(b or {}).get('conditions',[]))))

def changes(old,new,files,left,right,notes):
    """Pair within a path/group, using exact signatures for overloads. Never guess a symbol rename."""
    renamed={f['old']:f['new'] for f in files if f['status']=='R'}
    groups=defaultdict(lambda:[[],[]])
    for side,items in enumerate((old,new)):
        for obj in items:
            path=obj['file']
            key=(renamed.get(path,path) if not side else path,obj['kind'],obj['name'].upper())
            groups[key][side].append(obj)
    result=[]
    for key,(a,b) in sorted(groups.items()):
        if max(len(a),len(b))==1:
            pairs=[(a[0] if a else None,b[0] if b else None)]
        else:
            pairs=[];rest=b.copy()
            for x in a:
                hits=[t for t in rest if t['signature'] and t['signature']==x['signature']]
                if len(hits)==1 and sum(t['signature']==x['signature'] for t in a)==1:
                    rest.remove(hits[0]);pairs.append((x,hits[0]))
                else:pairs.append((x,None))
            pairs.extend((None,y) for y in rest)
            if any(not x or not y for x,y in pairs):notes.append(key[2]+' 多載無法唯一配對，分列移除與新增。')
        for x,y in pairs:
            if x and y and x['code']==y['code'] and x['file']==y['file']:continue
            result.append(difference(x,y))
    matched={(c['new'] or c['old'])['file'] for c in result}
    for f in files:
        a,b=f['old'],f['new'];path=b or a
        l=left.get(a,'');r=right.get(b,'')
        if l==r and path in matched:continue
        def file(p,content):
            if not p:return None
            deps=ddl(content) if Path(p).suffix.lower() in plsql._EXT else []
            return dict(kind='file',name=p,file=p,line=1,code=content,deps=deps,conditions=[])
        c=difference(file(a,l),file(b,r))
        c['note']='檔案層級變更，請核對完整 Git 差異。' if l or r else '未解析的檔案或僅格式、權限變更，請人工確認。'
        result.append(c)
    result.sort(key=lambda c:(c['priority'],c['name']))
    if len(result)>MAX_CHANGES:notes.append('變更超過 1000 項，僅展開前 1000 項。請縮小比較範圍。')
    for n,c in enumerate(result[:MAX_CHANGES],1):c['id']='C%03d'%n
    return result[:MAX_CHANGES]

def coverage(c,context,indices,universe,notes,budget,cache):
    """Reuse the Impact engine, separating local evidence from same-name dependencies."""
    rows={}
    def put(key,row):
        if key not in rows:
            if budget[0]<=0:
                budget[1]=True;return
            budget[0]-=1
            rows[key]=row
        elif rows[key]['side']!=row['side']:
            rows[key]['side']='BOTH'
            rows[key]['other_chain']=row['chain']
    def collect(idx,kind,name,side,why):
        cache_key=(side,kind,name.upper())
        if budget[0]<=0:
            budget[1]=True
            return
        if cache_key not in cache:
            if len(cache)>=100:cache.clear()
            cache[cache_key]=idx.query(kind,name)
        hit=cache[cache_key]
        if hit['truncated'] or hit['cycles']:notes.append(name+' 反查有循環或展開限制，請核對。')
        for r in hit['rows']:
            if r['op']=='DEFINITION':continue
            meta=idx.meta[r['origin']]
            if side=='INDEX':
                if context['environment']!='未核對' and meta['environment'] not in ('未核對',context['environment']):continue
                if kind!='component' and context['db_service'] and meta['db'] and context['db_service']!=meta['db']:continue
                if meta['job'] in context['own']:continue
            route=r['route']
            if why=='DATA' and side!='INDEX' and any(x['name']==c['name'] for x in route):continue
            chain=[dict(job=x['job'],card=x['card'],name=x['name'],file=x['path'],line=x['line'],system=idx.meta[x['job']]['system'],commit=idx.meta[x['job']]['commit']) for x in route]
            conditions=r.get('conditions') or []
            ref=meta['job'] if side=='INDEX' else 'self'
            key=(ref,why,name,r['op'],tuple((x['name'],x['file'],x['line']) for x in chain),tuple(conditions))
            row=dict(system=meta['system'],fab=meta['fab'],environment=meta['environment'],db=meta['db'],branch=meta['branch'],
                commit=meta['commit'] if side=='INDEX' else '',entry=r['entry'],target=name,kind=kind,
                op=r['op'],why=why,conditions=conditions,chain=chain,job=ref,side=side,
                scope_note=('同名候選，缺少環境或資料庫核對資料。' if side=='INDEX' and
                    ('未核對' in (meta['environment'],context['environment']) or
                     kind!='component' and (not meta['db'] or not context['db_service'])) else ''),
                state=r.get('state',''),note=r.get('note',''))
            put(key,row)
    # Changed symbols: reverse lookup on BOTH snapshots, including removed code.
    if c['kind']!='file':
        for side,obj,idx in zip(('BASE','TARGET'),(c['old'],c['new']),indices):
            if obj:collect(idx,c['kind'],obj['name'],side,'LOCAL')
        collect(universe,c['kind'],c['name'],'INDEX','CALLER')
    # A modified read alone does not change the contract for every table consumer.
    for name in sorted({n for op,n in c['deps'] if op in WRITES|{'ALTER','DROP','TRUNCATE','CREATE'}}):
        if name:
            collect(universe,'table',name,'INDEX','DATA')
            for side,idx in zip(('BASE','TARGET'),indices):collect(idx,'table',name,side,'DATA')
    return list(rows.values())

def build_tests(changes,ctx):
    """One reviewable test per distinct consumer, entry and change, with trace IDs."""
    tests=[];known={}
    def add(c,row,priority,theme,action,expect):
        scope=(row or ctx)
        entry=(row or {}).get('entry',c['name'])
        conditions=(row or {}).get('conditions',c['conditions'])
        key=(c['id'],scope['system'],scope['fab'],scope.get('branch'),scope.get('job'),entry,tuple(conditions),theme,scope.get('target'),scope.get('side'))
        if key in known:
            item=known[key]
            if priority=='P1':item['priority']='P1'
            if row and row['id'] not in item['paths']:item['paths'].append(row['id'])
            return
        if len(tests)>=9000:return
        item=dict(branch=scope.get('branch','') if row else '',commit=scope.get('commit',''),id='T%03d'%(len(tests)+1),change=c['id'],priority=priority,system=scope['system'],
            fab=scope['fab'],environment=scope['environment'],entry=entry,conditions=conditions,
            theme=theme,action=action,expect=expect,paths=[row['id']] if row else [],status='未執行')
        known[key]=item;tests.append(item)
    for c in changes:
        names=lambda ops:'、'.join(sorted({t for op,t in c['deps'] if op in ops}))
        writes=names(WRITES);reads=names({'READS'});errors=names({'RAISES'})
        obj=c['name'];p=c['priority']
        if c['kind']=='file' and not c['deps']:
            add(c,None,p,'人工核對','檢視 '+obj+' 的 Git 差異，確認編譯、畫面綁定或設定的使用位置。','列出受影響入口並補測，無影響時留下判斷依據。')
        elif c['status']=='DELETE':
            add(c,None,'P1','移除相容性','在隔離測試環境建置相依專案，從舊入口重播 '+obj+' 的呼叫。','無失效引用，替代流程符合變更單，舊路徑不再產生副作用。')
        elif c['status']=='MOVE':
            add(c,None,p,'搬移驗證','從乾淨工作目錄建置並執行 '+obj+' 的入口。','搜尋路徑、部署清單與物件引用正確，沒有重複載入。')
        elif c['kind']=='file':
            add(c,None,p,'結構相容','在隔離副本核對 '+names({'ALTER','DROP','CREATE','TRUNCATE'})+' 的 DDL、既有資料與回復腳本。','欄位、型別、權限與相依物件符合核准規格，回復演練可重現。')
        else:
            add(c,None,p,'功能與介面','以正常、空值與邊界輸入驗證 '+obj+'，比對版本前後的輸出與呼叫介面。','預期差異符合變更單，未變更的參數、欄位與錯誤處理維持相容。')
        if writes and c['status']!='DELETE':
            add(c,None,'P1','寫入一致性','用可回復測資執行 '+obj+' 對應的業務流程，記錄 '+writes+' 的異動前後與筆數，再模擬失敗。','主鍵、異動筆數及欄位符合規格，其他資料不變。失敗時無未預期的部分寫入。')
        if reads and c['status']!='DELETE':
            add(c,None,'P2','查詢結果','以命中、多筆及查無資料情境核對 '+reads+' 的查詢結果。','筆數、欄位、空值與篩選條件符合規格。')
        if errors:
            old_errors=(c['old'] or {}).get('errors',[])
            new_errors=(c['new'] or {}).get('errors',[])
            for guard,code,message in new_errors+[e for e in old_errors if e not in new_errors]:
                current=[guard,code,message] in new_errors
                hint=''
                m=re.fullmatch(r'([a-zA-Z_]\w*)\s*(<=|>=|=|<|>)\s*(-?\d{1,12})',guard)
                if m:
                    limit=int(m[3])
                    hint=f'以 {m[1]} = {limit-1}、{limit}、{limit+1} 作為整數邊界示例，先核對型別。'
                action=hint+'控制其餘前置條件，分別觸發及避開 '+(guard or '原錯誤分支')+'。'
                expected=('條件成立時核對 '+code+' / '+message+'，不成立時不應觸發此分支。' if current else
                          '核對原 '+code+' / '+message+' 分支被取代後的呼叫端處理。')
                add(c,None,'P1','異常分支 '+code+' · '+guard,action,expected)
        if names({'CHECK'}):
            add(c,None,'REVIEW','動態 SQL','追查 '+obj+' 的 SQL 組字、元件與連線設定。','以測試紀錄確認實際目標和參數，補列未辨識的測試。')
        for row in c['routes']:
            data=row['why']=='DATA'
            target=row['target']
            reason='核對該站點的版本與服務路由。' if row['side']=='INDEX' else ''
            if row['side']=='BASE':reason+='此路徑僅見於基準版，核對替代流程。'
            if data:
                action=reason+'用同一組測資重播 '+row['entry']+'，比對 '+target+' 異動前後的讀寫結果。'
                expect='資料一致，無重複扣帳、遺漏更新或非預期欄位變更。'
            else:
                action=reason+'從 '+row['entry']+' 驗證 '+target+' 的正常與失敗情境。'
                expect='輸入、回傳與異常處理符合變更單，未引用已移除的介面。'
            if row['conditions']:action+=' 分別覆蓋條件成立與不成立。'
            add(c,row,'P1' if row['op'] in WRITES else ('P2' if data else p),
                '資料相依' if data else '呼叫端相容',action,expect)
    tests.sort(key=lambda x:x['priority'])
    for n,t in enumerate(tests,1):t['id']='T%03d'%n
    return tests
