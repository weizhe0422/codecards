"""One local user, one job at a time. Only workspaces created here can be removed."""
import os
import pp_registry,parser_port,parser_report,time
import json
import re
import stat
import shutil
import subprocess
import sys
import threading
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
import bridge
from discovery import Registry,identity,ReviewError
from urllib.parse import urlsplit
from collections import Counter

HOME=Path(__file__).resolve().parent
ID=re.compile(r'[0-9a-f]{32}')
def now():
    return datetime.now().astimezone().isoformat(timespec='microseconds')

class InputError(ValueError): pass

def compiler_config(s,sha,wrappers,rules,k):
    config={key:s[key] for key in ('system','fab','environment')}
    config.update(languages=s.get('languages',['pas','sql']),db_service=s.get('db_service') or None,
        revision=sha,engine='cards-2.1',reviewed=s.get('reviewed',[]),patterns=rules,wrappers=wrappers,
        fallback_encoding='cp950',allow_empty=True,parser=k,preprocess=s['preprocess'],
        defines=s['defines'],parser_version=parser_port.BUILD[k])
    if s.get('extensions'):config['extensions']=s['extensions']
    return config

def save(p,d):
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
    tmp.replace(p)

def git(cwd,*args,local=False):
    env={k:v for k,v in os.environ.items() if k not in ('GIT_DIR','GIT_WORK_TREE','GIT_INDEX_FILE','GIT_OBJECT_DIRECTORY','GIT_ALTERNATE_OBJECT_DIRECTORIES','GIT_COMMON_DIR','GIT_ASKPASS','SSH_ASKPASS')}
    env.update(GIT_TERMINAL_PROMPT='0',GCM_INTERACTIVE='Never',GIT_ALLOW_PROTOCOL='file' if local else 'https:ssh',
               GIT_SSH_COMMAND='ssh -oBatchMode=yes -oConnectTimeout=25',LC_ALL='C')
    try:
        p=subprocess.run(['git','-c','core.hooksPath='+os.devnull,'-c','credential.interactive=false',*args],
           cwd=cwd,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=900)
    except FileNotFoundError:
        raise InputError('找不到 Git，請先安裝並確認 git 已加入 PATH。')
    if p.returncode:
        t=p.stderr.decode('utf8','replace').lower()
        if args[0]=='check-ref-format' or 'remote branch' in t or 'remote ref' in t:
            raise InputError('分支不存在或名稱無效，請填完整分支名，例如 feature/booking。')
        if 'authentication' in t or 'permission denied' in t or 'could not read username' in t:
            raise InputError('Git 驗證失敗。請先在本機設定 Git 憑證管理員或 SSH Agent，再重新分析。')
        if 'host key verification' in t:raise InputError('SSH 主機金鑰未通過驗證，請先在終端機確認 Git 主機。')
        if 'certificate' in t:raise InputError('Git 憑證驗證失敗，請檢查自訂 CA 信任設定。')
        if 'no space left' in t:raise InputError('磁碟空間不足，請清理後重試。')
        raise InputError('Git 作業失敗，請檢查路徑、存取權限、網路及分支名稱。')
    return p.stdout.decode('utf8','replace').strip()

def field(obj,k,limit=160):
    s=obj.get(k,'')
    if not isinstance(s,str) or len(s)>limit or any(ord(c)<32 for c in s):raise InputError('輸入格式錯誤或過長。')
    return s.strip()

def source_info(repo):
    if not repo or repo.startswith('-') or '?' in repo or '#' in repo:
        raise InputError('請輸入 Git Clone 網址或本機完整目錄，勿包含憑證。')
    if repo.startswith(('https://','ssh://')):
        u=urlsplit(repo)
        if (not u.hostname or not u.path.strip('/') or u.password is not None or
            (u.scheme=='https' and '@' in u.netloc) or u.hostname.startswith('-') or
            (u.username and not re.fullmatch(r'[A-Za-z0-9_.][A-Za-z0-9_.-]*',u.username)) or
            '\\' in repo or ' ' in repo):
            raise InputError('請使用不含密碼或 Token 的 HTTPS / SSH Clone 網址。')
        return repo,False
    if re.fullmatch(r'[\w.][\w.-]*@[\w.][\w.-]*:[^ \t]+',repo):return repo,False
    p=Path(repo).expanduser()
    if not p.is_absolute() or not p.is_dir():
        raise InputError('請輸入 HTTPS、SSH 或執行工具這台電腦上的 Git Repo 絕對路徑。')
    return str(p.resolve()),True

