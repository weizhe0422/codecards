"""Evidence-bound annotations, separate from the immutable parser snapshot."""
import json,time,sqlite3,contextlib,zipfile
from pathlib import Path
import semantic_cards as sc,gap_model,domain25
from jobs import InputError
from discovery import ReviewError

def check(ok,message):
    if not ok:raise InputError(message)
def require_text(v,n=64):
    check(isinstance(v,str) and v.strip() and len(v)<=n,'請提供有效的核對人或識別碼。')
    return v.strip()

class Desk:
    def __init__(self,manager,gaps):
        self.manager=manager;self.gaps=gaps
        self.path=Path(manager.root)/'semantic.sqlite'
        with self.db() as db:
            db.execute('''create table if not exists events (
                store text not null, cid text not null, version integer not null,
                action text not null, reviewer text not null, stamp integer not null,
                record text not null, primary key(store,cid,version))''')
    @contextlib.contextmanager
    def db(self):
        check(not self.path.is_symlink(),'紀錄路徑錯誤。')
        db=sqlite3.connect(self.path,timeout=8)
        try:
            with db:yield db
        except sqlite3.Error:raise InputError('無法儲存語意卡，請確認磁碟及寫入權限。') from None
        finally:db.close()
    def settings(self):
        g=self.gaps.settings()
        return dict(version=g['version'],url=g['config']['url'],model=g['config']['model'])
    def read(self,o):
        j=require_text(o.get('job'));engine=o.get('engine')
        with self.manager.lock:
            path=self.manager.folder(j)/'result.zip';job=self.manager.items[j]
            check(job['state']=='done' and engine in ('builtin','tree','ast') and engine in job['parsers'] and not path.is_symlink(),'請先選擇已完成的工作與 Parser。')
            prefix='' if engine==job['parsers'][0] else 'parsers/'+engine+'/'
        try:
            with zipfile.ZipFile(path) as z:
                d=json.loads(z.read(prefix+'layer1.json'))
                side=json.loads(z.read(prefix+'semantic.json')) if prefix+'semantic.json' in z.namelist() else None
        except (KeyError,ValueError,zipfile.BadZipFile,OSError):raise InputError('工作快照讀取失敗。')
        if not side or side.get('schema')!=sc.VERSION or side.get('scope')!=d['scope']:side=sc.compile_semantics(d)
        return d,side['cards'],self.store(j,engine,d)
    def store(self,j,engine,d):
        return sc.digest([sc.VERSION,j,engine,d['scope']['snapshot'],d['scope']['revision']])
    def allstates(self,store):
        with self.db() as db:
            return {cid:json.loads(raw) for cid,raw in db.execute('''select e.cid,e.record from events e
                join (select cid,max(version) n from events where store=? group by cid) v
                on e.cid=v.cid and e.version=v.n where e.store=?''',(store,store))}
    def approved(self,j,k,d,rows):
        state=self.allstates(self.store(j,k,d))
        return {r['id']:state[r['id']]['active']['text'] for r in rows if state.get(r['id'],{}).get('active') and state[r['id']]['key']==r['key']}
    def history(self,store,cid):
        with self.db() as db:
            return [dict(version=n,action=a,reviewer=r,stamp=t) for n,a,r,t in db.execute('select version,action,reviewer,stamp from events where store=? and cid=? order by version desc limit 20',(store,cid))]
    def save(self,store,row,expected,action,reviewer,**changes):
        cid=row['id']
        with self.db() as db:
            db.execute('begin immediate')
            result=db.execute('select version,record from events where store=? and cid=? order by version desc limit 1',(store,cid)).fetchone()
            v=result[0] if result else 0
            check(type(expected)==int and v==expected,'另一個分頁已修改，請重新載入。')
            state=json.loads(result[1]) if result else dict(key=row['key'],active=None,draft=None)
            check(state['key']==row['key'],'卡片內容已變更，請重新建卡。')
            stamp=int(time.time())
            if action in ('generate','draft'):
                state['draft']=dict(**changes,stamp=stamp)
            elif action=='approve':
                check(state['draft'],'請先建立草稿。')
                state['active']=dict(**state['draft'],reviewer=reviewer,approved_at=stamp)
                state['draft']=None
            elif action=='reject':
                check(state['draft'],'沒有待審草稿。');state['draft']=None
            elif action=='revoke':
                check(state['active'],'尚未核准。');state['active']=None
            else:raise InputError('不支援的操作。')
            state.update(version=v+1,last=action)
            db.execute('insert into events values(?,?,?,?,?,?,?)',(store,cid,v+1,action,reviewer,stamp,json.dumps(state,ensure_ascii=False)))
        return state
    def dispatch(self,o):
        action=o.get('action')
        if action=='settings':return self.settings()
        if action=='metrics':
            return dict(rows=json.loads((Path(__file__).resolve().parent/'sem/metrics.json').read_bytes()))
        d,rows,store=self.read(o);ev={v['id']:v for v in d['evidence']};states=self.allstates(store)
        if action=='list':
            def summary(r):
                s=states.get(r['id'],{})
                return dict(id=r['id'],name=r['name'],type=r['type'],facts=len(r['facts']),draft=bool(s.get('draft')),approved=bool(s.get('active')))
            return dict(scope=d['scope'],items=[summary(r) for r in rows],settings=self.settings())
        if action=='export':
            return dict(schema=sc.VERSION,engine=o['engine'],scope=d['scope'],cards=[dict(r,approved=states.get(r['id'],{}).get('active')) for r in rows],
                evidence=[{k:v[k] for k in ('id','path','start_line','end_line','sha256')} for v in ev.values()])
        cid=o.get('cid');row=next((r for r in rows if r['id']==cid),None)
        check(row is not None,'找不到卡片。')
        state=states.get(cid,dict(version=0,draft=None,active=None))
        try:request=domain25.request(row,ev,d['scope'],o.get('glossary',''))
        except ValueError as e:raise InputError(str(e)) from None
        fingerprint=sc.digest([row['key'],request,domain25.PROMPT])
        refs=sc.context(row,ev)
        allowed={x['ref'] for x in refs}
        if action=='source':
            rid=o.get('ref')
            check(isinstance(rid,str) and rid in allowed,'證據不屬於該卡片。')
            return ev[rid]
        if action!='get':
            check(o.get('key')==row['key'] and o.get('version')==state['version'],'版本已變動，請重新載入。')
            extras={};who=''
            if action=='generate':
                check(o.get('consent') is True and fingerprint==o.get('fingerprint'),'請先核對傳送內容。')
                desk=self.gaps
                check(desk.busy.acquire(False),'模型使用中，請稍後重試。')
                try:
                    with desk.lock:
                        check(desk.cfg['url'] and o.get('modelVersion')==desk.version,'模型設定有變動，請重新載入。')
                        cfg,key=dict(desk.cfg),desk.key
                    try:raw=gap_model.ask(cfg,key,domain25.PROMPT,request);text=sc.validate_text(raw)
                    except ReviewError:raise
                    except ValueError as e:raise InputError('模型回覆無法使用，現有內容已保留。'+str(e))
                finally:desk.busy.release()
                extras=dict(text=text,source='LLM',model=cfg['model'],refs=sorted({row['ref']}|{x['evidence'] for x in request['facts']}),input_hash=fingerprint,glossary=request["glossary"])
            elif action=='draft':
                try:text=sc.validate_text(o.get('text'))
                except ValueError as e:raise InputError(str(e)) from None
                ids=o.get('refs')
                check(isinstance(ids,list) and 1<=len(ids)<=len(allowed) and all(isinstance(i,str) and i in allowed for i in ids),'請選取此卡片的來源證據。')
                extras=dict(text=text,source='manual',refs=sorted(set(ids)))
                previous=state.get('draft') or state.get('active') or {}
                if previous.get('model'):
                    extras.update(model=previous['model'],input_hash=previous.get('input_hash'),glossary=previous.get('glossary',''))
            elif action in ('approve','revoke','reject'):
                who=require_text(o.get('reviewer'))
                if action=='approve':
                    check(o.get('checked') is True,'請先核對來源。')
                    check(state.get('draft') and o.get('text')==state['draft']['text'],'請先儲存最新的草稿，再核准。')
                    if state['draft']['text'].get('exception') and not any(f['group']=='error' and not f['candidate'] and not f['via'] for f in row['facts']):
                        check(o.get('uncertain') is True,'此卡沒有直接錯誤證據，請清空異常欄位或另行核對。')
            else:raise InputError('未知操作。')
            state=self.save(store,row,o['version'],action,who,**extras)
        return dict(row=row,state=state,refs=refs,payload=request,fingerprint=fingerprint,history=self.history(store,cid))
