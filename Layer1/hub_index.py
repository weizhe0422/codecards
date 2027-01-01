"""Git blob index for the Studio team workspace. No checkout or project evaluation."""
import hashlib, json, os, re, subprocess, tempfile, time
from pathlib import Path
from collections import Counter, defaultdict
import jobs, parser_port, polyglot, delphi, plsql, csharp_sql, source_bytes

ROSLYN = Path(os.environ.get('CODECARDS_ROSLYN') or Path(__file__).resolve().parent/'.runtime/roslyn/CodeCards.Roslyn')
PAS = {'.pas','.dpr','.dpk','.inc'}
SQL = polyglot.LANG['sql']
DEFS = re.compile(r'(?i)^\s*(?:(?:create\s+(?:or\s+replace\s+)?)?(?:class\s+)?(?:procedure|function|constructor|destructor|trigger|package(?:\s+body)?)\s+)([\w.$#]+)')
TABLE = re.compile(r'(?i)\b(from|join|delete\s+from|update|insert\s+into|merge\s+into|call|execute\s+procedure)\s+((?:"?[\w$#]+"?\.)?"?[\w$#]+"?)')
ERROR = re.compile(r'(?i)\b(raise_application_error|raise|showmessage(?:fmt)?|messagedlg|messagebox(?:\.show)?|exception\.create(?:fmt)?|throw|log(?:error|exception)|sqlerrm|except|catch|when\s+others)\b')
CANDIDATE = re.compile(r'(?i)\b(select|insert|update|delete|merge|execute\s+immediate|execsql|from|join|call|commandtext|sql\.add)\b')
CALL = re.compile(r'(?i)\b([\w.]+)\s*\(')
def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def parse(path, src, rules, scratch, unit=None, reports=None):
    sql_sites=[]
    ext = Path(path).suffix.lower()
    lines = src.splitlines()
    methods, cards, gaps, metrics, events = [], [], [], {}, []
    database = None
    effects = defaultdict(list)
    cs_owners={}
    def gap(n, reason):
        gaps.append(dict(file=path,line=n,reason=reason,text=lines[n-1][:200] if 0<n<=len(lines) else ''))
    # DFM event bindings have their own source positions, independent of .pas.
    if ext=='.dfm':
        form=delphi.extract({path:src},[])
        for item in form['gaps']:gap(item['start'],item['reason'])
        for e in form['edges']:
            if e['kind']=='BINDS':
                methods.append(dict(name=e['src'],start=e['start'],end=e['end'],calls=[e['dst']],event=True))
    elif ext in PAS:
        seen = set()
        for key in parser_port.LABEL:
            if not parser_port.available(key):
                metrics[key] = None
                continue
            t = time.monotonic()
            try:
                rows, notes = parser_port.run_one(key,src,path,scratch)
                metrics[key] = [len(rows),round((time.monotonic()-t)*1000),len(notes)]
                for a,b,name,*rest in rows:
                    ref = a,name.split('.')[-1].lower()
                    if ref not in seen:
                        methods.append(dict(name=name,start=a,end=b))
                        seen.add(ref)
            except Exception:
                gap(0,key+' 解析失敗')
                metrics[key] = [0,round((time.monotonic()-t)*1000),1]
    elif ext == '.cs':
        try:
            t = time.monotonic()
            out = unit if unit is not None else polyglot.analyze(src)
            if not out:raise ValueError('Roslyn')
            if reports is None:reports=csharp_sql.Project({path:out}).results[path]
            sql_sites=[r for r in reports if not r.get('proc')]
            methods,events = out['rows'],out['events']
            metrics['Roslyn'] = [len(methods),round((time.monotonic()-t)*1000),out['diagnostics']]
            if out['diagnostics']:gap(0,'Roslyn 語法診斷 '+str(out['diagnostics']))
        except (OSError,ValueError,subprocess.SubprocessError):
            metrics['Roslyn'] = None
            gap(0,'Roslyn 不可用，僅擷取文字線索')
    else:
        database = plsql.extract({path:src})
        methods = [dict(name=m['name'],start=m['start'],end=m['end'],calls=[]) for m in database['symbols']]
        if not methods:
            for n,line in enumerate(lines,1):
                match = DEFS.match(line)
                if match:
                    if methods:methods[-1]['end']=n-1
                    methods.append(dict(name=match[1],start=n,end=len(lines)))
        for e in database['gaps']:
            if not e['reason'].startswith('找不到唯一的呼叫目標'):gap(e['start'],e['reason'])
        for e in database['edges']:
            if e['kind']!='CALLS':
                effects[e['start']].append((e['kind'],e['dst']))
    counts = Counter()
    def add(kind,name,n,end=None,owner='',calls=None,note=''):
        base = [path,kind,name.casefold(),owner]
        counts[tuple(base)] += 1
        key = digest(base+[counts[tuple(base)]])[:24]
        block = '\n'.join(lines[n-1:end or n])
        cards.append(dict(id=key,kind=kind,name=name,file=path,line=n,end=end or n,owner=owner,
            text=(note+' '+block.strip()).strip()[:650],source=block[:32000] if kind=='CODE' else '',calls=calls or [],fp=digest([base,block,note])))
        return key
    starts, covered, candidates = defaultdict(list), set(), set()
    for m in methods:
        a,b=m['start'],m['end']
        calls = m.get('calls')
        if calls is None:
            calls = sorted(set(CALL.findall('\n'.join(lines[a:b])))|set(re.findall(r'(?im)^\s*([\w.]+)\s*;', '\n'.join(lines[a:b]))))[:500]
        m['id']=add('CODE',m['name'],a,b,calls=calls,note=m.get('routes',''))
        if m.get('event'):cards[-1]['event']=True
        starts[a].append(m)
        covered.add(('CODE',a))
        candidates.add(('CODE',a))
    # Keep database calls separate from ordinary same-language name matching.
    dbrefs=[]
    for e in (database or {}).get('edges',[])+(database or {}).get('external',[]):
        if e['kind']=='CALLS':
            for m in methods:
                if m['name']==e['src'] and m['start']<=e['start']<=m['end']:
                    dbrefs.append((m['id'],e['dst'],e['start']))
    if ext=='.cs':
        for m in methods:
            for r in reports or []:
                n=r['line']
                if m['name']!=r['method'] or not m['start']<=n<=m['end']:continue
                if r.get('proc'):dbrefs.append((m['id'],r['proc'],n))
                for reason in r['reasons']:gap(n,reason)
                if r.get('audit_only'):continue
                for ref in r['refs']:
                    status='' if r['status']=='parsed' else ' · CANDIDATE'
                    pair=(ref['kind']+status,ref['name'])
                    if (pair,m['id']) not in cs_owners.setdefault(n,[]):cs_owners[n].append((pair,m['id']))
    if ext=='.pas':
        pascal=delphi.extract({path:src},['Db.Call','Db.ExecProc'])
        for issue in pascal['gaps']:
            if 'DB 呼叫' in issue['reason']:gap(issue['start'],issue['reason'])
        for call in pascal['edges']:
            if call['kind']=='DB_CALL':
                owners=[m for m in methods if m['start']<=call['start']<=m['end']]
                if len(owners)==1:dbrefs.append((owners[0]['id'],call['dst'],call['start']))
    dbdefs=defaultdict(list)
    if ext in SQL:
        for obj in database['symbols']:
            dbdefs[obj['start']].append(obj['name'].casefold())
    byid={c['id']:c for c in cards}
    for owner,target,line in dbrefs:
        byid[owner].setdefault('db_calls',[]).append(target.casefold())
        byid[owner].setdefault('db_sites',{}).setdefault(target.casefold(),[]).append(line)
        covered.add(('DATA',line))
        candidates.add(('DATA',line))
    for c in cards:
        if c['line'] in dbdefs:c['db_names']=dbdefs[c['line']]
    for e in events:
        add('CODE',e['source']+' → '+e['handler'],e['line'],calls=[e['handler']],note='event')
    active=[]
    suggestions=Counter()
    # A declaration with a matching implementation does not need a second
    # method card. A package header is a container, not a missing procedure.
    implemented={m['name'].rsplit('.',1)[-1].casefold() for m in methods}
    implementation=next((i for i,line in enumerate(lines,1) if re.match(r'(?i)^\s*implementation\b',line)),0)
    # Associate SELECT with its parsed FROM, even across lines. Respect nested
    # subqueries and statement boundaries. Keep genuinely unparsed candidates.
    linked_selects=set()
    if database and database['symbols']:
        depth=0
        selects={}
        try:
            for t in plsql._tokens(src.replace('\r\n','\n').replace('\r','\n')):
                if t.key==';':
                    selects.clear()
                    depth=0
                elif t.key=='(':depth+=1
                elif t.key==')':
                    selects.pop(depth,None)
                    depth=max(0,depth-1)
                elif t.key=='SELECT':selects[depth]=t.line
                elif t.key=='FROM' and depth in selects and any(op=='READS' for op,_ in effects.get(t.line,())):
                    linked_selects.add(selects.pop(depth))
        except ValueError:
            pass  # plsql.extract already reported the malformed source.
    for n,line in enumerate(lines,1):
        active=[m for m in active if m['end']>=n]+starts[n]
        owner=active[-1]['id'] if active else ''
        if not line.strip() or line.lstrip().startswith(('//','--','(*','/*','{*')):continue
        if ext=='.dfm':continue
        definition=DEFS.match(line)
        if ext!='.cs' and definition:
            declaration=(ext in PAS and n<implementation and definition[1].casefold() in implemented)
            container=(database and database['symbols'] and re.search(r'(?i)\bpackage\s+body\b',definition[0]))
            if not (declaration or container):candidates.add(('CODE',n))
        if ext=='.cs' and re.search(r'\b(?:public|protected|private|internal)\b[^;=]*\w+\s*\(',line):
            candidates.add(('CODE',n))
            if owner:covered.add(('CODE',n))
        sql = re.sub(r"""['"]\s*(?:\+|\|\|)\s*['"]""",'',line)
        if ext!='.cs' and CANDIDATE.search(line):candidates.add(('DATA',n))
        if n in linked_selects:covered.add(('DATA',n))
        accesses=list(effects.get(n,()))
        # Fallback only for text outside a parsed routine or SQL embedded in a client.
        if ext!='.cs' and not accesses and not (database and database['symbols']):
            for match in TABLE.finditer(sql):
                obj=match[2].replace('"','')
                if obj.lower() in ('set','where','of','select','dual','only'):continue
                verb=match[1].upper().split()[0]
                op={'FROM':'READS','JOIN':'READS','INSERT':'INSERTS','UPDATE':'UPDATES',
                    'DELETE':'DELETES','MERGE':'MERGES'}.get(verb)
                if op:accesses.append((op+' · CANDIDATE',obj))
        for (op,obj),src_id in (cs_owners.get(n,[]) if ext=='.cs' else [(pair,owner) for pair in accesses]):
            add('DATA',obj,n,owner=src_id,note=op)
            cards[-1]['effect']=op
            candidates.add(('DATA',n))
            covered.add(('DATA',n))
        error=ERROR.search(line)
        if error:
            candidates.add(('ERROR',n))
            code=re.search(r"(?i)\b(?:ORA-\d+|ERR[_\w-]+|E\d{3,})\b|-\d{4,}",line)
            add('ERROR',code[0] if code else error[0],n,owner=owner,note=error[0])
            covered.add(('ERROR',n))
        for call in CALL.findall(line):
            name=call.split('.')[-1].casefold()
            if name in rules:
                kind=rules[name]
                candidates.add((kind,n))
                if (kind,n) not in covered:
                    add(kind,call,n,owner=owner,note='Pattern')
                    covered.add((kind,n))
            elif re.search('warn|error|fail|query|fetch|exec|notify|alert|sql',name) and not error and ('DATA',n) not in covered:
                suggestions[name]+=1
                candidates.add(('ERROR' if re.search('warn|error|fail|notify|alert',name) else 'DATA',n))
    for kind,n in sorted(candidates-covered):gap(n,kind+' 候選行未建卡')
    return dict(source_text=src,sql_sites=sql_sites,cards=cards,gaps=gaps,metrics=metrics,suggestions=dict(suggestions),
        coverage={k:[sum(t==k for t,n in candidates&covered),sum(t==k for t,n in candidates)] for k in ('CODE','DATA','ERROR')})