def islink(p):
    return p.is_symlink() or bool(getattr(p.lstat(),'st_file_attributes',0)&0x400)

def free_space(p):
    return sum((Path(root)/n).lstat().st_size for root,ds,fs in os.walk(p) for n in fs)

def retry_write(func,path,exc):
    if os.name!='nt' or not isinstance(exc[1],PermissionError): raise exc[1]
    os.chmod(path,stat.S_IWRITE)
    func(path)

def remove_tree(p):
    if not p.exists() and not p.is_symlink():return
    if islink(p) or not p.is_dir():raise InputError('暫存目錄已變更，停止清理。')
    shutil.rmtree(p,onerror=retry_write)

# A large system takes several times its size in memory, first to analyse and then to pack. Both happen
# in processes of their own, in the work folder of the job. The service only reads the few numbers they leave.

def apart(w,step,*args):
    """Run STEP, a module and its function, in a process of its own in the folder W."""
    return subprocess.run([sys.executable,'-IB','-X','utf8','-c','import importlib,sys; sys.path.insert(0,sys.argv[1]); m,f=sys.argv[2].split("."); getattr(importlib.import_module(m),f)(*sys.argv[3:])',
        str(HOME),step,*args],cwd=w,capture_output=True,timeout=3600,env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')},encoding='utf8',errors='replace')

def give_way():
    """In a process that analyses. When memory or processor time runs short, the service comes first."""
    try:Path('/proc/self/oom_score_adj').write_text('1000')
    except OSError:pass
    if hasattr(os,'nice'):os.nice(5)

def build(folder,sha,cards_only):
    """Inside the process: the cards of one parser."""
    give_way()
    from build_cards import compile_cards
    r=compile_cards(Path('clone'),Path('config.json'),Path(folder),ref=sha,cards_only=cards_only=='1')
    save(Path('built.json'),dict(revision=r['scope']['revision'],extension_hits=r.get('extension_hits',[]),cards=dict(Counter(c['type'] for c in r['cards'])),
        edges=len(r['edge']),gaps=len(r['gap']),snapshot=r['scope']['snapshot']))

def finish():
    """Inside the process: check the cards against the source and put every result into pending.zip."""
    import atlas
    give_way()
    w=Path.cwd()
    s,stats,wrappers,rules=(json.loads((w/'finish.json').read_text(encoding='utf8'))[k] for k in ('s','stats','wrappers','rules'))
    stage=w/'stage'
    result=json.loads((stage/'cards.json').read_text(encoding='utf8'))
    found=result.get('language_files',{})
    if not found and s.get('cards_only') and not s.get('demo'):
        return save(w/'finished.json',dict(error='分支沒有符合所選語言的原始碼。'))
    s['language_files']=found
    report=parser_report.comparison(stage,s,stats)
    coverage=report['coverage']['totals']
    counts=dict(Counter(c['type'] for c in result['cards']))
    counts.update(conditional_flows=sum(bool(f['conditions']) for f in result['flows']),flows=len(result['flows']),edges=len(result['edge']),gaps=len(result['gap']),cards=len(result['cards']))
    counts['sqlQuality']=result.get('knowledge_summary',{}).get('sqlQuality',{})
    summary={k:s[k] for k in ('system','fab','environment','branch','commit','started','demo')}
    summary.update(language_files=found,languages=s.get('languages'),detect=s.get('detect'),extensions=s.get('extensions',[]),coverage=coverage,cards_only=s['cards_only'],schema_version=result['schema_version'],db_service=s.get('db_service'),engine="cards-2.1",reviewed=s["reviewed"],snapshot=result['scope']['snapshot'],counts=counts,patterns=rules,wrappers=wrappers)
    summary['knowledge_summary']=result['knowledge_summary']
    summary['sql_coverage']=json.loads((stage/'SQLCoverage.json').read_bytes())['summary']
    summary['candidates']=[{k:r[k] for k in ('call','sql_arg','operation','hits')} for r in result['pattern_candidates']]
    with zipfile.ZipFile(w/'pending.zip','x',compression=zipfile.ZIP_DEFLATED) as z:
        for name in ('Knowledge.json','SourceIndex.json','SQLCoverage.json','cards.json','cards.sqlite','layer1.json','layer1.schema.json','semantic.json','Cards.html'):z.write(stage/name,name)
        for i,k in enumerate(s['parsers']):
            folder=stage/k if i else stage
            z.write(folder/'methods.json','parsers/'+k+'/methods.json')
            if i:
                for name in ('Knowledge.json','SourceIndex.json','SQLCoverage.json','cards.json','cards.sqlite','layer1.json','semantic.json','Cards.html'):
                    z.write(folder/name,'parsers/'+k+'/'+name)
        parser_report.write(z,report)
        summary.update(parsers=s['parsers'],defines=s['defines'],preprocess=s['preprocess'],stats=stats)
        if not s['cards_only']:
            z.write(stage/'SQL-Flow.html','SQL-Flow.html')
            from impact import compact
            z.writestr('impact.json',json.dumps(compact(result),ensure_ascii=False,separators=(',',':')))
        z.writestr('observations.json',json.dumps(result['observations'],ensure_ascii=False))
        z.writestr('summary.json',json.dumps(summary,ensure_ascii=False,indent=2))
        done=dict(language_files=found,coverage=coverage,counts=counts,schema_version=result['schema_version'],issues=any(f['issues'] for f in report['files']))
        del result,report
        atlas.add(z,stage,s['parsers'],w/'clone',s['commit'])
    save(w/'finished.json',done)

class Manager:
    def __init__(self,root):
        self.root=Path(root).resolve()
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.lock=threading.RLock()
        self.active=None
        self.items={}
        self.registry=Registry(self)
        for p in self.root.iterdir():
            if not ID.fullmatch(p.name) or not p.is_dir() or islink(p):continue
            try:
                s=json.loads((p/'status.json').read_text(encoding='utf8'))
                if s['id']!=p.name:continue
                self.items[p.name]=s
                if s['state']=='running':
                    if (p/'result.zip').is_file():s.update(state='done',step=4,note='上次結果已保存')
                    else:s.update(state='failed',note='上次程序中斷，請重新分析。')
                if (p/'work').exists():
                    s['work']='kept'
                    if s['auto'] or s['state']=='failed':self._clean(s)
                else:s['work']='cleaned'
                save(p/'status.json',s)
            except (ValueError,KeyError,OSError):continue

    def list(self):
        with self.lock:return [dict(s) for s in sorted(self.items.values(),key=lambda s:s['started'],reverse=True)]
    def folder(self,j):
        if not ID.fullmatch(j) or j not in self.items:raise InputError('找不到工作。')
        p=self.root/j
        if islink(p) or p.resolve().parent!=self.root:raise InputError('目錄檢查未通過。')
        return p
    def update(self,s,**values):
        with self.lock:
            s.update(values)
            save(self.folder(s['id'])/'status.json',s)
    def _clean(self,s):
        p=self.folder(s['id'])
        w=p/'work'
        try:
            if w.exists() or w.is_symlink():
                if islink(w) or (w/'.owner').read_text(encoding='ascii')!=s['id']:
                    raise InputError('目錄驗證失敗')
                # Keep marker until child deletion succeeds so a failed cleanup is retryable.
                for sub in ('clone','demo','stage'):
                    remove_tree(w/sub)
                for f in ('config.json','pending.zip','built.json','finish.json','finished.json'):
                    (w/f).unlink(missing_ok=True)
                if any(x.name!='.owner' for x in w.iterdir()):raise InputError('目錄多出未知內容')
                (w/'.owner').unlink()
                w.rmdir()
            s.update(work='cleaned',bytes=0)
        except (OSError,ValueError):s.update(work='warning')
    def clean(self,j):
        with self.lock:
            self.folder(j)
            s=self.items[j]
            if s['state']=='running':raise InputError('分析中無法清理。')
            self._clean(s)
            self.update(s)
            if s['work']=='warning':raise InputError('暫存目錄被占用或驗證失敗，請檢查後重試。')
    def start(self,obj):
        try:
            import polyglot
            choice=obj.get('languages','auto' if obj.get('cards_only') is True else ['pas','sql'])
            languages=polyglot.select(choice)
            selection=parser_port.options(obj if 'pas' in languages else dict(obj,parsers=['builtin']))
            selection.update(languages=languages,detect=choice=='auto')
        except ValueError as e:raise InputError(str(e))
        auto=obj.get('auto',True)
        demo=obj.get('demo',False)
        cards_only=obj.get('cards_only',False)
        if type(cards_only)!=bool or type(demo)!=bool or type(auto)!=bool:raise InputError('設定錯誤。')
        repo,local=('',True) if demo else source_info(field(obj,'repo',2048))
        branch='demo/main' if demo else field(obj,'branch',255)
        if not branch or branch.startswith('-') or branch=='HEAD' or branch.startswith('refs/'):
            raise InputError('請輸入短分支名，例如 main 或 release/v2。')
        git(HOME,'check-ref-format','refs/heads/'+branch)
        title='圖書預約範例' if demo else field(obj,'system') or re.split(r'[/\\:]',repo.rstrip('/'))[-1].removesuffix('.git') or 'Repo'
        wrappers=[w.strip() for w in field(obj,'wrappers',1200).split(',') if w.strip()] or ['Db.Call','Db.ExecProc']
        if demo:wrappers=['Db.Call','Db.ExecProc']
        if not all(re.fullmatch(r'\w+(?:\.\w+)*',w) for w in wrappers):raise InputError('元件呼叫名稱請用半形逗號分隔，例如 Db.Call, Db.ExecProc。')
        db_service='' if demo else field(obj,'db_service',120)
        if db_service and not re.fullmatch(r'[A-Za-z0-9_.-]+',db_service):
            raise InputError('資料庫別名只可使用英數、句點、底線或連字號。')
        rules=obj.get('patterns',[])
        if demo:rules=json.loads((HOME/'patterns.example.json').read_text(encoding='utf8'))
        mixed_demo=demo and obj.get('mixedDemo') is True
        if mixed_demo:title='圖書預約 · C# + Delphi + PL/SQL'
        flow_demo=demo and obj.get('flowDemo') is True
        branch_demo=demo and obj.get('branchDemo') is True
        parser_demo=demo and obj.get('parserDemo') is True
        if parser_demo:
            title='Parser 選型試跑'
        elif branch_demo:
            title='站點分支追蹤範例'
            rules=json.loads((HOME/'branch_config.json').read_text(encoding='utf8'))['patterns']
        elif flow_demo:
            title='跨 Unit SQL 追蹤範例'
            rules=json.loads((HOME/'flow_config.json').read_text(encoding='utf8'))['patterns']
        try:bridge.validate(rules,wrappers)
        except ValueError as e:raise InputError(str(e))
        with self.lock:
            if self.active:raise InputError('已有分析工作執行中，請等候完成。')
            j=uuid.uuid4().hex
            s=dict(id=j,**selection,mixed_demo=mixed_demo,parser_demo=parser_demo,cards_only=cards_only,db_service=db_service,system=title,branch=branch,auto=auto,demo=demo,flow_demo=flow_demo,branch_demo=branch_demo,started=now(),state='running',step=0,
                   note='準備暫存目錄',work='running',bytes=0,commit='',fab='DEMO' if demo else field(obj,'fab') or '未核對',
                   environment='TEST' if demo else field(obj,'environment') or '未核對')
            s['identity']=identity(repo,s)
            s['repo_key']=pp_registry.repo_id(repo)
            s['extensions']=[] if demo else pp_registry.active(self.root,s)
            s['reviewed']=[] if demo else self.registry.active(s['identity'])
            overlap={r['call'].casefold() for r in s['reviewed']} & {n.casefold() for n in wrappers+[r['call'] for r in rules]}
            if overlap:raise InputError('與已覆核規則重複，請先移除手填項目。'+'、'.join(sorted(overlap)))
            p=self.root/j
            p.mkdir(mode=0o700)
            if not demo:save(p/'origin.json',dict(repo=repo))
            self.items[j]=s
            self.update(s)
            self.active=j
            threading.Thread(target=self.run,args=(s,repo,local,wrappers,rules),daemon=False).start()
            return j
    def run(self,s,repo,local,wrappers,rules,pin=None):
        p=self.folder(s['id'])
        w=p/'work'
        success=False
        note='分析失敗'
        try:
            w.mkdir(mode=0o700)
            (w/'.owner').write_text(s['id'],encoding='ascii')
            if s['demo']:
                demo=w/'demo'
                if s.get('parser_demo'):
                    shutil.copytree(HOME/'parser_demo',demo)
                elif s.get('branch_demo'):
                    shutil.copytree(HOME/'branch_demo',demo)
                elif s.get('flow_demo'):
                    shutil.copytree(HOME/'flow_demo',demo)
                else:
                    shutil.copytree(HOME/'example',demo)
                    shutil.copyfile(HOME/'BridgeDemo.pas',demo/'BridgeDemo.pas')
                    if s.get('mixed_demo'):shutil.copyfile(HOME/'LibraryClient.cs',demo/'LibraryClient.cs')
                git(demo,'init','-q')
                git(demo,'symbolic-ref','HEAD','refs/heads/'+s['branch'])
                git(demo,'add','--','.')
                git(demo,'-c','user.name=CodeCards','-c','user.email=example@localhost','-c','commit.gpgSign=false','commit','-qm','Demo')
                repo=str(demo)
            self.update(s,step=1,note='正在複製指定分支')
            if pin:
                if not re.fullmatch('[a-f0-9]{40}|[a-f0-9]{64}',pin):raise InputError('Commit 不正確。')
                clone=w/'clone'
                clone.mkdir()
                git(clone,'init','-q',*(['--object-format=sha256'] if len(pin)==64 else []))
                git(clone,'fetch','--no-tags','--depth=1','--',repo,pin,local=local)
                sha=git(clone,'rev-parse','--verify','FETCH_HEAD^{commit}')
                if sha!=pin:raise InputError('無法讀取原始 Commit，停止回歸。')
            else:
                git(w,'clone','--single-branch','--no-tags','--depth=1','--no-checkout','--no-local','-o','origin',
                    '--branch',s['branch'],'--',repo,'clone',local=local)
                clone=w/'clone'
                if git(clone,'symbolic-ref','-q','HEAD')!='refs/heads/'+s['branch']:
                    raise InputError('無法確認指定分支。請使用分支而非 Tag。')
                sha=git(clone,'rev-parse','--verify','HEAD^{commit}')
                if sha!=git(clone,'rev-parse','--verify','refs/remotes/origin/'+s['branch']+'^{commit}'):
                    raise InputError('分支與提交不一致。')
            self.update(s,step=2,note='正在偵測語言、解析原始碼與建立關聯',commit=sha)
            stats={}
            stage=w/'stage'
            for i,k in enumerate(s['parsers']):
                label=parser_port.LABEL[k]
                self.update(s,step=2,note=f"建卡 {i+1}/{len(s['parsers'])} · {label}")
                folder=stage/k if i else stage
                config=compiler_config(s,sha,wrappers,rules,k)
                save(w/'config.json',config)
                begin=time.perf_counter()
                proc=apart(w,'jobs.build',str(folder.resolve()),sha,'1' if s['cards_only'] or i else '0')
                if proc.returncode:
                    if 'ROSLYN_FAILED' in proc.stderr:raise InputError('Roslyn 無法完成 C# 解析。請執行 codecards doctor 並核對 CODECARDS_ROSLYN。')
                    if '沒有可讀取的來源' in proc.stderr:raise InputError('分支沒有符合語言選擇的原始碼。')
                    if 'PARSER_FAILED' in proc.stderr:raise InputError(label+' 無法解析任何檔案，請核對原生程式執行權限、平台或單檔大小。')
                    raise InputError(label+' 建卡失敗，請核對編碼、記憶體或執行權限。')
                elapsed=round(1000*(time.perf_counter()-begin),2)
                current=json.loads((w/'built.json').read_text(encoding='utf8'))
                if current.pop('revision')!=sha:raise InputError('輸出版本不一致。')
                stats[k]=dict(current,total_ms=elapsed)
            self.update(s,step=3,note='正在核對方法、行號與參數')
            save(w/'finish.json',dict(s=s,stats=stats,wrappers=wrappers,rules=rules))
            proc=apart(w,'jobs.finish')
            if proc.returncode:raise InputError('無法核對並保存結果，請確認主機記憶體與磁碟空間。')
            done=json.loads((w/'finished.json').read_text(encoding='utf8'))
            if 'error' in done:raise InputError(done['error'])
            found,coverage,counts=done['language_files'],done['coverage'],done['counts']
            self.update(s,language_files=found,coverage=coverage,parser_report=True,schema_version=done['schema_version'],counts=counts,size=(w/'pending.zip').stat().st_size,step=4,note='保存結果並清理暫存檔')
            (w/'pending.zip').replace(p/'result.zip')
            success=True
            note='分析完成' if counts['cards'] else '完成掃描，未辨識出可建卡的實作，請查看解析缺口。'
            if any(t['unknown'] for t in coverage.values()):note+=' · 有來源檔未能判讀，請查看覆蓋率清冊。'
            if found.get('cs') and not coverage['pas']['files']:note+=' · C# 由 Roslyn 解析。'
            elif not coverage['pas']['files']:note+=' · 沒有 .pas 檔案，無法比較 Delphi 方法。'
            elif done['issues']:note+=' · 部分檔案有警告或略過，請查看 Parser 報告。'
        except InputError as e:note=str(e)
        except subprocess.TimeoutExpired:note='Git 或解析作業逾時，請檢查連線及專案大小。'
        except Exception as e:note='執行中斷，請確認磁碟空間、權限與來源格式。('+type(e).__name__+')'
        finally:
            with self.lock:
                try:
                    if s['auto'] or not success:self._clean(s)
                    else:
                        try:
                            remove_tree(w/'stage')
                            remove_tree(w/'demo')
                            (w/'config.json').unlink(missing_ok=True)
                            s.update(work='kept',bytes=free_space(w))
                        except (OSError,ValueError):s.update(work='warning')
                    self.update(s,state='done' if success else 'failed',finished=now(),note=note)
                finally:self.active=None

def common_patterns(manager):
    """Count the newest successful non-demo snapshot per named system."""
    seen=set()
    groups={}
    skipped=0
    for s in manager.list():
        if s['demo'] or s['state']!='done' or s['system'] in seen:continue
        seen.add(s['system'])
        try:
            p=manager.folder(s['id'])/'result.zip'
            if p.is_symlink():raise OSError()
            with zipfile.ZipFile(p) as z:
                candidates=json.loads(z.read('summary.json'))['candidates']
        except (ValueError,KeyError,OSError,zipfile.BadZipFile):
            skipped+=1
            continue
        for c in candidates:
            key=(c['call'].casefold(),c['sql_arg'],c['operation'])
            group=groups.setdefault(key,dict(call=c['call'],sql_arg=c['sql_arg'],operation=c['operation'],hits=0,systems=[]))
            group['hits']+=c['hits']
            group['systems'].append(dict(system=s['system'],branch=s['branch'],commit=s['commit'],hits=c['hits']))
    rows=sorted(groups.values(),key=lambda c:(-len(c['systems']),-c['hits'],c['call']))
    return {'systems':len(seen)-skipped,'skipped':skipped,'candidates':rows}
