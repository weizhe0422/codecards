"""Selection and line-preserving preprocessing for the Delphi CODE card front-end."""
import os, platform, re, subprocess, tempfile, time, hashlib, json
from pathlib import Path
import posixpath
import xml.etree.ElementTree as ET
import dataflow,delphi,pp_engine

HOME=Path(__file__).resolve().parent
LABEL={'builtin':'CodeCards','ast':'DelphiAST','tree':'Tree-sitter Pascal'}
BUILD={'builtin':'1.5','ast':'3840253 / FPC 3.2.2','tree':'576a5c2 / 0.25.2'}
if platform.system()=='Darwin':BUILD['ast']='3840253 / macOS FPC'
def executable(k):
    if platform.system()=='Darwin':
        return HOME/'native'/('darwin-'+platform.machine().lower())/('astcli' if k=='ast' else 'tscli')
    return HOME/'native'/({'ast':'astcli','tree':'tscli'}[k]+('.exe' if os.name=='nt' else ''))

def available(k):
    if k=='builtin':return True
    return (((platform.system() in ('Windows','Linux') and platform.machine().lower() in ('amd64','x86_64')) or (platform.system()=='Darwin' and platform.machine().lower()=='arm64'))
            and executable(k).is_file() and os.access(executable(k),os.X_OK))

def options(obj):
    ids=obj.get('parsers',['builtin'])
    if not isinstance(ids,list) or not 1<=len(ids)<=3 or not all(isinstance(k,str) and k in LABEL for k in ids) or len(set(ids))!=len(ids):
        raise ValueError('請選擇一至三個不同的 Parser。')
    for k in ids:
        if not available(k):raise ValueError(LABEL[k]+' 無法執行，請檢查平台與執行權限。')
    flags=obj.get('defines','VER150,WIN32')
    if not isinstance(flags,str) or len(flags)>2048:raise ValueError('編譯符號設定錯誤。')
    flags=sorted(set(x.upper() for x in re.split(r'[,;\s]+',flags) if x))
    if not all(re.fullmatch('[A-Z_][A-Z0-9_]*',x) for x in flags):raise ValueError('編譯符號須是識別字，請以逗號分隔。')
    enabled=obj.get('preprocess','parsers' in obj)
    if type(enabled)!=bool:raise ValueError('前處理選項錯誤')
    return dict(parsers=ids,defines=flags,preprocess=enabled)

# Mask inactive source while preserving original byte-independent line numbers.
TOK=re.compile(r"'(?:''|[^'\n])*'|//[^\n]*|\{[^}]*\}|\(\*.*?\*\)",re.S)
class Unsupported(Exception):pass
def constant_block(text):
    """Recognise only complete constant declarations, ignoring comments and quoted data."""
    masked=TOK.sub(lambda m:'0' if m[0].startswith("'") else ' ',text).strip()
    if not re.match(r'(?i)^const\b',masked) or not masked.endswith(';'):return False
    for decl in masked[5:-1].split(';'):
        if not re.fullmatch(r'\s*\w+\s*(?::\s*[\w.]+\s*)?=\s*[\w\s$#.+*/()\-]+',decl):return False
        if re.search(r'(?i)\b(?:begin|end|procedure|function|constructor|destructor|uses|asm|implementation|initialization|finalization|var|type|unit|class|raise|try|exit)\b',decl):return False
    return True