def link(cards,missing=None):
    lookup=defaultdict(list)
    db=defaultdict(list)
    for c in cards:
        if c['kind']=='CODE':
            for name in c.get('db_names',[]):db[name].append(c)
            lookup[polyglot.language(c['file']),c['name'].split('.')[-1].casefold()].append(c)
    edges=set()
    for c in cards:
        if c['owner']:
            kind=c.get('effect') or ('RAISES · CANDIDATE' if c['kind']=='ERROR' else c['kind'])
            edges.add((c['owner'],kind,c['id']))
        for name in c.get('db_calls',[]):
            targets=list(db.get(name,()))
            if c.get('db_names') and '.' not in name:
                prefix=c['db_names'][0].rpartition('.')[0]
                if prefix:targets+=db.get(prefix+'.'+name,[])
            if len(targets)!=1 and missing is not None:
                for line in c.get('db_sites',{}).get(name,[c['line']]):
                    missing.append(dict(file=c['file'],line=line,text=name,reason='程序目標不唯一或不存在'))
            if len(targets)==1:edges.add((c['id'],'DB_CALL · CANDIDATE',targets[0]['id']))
        for name in c['calls']:
            matches=lookup.get((polyglot.language(c['file']),name.split('.')[-1].casefold()),[])
            if '.' in name and not name.casefold().startswith(('self.','this.')):
                matches=[m for m in matches if m['name'].casefold()==name.casefold()]
            if len(matches)==1 and matches[0]['id']!=c['id']:
                edges.add((c['id'],'BINDS · CANDIDATE' if c.get('event') else 'CALL',matches[0]['id']))
            elif c.get('event') and missing is not None:
                missing.append(dict(file=c['file'],line=c['line'],text=name,reason='事件處理方法不唯一或不存在'))
    return sorted(edges)

