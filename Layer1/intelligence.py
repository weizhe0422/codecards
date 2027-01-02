"""Offline, immutable source snapshot and static relationship index."""
import hashlib
import codecs
import json
import os
import sqlite3
import subprocess
from collections import defaultdict
from pathlib import Path
import code_index as legacy
import delphi
import plsql
import polyglot
import source_bytes

def serialize(item):
    return json.dumps(item, ensure_ascii=False, sort_keys=True, indent=2)

def save_new(path,data):
    with path.open('x',encoding='utf-8',newline='\n') as f:
        f.write(data+'\n')

def sources(source, ref, encoding, allow_empty=False, languages=None, extra=None):
    allowed=set.union(*(polyglot.LANG[k] for k in (languages or polyglot.LANG)))
    if extra is not None:allowed=allowed|{'.ini','.xml','.config','.json'}
    """Read only committed blobs when --ref supplied. Ignore symlinks."""
    source=source.resolve(strict=True)
    if not source.is_dir():
        raise ValueError("Need a directory")
    if ref:
        if ref.startswith('-'):
            raise ValueError('Invalid ref')
        sha=legacy.git(source,'rev-parse','--verify',ref+'^{commit}').decode().strip()
        def entries():
            for entry in legacy.git(source,'ls-tree','-rz','--full-tree',sha).split(b'\0'):
                if not entry:
                    continue
                info,name=entry.split(b'\t',1)
                mode,kind,oid=info.split()
                path=name.decode('utf-8',errors='backslashreplace')
                if path.lower().endswith('.json') and path!='codecards.catalog.json':continue
                if kind==b'blob' and mode in (b'100644',b'100755') and Path(path).suffix.lower() in allowed:
                    yield path,oid
        def blobs():
            # Stream only supported committed files, without checking out files or running filters.
            with subprocess.Popen(['git','-C',str(source),'cat-file','--batch'],
                                  stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
                try:
                    for path,oid in entries():
                        proc.stdin.write(oid+b'\n')
                        proc.stdin.flush()
                        h=proc.stdout.readline().split()
                        if len(h)!=3 or h[:2]!=[oid,b'blob']:
                            raise ValueError('Git 物件讀取失敗')
                        size=int(h[2])
                        raw=proc.stdout.read(size)
                        if len(raw)!=size or proc.stdout.read(1)!=b'\n':
                            raise ValueError('Git 物件不完整')
                        yield path,raw
                finally:
                    proc.stdin.close()
                if proc.wait():
                    raise ValueError('Git 批次讀取失敗')
    else:
        sha=None
        def blobs():
            for root,dirs,names in os.walk(source):
                dirs[:]=[d for d in sorted(dirs) if d not in ('.git','.svn') and not (Path(root)/d).is_symlink()]
                for name in sorted(names):
                    if name.lower().endswith('.json') and name!='codecards.catalog.json':continue
                    f=Path(root)/name
                    if f.suffix.lower() in allowed and not f.is_symlink() and f.is_file():
                        yield f.relative_to(source).as_posix(),f.read_bytes()
    files={};manifest={};gaps=[]
    def read(path,raw):
        text,lost=source_bytes.read(raw,encoding)
        if lost:gaps.append(dict(src='',path=path,start=lost[0],end=lost[0],reason=lost[1]))
        return text
    for path,raw in blobs():
        if extra is not None and Path(path).suffix.lower() in ('.ini','.xml','.config','.json'):
            if path.lower().endswith('.json') and path!='codecards.catalog.json':continue
            if len(raw)>2*1024*1024:
                gaps.append(dict(src='',path=path,start=1,end=1,reason='設定檔超過 2 MiB，未讀取'))
                continue
            try:extra[path]=read(path,raw)
            except ValueError:gaps.append(dict(src='',path=path,start=1,end=1,reason='設定檔格式無法解析'))
            continue
        manifest[path]=hashlib.sha256(raw).hexdigest()
        try:
            files[path]=read(path,raw).replace('\r\n','\n').replace('\r','\n')
        except ValueError:
            gaps.append(dict(src='',path=path,start=1,end=1,reason='二進位檔，沒有可讀的文字，已略過。DFM 請另存為文字格式。'))
    if not files and not allow_empty:
        raise ValueError('沒有可讀取的來源，請檢查檔案、副檔名和編碼。')
    return files,manifest,gaps,sha

def unique_folder(out):
    out=Path(out)
    out.mkdir(parents=True,exist_ok=False)
    return out

def build(source,conf,out,ref=None):
    codecs.lookup(conf.get('fallback_encoding','cp950'))
    if not isinstance(conf.get('wrappers'),list) or any(not isinstance(x,str) or not x.strip() for x in conf['wrappers']):
        raise ValueError('wrappers 必須為名稱陣列')
    mappings=conf.get('target_map',{})
    if not isinstance(mappings,dict) or not all(isinstance(k,str) and isinstance(v,str) for k,v in mappings.items()):
        raise ValueError('target_map 必須為字串對照表')
    terms=conf.get('terms',{})
    if not isinstance(terms,dict) or not all(isinstance(d,dict) and all(
            isinstance(k,str) and isinstance(v,str) and k and v for k,v in d.items()) for d in terms.values()):
        raise ValueError('請依程序名稱將 terms 設為兩層詞彙對照表。')
    extra={}
    files,manifest,skips,sha=sources(Path(source),ref,conf.get('fallback_encoding','cp950'),conf.get('allow_empty',False),conf.get('languages',['pas','sql']),extra)
    scope={key:conf.get(key) or '未核對' for key in ('system','fab','environment','revision')}
    if any(not isinstance(x,str) for x in scope.values()):
        raise ValueError('scope 欄位應為字串')
    if sha:
        scope['revision']=sha
    if extra:conf=dict(conf,configuration=hashlib.sha256(serialize(extra).encode()).hexdigest())
    scope['snapshot']=hashlib.sha256(serialize([manifest,conf,scope]).encode()).hexdigest()
    scope['origin']='git' if sha else 'folder'
    if 'parser' in conf:
        from parser_port import stage
        methods,notices,originals=stage(files,manifest,conf,out)
    df=delphi.extract(files,conf['wrappers'])
    if 'parser' in conf:
        df['symbols']=[m for m in df['symbols'] if m['kind']=='event']+methods
        df['gaps'].extend(notices)
    db=plsql.extract({k:v for k,v in files.items() if Path(k).suffix.lower() in legacy.SQL})
    if conf.get('extensions'):
        from pp_engine import candidates
        for path,src in files.items():
            if Path(path).suffix.lower() not in legacy.SQL:continue
            occupied=[(v['start'],v['end']) for v in db['symbols'] if v['path']==path]
            db['symbols'].extend(dict(path=path,**v) for v in candidates(src,'PL/SQL',conf['extensions'],occupied))
    symbols=df['symbols']+db['symbols']
    data={'scope':scope,'manifest':manifest,'symbols':symbols,'gaps':skips+df['gaps']+db['gaps'],'rules':db['rules']}
    sym=defaultdict(list)
    for s in symbols:
        # Triggers and views are definitions, never the target of a call.
        if s['kind'] in ('trigger','view'):continue
        sym[s['name'].casefold()].append(s)
    routines={s['name'].casefold():s['name'] for s in db['symbols'] if s['kind'] in ('procedure','function')}
    alias=defaultdict(set)
    for s in db['symbols']:
        if s.get('alias') and s['kind'] in ('procedure','function'):alias[s['alias'].casefold()].add(s['name'])
    def routine(name):
        """Stored routine for a name used by a client. A schema may be missing on either side."""
        key=name.casefold()
        near=alias[key] if key in alias else {key.partition('.')[2]}
        return routines.get(key) or (routines.get(next(iter(near)).casefold(),'') if len(near)==1 else '')
    bind={k.casefold():v for k,v in mappings.items()}
    edges=df['edges']+db['edges']
    for e in edges:
        kind=e['kind']
        weak=e.pop('weak',False)
        if kind in ('BINDS','CALLS','DB_CALL'):
            target=e['dst']
            if kind=='DB_CALL' and target.casefold() in bind:
                e['literal']=target
                target=bind[target.casefold()]
                e['dst']=target
            if kind=='DB_CALL' and target.casefold() not in sym and routine(target):
                e.setdefault('literal',target)
                target=e['dst']=routine(target)
            options=sym.get(target.casefold(),[])
            if kind=='DB_CALL':
                options=[s for s in options if s['kind'] in ('procedure','function')]
            if len(options)==1 and len(sym[target.casefold()])==1:
                e['dst']=options[0]['name']
                e['resolution']='candidate' if kind=='DB_CALL' or weak else 'static'
            else:
                e['resolution']='ambiguous' if options else 'unresolved'
        else:
            e.setdefault('resolution','static')
    data['external']=db.get('external',[])
    data['queries']=db.get('queries',[])
    data['edges']=edges
    polyglot.attach(data,files,conf)
    data['language_files']=dict(__import__('collections').Counter(polyglot.language(p) for p in manifest))
    covered={r['path'] for r in symbols+data['gaps']}
    for path in files:
        if path not in covered:
            data['gaps'].append(dict(src='',path=path,start=1,end=1,reason='此檔案僅完成全文切片，無法辨識支援的入口或程序。'))
    out=unique_folder(out)
    con=sqlite3.connect(out/'index.sqlite')
    try:
        con.executescript("""
        CREATE TABLE snapshot(commit_id TEXT, scope TEXT, config TEXT);
        CREATE TABLE files(path TEXT PRIMARY KEY, sha256 TEXT, content TEXT);
        CREATE TABLE symbols(name TEXT COLLATE NOCASE,kind,path,start,end);
        CREATE INDEX definitions ON symbols(name);
        CREATE TABLE edges(src TEXT COLLATE NOCASE, dst TEXT COLLATE NOCASE, kind,path,start,end,resolution,literal);
        CREATE INDEX incoming ON edges(dst);
        CREATE INDEX outgoing ON edges(src);
        CREATE TABLE rules(src TEXT COLLATE NOCASE,condition,code,message,path,start,end);
        CREATE TABLE gaps(src TEXT COLLATE NOCASE,path,start,end,reason);
        CREATE TABLE chunks(id INTEGER PRIMARY KEY,path,anchor,first_line,last_line,body);
        """)
        con.execute('INSERT INTO snapshot VALUES(?,?,?)',(sha or scope['snapshot'],serialize(scope),serialize(conf)))
        try:
            con.execute('CREATE VIRTUAL TABLE terms USING fts5(anchor,code)')
            data['fts5']=True
        except sqlite3.OperationalError:
            data['fts5']=False
        for path,digest in manifest.items():
            con.execute('INSERT INTO files VALUES(?,?,?)',(path,digest,files.get(path)))
            if path not in files or not data['fts5']:
                continue
            for anchor,first,last,body in legacy.chunks(files[path].splitlines(),Path(path).suffix.lower()):
                r=con.execute('INSERT INTO chunks(path,anchor,first_line,last_line,body) VALUES(?,?,?,?,?)',(path,anchor,first,last,body))
                con.execute('INSERT INTO terms(rowid,anchor,code) VALUES(?,?,?)',
                            (r.lastrowid,legacy.searchable(anchor),legacy.searchable(body)))
        for table in ('symbols','edges','rules','gaps'):
            keys=[c[1] for c in con.execute('PRAGMA table_info('+table+')')]
            con.executemany('INSERT INTO '+table+' VALUES('+','.join('?' for _ in keys)+')',
                            ([item.get(k) for k in keys] for item in data[table]))
        con.commit()
    finally:
        con.close()
    save_new(out/'facts.json',serialize(data))
    data['aux']=extra
    data['routine']=routine
    if 'parser' in conf:data['originals']=originals
    return data

def connect(folder):
    con=sqlite3.connect((Path(folder)/'index.sqlite').resolve().as_uri()+'?mode=ro',uri=True)
    con.row_factory=sqlite3.Row
    return con

def describe(f):
    src,dst=f['src'],f['dst']
    kind=f['kind']
    if kind=='GAP':
        return f['reason']
    if kind=='RULE':
        return f"在 {src}，若 {f['condition']}，此分支呼叫 raise_application_error({f['code']}, '{f['message']}')。"
    if kind=='DB_CALL':
        lit=f.get('literal') or dst
        mapping=f'，設定對照為 {dst}' if lit!=dst else ''
        s=f'{src} 透過自製元件指定 {lit}{mapping}。'
        if f['resolution']=='candidate':
            s+='僅依名稱連至候選程序，實際 Schema 和部署版本待核對。'
    else:
        verb={'BINDS':'在表單綁定','CALLS':'程式內呼叫','READS':'含查詢來源','INSERTS':'含新增語句，目標為','UPDATES':'含更新語句，目標為','DELETES':'含刪除語句，目標為'}.get(kind,kind)
        s=f'{src} {verb} {dst}。'
    return s+{'unresolved':'尚未找到對應定義。','ambiguous':'定義不唯一，停止往下追查。'}.get(f['resolution'],'')

def assemble(folder,entry,limit=100):
    con=connect(folder)
    try:
        scope=json.loads(con.execute('SELECT scope FROM snapshot').fetchone()[0])
        rows=con.execute('SELECT name FROM symbols WHERE name=?',(entry,)).fetchall()
        if len(rows)!=1:
            raise ValueError('找不到唯一入口，請檢查 facts.json 或縮小快照範圍。')
        entry=rows[0][0]
        facts=[]; visited=set();queue=[entry];seen_paths=set();cache={}
        def add(f):
            if len(facts)>=limit:
                raise ValueError('此入口事實過多，請改以較小的方法或程序作為入口。')
            f=dict(f)
            for k in ('dst','src'):
                f[k]=f.get(k) or ''
            path=f['path']
            if path not in cache:
                val=con.execute('SELECT content FROM files WHERE path=?',(path,)).fetchone()
                cache[path]=(val[0] or '').splitlines() if val else []
            lines=cache[path]
            start,end=f['start'],f['end']
            if not (1<=start<=end<=len(lines)) and f['kind']!='GAP':
                raise ValueError(f'無效引用 {path} {start}..{end}')
            f.update(id='E%03d'%(len(facts)+1),snippet='\n'.join(lines[start-1:min(end,start+15)])[:1800])
            f['statement']=describe(f)
            facts.append(f)
        while queue:
            src=queue.pop(0)
            if src.casefold() in visited:continue
            visited.add(src.casefold())
            where=con.execute('SELECT path FROM symbols WHERE name=?',(src,)).fetchone()
            if where:seen_paths.add(where[0])
            items=[]
            for table,kind in [('edges',None),('rules','RULE'),('gaps','GAP')]:
                for row in con.execute('SELECT * FROM '+table+' WHERE src=?',(src,)):
                    item=dict(row)
                    if kind:
                        item.update(kind=kind,resolution='unresolved' if kind=='GAP' else 'static')
                    items.append(item)
            for f in sorted(items,key=lambda r:(r['start'],r['end'])):
                add(f)
                if f['kind'] in ('BINDS','CALLS','DB_CALL') and f['resolution'] in ('candidate','static'):
                    queue.append(f['dst'])
        for row in con.execute("SELECT * FROM gaps WHERE src=''"):
            if row['path'] in seen_paths:add(dict(row,kind='GAP',resolution='unresolved'))
        return dict(scope=scope,entry=entry,facts=facts,draft=[],mode='template',
                    total_gaps=con.execute("SELECT COUNT(*) FROM gaps").fetchone()[0])
    finally:con.close()