def preprocess(files,path,flags,lookup):
    names=set(flags)
    budget=[0]
    def process(file,chain):
        if file in chain or len(chain)>12:raise Unsupported('Include 迴圈或過深')
        text=files[file]
        budget[0]+=len(text)
        if budget[0]>32*1024*1024:raise Unsupported('前處理展開過大')
        stack=[];active=True;out=[];pos=0
        def emit(chunk,on):
            out.append(chunk if on else re.sub('[^\n]',' ',chunk))
        for m in TOK.finditer(text):
            emit(text[pos:m.start()],active)
            raw=m[0];pos=m.end()
            directive=re.fullmatch(r'(?:\{|\(\*)\s*\$([a-z]+)\s*(.*?)(?:\}|\*\))',raw,re.S|re.I)
            if not directive:
                emit(raw,active);continue
            cmd=directive[1].upper();arg=directive[2].strip();sym=arg.upper()
            if cmd in ('IFDEF','IFNDEF','DEFINE','UNDEF') and not re.fullmatch('[A-Z_][A-Z0-9_]*',sym):
                raise Unsupported('不支援的編譯符號 '+arg)
            if cmd in ('IFDEF','IFNDEF'):
                stack.append((active,False))
                active=active and ((sym in names)==(cmd=='IFDEF'))
            elif cmd=='ELSE':
                if not stack or stack[-1][1]:raise Unsupported('ELSE 配對錯誤')
                parent,_=stack[-1];stack[-1]=(parent,True)
                active=parent and not active
            elif cmd=='ENDIF':
                if not stack:raise Unsupported('ENDIF 配對錯誤')
                active=stack.pop()[0]
            elif cmd.startswith('IF') or cmd in ('ELSEIF','IFEND'):raise Unsupported('尚未支援 '+cmd)
            elif active and cmd=='DEFINE':names.add(sym)
            elif active and cmd=='UNDEF':names.discard(sym)
            elif active and cmd in ('I','INCLUDE') and arg not in ('+','-'):
                rel=arg.strip("'").replace('\\','/')
                key=posixpath.normpath(posixpath.join(posixpath.dirname(file),rel)).casefold()
                target=lookup.get(key)
                if not target or files.get(target) is None or not key.endswith('.inc'):raise Unsupported('找不到唯一的相對路徑 INC '+rel)
                nested=process(target,chain+[file])
                if TOK.sub(lambda z:z[0] if z[0].startswith("'") else '',nested).strip():
                    if not constant_block(nested):
                        raise Unsupported('INC 非純常數宣告，需人工核對 '+rel)
                    # The include contributes no methods. Keep declarations on the directive's line.
                    flat=TOK.sub(lambda z:z[0] if z[0].startswith("'") else ' ',nested)
                    out.append(' '+' '.join(flat.splitlines())+' ')
            emit(raw,False)
        emit(text[pos:],active)
        if stack:raise Unsupported('未配對的條件指令')
        return ''.join(out)
    return process(path,[])

def norm(x):return ''.join(x.casefold().split())
def header(s):
    if not s.endswith(';'):return '?','?'
    m=re.search(r'(?i)(?:procedure|constructor|destructor|function)\s+[\w.]+\s*(?:\((.*?)\))?\s*(?::\s*([\w.]+))?\s*;',s)
    if not m:return '?','?'
    args=[]
    for item in (m[1] or '').split(';'):
        if not item.strip():continue
        z=re.fullmatch(r'\s*(?:(const|var|out)\s+)?([\w,\s]+):(.+)',item,re.I)
        if not z:return '?','?'
        args.extend(norm((z[1]+':' if z[1] else '')+n+':'+z[3]) for n in z[2].split(','))
    return ','.join(args),norm(m[2] or '')

def xmlrows(raw):
    def typ(t):
        if t is None:return ''
        if t.get('type')=='array':return 'arrayof'+typ(t.find('TYPE'))
        return norm(t.get('name','?'))
    for n in ET.fromstring(raw).findall('./IMPLEMENTATION//METHOD'):
        body=n.find('STATEMENTS')
        if body is None or int(body.get('end_line'))<int(n.get('begin_line')):continue
        args=[]
        for p in n.findall('./PARAMETERS/PARAMETER'):
            mode=p.get('kind','')
            args.append(norm((mode+':' if mode else '')+p.find('NAME').get('value')+':'+typ(p.find('TYPE'))))
        yield n.get('begin_line'),body.get('end_line'),n.get('name'),','.join(args),typ(n.find('./RETURNTYPE/TYPE'))

