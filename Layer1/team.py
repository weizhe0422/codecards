"""Studio workspace service. Loopback only, single writer queue."""
import csv, zlib, zipfile, card_contract, retrieve, io, json, logging, re, secrets, shutil, sqlite3, tempfile, threading, time
from pathlib import Path
from collections import Counter, defaultdict
from contextlib import contextmanager
from urllib.parse import urlsplit
from http.cookies import SimpleCookie
import team_guard, evidence_rank, lineage, portfolio, expert, dfm
import gap_model, jobs, hub_index as ix, hub_worker, source_lookup

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY,role TEXT,secret TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS systems(id INTEGER PRIMARY KEY,name TEXT,site TEXT,repo TEXT,branch TEXT,hook TEXT,UNIQUE(name,site,branch));
CREATE TABLE IF NOT EXISTS queue(id INTEGER PRIMARY KEY,sid INTEGER,status TEXT,detail TEXT,created TEXT,delivery TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS joined(delivery TEXT PRIMARY KEY,job INTEGER);
CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY,sid INTEGER,rev TEXT,created TEXT,files TEXT,stats TEXT,edges TEXT);
CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY,body TEXT);
CREATE TABLE IF NOT EXISTS cards(snap INTEGER,uid TEXT,fp TEXT,body TEXT,PRIMARY KEY(snap,uid));
CREATE TABLE IF NOT EXISTS originals(snap INTEGER PRIMARY KEY, compressed BLOB);
CREATE TABLE IF NOT EXISTS reviews(sid INTEGER,uid TEXT,fp TEXT,status TEXT,actor TEXT,PRIMARY KEY(sid,uid,fp));
CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY,sid INTEGER,uid TEXT,title TEXT,url TEXT,UNIQUE(sid,uid,url));
CREATE TABLE IF NOT EXISTS patterns(name TEXT PRIMARY KEY,kind TEXT,actor TEXT);
CREATE TABLE IF NOT EXISTS cases(sid INTEGER,q TEXT,uid TEXT,PRIMARY KEY(sid,q));
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,created TEXT,actor TEXT,action TEXT,sid INTEGER);
CREATE INDEX IF NOT EXISTS history ON snapshots(sid,id);
"""
INTERRUPTED='服務在索引期間中斷兩次，不再自動重跑，保留前次版本。請確認主機狀況後重新索引。'
def rows(db,q,*p):return [dict(x) for x in db.execute(q,p)]
def check(ok,msg='輸入無效'):
    if not ok:raise ValueError(msg)
def field(o,k,n=120):
    s=jobs.field(o,k,n)
    check(s,'請填寫 '+k)
    return s
def tokens(s):
    text=re.sub(r'([a-z])([A-Z])',r'\1 \2',s).lower()
    return set(re.findall(r'(?=([\u3400-\u9fff]{2}))',text)) | set(re.findall(r'[a-z0-9]{2,}',text))

def fill(limit,*groups):
    """The cards of all groups in this order, each once. A group with a number adds only so many that are not there yet."""
    taken={}
    for keys,room in groups:taken.update(dict.fromkeys([key for key in dict.fromkeys(keys) if key not in taken][:room]))
    return list(taken)[:limit]

def rank(cards,edges,docs,q,original=None,why=None,limit=20):
    why={} if why is None else why
    if original:
        # Preserve all parser-specific hints, SQL routes, state and UI bindings.
        names={c['id']:c['match_key'][:24] for c in original['cards']}
        evidence={}
        found=[names[h['id']] for h in evidence_rank.rerank(retrieve.index(original),q,evidence)]
        why.update((names[key],reasons) for key,reasons in evidence.items())
        # Who types what a button says looks for its method. First those that say exactly this, then those that say it with other details.
        answer,place,says=dfm.asks(q),{key:n for n,key in enumerate(found)},Counter()
        for l in original.get('ui_label',[]):
            key=names[l['target']]
            says[key]=max(says[key],answer(l['caption']))
        same,near=[sorted((key for key,n in says.items() if n==level),key=lambda key:(place.get(key,len(place)),key)) for level in (2,1)]
        # A document may still lead to a card that this version no longer has.
        word,known=q.casefold(),{c['id'] for c in cards}
        about=[(d['uid'],d['title'].casefold()) for d in docs if d['uid'] in known and word in d['title'].casefold()]
        linked,titled=[uid for uid,_ in about],[uid for uid,title in about if title==word]
        exact=[c['id'] for c in cards if word in c['name'].casefold()]
        equal=[c['id'] for c in cards if word==c['name'].casefold()]
        # Handle error messages, literals and terms outside the method tokenizer.
        more=[c['id'] for c in cards if word in c['text'].casefold()]
        if found or same or near or linked or exact or more:
            for key in linked+exact:why[key]=['卡名或文件標題直接符合']
            for key in same:why[key]=['表單標題相同',*why.get(key,[])]
            for key in near:why[key]=['表單標題相近',*why.get(key,[])]
            for key in more:why.setdefault(key,['片段包含查詢文字'])
            # What matches as a whole has room of its own, so that many documents, names or buttons never hide another whole match.
            return fill(limit,(titled,5),(equal,5),(same+near,10),(linked,None),(exact,None),(found[:20],None),(same+near,None),(more,None))

    # Pass method evidence and edges through Studio's hybrid/state-flow ranker.
    # Preserve literal error/table identifiers and linked document titles.
    hints=defaultdict(list)
    for d in docs:hints[d['uid']].append(d['title'])
    weights=Counter()
    doc=dict(cards=[],edge=[],binding=[],evidence=[],ui_label=[])
    terms=tokens(q)
    for c in cards:
        uid=c['id']
        label=c['name']+' '+' '.join(hints[uid])
        if c['kind']=='CODE':
            lang='Delphi' if Path(c['file']).suffix.lower() in ix.PAS else 'Other'
            doc['cards'].append(dict(id=uid,type='CODE',name=c['name'],fields=dict(language=lang),evidence_id=uid))
            doc['evidence'].append(dict(id=uid,path=c['file'],start_line=c['line'],end_line=c['end'],snippet=c.get('source') or c['text']))
            doc['ui_label'].extend(dict(target=uid,caption=t) for t in hints[uid])
        score=4*len(terms&tokens(label))+len(terms&tokens(c['file']))+len(terms&tokens(c['text']))
        if q.casefold() in label.casefold():score+=35
        if q.casefold() in c['text'].casefold():score+=5
        if score:
            weights[uid]=score
            why[uid]=['卡名或文件標題直接符合' if q.casefold() in label.casefold() else '檔名或片段符合']
            if label.split(' ')[0].casefold()==q.casefold():weights[uid]+=32
    for a,k,b in edges:
        doc['edge'].append(dict(src=a,dst=b,kind='CALLS' if k=='CALL' else k,resolution='CANDIDATE'))
    context={}
    for h in evidence_rank.rerank(retrieve.index(doc),q,context)[:30]:
        why.setdefault(h['id'],[]).extend(context.get(h['id'],[]))
        weights[h['id']]+=16*h['score']
    direct=weights.copy()
    for a,_,b in edges:
        for origin,target in ((a,b),(b,a)):
            if direct[origin]:weights[target]=max(weights[target],direct[target]+direct[origin]*.35)
    for key in weights:why.setdefault(key,['相鄰卡片的關聯'])
    return [uid for uid,_ in weights.most_common(limit)]

def titles(db,snap,original,q,keys):
    """The captions behind the cards of a search that answer the question or share a word with it, with their rows as they are in the form.
    A label knows the row that binds the event. The caption stands in the same component."""
    words,answer=set(retrieve.terms(q)),dfm.asks(q)
    names={c['id']:c['match_key'][:24] for c in original['cards']}
    places={v['id']:v for v in original['evidence']}
    found,forms=defaultdict(dict),{}
    for l in original.get('ui_label',[]):
        key,level=names[l['target']],answer(l['caption'])
        if key not in keys or not (level or words&set(retrieve.terms(l['caption']))):continue
        v=places[l['evidence_id']]
        path,row=v['path'],v['start_line']
        if path not in forms:
            lines=source_lookup.text(db,snap,path).split('\n')
            forms[path]=lines,{n:(first,last) for _,first,last,own in dfm.captions(lines) for n in own}
        lines,own=forms[path]
        first,last=own.get(row,(row,row))
        found[key][path,first]=dict(text=l['caption'].strip(),same=level==2,near=level==1,file=path,line=first,end=last,
            source='\n'.join(lines[first-1:last]) if row in own else v['snippet'])
    return {key:sorted(rows.values(),key=lambda t:(not t['same'],not t['near']))[:3] for key,rows in found.items()}

def gaps_of(doc):
    return [dict(file=g['path'],line=g['start_line'],reason=g['reason'],text='') for g in doc['gap']]

def frozen(doc,augment=False):
    card_contract.validate(doc)
    ev={x['id']:x for x in doc['evidence']}
    ids={c['id']:c['match_key'][:24] for c in doc['cards']}
    cards=[]
    for c in doc['cards']:
        v=ev[c['evidence_id']]
        cards.append(dict(id=ids[c['id']],kind=c['type'],name=c['name'],file=v['path'],line=v['start_line'],
            end=v['end_line'],text=v['snippet'][:650],source=v['snippet'][:32000],fp=ix.digest([c['match_key'],v['snippet']])))
    edges=[(ids[e['src']],e['kind']+(' · CANDIDATE' if e['resolution']=='CANDIDATE' else ''),ids[e['dst']]) for e in doc['edge'] if e['src'] in ids and e['dst'] in ids]
    if augment:
        for original,c in zip(doc['cards'],cards):
            fields=original['fields']
            if c['kind']=='ERROR' and fields.get('error_number') is not None and not fields.get('guard_raw'):
                c['name']=str(fields['error_number'])
        seen=set()
        for b in doc['binding']:
            v=ev[b['evidence_id']]
            key=ix.digest(['event',v['path'],b['event']])[:24]
            if key not in seen:
                cards.append(dict(id=key,name=b['event'],kind='CODE',file=v['path'],line=v['start_line'],
                    end=v['end_line'],text=v['snippet'][:650],source=v['snippet'][:32000],fp=ix.digest([key,v['snippet']])))
                seen.add(key)
            edges.append((key,'BINDS',ids[b['target']]))
    linked={i for a,k,b in edges for i in (a,b)}
    missing=gaps_of(doc)
    rev=doc['scope']['revision']
    stats=dict(files=len({v['path'] for v in ev.values()}),reused=0,cards=len(cards),edges=len(edges),rev=rev,
               gaps=len(missing),missing=missing[:250],changes=0,delta=[],rules={},parsers={},suggestions={},
               coverage=dict(CODE=[0,0],DATA=[0,0],ERROR=[0,0],LINK=[len(linked),len(cards)]))
    return cards,edges,stats

def summarize(files,old,rev,reused,canonical=None):
    cards, gaps, cov, parsers, suggestions = [],[],defaultdict(lambda:[0,0]),{},Counter()
    for _,r in files.values():
        cards.extend(r['cards'])
        gaps.extend(r['gaps'])
        suggestions.update(r['suggestions'])
        for k,(a,b) in r['coverage'].items():cov[k][0]+=a;cov[k][1]+=b
        for k,v in r['metrics'].items():
            if v is None:parsers.setdefault(k,None)
            else:parsers[k]=[x+y for x,y in zip(parsers.get(k) or [0,0,0],v)]
    if canonical is None:edges=ix.link(cards,gaps)
    else:
        cards,edges,_=frozen(canonical['doc'],True)
        gaps.extend(gaps_of(canonical['doc']))      # all of them. A version lists 250 gaps and counts every one
        gaps=list({(x['file'],x['line'],x['reason']):x for x in gaps}.values())
    linked={i for a,k,b in edges for i in (a,b)}
    cov['LINK']=[len(linked),len(cards)]
    now={c['id']:c for c in cards}
    delta=[]
    for uid in sorted(set(old)|set(now)):
        before,after=old.get(uid),now.get(uid)
        if before and after and before['fp']==after['fp']:continue
        c=after or before
        delta.append(dict(op='+' if not before else '-' if not after else '~',name=c['name'],file=c['file'],line=c['line'],id=uid))
    return cards,edges,dict(files=len(files),reused=reused,cards=len(cards),edges=len(edges),gaps=len(gaps),
        coverage=cov,parsers=parsers,suggestions=suggestions,changes=len(delta),delta=delta[:250],rev=rev,missing=gaps[:250])

def take(db,after,step=4_000_000):
    """Copy the next results of single files from the attached parcel. Return where to go on, or None at the end."""
    size=0
    for at,key,body in db.execute('select rowid,key,body from parcel.cache where rowid>? order by rowid',(after,)):
        db.execute('insert or ignore into cache values(?,?)',(key,body))
        size+=len(body)
        if size>step:return at

def queue(db):
    """What runs is always shown, then the next 30 that wait, then the last 30 that ended."""
    pick='select q.id,q.sid,q.status,q.detail,q.created,s.name from queue q left join systems s on s.id=q.sid where q.status'
    return (rows(db,pick+"='running' order by q.id")+rows(db,pick+"='queued' order by q.id limit 30")
        +rows(db,pick+" not in ('queued','running') order by q.id desc limit 30"))

class Hub:
    def __init__(self,manager,desk):
        self.manager,self.desk=manager,desk
        self.path=manager.root/'team.sqlite'
        self.lock=threading.RLock()
        self.sessions={}
        self.csrf=secrets.token_urlsafe(32)
        self.running=False
        # What a stopped service left behind. Only this service uses the folder.
        self.bench=manager.root/'team-work'
        shutil.rmtree(self.bench,ignore_errors=True)
        self.bench.mkdir(mode=0o700,exist_ok=True)
        self.current,self.stop=0,threading.Event()
        with self.db() as db:
            db.executescript(SCHEMA+team_guard.SCHEMA+portfolio.SCHEMA+expert.SCHEMA+source_lookup.SCHEMA)
            self.guard=team_guard.Guard(self)
            if 'attempts' not in {r[1] for r in db.execute('pragma table_info(queue)')}:
                db.execute('alter table queue add column attempts integer not null default 0')
            if 'cancel' not in [r[1] for r in db.execute('pragma table_info(queue)')]:
                db.execute('alter table queue add column cancel integer not null default 0')
            # A cancelled index must not start again after the service was stopped.
            db.execute("update queue set status='cancelled',detail='已取消，保留前次版本。' where status='running' and cancel=1")
            # The service ended while these were running. Try once more, then leave it to a person.
            db.execute("update queue set status='failed',detail=? where status='running' and attempts>1",(INTERRUPTED,))
            db.execute("update queue set status='queued',detail='' where status='running'")
            # One waiting index is enough for a system, see enqueue. The first may be the one that was interrupted.
            db.execute("""update queue set status='cancelled',detail='已併入同一系統較早的工作。' where status='queued'
                and id>(select min(id) from queue q where q.sid=queue.sid and q.status='queued')""")
            if db.execute("select 1 from queue where status='queued'").fetchone():self.wake()

    @contextmanager
    def db(self):
        with self.lock:
            db=sqlite3.connect(self.path,timeout=10)
            db.row_factory=sqlite3.Row
            try:
                with db:yield db
            finally:db.close()

    def wake(self):
        if self.running:return
        self.running=True
        threading.Thread(target=self.work,daemon=True).start()

    def enqueue(self,db,sid,delivery=None):
        """Ask for an index of the newest commit. Return its job, and whether the job is new.
        A job reads the commit and the rules when it starts. Until then it serves every further request for its system.
        Once it runs, the next request gets a job of its own, because the branch may have moved on."""
        known=db.execute('select id from queue where delivery=? union select job from joined where delivery=?',(delivery,delivery)).fetchone()
        if known:return known[0],False
        waiting=db.execute("select id from queue where sid=? and status='queued'",(sid,)).fetchone()
        if waiting:
            job=waiting[0]
            if delivery:db.execute('insert into joined values(?,?)',(delivery,job))
        else:
            check(db.execute('select count(*) from queue where status="queued"').fetchone()[0]<1000,'佇列已滿')
            job=db.execute("insert into queue(sid,status,created,delivery) values(?,'queued',?,?)",(sid,jobs.now(),delivery)).lastrowid
        self.wake()
        return job,not waiting

    def work(self):
        try:
            while self.next():pass
        except BaseException:
            self.running=False      # a full disk, for example. The next request starts the queue again
            raise

    def next(self):
        """Index the system that waits longest. False when none is waiting."""
        with self.db() as db:
            # One index runs at a time. A row that still says so here is left from one whose end could not be written.
            db.execute("update queue set status='failed',detail='索引結果無法記錄，保留前次版本。' where status='running'")
            item=db.execute("select id,sid from queue where status='queued' order by id limit 1").fetchone()
            if not item:
                self.running=False
                return False
            jid,sid=item
            db.execute("update queue set status='running',detail='',attempts=attempts+1 where id=?",(jid,))
            self.current,self.stop=jid,threading.Event()
        try:
            self.index(sid)
            state,msg='done',''
        except hub_worker.Cancelled:state,msg='cancelled','已取消，保留前次版本。'
        except Exception as exc:
            state,msg='failed',str(exc) if isinstance(exc,jobs.InputError) else '索引失敗，保留前次版本。'+type(exc).__name__
        with self.db() as db:
            # A finished index is already marked, together with its snapshot. Nothing after that can undo it.
            if state!='done':
                if db.execute('select cancel from queue where id=?',(jid,)).fetchone()[0]:state,msg='cancelled','已取消，保留前次版本。'
                db.execute("update queue set status=?,detail=? where id=? and status='running'",(state,msg,jid))
            self.current=0
        return True

    def index(self,sid):
        """A process of its own does the work, see hub_worker.py. However large a system is, the service stays up."""
        with self.db() as db:
            system=dict(db.execute('select id,name,site,repo,branch from systems where id=?',(sid,)).fetchone())
            rules=dict(db.execute('select name,kind from patterns'))
            last=db.execute('select max(id) from snapshots where sid=?',(sid,)).fetchone()[0] or 0
        scratch=tempfile.TemporaryDirectory(dir=self.bench)
        try:
            work=scratch.name
            hub_worker.run(dict(system=system,rules=rules,db=str(self.path),last=last),work,self.stop,self.tell)
            self.store(sid,Path(work)/'parcel.sqlite')
        finally:
            try:scratch.cleanup()
            except OSError as exc:
                # Only a warning. The result of the index stands as it is.
                logging.warning('Index %s: cannot remove %s (%s)',self.current,scratch.name,type(exc).__name__)

    def tell(self,step):
        with self.db() as db:db.execute('update queue set detail=? where id=? and cancel=0',(step,self.current))

    def store(self,sid,parcel):
        """Take over what the worker found. The texts come first and in small steps, so that nobody waits long for an answer.
        They belong to no version until the last step adds it, and marks the job as done in the same transaction."""
        jid=self.current
        for copy in (take,source_lookup.take):
            at=0
            while at is not None:
                if self.stop.is_set():raise hub_worker.Cancelled
                with self.db() as db:
                    db.execute('attach ? as parcel',(str(parcel),))
                    at=copy(db,at)
                time.sleep(.005)
        with self.db() as db:
            db.execute('attach ? as parcel',(str(parcel),))
            if self.stop.is_set() or db.execute('select cancel from queue where id=?',(jid,)).fetchone()[0]:raise hub_worker.Cancelled
            part=dict(db.execute("select name,body from parcel.parts where name in ('rev','files','stats','edges')"))
            snap=db.execute('insert into snapshots(sid,rev,created,files,stats,edges) values(?,?,?,?,?,?)',
                (sid,part['rev'],jobs.now(),part['files'],part['stats'],part['edges'])).lastrowid
            source_lookup.settle(db,snap)
            db.execute("insert into originals select ?,body from parcel.parts where name='original'",(snap,))
            db.execute('insert into cards select ?,uid,fp,body from parcel.cards',(snap,))
            db.execute("update queue set status='done',detail='' where id=?",(jid,))

    def cancel(self,db,jid):
        """Take one index out of the queue, or stop it. Nothing of it is kept."""
        row=db.execute('select status from queue where id=?',(jid,)).fetchone()
        check(row and row['status'] in ('queued','running'),'這筆工作已經結束')
        if row['status']=='running' and self.running and jid==self.current:
            db.execute("update queue set cancel=1,detail='取消中' where id=?",(jid,))
            self.stop.set()
        else:db.execute("update queue set status='cancelled',detail='已取消，保留前次版本。' where id=?",(jid,))
        return {}

    def import_job(self,db,j):
        with self.manager.lock:
            job=self.manager.items.get(j)
            check(job and job['state']=='done','請選取已完成的 Studio 工作')
            path=self.manager.folder(j)/'result.zip'
            check(path.is_file() and not path.is_symlink())
            with zipfile.ZipFile(path) as z:
                # Read into objects it takes about ten times its size, here in the service.
                need=sum(i.file_size for i in z.infolist() if i.filename in ('layer1.json','SourceIndex.json'))*10>>20
                check(need<(hub_worker.allowance() or 1<<20)/2,f'匯入這份結果需要約 {need/1024:.1f} GB 記憶體，這台主機不足。請改在「登錄系統」填入 Git 分支，由團隊工作區建立索引。')
                doc=json.loads(z.read('layer1.json'))
                source=json.loads(z.read('SourceIndex.json')) if 'SourceIndex.json' in z.namelist() else None
        graph=source.get('knowledge') if source else None
        cards,edges,stats=frozen(doc,bool(graph))
        if graph:stats['knowledge_summary']=graph['summary']
        branch=job['branch']+' · 快照 '+j
        sid=db.execute("insert into systems(name,site,repo,branch) values(?,?,'',?)",(job['system'],job['fab'],branch)).lastrowid
        snap=db.execute("insert into snapshots(sid,rev,created,files,stats,edges) values(?,?,?,'{}',?,?)",
            (sid,stats['rev'],jobs.now(),json.dumps(stats),json.dumps(edges))).lastrowid
        db.executemany('insert into cards values(?,?,?,?)',[(snap,c['id'],c['fp'],json.dumps(c)) for c in cards])
        if source:
            check(source['revision']==stats['rev'],'來源索引和快照版本不符')
            source_lookup.index(db,snap,source['files'],source['sql']['sites'],graph)
        db.execute('insert into originals values(?,?)',(snap,zlib.compress(json.dumps(doc,ensure_ascii=False).encode(),3)))
        return dict(sid=sid)

    def webhook(self,sid,token,event,delivery,o):
        with self.db() as db:
            s=db.execute('select * from systems where id=?',(sid,)).fetchone()
            check(s and s['hook'] and secrets.compare_digest(s['hook'],ix.digest(token)),'拒絕存取')
            check(event=='Push Hook' and o.get('ref')=='refs/heads/'+s['branch'] and o.get('checkout_sha') is not None)
            check(isinstance(delivery,str) and 0<len(delivery)<=160)
            self.enqueue(db,sid,str(sid)+':'+delivery)
            db.execute("insert into audit(created,actor,action,sid) values(?,'gitlab','push',?)",(jobs.now(),sid))
        return {'accepted':True}

    def login(self,db,o):
        name=field(o,'name')
        user=db.execute('select * from users where name=?',(name,)).fetchone()
        check(user and secrets.compare_digest(user['secret'],ix.digest(field(o,'secret'))),'帳號或登入金鑰有誤')
        key=secrets.token_urlsafe(32)
        self.sessions[key]=(name,user['secret'],time.time()+28800)
        return key

    def actor(self,db,owner,cookie):
        if owner:return 'Studio','owner'
        session=self.sessions.get(cookie)
        if session and session[2]>time.time():
            user=db.execute('select * from users where name=? and secret=?',session[:2]).fetchone()
            if user:return user['name'],user['role']
        return '', ''

    def dispatch(self,o,owner=False,cookie='',packed=False):
        action=field(o,'action')
        if action in team_guard.ACTIONS:return self.guard.dispatch(o,owner,cookie)
        sid=int(o.get('sid') or 0)
        with self.db() as db:
            if action=='login':return {'cookie':self.login(db,o)}
            if action=='logout':
                self.sessions.pop(cookie,None)
                return {'cookie':''}
            actor,role=self.actor(db,owner,cookie)
            if not role:raise PermissionError
            if action=='state':return self.state(db,sid,o,actor,role)
            if action in ('source_page','sql_coverage','knowledge'):
                snap=int(o.get('snap',0))
                check(db.execute('SELECT 1 FROM snapshots WHERE sid=? AND id=?',(sid,snap)).fetchone(),'找不到指定版本')
                offset=max(0,int(o.get('offset',0)))
                if action=='knowledge':return source_lookup.knowledge(db,snap,packed)
                if action=='source_page':return source_lookup.search(db,snap,field(o,'q',500),offset)
                return source_lookup.coverage(db,snap,o.get('group',''),offset) or {}
            if action=='trace':return lineage.explore(db,sid,int(o['snap']),o)
            if action=='fleet':return portfolio.listing(db,o)
            if action=='feedback':return portfolio.history(db,sid,int(o['snap']),field(o,'uid'))
            allowed={'reader':set(),'reviewer':{'review','case'},'editor':{'review','case','docs','unlink','sync','cancel'}}
            if role!='owner' and action not in allowed[role]:raise PermissionError
            noted,about=action,sid
            if action=='cancel':
                # The page sends the system that is selected. The record names the one whose index was stopped.
                jid=int(o.get('id') or 0)
                found=db.execute('select sid from queue where id=?',(jid,)).fetchone()
                noted,about=f'cancel #{jid}',found['sid'] if found else None
            db.execute('insert into audit(created,actor,action,sid) values(?,?,?,?)',(jobs.now(),actor,noted,about))
            if action in ('bulk_preview','bulk_register','schedule'):
                return portfolio.manage(self,db,o)
            if action in ('user','revoke'):
                name=field(o,'name',48)
                check(name.lower()!='studio' and re.fullmatch(r'[\w.-]+',name))
                if action=='revoke':
                    db.execute('delete from users where name=?',(name,))
                    return {}
                check(o['role'] in allowed)
                secret=secrets.token_urlsafe(32)
                db.execute('insert into users values(?,?,?)',(name,o['role'],ix.digest(secret)))
                return dict(secret=secret)
            if action=='import':return self.import_job(db,field(o,'job'))
            if action=='cancel':return self.cancel(db,int(o.get('id') or 0))
            if action=='register':
                repo,local=jobs.source_info(field(o,'repo',1600))
                branch=field(o,'branch')
                check(not branch.startswith('-'))
                jobs.git(self.manager.root,'check-ref-format','refs/heads/'+branch)
                sid=db.execute('insert into systems(name,site,repo,branch) values(?,?,?,?)',(field(o,'name'),field(o,'site'),repo,branch)).lastrowid
                self.enqueue(db,sid)
                return dict(sid=sid)
            if action=='batch':
                for s in db.execute("select id from systems where repo<>''"):self.enqueue(db,s[0])
                return {}
            if action in ('rule','disable'):
                name=field(o,'name').casefold()
                check(re.fullmatch('[a-z_][a-z0-9_]*',name))
                if action=='disable':db.execute('delete from patterns where name=?',(name,))
                else:
                    check(o['kind'] in ('ERROR','DATA'))
                    db.execute('insert or replace into patterns values(?,?,?)',(name,o['kind'],actor))
                for s in db.execute("select id from systems where repo<>''"):self.enqueue(db,s[0])
                return {}
            check(db.execute('select 1 from systems where id=?',(sid,)).fetchone(),'請先選擇系統')
            if action in ('agent_create','agent_revoke'):
                return expert.manage(db,sid,o)
            if action in ('sync','hook'):check(db.execute("select 1 from systems where id=? and repo<>''",(sid,)).fetchone(),'匯入快照不可同步')
            if action in ('case','docs','unlink','review'):self.guard.invalidate(sid)
            if action=='sync':
                job,added=self.enqueue(db,sid)
                return dict(job=job,added=added)
            if action=='hook':
                secret=secrets.token_urlsafe(32)
                db.execute('update systems set hook=? where id=?',(ix.digest(secret) if not o.get('disable') else None,sid))
                return dict(secret='' if o.get('disable') else secret)
            if action=='unlink':
                db.execute('delete from docs where sid=? and id=?',(sid,int(o['id'])))
                return {}
            snap=db.execute('select max(id) from snapshots where sid=?',(sid,)).fetchone()[0]
            def card(uid):
                c=db.execute('select fp from cards where snap=? and uid=?',(snap,uid)).fetchone()
                check(c,'卡片已變更，請重新整理')
                return c[0]
            if action=='docs':
                records=[o]
                if o.get('csv'):
                    reader=csv.DictReader(io.StringIO(o['csv'].lstrip('\ufeff')))
                    check(reader.fieldnames==['title','url','card_id'],'CSV 首列須為 title,url,card_id')
                    records=list(reader)
                    check(0<len(records)<=1000)
                for r in records:
                    uid=r.get('card_id') or ''
                    if uid:card(uid)
                    url=field(r,'url',2048)
                    u=urlsplit(url)
                    check(u.scheme in ('http','https') and u.hostname and u.username is None and '\\' not in url and ' ' not in url,'請填寫無帳密的 HTTP(S) 文件網址')
                    db.execute('insert into docs(sid,uid,title,url) values(?,?,?,?) on conflict(sid,uid,url) do update set title=excluded.title',(sid,uid,field(r,'title',240),url))
                return dict(count=len(records))
            if action in ('case','review'):
                uid=field(o,'uid')
                fp=card(uid)
                if action=='case':
                    db.execute('insert or replace into cases values(?,?,?)',(sid,field(o,'q',500),uid))
                else:
                    check(fp==o['fp'] and o['status'] in ('pass','fail'),'版本有異動，請重閱')
                    portfolio.record(db,sid,snap,uid,fp,actor,o)
                    db.execute('insert or replace into reviews values(?,?,?,?,?)',(sid,uid,fp,o['status'],actor))
                return {}
            raise ValueError('不支援的動作')

    def state(self,db,sid,o,actor,role,with_guard=True):
        systems=rows(db,'select id,name,site,branch,length(repo) as live from systems order by name,site')
        if not sid and systems:sid=systems[0]['id']
        owner=role=='owner'
        result=dict(sid=sid,actor=actor,role=role,systems=systems,docs=rows(db,'select * from docs where sid=?',sid),
            queue=queue(db),waiting=db.execute("select count(*) from queue where status='queued'").fetchone()[0],
            busy=bool(db.execute("select 1 from queue where status in ('queued','running')").fetchone()),
            patterns=rows(db,'select * from patterns'),suggestions=[],history=[],cards=[],total=0,
            users=rows(db,'select name,role from users') if owner else [],audit=rows(db,'select * from audit order by id desc limit 25') if owner else [])
        result['jobs']=[dict(id=j['id'],name=j['system'],branch=j['branch'],rev=j.get('commit','') or '') for j in self.manager.list() if j['state']=='done'] if owner else []
        if with_guard:
            result['guard']=self.guard.status(db,sid,role)
            if owner:result['agents']=expert.listing(db,sid)
        history=rows(db,'select id,rev,created,stats from snapshots where sid=? order by id desc limit 50',sid)
        suggestions=Counter()
        if with_guard and o.get('patterns',True):
            for row in db.execute('select stats from snapshots where id in (select max(id) from snapshots group by sid)'):
                suggestions.update(json.loads(row[0])['suggestions'])
        result['suggestions']=suggestions.most_common(40)
        if not history:return result
        selected=int(o.get('snap') or history[0]['id'])
        for row in history:
            stats=json.loads(row.pop('stats'))
            result['history'].append(dict(row,**{k:stats[k] for k in ('coverage','cards','gaps','changes','rules')}))
            if row['id']==selected:result.update(stats,snap=selected,suggestions=suggestions.most_common(40))
        check('snap' in result,'版本已超出近期清單')
        if with_guard:
            result['source_ready']=bool(db.execute('select 1 from sql_report where snap=?',(selected,)).fetchone())
            if o.get('summaryOnly'):return result
            if o.get('sqlPanel'):result['sqlCoverage']=source_lookup.coverage(db,selected,o.get('group',''),max(0,int(o.get('offset',0))))
        edges=json.loads(db.execute('select edges from snapshots where id=?',(selected,)).fetchone()[0])
        cards={}
        for body,status,by in db.execute('select c.body,r.status,r.actor from cards c left join reviews r on r.uid=c.uid and r.fp=c.fp and r.sid=? where c.snap=?',(sid,selected)):
            c=json.loads(body)
            c.pop('calls',None)
            cards[c['id']]=dict(c,status=status,by=by,links=[])
        for a,k,b in edges:
            for src,tgt,arrow in ((a,b,'→'),(b,a,'←')):
                cards[src]['links'].append(dict(id=tgt,name=cards[tgt]['name'],rel=arrow+k))
        result['review']=Counter(c['status'] or 'open' for c in cards.values())
        q=jobs.field(o,'q',500)
        uid=o.get('uid')
        original=None
        if q or o.get('evaluate'):
            row=db.execute('select compressed from originals where snap=?',(selected,)).fetchone()
            if row:original=json.loads(zlib.decompress(row[0]))
        why={}
        if uid:keys=[uid] if uid in cards else []
        elif q:
            keys=rank(cards.values(),edges,result['docs'],q,original,why,None if o.get('kind') else 20)
            if with_guard and result['source_ready'] and not o.get('kind'):
                result['sourceMatches']=source_lookup.search(db,selected,q,max(0,int(o.get('textOffset',0))))
        else:keys=list(cards)
        if with_guard:
            result['quality']=portfolio.quality(db,sid,cards,selected)
            for k in keys:
                if k in why:cards[k]['why']=why[k][:4]
        kind=o.get('kind')
        if kind:keys=[k for k in keys if (not cards[k]['links'] if kind=='orphan' else (cards[k]['status'] or 'open')==kind if kind in ('open','fail','pass') else cards[k]['kind']==kind)]
        if q and not uid:
            keys=keys[:20]
            if with_guard and original:
                for k,found in titles(db,selected,original,q,set(keys)).items():cards[k]['titles']=found
        start=max(0,int(o.get('start',0)))
        result.update(total=len(keys),cards=[{a:b for a,b in cards[k].items() if a!='source'} for k in keys[start:start+25]])
        cases=rows(db,'select q,uid from cases where sid=?',sid)
        result['cases']=len(cases)
        if o.get('evaluate'):
            for c in cases:
                hits=rank(cards.values(),edges,result['docs'],c['q'],original)[:5]
                c['rank']=hits.index(c['uid'])+1 if c['uid'] in hits else 0
            result['evaluation']=cases
        return result

def post(h):
    s=h.server
    hub=s.hub
    try:
        check(h.allowed() and h.headers.get_content_type()=='application/json')
        n=int(h.headers.get('Content-Length',0))
        check(0<n<=1024*1024)
        hook=re.fullmatch(r'/api/gitlab/(\d+)',h.path)
        if not hook:check(h.path=='/api/hub' and h.headers.get('X-Hub-Token')==hub.csrf)
        o=json.loads(h.rfile.read(n))
        check(isinstance(o,dict))
        if hook:
            return h.send(hub.webhook(int(hook[1]),h.headers.get('X-Gitlab-Token',''),h.headers.get('X-Gitlab-Event'),h.headers.get('X-Gitlab-Event-UUID'),o),status=202)
        jar=SimpleCookie()
        jar.load(h.headers.get('Cookie',''))
        name=s.cookie_name+'_team'
        key=jar.get(name)
        res=hub.dispatch(o,h.signed_in(),key.value if key else '',packed=True)
        if isinstance(res,bytes):
            # Stored the way a browser unpacks it. Nothing is read or built here.
            plain='deflate' not in h.headers.get('Accept-Encoding','')
            if not plain:h.encoding='deflate'
            return h.send(zlib.decompress(res) if plain else res)
        if 'cookie' in res:
            value=res.pop('cookie')
            h.cookie_header=name+'='+value+'; HttpOnly; SameSite=Strict; Path=/api/hub; Max-Age='+('28800' if value else '0')
        return h.send(res)
    except PermissionError:return h.send(dict(error='請登入具備權限的帳號'),status=403)
    except sqlite3.IntegrityError:return h.send(dict(error='名稱或系統已存在'),status=409)
    except (ValueError,gap_model.Problem) as exc:
        return h.send(dict(error=str(exc)[:200] if type(exc) in (ValueError,jobs.InputError,gap_model.Problem) else '格式錯誤'),status=400)
    except Exception:return h.send(dict(error='無法處理要求，請檢查資料'),status=400)
