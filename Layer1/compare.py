"""Commit-pinned change jobs, isolated from ordinary scans and rule history."""
import json,os,pickle,re,threading,uuid,zipfile,subprocess
from pathlib import Path
from jobs import apart,git,give_way,field,source_info,InputError,now,save,remove_tree,islink,ID,HOME
from discovery import identity
from change_engine import changes,projection,file_remainder,coverage,build_tests,MAX_ROUTES
from impact import Index,compact
import bridge

def ref_spec(obj,side):
    typ=field(obj,side+'Type',10)
    name=field(obj,side,255)
    if typ=='commit':
        if not re.fullmatch('[0-9a-fA-F]{7,40}|[0-9a-fA-F]{64}',name):raise InputError('Commit 請填 7 到 40 位的 SHA 或完整的 64 位 SHA。')
        return dict(type=typ,name=name,ref=name.lower())
    if typ not in ('branch','tag') or not name or name.startswith(('-','refs/')) or name=='HEAD':
        raise InputError('請選擇 Branch、Tag 或 Commit，並填入短名稱或 SHA。')
    ref=('refs/heads/' if typ=='branch' else 'refs/tags/')+name
    try:git(HOME,'check-ref-format',ref)
    except InputError:raise InputError('分支或標籤名稱格式不符。')
    return dict(type=typ,name=name,ref=ref)

def fetch(work,repo,local,refs):
    db=work/'objects'
    short=any(r['type']=='commit' and len(r['ref']) not in (40,64) for r in refs)
    if short:
        git(work,'clone','--bare','--no-local','--',repo,'objects',local=local)
        specs=[r['ref'] for r in refs]
    else:
        init=['--object-format=sha256'] if any(r['type']=='commit' and len(r['ref'])==64 for r in refs) else []
        git(work,'init','--bare','-q',*init,'objects')
        specs=['refs/codecards/base','refs/codecards/target']
        mappings=['+'+r['ref']+':'+dest for r,dest in zip(refs,specs)]
        try:git(db,'fetch','--depth=1','--no-tags','--no-recurse-submodules','--',repo,*mappings,local=local)
        except InputError as ex:
            raise InputError('無法取得兩個版本，請核對類型、名稱與遠端是否允許以 SHA 擷取。'+str(ex))
    for r,spec in zip(refs,specs):
        try:
            if r['type']=='commit' and short:
                ids=git(db,'rev-parse','--disambiguate='+spec).splitlines()
                if len(ids)!=1:raise InputError()
                spec=ids[0]
            sha=git(db,'rev-parse','--verify',spec+'^{commit}')
            if not re.fullmatch('[a-f0-9]{40}|[a-f0-9]{64}',sha):raise InputError()
            if r['type']=='commit' and not sha.startswith(r['ref']):raise InputError()
            r['sha']=sha
        except InputError:raise InputError('找不到唯一的 Commit，請使用完整 SHA 或確認 Tag 指向 Commit。')
    return db

def diff_files(db,a,b):
    diff=git(db,'diff','--no-ext-diff','--no-textconv','--name-status','-z','-M',a,b,'--')
    items=iter(diff.rstrip('\0').split('\0')) if diff else []
    files=[]
    for code in items:
        path=next(items)
        files.append(dict(status=code[0],old=None if code[0]=='A' else path,
              new=next(items) if code[0]=='R' else None if code[0]=='D' else path))
    return files

def make_demo(work):
    demo=work/'fixture';demo.mkdir()
    git(demo,'init','-q')
    git(demo,'symbolic-ref','HEAD','refs/heads/release/stock')
    def commit(message):
        git(demo,'add','.')
        git(demo,'-c','user.name=CodeCards','-c','user.email=example@localhost','-c','commit.gpgSign=false','commit','-qm',message)
    text=(HOME/'example/PKG_BOOK.pkb').read_text(encoding='utf8')
    package=demo/'PKG_BOOK.pkb'
    package.write_text(text,encoding='utf8')
    commit('Base inventory reservation')
    git(demo,'-c','tag.gpgSign=false','tag','v1.0')
    package.write_text(text.replace('    IF p_qty > v_available THEN',"""    IF p_qty <= 0 THEN
      raise_application_error(-20043, 'E043');
    END IF;
    IF p_qty > v_available THEN""").replace('END PKG_BOOK;',"""  PROCEDURE CANCEL_RESERVATION(p_id IN NUMBER) IS
  BEGIN
    DELETE FROM reservation WHERE reservation_id = p_id;
  END CANCEL_RESERVATION;
END PKG_BOOK;"""),encoding='utf8')
    commit('Validate quantity and add cancellation')
    return str(demo)