def run_one(k,src,path,scratch):
    lines=src.splitlines()
    if k=='builtin':
        df=delphi.extract({path:src},[])
        gaps=df['gaps']
        rows={(s['start'],s['name'].casefold()):(s['start'],s['end'],s['name']) for s in df['symbols']}
        for m in dataflow.parse(path,lines,gaps):
            rows.setdefault((m.start,m.symbol.casefold()),(m.start,m.end,m.symbol))
        return [(*x,*header(lines[x[0]-1].strip())) for x in rows.values()],[g['reason'] for g in gaps]
    if len(src.encode())>32*1024*1024:raise ValueError('單一檔案超過 32 MiB')
    (scratch/'input.pas').write_bytes(src.encode())
    p=subprocess.run([str(executable(k))],cwd=scratch,timeout=45,capture_output=True,check=True)
    notes=p.stderr.decode(errors='replace').splitlines()
    if k=='ast':rows=xmlrows(p.stdout)
    else:rows=(x.split('\t') for x in p.stdout.decode().splitlines())
    tt=delphi._lex(src,lambda *args:None)
    unit=tt[1].text if len(tt)>1 and tt[0].key=='unit' else Path(path).stem
    out=[]
    for a,b,name,args,ret in rows:
        a,b=int(a),int(b)
        if not name or not 1<=a<=b<=len(lines):raise ValueError('方法位置不合法')
        if '.' not in name:name=unit+'.'+name
        out.append((a,b,name,norm(args),norm(ret)))
    return out,notes

def stage(files,manifest,cfg,out):
    k=cfg['parser'];lookup={};changed={};report=[];gaps=[];symbols=[]
    for f in files:
        key=f.casefold()
        lookup[key]=None if key in lookup else f
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        for path in sorted(x for x in manifest if x.lower().endswith('.pas')):
            src=files.get(path);rows=[];notes=[];state='ok';ms=0;expanded=cfg['preprocess']
            if src is None:state='skipped';notes=['無法解碼或二進位檔']
            else:
                try:
                    if expanded:
                        try:
                            clean=preprocess(files,path,cfg['defines'],lookup)
                            if clean!=src:changed[path]=src;files[path]=clean
                        except Unsupported as ex:
                            # One directive must not hide a whole file. Every build branch stays visible.
                            expanded=False;notes=['前處理未完成，改讀未展開的原始碼，各編譯分支都會列出。'+str(ex)]
                    started=time.perf_counter()
                    rows,more=run_one(k,files[path],path,Path(temp))
                    ms=round((time.perf_counter()-started)*1000,3)
                    notes+=more
                    if notes:state='partial'
                except (OSError,subprocess.SubprocessError,ValueError,AttributeError,TypeError,ET.ParseError,IndexError,RecursionError) as ex:
                    state='failed';notes=[type(ex).__name__+' · '+str(ex)[:200]]
                if state in ('failed','skipped'):
                    changed[path]=src
                    files[path]='\n'*src.count('\n')
            for msg in notes:gaps.append(dict(src='',path=path,start=1,end=1,reason=LABEL[k]+' · '+msg))
            extra=[]
            if cfg.get('extensions') and state in ('ok','partial') and expanded:
                extra=pp_engine.candidates(files[path],'Delphi',cfg['extensions'],[(r[0],r[1]) for r in rows])
                symbols.extend(dict(path=path,**v) for v in extra)
            report.append(dict(path=path,extensions=extra,sha=manifest[path],state=state,notes=notes,ms=ms,methods=rows))
            for a,b,n,args,ret in rows:
                symbols.append(dict(path=path,start=a,end=b,kind='method',name=n))

    native_id=hashlib.sha256(executable(k).read_bytes()).hexdigest() if k!='builtin' else None
    (out.parent/'methods.json').write_text(json.dumps(dict(id=k,label=LABEL[k],build=BUILD[k],binary=native_id,files=report),ensure_ascii=False),encoding='utf8')
    return symbols,gaps,changed

def check_native():
    """Run a trusted embedded unit only. No local project is needed."""
    status={'builtin':True}
    probe='unit Tiny;\ninterface\nimplementation\nprocedure Check;\nbegin end;\nend.\n'
    for k in ('ast','tree'):
        status[k]=False
        if not available(k):continue
        try:
            with tempfile.TemporaryDirectory() as tmp:
                methods,notes=run_one(k,probe,'Tiny.pas',Path(tmp))
                status[k]=(not notes and len(methods)==1 and methods[0][:3]==(4,5,'Tiny.Check'))
        except Exception:
            pass
    return status