def scan(system,rules,cache,canonical=None):
    repo,local=jobs.source_info(system['repo'])
    with tempfile.TemporaryDirectory(prefix='cc-index-') as tmp:
        work=Path(tmp)
        jobs.git(work,'clone','--no-checkout','--no-local','--single-branch','--depth=1','--branch',system['branch'],'--',repo,'src',local=local)
        root=work/'src'
        rev=jobs.git(root,'rev-parse','HEAD')
        tree=jobs.git(root,'ls-tree','-rlz','HEAD')
        data, fresh, reused, size = {}, {}, 0, 0
        # Invalidate dependencies when any C# file changes, including partial
        # classes and helpers outside the edited file.
        cs_digest=digest([v for v in tree.split('\0') if v.lower().endswith('.cs')])
        units={}
        pending={}
        for item in tree.split('\0'):
            if not item:continue
            meta,path=item.split('\t',1)
            mode,typ,oid,length=meta.split()
            if mode not in ('100644','100755') or Path(path).suffix.lower() not in PAS|SQL|{'.cs','.dfm'}:continue
            if path in data:raise ValueError('檔名編碼衝突')
            key=digest(['6.2.0/7',cs_digest if path.lower().endswith('.cs') else '',path,oid,rules,str(ROSLYN),ROSLYN.exists(),[parser_port.available(k) for k in parser_port.LABEL]])
            if key in cache:
                parsed=cache[key]
                reused+=1
            else:
                if int(length)>8*1024*1024:raise ValueError('單檔超過 8 MiB，未更新索引')
                size+=int(length)
                if size>256*1024*1024:raise ValueError('變更檔案超過 256 MiB，請拆分專案')
                raw=subprocess.run(['git','cat-file','blob',oid],cwd=root,timeout=60,check=True,capture_output=True,
                    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}).stdout
                # Read the bytes the way the cards do. A binary form is only told apart here.
                try:src=source_bytes.read(raw,'cp950')[0]
                except ValueError:src=raw.decode('cp950','replace')
                if path.lower().endswith('.cs'):
                    pending[path]=(key,src)
                    continue
                parsed=parse(path,src,rules,work)
                fresh[key]=parsed
            data[path]=(key,parsed)
        wrappers=[k for k,v in rules.items() if v=='DATA']
        units=polyglot.analyze_project({p:v[1] for p,v in pending.items()})
        project=csharp_sql.Project(units,wrappers)
        for path,(key,src) in pending.items():
            parsed=parse(path,src,rules,work,units.get(path,{}),project.results[path])
            fresh[key]=parsed
            data[path]=(key,parsed)
        if not data:raise ValueError('找不到支援的原始碼')
        if canonical is not None:
            import build_cards
            # Keep the legacy detector for independent coverage, but persist only
            # the same cards and query evidence that Studio would export.
            setup=dict(system=system['name'],fab=system['site'] or '未核對',
                environment='未核對',languages=list(polyglot.LANG),**parser_port.options({'parsers':['builtin']}))
            config=jobs.compiler_config(setup,rev,['Db.Call','Db.ExecProc']+wrappers,[],'builtin')
            cfg=work/'settings.json';cfg.write_text(json.dumps(config),encoding='utf8')
            out=work/'cards'
            build_cards.compile_cards(root,cfg,out,rev,cards_only=True)
            canonical.update(doc=json.loads((out/'layer1.json').read_bytes()),
                             source=json.loads((out/'SourceIndex.json').read_bytes()))
        return rev,data,fresh,reused