def analyze(work,refs,cfg,ctx,universe,progress):
    """The service only waits. Both versions are read, and then compared, in processes of their own, see jobs.apart."""
    leave(work/'task',(refs,cfg,ctx,diff_files(work/'objects',refs[0]['sha'],refs[1]['sha'])))
    leave(work/'systems',universe)
    for step,note,*call in ((2,'解析基準版','compare.side','0'),(3,'解析目標版','compare.side','1'),(4,'比對方法與 SQL，反查跨系統路徑','compare.relate')):
        progress(step,note)
        if apart(work,*call).returncode:raise InputError('比較未完成，請核對版本、來源格式、主機記憶體與磁碟空間。')
    return json.loads((work/'related.json').read_text(encoding='utf8'))

# What one process leaves in the work folder for the next one. Nobody else writes there.

def leave(path,obj):
    with open(path,'xb') as f:pickle.dump(obj,f)

def left(path):
    with open(path,'rb') as f:return pickle.load(f)

def side(n):
    """Inside the process: what the comparison needs of one version."""
    from build_cards import compile_cards
    give_way()
    i=int(n)
    refs,cfg,_,files=left('task')
    out=Path('new' if i else 'old');config=Path('config.json');sha=refs[i]['sha']
    save(config,dict(cfg,revision=sha,allow_empty=True))
    doc=compile_cards(Path('objects'),config,out,ref=sha,keep={})
    if doc['scope']['revision']!=sha:raise InputError('Git 版本與快照不符。')
    objects=projection(doc)
    leave('side'+n,dict(snapshot=doc['scope']['snapshot'],gaps=dict(count=len(doc['gap']),examples=doc['gap'][:35]),
        objects=objects,extra=file_remainder(out,objects,{x['new' if i else 'old'] for x in files}),index=compact(doc)))

def relate():
    """Inside the process: what changed, whom it affects, and the report."""
    from change_report import package
    give_way()
    refs,cfg,ctx,files=left('task')
    universe=left('systems')
    notes=list(universe.notes)
    if ctx['environment']=='未核對':notes.append('未指定環境，跨系統候選可能來自不同環境。')
    if not universe.meta:notes.append('目前沒有跨系統快照，僅分析此次比較的 Repo。')
    if not files:notes.append('兩個版本的 Git 檔案內容相同，未產生回歸項目。')
    sides=[left('side0'),left('side1')]
    for r,x,name in zip(refs,sides,('基準版','目標版')):
        r['snapshot']=x['snapshot']
        if x['gaps']['count']:notes.append(f"{name} 有 {x['gaps']['count']} 筆解析缺口，請查驗來源。")
    indices=[Index([('local',r['name'],x['index'])]) for r,x in zip(refs,sides)]
    changeset=changes(*(x['objects'] for x in sides),files,*(x['extra'] for x in sides),notes)
    budget=[MAX_ROUTES,False];cache={}
    for c in changeset:
        c['routes']=coverage(c,ctx,indices,universe,notes,budget,cache)
        for n,row in enumerate(c['routes'],1):row['id']=c['id']+'-R'+str(n)
    if budget[1]:notes.append('路徑超過 5000 條，請縮小比較範圍。')
    tests=build_tests(changeset,ctx)
    if len(tests)>=9000:notes.append('清單已達 9000 項上限，請縮小比較範圍。')
    if any(x['priority']=='REVIEW' for x in changeset):notes.append('部分檔案或非方法區段需要人工核對，無法從卡片推定完整影響。')
    scopes=[]
    for meta in universe.meta.values():
        same=meta['job'] in ctx['source_jobs']
        status='CONSUMER'
        if same:
            status='BASE' if meta['commit']==refs[0]['sha'] else 'TARGET' if meta['commit']==refs[1]['sha'] else 'DIFFERENT'
            if status=='DIFFERENT':notes.append(f"{meta['system']} / {meta['fab']} / {meta['branch']} 的快照與兩版皆不同，需核對實際部署。")
        scopes.append(dict(meta,baseline=status))
    if not ctx['source_jobs']:notes.append('查無同一來源的既有快照，無法以掃描紀錄核對站點版本。')
    if any(s['gaps'] for s in scopes):notes.append('既有系統快照含解析缺口，查無關聯不代表沒有影響。')
    if not ctx['db_service']:notes.append('未設定資料庫別名，同名資料庫物件須人工確認。')
    package(dict(version='1.4',created=now(),context=ctx,refs=refs,files=files,changes=changeset,tests=tests,
        gaps=[x['gaps'] for x in sides],notes=list(dict.fromkeys(notes)),scopes=scopes,catalog=universe.version,
        rules=dict(patterns=cfg['patterns'],reviewed=cfg['reviewed'],wrappers=cfg['wrappers'])),Path('report.zip'))
    save(Path('related.json'),dict(changes=len(changeset),tests=len(tests)))

