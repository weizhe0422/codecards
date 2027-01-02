"""Index one system of the team workspace in a process of its own.

The service starts this process, watches it and copies its result. A system that needs more memory than
the host can spare ends this process and nothing else. It only reads team.sqlite. What it finds goes to a
file of its own, and becomes a version of the workspace when everything is there.
"""
import json, os, signal, sqlite3, subprocess, sys, threading, time
from pathlib import Path
import jobs

HOME=Path(__file__).resolve().parent
HOURS=4
PARCEL="""
PRAGMA journal_mode=OFF;
PRAGMA synchronous=OFF;
CREATE TABLE cache(key TEXT PRIMARY KEY,body TEXT);
CREATE TABLE cards(uid TEXT PRIMARY KEY,fp TEXT,body TEXT);
CREATE TABLE blobs(digest TEXT PRIMARY KEY,body BLOB);
CREATE TABLE paths(path TEXT PRIMARY KEY,digest TEXT);
CREATE TABLE parts(name TEXT PRIMARY KEY,body BLOB);
"""
EXPECTED=('找不到支援','單檔超過','變更檔案超過')

class Cancelled(Exception):pass

LEAST=256

def allowance():
    """Memory that one index may use, in MB. The rest of the host belongs to the service. None: not known, no limit."""
    try:return max(256,int(os.environ['CODECARDS_INDEX_MEMORY_MB']))
    except (KeyError,ValueError):pass
    found=[]
    try:found.append(os.sysconf('SC_PAGE_SIZE')*os.sysconf('SC_PHYS_PAGES'))
    except (AttributeError,ValueError,OSError):pass
    try:own=Path('/proc/self/cgroup').read_text().splitlines()[-1].split('::',1)[-1].strip('/')
    except (OSError,IndexError):own=''
    for folder in {'',own}:         # a container or a service manager can allow less than the host has
        try:found.append(int((Path('/sys/fs/cgroup')/folder/'memory.max').read_text()))
        except (OSError,ValueError):pass
    if found:
        total=min(found)>>20
        # Keep 1.5 GB for the rest of a large host. A small one gives up to 512 MB, never more than three quarters of it.
        return max(min(total*3//4,total-1536),min(512,total*3//4))

def used(group):
    """Memory of the worker and of everything it started, in MB. None when the host does not tell."""
    total=0
    if Path('/proc/self/stat').is_file():
        for p in os.listdir('/proc'):
            if not p.isdigit():continue
            try:
                if int(Path('/proc',p,'stat').read_text().rsplit(')',1)[1].split()[2])!=group:continue
                total+=sum(int(x.split()[1]) for x in Path('/proc',p,'status').read_text().splitlines() if x.startswith(('VmRSS:','VmSwap:')))
            except (OSError,IndexError,ValueError):continue
        return total>>10
    try:rows=subprocess.run(['ps','-axo','pgid=,rss='],capture_output=True,timeout=10,check=True).stdout.splitlines()
    except (OSError,subprocess.SubprocessError):return None
    return sum(int(r.split()[1]) for r in rows if int(r.split()[0])==group)>>10

def end(proc):
    """Stop the worker together with git and the parsers that it started."""
    try:
        if os.name=='nt':subprocess.run(['taskkill','/F','/T','/PID',str(proc.pid)],capture_output=True)
        else:os.killpg(proc.pid,signal.SIGKILL)
    except OSError:pass
    try:proc.stdin.close()
    except OSError:pass
    proc.wait()

def run(job,work,stop,tell):
    """Start the worker, watch it, and return when the result is complete. STOP is an event that cancels it."""
    limit=allowance()
    if limit and limit<LEAST:raise jobs.InputError(f'可用記憶體只有 {limit} MB，索引至少需要 {LEAST} MB。請改用記憶體較大的主機。')
    proc=subprocess.Popen([sys.executable,'-IB','-X','utf8','-c','import sys; sys.path.insert(0,sys.argv[1]); import hub_worker; hub_worker.main()',str(HOME)],
        cwd=work,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True,
        env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')})
    begin=time.monotonic();pause=.02;step=''
    try:
        try:
            proc.stdin.write(json.dumps(job).encode()+b'\n')
            proc.stdin.flush()
        except OSError:pass                 # it ended at once, the exit code tells
        while proc.poll() is None:
            if stop.wait(pause):raise Cancelled
            pause=min(pause*1.4,.5)
            now=report(work).get('step',step)
            if now!=step:
                step=now
                tell(step)
            if time.monotonic()-begin>HOURS*3600:raise jobs.InputError(f'索引超過 {HOURS} 小時，已停止，保留前次版本。')
            if limit and pause==.5 and (used(proc.pid) or 0)>limit:raise jobs.InputError(memory(limit))
    finally:end(proc)
    error=report(work).get('error')
    if error:raise jobs.InputError(error)
    if proc.returncode:
        raise jobs.InputError('索引程序被系統終止，通常是主機記憶體不足。已保留前次版本。' if proc.returncode==-9 else '索引程序意外結束，已保留前次版本。')

def memory(limit):
    return f'索引需要的記憶體超過上限 {limit/1024:.1f} GB，已停止，保留前次版本。請改用記憶體較大的主機，或拆分系統後重試。'

def report(work,**values):
    """The worker adds its step or its error here, and the service reads the last line.
    The file is never replaced. Windows refuses that while somebody reads it."""
    path=Path(work)/'report.jsonl'
    if values:
        with path.open('a',encoding='utf8') as f:f.write(json.dumps(values)+'\n')
        return
    try:return json.loads(path.read_text(encoding='utf8').splitlines()[-1])
    except (OSError,ValueError,IndexError):return {}


# From here on: inside the worker.

class Cache:
    """What the files of the last version gave, one at a time."""
    def __init__(self,db,keys):self.db,self.keys=db,keys
    def __contains__(self,key):return key in self.keys
    def __getitem__(self,key):return json.loads(self.db.execute('select body from cache where key=?',(key,)).fetchall()[0][0])

def earlier(db,snap):
    """The cards of the last version, to tell what changed. In small steps, because a reader keeps the service from writing."""
    last=''
    while rows:=db.execute("""select uid,fp,json_extract(body,'$.name'),json_extract(body,'$.file'),json_extract(body,'$.line')
            from cards where snap=? and uid>? order by uid limit 500""",(snap,last)).fetchall():
        for uid,fp,name,file,line in rows:yield uid,dict(fp=fp,name=name,file=file,line=line)
        last=uid

def index(job,work):
    import hub_index,source_lookup,team
    say=lambda step:report(work,step=step)
    out=sqlite3.connect(work/'parcel.sqlite')
    out.executescript(PARCEL)
    base=sqlite3.connect(Path(job['db']).resolve().as_uri()+'?mode=ro',uri=True,timeout=60)
    last=base.execute('select files from snapshots where id=?',(job['last'],)).fetchall()
    cache=Cache(base,set(json.loads(last[0][0]).values()) if last else set())
    old=dict(earlier(base,job['last']))
    def keep(key,parsed,new):
        # Coverage and gaps of every file, but neither its text nor cards that no version shows.
        if new:out.execute('insert or ignore into cache values(?,?)',(key,json.dumps(parsed)))
        return dict({k:parsed[k] for k in ('gaps','metrics','suggestions','coverage')},cards=[])
    found={}
    rev,data,_,reused=hub_index.scan(job['system'],job['rules'],cache,found,work,keep,say)
    say('整理結果')
    doc,source=found.pop('doc'),found.pop('source')
    cards,edges,stats=team.summarize(data,old,rev,reused,dict(doc=doc))
    stats.update(knowledge_summary=source['knowledge']['summary'],rules=job['rules'])
    out.executemany('insert into cards values(?,?,?)',((c['id'],c['fp'],json.dumps(c)) for c in cards))
    out.executemany('insert into parts values(?,?)',[('rev',rev),('files',json.dumps({p:k for p,(k,_) in data.items()})),
        ('stats',json.dumps(stats)),('edges',json.dumps(edges)),('original',source_lookup.pack(doc))])
    del cards,edges,data,old,doc
    source_lookup.wrap(out,base,source['files'],source['sql']['sites'],source['knowledge'])
    out.commit()
    out.close()

def follow():
    """The service holds the other end of the input. When it is gone, nobody waits for the result."""
    while os.read(0,64):pass
    if os.name=='nt':os._exit(1)
    os.killpg(0,signal.SIGKILL)

def main():
    work=Path.cwd()
    job=json.loads(sys.stdin.buffer.readline())
    threading.Thread(target=follow,daemon=True).start()
    jobs.give_way()
    try:index(job,work)
    except MemoryError:error='索引時主機記憶體不足，已停止，保留前次版本。請改用記憶體較大的主機，或拆分系統後重試。'
    except Exception as exc:
        error=str(exc) if isinstance(exc,jobs.InputError) or str(exc).startswith(EXPECTED) else (
            'Roslyn 無法完成 C# 解析，保留前次版本。請核對主機記憶體，或執行 codecards doctor。' if 'Roslyn' in str(exc) or 'ROSLYN' in str(exc) else
            '索引失敗，保留前次版本。'+type(exc).__name__)
    else:return
    report(work,error=error)
    raise SystemExit(1)