class Comparisons:
    def __init__(self,manager,store):
        self.manager=manager;self.store=store
        self.root=manager.root/'comparisons'
        if self.root.is_symlink() or (self.root.exists() and islink(self.root)):raise InputError('比較目錄不可是連結。')
        self.root.mkdir(mode=0o700,exist_ok=True)
        self.items={}
        for folder in self.root.iterdir():
            if not ID.fullmatch(folder.name) or not folder.is_dir() or islink(folder):continue
            try:
                s=json.loads((folder/'status.json').read_text('utf8'))
                if s['id']!=folder.name:continue
                self.items[s['id']]=s
                if s['state']=='running':
                    s.update(state='done' if (folder/'result.zip').is_file() else 'failed',note='上次作業中斷，已檢查輸出。')
                self.clean(s)
                save(folder/'status.json',s)
            except (KeyError,ValueError,OSError):continue
    def folder(self,j):
        if not ID.fullmatch(j) or j not in self.items:raise InputError('找不到比較工作。')
        p=self.root/j
        if islink(self.root) or not p.is_dir() or islink(p) or p.resolve().parent!=self.root:raise InputError('工作路徑已變更。')
        return p
    def clean(self,s):
        try:
            work=self.folder(s['id'])/'work'
            if work.exists() or work.is_symlink():
                if islink(work) or (work/'.owner').read_text('ascii')!=s['id']:raise InputError()
                remove_tree(work)
            s['work']='cleaned'
        except (OSError,ValueError):s['work']='warning'
    def list(self):
        with self.manager.lock:return [s.copy() for s in sorted(self.items.values(),key=lambda x:x['started'],reverse=True)]
    def start(self,obj):
        demo=obj.get('demo') is True
        if demo:
            obj=dict(system='庫存程序庫',fab='SITE_A',environment='TEST',db_service='LIBRARY.BOOK',baseType='tag',base='v1.0',targetType='branch',target='release/stock')
        repo,local=('',True) if demo else source_info(field(obj,'repo',2048))
        refs=[ref_spec(obj,k) for k in ('base','target')]
        ctx=dict(system=field(obj,'system') or re.split(r'[/\\:]',repo.rstrip('/'))[-1].removesuffix('.git') or 'Repo',
            fab=field(obj,'fab') or '未核對',environment=field(obj,'environment') or '未核對',
            db_service=field(obj,'db_service',120),demo=demo,branch=field(obj,'rulesBranch',255),own=[],source_jobs=[])
        if ctx['environment'] not in ('TEST','DEV','PROD','未核對'):raise InputError('請選擇環境。')
        if ctx['db_service'] and not re.fullmatch(r'[A-Za-z0-9_.-]+',ctx['db_service']):raise InputError('資料庫別名格式不符。')
        wrappers=[x.strip() for x in field(obj,'wrappers',1200).split(',') if x.strip()] or ['Db.Call','Db.ExecProc']
        if not all(re.fullmatch(r'\w+(?:\.\w+)*',w) for w in wrappers):raise InputError('程序元件名稱無效。')
        rules=obj.get('patterns',[])
        try:bridge.validate(rules,wrappers)
        except ValueError as ex:raise InputError(str(ex))
        approved=self.manager.registry.active(identity(repo,ctx)) if ctx['branch'] and not demo else []
        if {x['call'].casefold() for x in approved}&{x.casefold() for x in wrappers+[r['call'] for r in rules]}:raise InputError('覆核與手填規則重複，請只保留一份。')
        cfg={k:ctx[k] for k in ('system','fab','environment','db_service')}
        cfg.update(wrappers=wrappers,patterns=rules,reviewed=approved,fallback_encoding='cp950')
        with self.manager.lock:
            if self.manager.active:raise InputError('已有 Git 分析或比較正在執行。')
            j=uuid.uuid4().hex
            s=dict(id=j,state='running',step=0,note='準備比較',system=ctx['system'],base=refs[0]['name'],target=refs[1]['name'],demo=demo,started=now(),work='running')
            if islink(self.root):raise InputError('比較目錄異常。')
            (self.root/j).mkdir(mode=0o700)
            self.items[j]=s
            save(self.folder(j)/'status.json',s)
            self.manager.active=j
            threading.Thread(target=self.run,args=(s,repo,local,refs,cfg,ctx),daemon=True).start()
            return j
    def report(self,j):
        p=self.folder(j)/'result.zip'
        if self.items[j]['state']!='done' or p.is_symlink() or not p.is_file():raise InputError('比較報告不存在。')
        return p
    def progress(self,j,update=None):
        with self.manager.lock:
            p=self.report(j).parent/'progress.json'
            if p.is_symlink():raise InputError('進度路徑異常。')
            data=json.loads(p.read_text(encoding='utf8')) if p.is_file() else {}
            if update is not None:
                key=field(update,'test',8);value=field(update,'status',15)
                if value not in ('未執行','通過','失敗','略過') or not re.fullmatch('T[0-9]{3,4}',key) or not 1<=int(key[1:])<=self.items[j]['tests'] or key!='T%03d'%int(key[1:]):
                    raise InputError('測試編號或狀態無效。')
                data[key]=value;save(p,data)
            return data
    def retry(self,j):
        with self.manager.lock:
            p=self.folder(j);s=self.items[j]
            if s['state']=='running':raise InputError('作業進行中。')
            self.clean(s);save(p/'status.json',s)
            return s['work']
    def run(self,s,repo,local,refs,cfg,ctx):
        folder=self.root/s['id'];work=folder/'work'
        def update(step,msg):
            with self.manager.lock:
                s.update(step=step,note=msg)
                save(folder/'status.json',s)
        state='failed';msg='比較失敗'
        try:
            self.folder(s['id'])
            work.mkdir(mode=0o700);(work/'.owner').write_text(s['id'],encoding='ascii')
            if s['demo']:repo=make_demo(work)
            update(1,'擷取基準與目標版本')
            fetch(work,repo,local,refs)
            universe=self.store.get(s['demo'])
            if s['demo']:
                # The fixture's SITE_A package is the exact source used for the demo tag.
                from copy import deepcopy
                universe=deepcopy(universe)
                for m in universe.meta.values():
                    if m['system']==ctx['system'] and m['fab']=='SITE_A':m['commit']=refs[0]['sha']
                ctx['source_jobs']=[j for j,m in universe.meta.items() if m['system']==ctx['system']]
            else:
                for job in self.manager.list():
                    if job['id'] in universe.meta and identity(repo,job)==job.get('identity'):ctx['source_jobs'].append(job['id'])
            ctx['own']=[j for j in ctx['source_jobs'] if all(universe.meta[j][k]==ctx[k] for k in ('system','fab','environment'))]
            counts=analyze(work,refs,cfg,ctx,universe,update)
            update(5,'寫入離線報告與回歸清單')
            (work/'report.zip').replace(folder/'result.zip')
            state='done';msg='比較完成'
            with self.manager.lock:s.update(counts)
        except InputError as e:msg=str(e) or '輸入或暫存路徑無效。'
        except subprocess.TimeoutExpired:msg='Git 或解析作業逾時，請檢查連線及專案大小。'
        except Exception as e:msg='比較未完成，請核對版本、來源格式與磁碟空間。('+type(e).__name__+')'
        finally:
            with self.manager.lock:
                try:
                    self.folder(s['id']);self.clean(s);s.update(state=state,note=msg,finished=now())
                    save(folder/'status.json',s)
                finally:self.manager.active=None
